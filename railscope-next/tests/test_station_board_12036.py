import sys, unittest, datetime as dt, json, sqlite3, tempfile
from pathlib import Path
from contextlib import closing
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"pipelines"))
import station_board_12036 as board

class StationBoard(unittest.TestCase):
 def html(self, row='<td>G7314</td><td>黄山北</td><td>南京南</td><td>20:34</td><td>20A、21A检票口</td><td>晚点2分</td>'):
  return '<h1>上海虹桥站候车信息大屏</h1><p class="sub">更新日期：2026-12-18 · 共 <b>1</b> 趟列车 · 电报码 AOH</p><table class="data-table"><thead><tr>'+''.join('<th>'+x+'</th>' for x in board.HEAD)+'</tr></thead><tbody><tr>'+row+'</tr></tbody></table>'
 def test_parse_fact_not_track(self):
  entry,=board.parse(self.html(),"AOH","上海虹桥","2026-12-18")
  self.assertEqual((entry["code"],entry["departure"],entry["gate"],entry["status"]),("G7314","20:34","20A、21A检票口","晚点2分"))
  self.assertNotIn("track",entry)
 def test_wrong_station_or_day_rejected(self):
  for code,name,date in [("AOH","上海虹桥","2026-12-03"),("SHH","上海","2026-12-18")]:
   with self.assertRaises(ValueError): board.parse(self.html(),code,name,date)
 def test_codes_and_minute_must_match_and_be_unique(self):
  o,=board.parse(self.html(),"AOH","上海虹桥","2026-12-18")
  call=lambda id,code="G7314",time=74040: dict(id=id,seq=5,code=code,departure=time)
  self.assertEqual(board.attach(o,[call("xx"),call("yy","G7315"),call("zz",time=74041)])["run_id"],"xx")
  self.assertEqual(board.attach(o,[call("xx"),call("yy")])["match"],"ambiguous")
  self.assertEqual(board.attach(o,[])["match"],"unmatched")
 def test_midnight_is_civil_day(self):
  o={"code":"D3142","departure":"00:01"}
  result=board.attach(o,[dict(id="previous",seq=8,code="D3142",departure=86460,day_offset=1),dict(id="today",seq=2,code="D3142",departure=120)])
  self.assertEqual(result["run_id"],"previous")
 def test_build_uses_separate_index_and_ignores_wrong_day(self):
  with tempfile.TemporaryDirectory(dir=Path(__file__).resolve().parents[1]) as tmp:
   root=Path(tmp); db=root/"research.sqlite"
   with closing(sqlite3.connect(db)) as c, c:
    c.executescript("create table run(id,day,record); create table stop(run,seq,code,departure,station); insert into run values (\x27a\x27,\x272026-12-18\x27,\x27dated_plan\x27),(\x27b\x27,\x272026-12-17\x27,\x27dated_plan\x27); insert into stop values (\x27a\x27,3,\x27G7314\x27,74040,\x27AOH\x27),(\x27b\x27,3,\x27G7314\x27,74040,\x27AOH\x27);")
   before=db.read_bytes(); out=root/"evidence"
   result=board.build(db,out,"AOH","2026-12-18",dt.datetime.fromisoformat("2026-12-18T20:34:00+08:00"),self.html().encode())
   self.assertEqual(result["matches"],1)
   self.assertEqual(set(json.loads((out/"by-run/2026-12-18.json").read_text("utf8"))),{"a"})
   self.assertFalse((out/"by-run/2026-12-17.json").exists())
   self.assertEqual(db.read_bytes(),before)
 def test_conflicting_gate_is_not_a_matched_record(self):
  self.assertEqual(board.combine([dict(code="G7314",departure="20:34",gate="20A"),dict(code="G7314",departure="20:34",gate="21A")])[0]["gate_conflict"],True)

if __name__=="__main__":unittest.main()
