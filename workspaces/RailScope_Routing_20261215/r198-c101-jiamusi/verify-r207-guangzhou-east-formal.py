from pathlib import Path
import hashlib,json,runpy
from contextlib import closing
P=Path(__file__).resolve().parent
A=runpy.run_path(str(P/'apply-dated-reuse.py'))
BATCH='r207-guangzhou-east-diamond-verified-plan-reference'
R=P/'r207-formal-guangzhou-east-69'
J=lambda n:json.loads((R/n).read_text(encoding='utf8'))
READBACK=J('readback.json')
REHEARSAL=J('rollback.json')
assert READBACK['dated_reads']==len(REHEARSAL['runs'])==66
assert READBACK['native']==J('native.json') and not READBACK['native']['isolated_only']
assert READBACK['native']['native_runs']==READBACK['native']['original_points']==42 and READBACK['native']['negative_points']==84
assert READBACK['physical_corridors']==18 and READBACK['new_leg_count']==24 and READBACK['actual_dispatch_not_proven']
assert A['graph_sig']()=='99f3f6a354c9bbff0139467cbf7a8126677db36ba25cf02d30ee2958139b5656'
by_day={}
with closing(A['opened'](A['BASE'])) as db:
 for r in REHEARSAL['runs']:
  rid,day=r['old'][:2];run=A['one'](db,'select * from run where id=?',(rid,))
  assert run==tuple(r['new']) and run[11].startswith('r207-gzq-shared-')
  stops=db.execute('select * from stop where run=? order by seq',(rid,)).fetchall()
  assert hashlib.sha256(A['js'](stops).encode('utf8')).hexdigest()==r['stops']
  motion=db.execute('select * from motion where run=? order by day,bucket,start,end,leg,stationary',(rid,)).fetchall()
  assert [list(row) for row in motion]==r['motion']
  reuse=A['one'](db,'select * from train_motion_reuse where target_run=?',(rid,))
  assert (list(reuse) if reuse else None)==r['reuse']
  fact=A['one'](db,'select evidence from reference_route_recovery where run=? and as_of=? and strategy=?',(rid,day,BATCH))
  assert fact==(r['evidence'],)
  assert json.loads(fact[0])['actual_dispatch_track_verified'] is False
  by_day[day]=by_day.get(day,0)+1
 assert by_day=={'2026-12-03':33,'2026-12-18':33}
 print(A['js'](dict(R207_live=by_day, current=[v for v in A['counts'](db) if v[0] in by_day], native=READBACK['native'])))
