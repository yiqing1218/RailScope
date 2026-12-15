"""Attach only uniquely evidenced current reference shapes to new collection sections."""
import argparse,sqlite3,json,hashlib,math
from collections import Counter
from pathlib import Path
from datetime import date

def valid_shape(raw):
    try:
        g=json.loads(raw)
        typ=g.get('type');p=g['coordinates']
        if typ=='LineString':p=[p]
        if typ not in ('LineString','MultiLineString') or not p:return False
        return all(len(part)>=2 and all(len(xy)>=2 and
          math.isfinite(xy[0]) and -180<=xy[0]<=180 and
          math.isfinite(xy[1]) and -90<=xy[1]<=90 for xy in part)
          and any(pt[:2]!=part[0][:2] for pt in part[1:]) for part in p)
    except (ValueError,TypeError,AttributeError,KeyError,IndexError):
        return False

def credible(d,p):
    try:
        s={'day':'','month':'-01','year':'-01-01'}[p]
        return len(d)==10-len(s) and bool(date.fromisoformat(d+s))
    except (TypeError,ValueError,KeyError):return False

def main(src,out):
    if out.exists() or out.resolve()==src.resolve():raise ValueError('use a new output DB')
    c=sqlite3.connect(src.resolve().as_uri()+'?mode=ro',uri=True)
    db=sqlite3.connect(out);c.backup(db);c.close()
    db.execute('PRAGMA foreign_keys=ON')
    db.execute('''CREATE TABLE collection_geometry_reference (
     section TEXT PRIMARY KEY REFERENCES section(id),reference_section TEXT NOT NULL REFERENCES section(id),
     geometry_sha256 TEXT NOT NULL,geometry_source TEXT NOT NULL,matching_rule TEXT NOT NULL)''')
    ct=Counter()
    rows=db.execute("""SELECT m.id,m.line,m.section,m.date,m.precision,m.status,m.forecast,
                              s.origin,s.destination
                       FROM milestone m JOIN section s ON m.section=s.id
                       WHERE m.source LIKE 'collection:%' AND s.id LIKE 'collection:%'
                             AND s.geometry IS NULL""").fetchall()
    for mid,line,sec,d,prec,status,fc,a,b in rows:
        ct['events_total']+=1
        if fc or status not in ('construction','operating') or not credible(d,prec) or not a or not b or a==b:
            ct['excluded']+=1;continue
        match=db.execute("""SELECT id,geometry,geometry_source FROM section WHERE line=?
         AND id NOT LIKE 'collection:%' AND geometry IS NOT NULL
         AND ((origin=? AND destination=?) OR (origin=? AND destination=?))""",(line,a,b,b,a)).fetchall()
        if not match:ct['no_exact_reference']+=1;continue
        if len(match)!=1:ct['ambiguous']+=1;continue
        ref,g,gs=match[0]
        if not gs or not any(x in gs for x in ('现状','OSM')) or not valid_shape(g):
            ct['invalid_or_undocumented_geometry']+=1;continue
        prov=f'现状轨道参考（非历史测量） · {gs} · 对照区段 {ref}'
        c=db.execute("""INSERT OR IGNORE INTO collection_geometry_reference VALUES(?,?,?,?,?)""",
           (sec,ref,hashlib.sha256(g.encode()).hexdigest(),gs,'exact_line_and_unordered_endpoints_unique'))
        if c.rowcount:
            db.execute('UPDATE section SET geometry=?,geometry_source=? WHERE id=? AND geometry IS NULL',(g,prov,sec))
            ct['linked_sections']+=1
        ct['linked_events']+=1
        ct['linked_'+status]+=1
    # Playback uses section id as drawing edge; budget is distinct geometry sections, not event count.
    assert not db.execute('PRAGMA foreign_key_check').fetchmany(1)
    assert db.execute('PRAGMA quick_check').fetchone()==('ok',)
    db.commit()
    print(json.dumps(ct,ensure_ascii=False))
    print('2026-12-03 bound plans:',db.execute(
          "SELECT count(*) FROM run WHERE day='2026-12-03' AND record='dated_plan' AND corridor IS NOT NULL").fetchone()[0])
if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('source',type=Path);p.add_argument('output',type=Path)
    a=p.parse_args();main(a.source,a.output)
