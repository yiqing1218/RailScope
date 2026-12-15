"""Apply evidence-backed *present-day reference* coordinates to an existing dated section."""
import argparse,hashlib,json,math,sqlite3
from pathlib import Path
LINE='urban:芜湖:WHU-1'
SECTION=LINE+'-01'
OPEN='2021-11-03'

def apply(db, canonical, evidence):
    e=json.loads(Path(evidence).read_text('utf-8-sig'))
    assert e['event_id']==652 and e['same_line_section']==SECTION
    event=db.execute("""select m.line,m.section,m.date,m.kind,m.status,m.forecast,s.geometry
      from milestone m join section s on s.id=m.section where m.id=652""").fetchone()
    assert event[:6]==(LINE,SECTION,OPEN,'载客开通','operating',0),event[:6]
    assert hashlib.sha256(event[6].encode()).hexdigest()==e['geometry_sha256']
    st=e['selected'];assert len(st)==25 and len({x['source_ref'] for x in st})==25
    assert all(a['chainage_m']<b['chainage_m'] for a,b in zip(st,st[1:]))
    row=db.execute('select seq,name,x,y,source from line_station where line=? and section=? order by seq',(LINE,SECTION)).fetchall()
    assert len(row)==25
    db.execute("""CREATE TABLE IF NOT EXISTS history_station_reference(
      line TEXT NOT NULL REFERENCES line(id), section TEXT NOT NULL REFERENCES section(id),
      seq INTEGER NOT NULL,name TEXT NOT NULL,source_ref TEXT NOT NULL,source_version INTEGER NOT NULL,
      entity_id TEXT NOT NULL,x REAL NOT NULL,y REAL NOT NULL,near_shape_m REAL NOT NULL,
      chainage_m REAL NOT NULL,position_role TEXT NOT NULL CHECK(position_role='present_day_reference'),
      original_station_source TEXT,alignment_sha256 TEXT NOT NULL,PRIMARY KEY(line,section,seq))""")
    for (seq,name,x,y,source),ref in zip(row,st):
        assert seq==ref['seq'] and name==ref['name'] and x is None and y is None
        assert 0<=ref['near_shape_m']<=15 and ref['stop_areas']
        feature=canonical.execute("""select e.source_ref,s.source_version,e.name,e.class,
          g.min_x,g.min_y,g.max_x,g.max_y,s.tags from entity e
          join source_object s on s.ref=e.source_ref join geometry g on g.entity_id=e.id where e.id=?""",(ref['entity_id'],)).fetchone()
        assert feature[:2]==(ref['source_ref'],ref['source_version']),name
        tags=json.loads(feature[8]); assert feature[2].removesuffix('站')==name.removesuffix('站') and (feature[3]=='metro_station' or (tags.get('station')=='monorail' and tags.get('public_transport')=='station') or tags.get('monorail')=='yes'),(name,feature)
        lon,lat=ref['xy'];assert 118.2<lon<118.6 and 31.0<lat<31.7
        assert all(math.isclose(a,b,abs_tol=1e-7) for a,b in zip(feature[4:8],(lon,lat,lon,lat)))
        update=db.execute("""update line_station set x=?,y=?
            where line=? and section=? and seq=? and name=? and x is null and y is null""",(lon,lat,LINE,SECTION,seq,name))
        assert update.rowcount==1
        db.execute("insert into history_station_reference values(?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
           (LINE,SECTION,seq,name,ref['source_ref'],ref['source_version'],ref['entity_id'],lon,lat,ref['near_shape_m'],
              ref['chainage_m'],'present_day_reference',source,e['geometry_sha256']))
    return len(st)

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('candidate',type=Path);p.add_argument('canonical',type=Path);p.add_argument('evidence',type=Path);a=p.parse_args()
    c=sqlite3.connect(a.canonical.resolve().as_uri()+'?mode=ro',uri=True)
    with sqlite3.connect(a.candidate) as d:
        d.execute('pragma foreign_keys=on')
        n=apply(d,c,a.evidence)
        assert not d.execute('pragma foreign_key_check').fetchone()
    print(json.dumps({'wuhu_reference_positions':n,'historical_geometry_changed':False}))
