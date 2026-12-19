"""Read-only evidence to isolated research.sqlite copy; no routes are synthesized."""
import argparse,csv,sqlite3,hashlib,json,re
from datetime import date
from pathlib import Path
from collections import Counter

def key(*parts):
    return 'collection:'+hashlib.sha256(json.dumps(parts,ensure_ascii=False).encode()).hexdigest()[:26]
def run(base,evidence,target):
    if target.exists() or base.resolve()==target.resolve():
        raise ValueError('Target must be a new isolated copy')
    target.parent.mkdir(parents=True,exist_ok=True)
    src=sqlite3.connect(base.resolve().as_uri()+'?mode=ro',uri=True)
    db=sqlite3.connect(target)
    src.backup(db);src.close()
    db.execute('PRAGMA foreign_keys=ON')
    ct=Counter()
    def rows(n):
        with (evidence/(n+'.csv')).open(encoding='utf-8-sig',newline='') as f:
            yield from csv.DictReader(f)
    def line(r):
        mode=r['system']; city=r['city'] or ('全国' if mode=='rail' else '')
        if mode not in ('metro','rail') or not city or not r['line_name']:return
        found=db.execute('SELECT id FROM line WHERE mode=? AND city=? AND name=?',(mode,city,r['line_name'])).fetchall()
        if len(found)==1:return found[0][0]
        if len(found)>1:ct['ambiguous_line_rows']+=1;return
        ct['unmatched_line_rows']+=1
    def source(r):
        u=r['source_url'];pub=r['source_date'];loc=r['source_locator']
        if not u.startswith(('https://','http://')):return
        i=key(u,pub,loc)
        db.execute('INSERT OR IGNORE INTO source VALUES(?,?,?,?)',(i,loc or '补数资料',u,pub or '来源未载日期'))
        return i
    def section(li,kind,name,origin,dest,status,so):
        i=key(li,kind,name,origin,dest)
        db.execute('INSERT OR IGNORE INTO section VALUES(?,?,?,?,?,?,?,?,?)',(i,li,name,origin,dest,status,so,None,None))
        return i
    def profile(li,label,val,r):
        if not val:return
        so=source(r); dt=r['source_date'] or None
        if not so:return
        if not db.execute('SELECT 1 FROM profile WHERE line=? AND label=? AND value=? AND source=?',(li,label,val,so)).fetchone():
            db.execute('INSERT INTO profile VALUES(?,?,?,?,?,?)',(li,None,dt,label,val,so));ct['profiles']+=1
    for r in rows('lines'):
        li=line(r);so=source(r) if li else None
        if not so:continue
        # Keep sourced values separately; do not replace route class, endpoints or display color.
        for field,label,unit in [('operator','补数·运营方',''),('length_km','补数·线路长度',' km'),('design_speed_kmh','补数·设计速度',' km/h'),('gauge_mm','补数·轨距',' mm'),('electrification','补数·供电',''),('status','补数·运营状态','')]:
            if r[field]:profile(li,label,r[field]+unit,r)
    for r in rows('line_stations'):
        li=line(r);so=source(r) if li else None
        if not so or not r['seq'].isdigit():continue
        direction=r['direction'];ends=direction.split('→')
        sec=section(li,'station_order','现行站序 · '+(' / '.join(filter(None,[r['branch'],direction])) or '来源顺序'),ends[0] if len(ends)==2 else None,ends[1] if len(ends)==2 else None,None,so)
        same=db.execute('SELECT name FROM line_station WHERE line=? AND section=? AND seq=?',(li,sec,int(r['seq']))).fetchall()
        if same:
            if any(n!=r['station_name'] for n, in same):ct['conflicting_station_order']+=1
            continue
        db.execute('INSERT INTO line_station VALUES(?,?,?,?,?,?,?)',(li,sec,int(r['seq']),r['station_name'],None,None,so))
        ct['station_order']+=1
    for r in rows('construction_events'):
        li=line(r);so=source(r) if li else None
        if not so:continue
        d=r['date'];precision=r['date_precision']
        try:
            if {'day':10,'month':7,'year':4}.get(precision)!=len(d):raise ValueError()
            date.fromisoformat(d+{'day':'','month':'-01','year':'-01-01'}[precision])
        except (ValueError,KeyError):ct['invalid_event_date']+=1;continue
        typ=r['event_type'];fc=r['forecast'].strip().lower() in ('1','true','yes')
        if re.search('预计|计划|拟开',typ):fc=True
        # Only positive, bounded passenger opening types can trigger operating status.
        if fc:status=None
        elif typ in ('开通初期运营','载客试运营','正式开通','开通运营','开通试运营','试运营','开通','开通载客','换乘开通','甩站补开'):status='operating'
        elif re.search('开工|贯通|封顶|始发|施工|土建',typ):status='construction'
        else:status=None
        sec=section(li,'event',r['phase'],r['from_station'],r['to_station'],None,so)
        label=typ+(' · '+r['station_names_in_order'].replace('|','、') if r['station_names_in_order'] else '')
        if not db.execute('SELECT 1 FROM milestone WHERE line=? AND section=? AND kind=? AND date=? AND forecast=?',(li,sec,typ,d,int(fc))).fetchone():
            db.execute('INSERT INTO milestone(line,section,date,precision,kind,status,forecast,label,source,locator) VALUES(?,?,?,?,?,?,?,?,?,?)',(li,sec,d,precision,typ,status,int(fc),label,so,r['source_locator']))
            ct['milestones']+=1
    db.execute("""CREATE TABLE IF NOT EXISTS collection_station_detail(
      mode TEXT NOT NULL,city TEXT NOT NULL,name TEXT NOT NULL,station_type TEXT NOT NULL,
      opened_on TEXT,station_code TEXT,former_names TEXT,operator TEXT,
      levels TEXT,platform_count TEXT,track_count TEXT,accessibility TEXT,source TEXT REFERENCES source(id),
      PRIMARY KEY(mode,city,name,station_type,source))""")
    for r in rows('stations'):
        so=source(r)
        if not so or not r['city'] or not r['station_name']:continue
        c=db.execute('INSERT OR IGNORE INTO collection_station_detail VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)',[r[k] or None for k in ('system','city','station_name','station_type','opened_on','station_code','former_names','operator','levels','platform_count','track_count','accessibility')]+[so])
        ct['station_details']+=c.rowcount
    if (evidence / 'station_history_events.csv').is_file():
        db.execute("""CREATE TABLE IF NOT EXISTS station_history_event(
          line TEXT NOT NULL REFERENCES line(id), section TEXT NOT NULL REFERENCES section(id),
          seq INTEGER NOT NULL, date TEXT NOT NULL, precision TEXT NOT NULL, kind TEXT NOT NULL,
          name TEXT, previous_name TEXT, source TEXT NOT NULL REFERENCES source(id),
          PRIMARY KEY(line,section,seq,date,kind))""")
        for r in rows('station_history_events'):
            line_id, section_id, seq = r['line_id'], r['section_id'], r['seq']
            event_date, precision, kind = r['date'], r['date_precision'], r['event_type']
            name = r['name'].strip()
            previous_name = r['previous_name'].strip()
            try:
                suffix = {'day':'', 'month':'-01', 'year':'-01-01'}[precision]
                if len(event_date + suffix) != 10 or not seq.isdigit():
                    raise ValueError()
                date.fromisoformat(event_date + suffix)
            except (ValueError, KeyError):
                ct['invalid_station_event'] += 1
                continue
            candidates = db.execute('SELECT name FROM line_station WHERE line=? AND section=? AND seq=?',
                                    (line_id, section_id, int(seq))).fetchall()
            if len(candidates) != 1 or kind not in ('opening','rename','closure') or (kind == 'rename' and not (name and previous_name)):
                ct['unmatched_station_event'] += 1
                continue
            so = source(r)
            if not so:
                ct['unmatched_station_event'] += 1
                continue
            insert = db.execute('INSERT OR IGNORE INTO station_history_event VALUES(?,?,?,?,?,?,?,?,?)',
                                (line_id, section_id, int(seq), event_date, precision, kind, name or None, previous_name or None, so))
            ct['station_events'] += insert.rowcount
    assert not db.execute('PRAGMA foreign_key_check').fetchmany(1)
    db.commit()
    print(json.dumps(ct,ensure_ascii=False))
    print(db.execute('PRAGMA quick_check').fetchone())
if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('base',type=Path);p.add_argument('evidence',type=Path);p.add_argument('out',type=Path)
    a=p.parse_args();run(a.base,a.evidence,a.out)
