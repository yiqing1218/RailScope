"""Download/export one public 12036 station-board snapshot; no schedule/map writes."""
import argparse, csv, datetime as dt, hashlib, json, re, sqlite3, tempfile
from collections import defaultdict
from contextlib import closing
from html.parser import HTMLParser
from pathlib import Path
from urllib.request import Request, urlopen

HEAD=("车次","始发站","终到站","开点","候车室/检票口","状态")
STATIONS={"AOH":("上海虹桥","https://www.12036.com/stationname-shanghaihongqiao")}
CAP=1_500_000
TZ=dt.timezone(dt.timedelta(hours=8))
CODE=re.compile(r"[A-Z]{0,2}[0-9]{1,5}")
HHMM=re.compile(r"(?:[01][0-9]|2[0-3]):[0-5][0-9]")
FIELDS=("code","origin","destination","departure","gate","status")

class Table(HTMLParser):
 def __init__(self):
  super().__init__()
  self.rows=[];self.header=[];self.text=[];self.tables=0;self.table=False;self.row=None;self.cell=None
 def handle_starttag(self,tag,attrs):
  if tag=="table" and "data-table" in dict(attrs).get("class","").split():
   self.tables+=1;self.table=True
  if not self.table:return
  if tag=="tr":self.row=[]
  if tag in ("td","th") and self.row is not None:self.cell=(tag,[])
 def handle_endtag(self,tag):
  if not self.table:return
  if self.cell and tag==self.cell[0]:
   self.row.append((tag," ".join("".join(self.cell[1]).split())));self.cell=None
  if tag=="tr" and self.row is not None:
   if all(tag=="th" for tag,_ in self.row):self.header.extend(v for _,v in self.row)
   else:self.rows.append([v for _,v in self.row])
   self.row=None;self.cell=None
  if tag=="table":self.table=False
 def handle_data(self,s):
  self.text.append(s)
  if self.cell:self.cell[1].append(s)

def parse(html,station,name,day):
 p=Table();p.feed(html)
 t=" ".join(" ".join(p.text).split())
 m=re.search(r"更新日期\s*[：:]\s*(\d{4}-\d{2}-\d{2})\s*·\s*共\s*(\d{1,5})\s*趟列车\s*·\s*电报码\s*([A-Z0-9]{2,5})\b",t)
 if not m or m[1]!=day or m[3]!=station or name+"站候车信息大屏" not in t:
  raise ValueError("网页的日期／站名／电报码与请求不符")
 if p.tables!=1 or tuple(p.header)!=HEAD or len(p.rows)!=int(m[2]) or not 0<len(p.rows)<=4000:
  raise ValueError("候车大屏表格结构已变或没有有效行")
 result=[]
 for row in p.rows:
  if len(row)!=len(FIELDS) or not CODE.fullmatch(row[0]) or not HHMM.fullmatch(row[3]) or any(len(x)>160 for x in row):
   raise ValueError("候车大屏行格式异常，整次不导入")
  result.append(dict(zip(FIELDS,row)))
 return result

def attach(obs,calls):
 h,m=map(int,obs["departure"].split(":")); seconds=(h*60+m)*60
 candidates={(c["id"],c["seq"]) for c in calls if c["code"]==obs["code"] and c["departure"]==seconds+86400*c.get("day_offset",0)}
 if len(candidates)!=1:return dict(match="ambiguous" if candidates else "unmatched")
 run,seq=candidates.pop()
 return dict(match="exact",run_id=run,seq=seq)

def combine(rows):
 groups=defaultdict(list)
 for r in rows:groups[(r["code"],r["departure"])].append(r)
 out=[]
 for _,items in groups.items():
  # A bare '检票口' is not a value. Multiple different published gate labels remain visible.
  gates=sorted({r["gate"] for r in items if r["gate"] not in ("","-","—","检票口")})
  item=dict(items[-1],gate_conflict=len(gates)>1,observed_gates=gates)
  if len(gates)==1:item["gate"]=gates[0]
  out.append(item)
 return out

def atomic(path,content):
 path.parent.mkdir(parents=True,exist_ok=True)
 with tempfile.NamedTemporaryFile(dir=path.parent,delete=False) as f:
  temp=Path(f.name);f.write(content)
 try:temp.replace(path)
 finally:temp.unlink(missing_ok=True)

def dump(p,obj):atomic(p,(json.dumps(obj,ensure_ascii=False,indent=2)+"\n").encode("utf-8"))

def download(url):
 req=Request(url,headers={"User-Agent":"RailScope manual station board snapshot/1.0","Accept":"text/html"})
 with urlopen(req,timeout=15) as r:
  if r.geturl()!=url or r.headers.get_content_type()!="text/html":raise ValueError("不是原车站网页")
  body=r.read(CAP+1)
 if len(body)>CAP:raise ValueError("网页太大")
 return body

