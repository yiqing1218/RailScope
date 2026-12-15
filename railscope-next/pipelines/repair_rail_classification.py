"""Correct the persisted class of provably operating OSM ordinary rail edges."""
from __future__ import annotations
import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path
import shutil
import sqlite3
from osm_source import describe

REVISION='source-tags-national-rail-1'

def classify(tags):
    if (tags.get('railway')!='rail' or tags.get('usage') not in ('main','branch')
        or tags.get('service') or tags.get('freight')=='only' or tags.get('passenger') in ('no','none')
        or tags.get('construction') or tags.get('proposed') or tags.get('disused') in ('yes','true')
        or tags.get('abandoned') in ('yes','true')):
        return None
    p=describe(tags)
    return p[1] if p in (('rail','conventional','operating'),('rail','high_speed','operating')) else None

def digest(path):
    with path.open('rb') as inp:return hashlib.file_digest(inp,'sha256').hexdigest()

def run(source,output):
    if not source.is_dir() or source.resolve()==output.resolve() or output.exists():
        raise ValueError('output must be a new archive directory')
    manifest=json.loads((source/'manifest.json').read_text('utf-8-sig'))
    if manifest['snapshot']!=output.name or manifest['snapshot']!=source.name:
        raise ValueError('identity must stay unchanged')
    output.mkdir(parents=True)
    old=source/'canonical.sqlite'; new=output/old.name
    print('Copying fixed-snapshot data pack',flush=True)
    shutil.copyfile(old,new)
    if digest(new)!=manifest['files'][old.name]:
        raise ValueError('source/database hash mismatch')
    shutil.copyfile(source/'transport.pmtiles',output/'transport.pmtiles')
    if digest(output/'transport.pmtiles')!=manifest['files']['transport.pmtiles']:
        raise ValueError('geometry tiles hash mismatch')
    counts=Counter()
    with sqlite3.connect(new) as db:
        db.execute('pragma foreign_keys=on')
        wk=db.execute("select 1 from source_snapshot where source_sha256=?",(manifest['source_sha256'],)).fetchone()
        if not wk:raise ValueError('source fingerprint absent')
        rows=db.execute("""
          SELECT e.id,s.tags FROM entity e JOIN edge ed ON ed.id=e.id
          JOIN source_object s ON s.ref=e.source_ref
          WHERE e.kind='rail' AND e.status='operating' AND e.class='unknown'
            AND s.ref like 'osm:way:%' AND json_extract(s.tags,'$.railway')='rail'
            AND json_extract(s.tags,'$.usage') IN ('main','branch')
          ORDER BY e.id
        """).fetchall()
        corrections=[]
        for key,t in rows:
            if cl:=classify(json.loads(t)):
                counts[cl]+=1;corrections.append((cl,key))
        if not corrections:raise ValueError('no evidence-backed classification changes')
        cursor=db.executemany("update entity set class=? where id=? and kind='rail' and status='operating' and class='unknown'",corrections)
        if cursor.rowcount!=len(corrections):raise ValueError('unexpected classification write')
        print('Corrected class only:',dict(counts),flush=True)
    db.close()
    patched=digest(new)
    audit={'policy':REVISION,'original_pack_sha256':manifest['files']['canonical.sqlite'],'patched_pack_sha256':patched,
           'changed':len(corrections),'counts_by_class':dict(counts),'changed_only':'entity.class','source_sha256':manifest['source_sha256']}
    manifest['files']['canonical.sqlite']=patched
    manifest['rail_classification_revision']=audit
    (output/'manifest.json').write_text(json.dumps(manifest,ensure_ascii=False,separators=(',',':')),encoding='utf-8')
    (output/'rail-classification-audit.json').write_text(json.dumps(audit,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps(audit),flush=True)

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('source',type=Path)
    p.add_argument('output',type=Path)
    a=p.parse_args()
    run(a.source,a.output)
