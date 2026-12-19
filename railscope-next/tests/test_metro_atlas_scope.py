"""Exercise the exact SQL for the city-history atlas with representative track rows."""
import re
import sqlite3
import unittest
from pathlib import Path

RUST = Path(__file__).resolve().parents[1] / "crates/core/src/metro_atlas.rs"

class UrbanAtlasScopeTest(unittest.TestCase):
    def test_shanghai_atlas_does_not_include_national_rail(self):
        text = RUST.read_text(encoding="utf-8")
        sql = re.search(r'"(SELECT e\.id,e\.name,e\.status,e\.source_ref,src\.source_version.*?LIMIT 16001)"',text,re.S)[1]
        conn = sqlite3.connect(":memory:")
        conn.executescript("""
        CREATE TABLE spatial(max_x,min_x,max_y,min_y);
        CREATE TABLE geometry(entity_id,wgs84_wkb);
        CREATE TABLE entity(id,name,status,source_ref,verification,confidence,kind,class);
        CREATE TABLE edge(id,from_node,to_node);
        CREATE TABLE source_object(ref,source_version,tags);
        """)
        examples = [
            ("metro", "上海地铁8号线", "metro","subway"),
            ("local", "嘉闵线", "rail","conventional"),
            ("airport", "机场联络线", "rail","conventional"),
            ("husu", "沪苏通线", "rail","high_speed"),
            ("huhang", "沪杭高速线", "rail","high_speed"),
            ("huyurong", "沪渝蓉高速线", "rail","high_speed"),
            ("alias", "机场联络线附属测试边", "rail","high_speed"),
            ("untagged", "沪苏通线", "rail","conventional"),
        ]
        for key,name,kind,cls in examples:
            conn.execute("INSERT INTO entity VALUES(?,?, 'operating',?, 'verified','high',?,?)",(key,name,key,kind,cls))
            conn.execute("INSERT INTO spatial VALUES(121.5,121.4,31.3,31.2)")
            conn.execute("INSERT INTO geometry VALUES(?,NULL)",(key,))
            conn.execute("INSERT INTO edge VALUES(?,'a','b')",(key,))
            conn.execute("INSERT INTO source_object VALUES(?,1,'{}')",(key,))
        bounds = (120.6,30.5,122.3,31.9)
        self.assertEqual({r[0] for r in conn.execute(sql,(*bounds,True))},{"metro","local","airport"})
        self.assertEqual({r[0] for r in conn.execute(sql,(*bounds,False))},{"metro"})

if __name__ == "__main__":
    unittest.main()