def bind_rows(db,station,day):
 prior=(dt.date.fromisoformat(day)-dt.timedelta(days=1)).isoformat()
 sql="""select r.id,r.day,s.seq,s.code,s.departure from run r
 join stop s on s.run=r.id where r.record='dated_plan' and r.day in (?,?)
 and s.station=? and s.departure is not null"""
 with closing(sqlite3.connect(db.resolve().as_uri()+"?mode=ro",uri=True)) as con:
  return [dict(id=id,seq=seq,code=code,departure=departure,day_offset=int(date==prior))
          for id,date,seq,code,departure in con.execute(sql,(day,prior,station))]

def build(db,root,station,day,captured,body):
 name,url=STATIONS[station]
 parse_rows=parse(body.decode("utf-8"),station,name,day)
 calls=bind_rows(db,station,day)
 sha=hashlib.sha256(body).hexdigest()
 directory=root/"12036"/station/day
 stamp=captured.strftime("%Y%m%dT%H%M%S%f%z")
 snap=directory/(stamp+"-"+sha[:10]+".json")
 rows=[dict(r,**attach(r,calls),captured_at=captured.isoformat(),source_sha256=sha) for r in parse_rows]
 data=dict(schema=1,source="12036 public board (unofficial)",url=url,station=station,station_name=name,
           board_date=day,captured_at=captured.isoformat(),sha256=sha,rows=rows)
 dump(snap,data)
 rows_all=[]
 for p in sorted(directory.glob("*.json")):
  if p.stat().st_size>CAP:continue
  d=json.loads(p.read_text("utf-8"))
  if (d.get("station"),d.get("board_date"),d.get("url"))==(station,day,url):
   rows_all.extend(d["rows"])
 rows_all=[dict({k:r[k] for k in (*FIELDS,"captured_at","source_sha256")},**attach(r,calls)) for r in rows_all]
 aggregate=combine(rows_all)
 export=directory/"station-board.csv"
 import io
 buf=io.StringIO(newline="")
 fields=("board_date","station","station_name",*FIELDS,"match","run_id","seq","gate_conflict","observed_gates","captured_at","source_sha256","source_url")
 dw=csv.DictWriter(buf,fieldnames=fields)
 dw.writeheader()
 def clean(v):
  v=v if isinstance(v,str) else str(v) if v is not None else ""
  return "'"+v if v.startswith(("=","+","-","@","\t","\r","\n")) and v not in ("-","—") else v
 for r in aggregate:
  record=dict(r,board_date=day,station=station,station_name=name,source_url=url,observed_gates=" | ".join(r["observed_gates"]))
  dw.writerow({k:clean(v) for k,v in record.items()})
 atomic(export,buf.getvalue().encode("utf-8-sig"))
 # A cross-midnight run is stored under its operating day, not the board calendar day.
 prior=(dt.date.fromisoformat(day)-dt.timedelta(days=1)).isoformat()
 by_day={prior:defaultdict(list),day:defaultdict(list)}
 id_to_day={x["id"]:prior if x["day_offset"] else day for x in calls}
 for row in aggregate:
  if row["match"]!="exact":continue
  owned=id_to_day[row["run_id"]]
  by_day[owned][row["run_id"]].append({**row,"board_date":day,"station":station,"station_name":name,"url":url})
 for d,by_run in by_day.items():
  index=root/"by-run"/(d+".json")
  index_data=json.loads(index.read_text("utf-8")) if index.is_file() else {}
  for rid in list(index_data):
   index_data[rid]=[a for a in index_data[rid] if (a.get("station"),a.get("board_date"))!=(station,day)]
   if not index_data[rid]:del index_data[rid]
  for rid,refs in by_run.items():index_data.setdefault(rid,[]).extend(refs)
  if index_data or index.is_file():dump(index,index_data)
 return dict(rows=len(rows),total=len(aggregate),matches=sum(r["match"]=="exact" for r in aggregate),
             gates=sum(bool(r["observed_gates"]) for r in aggregate), conflicts=sum(r["gate_conflict"] for r in aggregate),
             source_sha256=sha, snapshot=str(snap),csv=str(export))

def main():
 p=argparse.ArgumentParser(description=__doc__)
 p.add_argument("--station",choices=STATIONS,default="AOH")
 p.add_argument("--db",type=Path,required=True,help="RailScope 正式时刻库（只读）")
 p.add_argument("--out",type=Path,required=True,help="候车证据目录，与正式库分开")
 p.add_argument("--html",type=Path,help="用户保存的公开网页 HTML；不填则只下载一次")
 p.add_argument("--snapshot-at",type=dt.datetime.fromisoformat,help="保存的 HTML 抓取时间，须含时区")
 a=p.parse_args()
 if bool(a.html)!=bool(a.snapshot_at):p.error("HTML 和采集时间必须一起提供")
 if a.snapshot_at and a.snapshot_at.utcoffset() is None:p.error("采集时间必须带时区")
 capture=a.snapshot_at.astimezone(TZ) if a.snapshot_at else dt.datetime.now(TZ)
 if a.html and a.html.stat().st_size>CAP:p.error("HTML 超过大小限制")
 body=a.html.read_bytes() if a.html else download(STATIONS[a.station][1])
 print(json.dumps(build(a.db,a.out,a.station,capture.date().isoformat(),capture,body),ensure_ascii=False))
if __name__=="__main__":main()
