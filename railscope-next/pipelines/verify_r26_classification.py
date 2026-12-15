"""Read-only pack acceptance: all changed class values match exact retained source tags."""
import argparse,json,sqlite3
from pathlib import Path
from repair_rail_classification import classify
p=argparse.ArgumentParser(description=__doc__)
p.add_argument('original',type=Path)
p.add_argument('candidate',type=Path)
a=p.parse_args()
old=a.original/'canonical.sqlite'
new=a.candidate/'canonical.sqlite'
audit=json.loads((a.candidate/'rail-classification-audit.json').read_text('utf-8'))
c=sqlite3.connect(new.resolve().as_uri()+'?mode=ro',uri=True)
c.execute('attach ? as original',(old.resolve().as_uri()+'?mode=ro',))
expected=['id','render_id','name','kind','status','source_ref','verification','confidence']
where=' or '.join(f'x.{k} is not y.{k}' for k in expected)
assert not c.execute(f'select 1 from main.entity x left join original.entity y on y.id=x.id where {where} limit 1').fetchone()
assert c.execute('select count(*) from main.entity').fetchone()==c.execute('select count(*) from original.entity').fetchone()
changed=c.execute("""select x.id,x.class,y.class,s.tags,x.kind,x.status from main.entity x
 join original.entity y on y.id=x.id join original.source_object s on s.ref=x.source_ref
 where x.class!=y.class""").fetchall()
assert len(changed)==audit['changed']
assert all(before=='unknown' and kind=='rail' and status=='operating' and classify(json.loads(t))==cl
           for key,cl,before,t,kind,status in changed)
# Enumerate each changed edge's endpoints, direction flags and length, not just its ID.
for key,cl,before,t,kind,status in changed:
    x=c.execute('select * from main.edge where id=?',(key,)).fetchone()
    y=c.execute('select * from original.edge where id=?',(key,)).fetchone()
    assert x is not None and x==y,key
assert not c.execute("select name from sqlite_master where type='trigger' and tbl_name='entity'").fetchone()
print(json.dumps({'changed_verified':len(changed),'changed_metadata_fields':['class'],'edge_identity_and_direction_preserved':True}))
