//! Read-only diagnosis plus versioned repair drafts in the active workspace.
use anyhow::{Context, Result, ensure};
use rusqlite::{Connection, OpenFlags, OptionalExtension, params};
use serde::Deserialize;
use serde_json::{Value, json};
use sha2::{Digest, Sha256};
use std::{collections::{BTreeMap, BTreeSet, HashMap}, fs, io::{BufRead, BufReader}, path::Path, time::UNIX_EPOCH};

#[derive(Deserialize)]
#[serde(tag="action",rename_all="snake_case")]
pub enum Request {
    Board { day: String },
    Local { query: crate::operations::local_corridor::Query },
    Line { id: String },
    Station { id: String },
    Probe { day: String, id: String },
    Draft { day: String, id: String, issue: String },
    Save { day: String, id: String, issue: String, kind: String, source: String,
           original: Value, proposed: Value, expected: u32 },
}

fn fingerprint(path: &Path) -> Result<String> {
    let m=fs::metadata(path)?;
    let stamp=m.modified()?.duration_since(UNIX_EPOCH)?.as_nanos();
    let hash=format!("{:x}",Sha256::digest(fs::read(path.with_file_name("manifest.json"))?));
    Ok(format!("{:x}",Sha256::digest(format!("[{},{},\"{}\"]",m.len(),stamp,hash))))
}

fn entries(path:&Path)->impl Iterator<Item=Value> {
    fs::File::open(path).ok().into_iter().flat_map(|f|BufReader::new(f).lines().map_while(Result::ok))
        .filter_map(|s|serde_json::from_str(&s).ok())
}

fn csv_data(path:&Path,key:&str)->HashMap<String,Value> {
    let mut out=HashMap::new();
    if let Ok(mut reader)=csv::Reader::from_path(path) {
        for row in reader.deserialize::<BTreeMap<String,String>>().flatten() {
            if let Some(id)=row.get(key) {out.insert(id.clone(),json!(row));}
        }
    }
    out
}

#[derive(Default)]
struct Audit {
    status: &'static str,
    rule: Value,
    cases: HashMap<String,Vec<Value>>,
}

fn audit(dir:Option<&Path>, day:&str, topology:Option<&str>, pinned:bool)->Audit {
    let Some(dir)=dir else {return Audit{status:"missing",..Audit::default()}};
    let Some(summary)=fs::read(dir.join("summary.json")).ok().and_then(|b|serde_json::from_slice::<Value>(&b).ok())
        else {return Audit{status:"missing",..Audit::default()}};
    if summary["day"]!=day {return Audit{status:"other_day",..Audit::default()}}
    let rule=&summary["rule"];
    let fresh=pinned&&topology.is_some_and(|v|summary["topology"]==v);
    let gaps=csv_data(&dir.join("shared-gaps.csv"),"key");
    let runs=csv_data(&dir.join("run-results.csv"),"run");
    let mut cases:HashMap<String,Vec<Value>>=HashMap::new();
    for v in entries(&dir.join("gap-evidence.jsonl")) {
        let Some(key)=v["key"].as_str() else {continue};
        if v["topology"]!=summary["topology"]||v["rule"]!=*rule {continue}
        let failure=v["reason"].as_str().unwrap_or("unknown");
        let Some(ids)=v["runs"].as_array() else {continue};
        let evidence=json!({"physical":v["physical"],"directed":v["directed"],"budget":v["budget"],
            "bounds":v["bounds"],"rule":rule,"ports_limited":v["port_limit"],"paths_limited":v["candidate_limit"],
            "incoming":v["arrivals"],"outgoing":v["departures"],"direction_evidence":v["direction_evidence"]});
        for id in ids.iter().filter_map(Value::as_str) {
            if !runs.contains_key(id) {continue}
            cases.entry(id.to_owned()).or_default().push(json!({"key":format!("{}:{key}",rule),"reason":failure,
               "from":v["start"],"to":v["end"],"via":v["via"],"source":"区间核查台账","archived":!fresh,
               "evidence":evidence,"suggestion":gaps.get(key).map(|g|g["suggestion"].clone())}));
        }
    }
    for v in entries(&dir.join("run-evidence.jsonl")) {
        let Some(id)=v["run"].as_str() else {continue};
        let Some(csv)=runs.get(id) else {continue};
        if csv["reason"]!=v["reason"] {continue}
        let reason=v["reason"].as_str().unwrap_or("unknown");
        if reason=="continuous_automatic_reference" {continue}
        let group=v["start"].as_str().zip(v["end"].as_str()).map(|(a,b)|
            format!("{rule}:{reason}:{}:{a}:{}",v["previous"].as_str().unwrap_or("_"),b))
            .unwrap_or_else(||format!("{rule}:{reason}:{id}"));
        let joined=reason=="transfer_incompatible"&&v["previous"].is_string();
        cases.entry(id.to_owned()).or_default().push(json!({"key":group,"reason":reason,
           "from":if joined {&v["previous"]} else {&v["start"]},"to":v["end"],
           "via":if joined {&v["start"]}else{&Value::Null},"seq":v["first_seq"],
           "source":"车次核查台账","archived":!fresh,"evidence":{"incoming":v["incoming"],"outgoing":v["departures"],
           "station_join":v["station_join"],"local_counts":v["local_counts"],"rule":rule}}));
    }
    Audit {status:if fresh {"current"} else {"stale"},rule:rule.clone(),cases}
}

/// A first failing join remains evidence only for its exact run, date and topology.
pub(crate) fn local_join(canonical_path:&Path,day:&str,run:&str)->Option<Value> {
    let dir=std::path::PathBuf::from(std::env::var_os("RAILSCOPE_REPAIR_AUDIT")?);
    let summary:Value=serde_json::from_slice(&fs::read(dir.join("summary.json")).ok()?).ok()?;
    if summary["day"]!=day||summary["topology"]!=fingerprint(canonical_path).ok()?.as_str(){return None}
    let witness=entries(&dir.join("run-evidence.jsonl")).find(|x|x["run"]==run&&x["reason"]=="transfer_incompatible")?;
    let outgoing=witness["first_seq"].as_u64()?;
    let index=outgoing.checked_sub(1)?;
    if !witness["station_join"].is_object() {return None}
    Some(json!({"index":index,"status":"failed","reason":"已核查的到达走法与出发候选无法接续",
       "evidence":witness["station_join"],"rule":summary["rule"],"topology":summary["topology"]}))
}

fn table(db:&Connection)->Result<()> {
    db.execute_batch("CREATE TABLE IF NOT EXISTS national_repair_draft (
      scope TEXT NOT NULL, day TEXT NOT NULL, run TEXT NOT NULL, issue TEXT NOT NULL, revision INTEGER NOT NULL,
      kind TEXT NOT NULL, source TEXT NOT NULL, original TEXT NOT NULL, proposed TEXT NOT NULL, created TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
      PRIMARY KEY(scope,day,run,issue,revision))")?;
    Ok(())
}

fn board(db:&Connection,work:&Connection,day:&str,scope:&str,at:Audit)->Result<Value> {
    table(work)?;
    let stations=station_index(db)?;
    let mut by_coords:HashMap<(u64,u64),Vec<&String>>=HashMap::new();
    for (id,s) in &stations {
        if let Some((x,y))=s[2].as_f64().zip(s[3].as_f64()) {by_coords.entry((x.to_bits(),y.to_bits())).or_default().push(id);}
    }
    let mut collisions=HashMap::new();
    for ids in by_coords.values().filter(|ids|ids.len()>1) {
        for &id in ids {
            if stations[id][1].is_null() {
                let other=ids.iter().copied().filter(|x|*x!=id).map(|x|stations[x][0].clone()).collect::<Vec<_>>();
                collisions.insert(id.clone(),other);
            }
        }
    }
    let existing=db.prepare("SELECT DISTINCT origin,destination,profile FROM leg")?
        .query_map([],|r|Ok((r.get::<_,String>(0)?,r.get::<_,String>(1)?,r.get::<_,String>(2)?)))?
        .filter_map(Result::ok).filter_map(|(a,b,tag)|class_in(&tag).map(|p|(a,b,p))).collect::<BTreeSet<_>>();
    let mut affected:HashMap<String,Vec<Value>>=HashMap::new();
    let mut prior:Option<(String,String)>=None;
    let mut stmt=db.prepare("SELECT r.id,s.seq,s.station,r.code,r.reason FROM run r JOIN stop s ON s.run=r.id
                                WHERE r.day=?1 AND r.record='dated_plan' AND r.corridor IS NULL ORDER BY r.id,s.seq")?;
    for row in stmt.query_map([day],|r|Ok((r.get::<_,String>(0)?,r.get::<_,i64>(1)?,r.get::<_,String>(2)?,r.get::<_,String>(3)?,r.get::<_,String>(4)?)))? {
        let (id,seq,station,code,reason)=row?;
        if reason!="source_time_conflict" {
            if let Some((_,from))=prior.as_ref().filter(|(other,_)|other==&id){
                let profile=class_for(&code);
                let tuple=(from.clone(),station.clone(),profile);
                if from!=&station&&!existing.contains(&tuple){
                    affected.entry(id.clone()).or_default().push(json!({"key":format!("pending-pair:{profile}:{from}:{station}"),
                        "reason":"pending_pair","source":"实时计划与区间目录","from":from,"to":station,"seq":seq.saturating_sub(1),
                        "evidence":{"profile":profile,"catalog":"没有同类同方向的已编译站间区间"}}));
                }
            }
        }
        prior=Some((id.clone(),station.clone()));
        if stations.get(&station).is_some_and(|s|s[1].is_null()) {
            let station_data=&stations[&station];
            affected.entry(id).or_default().push(json!({"key":format!("station:{station}"),"reason":"station_unbound",
                "from":station,"seq":seq,"source":"实时站点绑定","evidence":{"original":station_data,"coincident":collisions.get(&station)}}));
        }
    }
    let drafts=work.prepare("SELECT run,issue,max(revision) FROM national_repair_draft WHERE scope=? AND day=? GROUP BY run,issue")?
        .query_map(params![scope,day],|row|Ok(((row.get::<_,String>(0)?,row.get::<_,String>(1)?),row.get::<_,u32>(2)?)))?
        .collect::<rusqlite::Result<HashMap<_,_>>>()?;
    let has_overrides:bool=work.query_row("SELECT EXISTS(SELECT 1 FROM sqlite_schema WHERE name='national_corridor_override')",[],|r|r.get(0))?;
    let applied:BTreeSet<String>=if has_overrides {
        work.prepare("SELECT id FROM national_corridor_override WHERE snapshot=? AND day=?")?
            .query_map(params![scope,day],|r|r.get(0))?.collect::<rusqlite::Result<_>>()?
    } else {BTreeSet::new()};
    let has_history:bool=work.query_row("SELECT EXISTS(SELECT 1 FROM sqlite_schema WHERE name='national_repair_history')",[],|r|r.get(0))?;
    let previous_actions:HashMap<String,String>=if has_history {
        work.prepare("SELECT x.id,x.action FROM national_repair_history x WHERE x.scope=?1 AND x.day=?2
            AND x.revision=(SELECT max(revision) FROM national_repair_history y WHERE y.scope=x.scope AND y.day=x.day AND y.id=x.id)")?
            .query_map(params![scope,day],|r|Ok((r.get(0)?,r.get(1)?)))?.collect::<rusqlite::Result<_>>()?
    } else {HashMap::new()};
    let mut groups:BTreeMap<String,Value>=BTreeMap::new();
    let mut total=0usize;
    let mut bound=0usize;
    let mut live_affected=0usize;
    let mut stmt=db.prepare("SELECT r.id,r.code,r.origin,r.destination,r.corridor,r.reason,s.label,s.url,s.version
        FROM run r LEFT JOIN source s ON s.id=r.source WHERE r.day=? AND r.record='dated_plan' ORDER BY r.code,r.id")?;
    let mut rows=stmt.query([day])?;
    while let Some(r)=rows.next()? {
        total+=1;
        let id:String=r.get(0)?;
        let corridor:Option<String>=r.get(4)?;
        if corridor.is_some() {bound+=1}
        if corridor.is_some()&&!applied.contains(&id)&&!previous_actions.contains_key(&id) {continue}
        let mut issues=affected.remove(&id).unwrap_or_default();
        let old=r.get::<_,String>(5)?;
        if corridor.is_none()&&old=="source_time_conflict" {
            issues.push(json!({"key":format!("clock:{id}"),"reason":"source_time_conflict","source":"实时计划校验"}));
        }
        issues.extend(at.cases.get(&id).cloned().unwrap_or_default());
        if corridor.is_none()&&!issues.iter().any(|i|i["archived"]!=true) {
            issues.push(json!({"key":format!("pending:{id}"),"reason":"pending","source":"实时计划库","evidence":{"prior_reason":old}}));
        }
        if applied.contains(&id) {
            issues.push(json!({"key":format!("override:{id}"),"reason":"override","source":"运行覆盖层"}));
        }
        if previous_actions.get(&id).is_some_and(|x|x=="undone"||x=="cleared"){
            issues.push(json!({"key":format!("undone:{id}"),"reason":"undone","source":"版本化修复记录"}));
        }
        if issues.is_empty(){continue}
        live_affected+=usize::from(corridor.is_none());
        let instance=json!({"id":id,"code":r.get::<_,String>(1)?,"origin":r.get::<_,String>(2)?,
            "destination":r.get::<_,String>(3)?,"day":day,"applied":applied.contains(&id),
            "source":[r.get::<_,Option<String>>(6)?,r.get::<_,Option<String>>(7)?,r.get::<_,Option<String>>(8)?]});
        for mut issue in issues {
            let key=issue["key"].as_str().context("missing issue identity")?.to_owned();
            if let Some(v)=drafts.get(&(id.clone(),key.clone())) {issue["revision"]=json!(v)}
            let mut run=instance.clone();
            run["seq"]=issue["seq"].clone();
            run["revision"]=issue["revision"].clone();
            if let Some(entry)=groups.get_mut(&key) {
                let items=entry["runs"].as_array_mut().unwrap();
                if !items.iter().any(|x|x["id"]==id) {items.push(run)}
            } else {
                for name in ["from","to","via"] {
                    let details=issue[name].as_str().and_then(|id|stations.get(id)).cloned();
                    issue[format!("{name}_station")]=json!(details);
                }
                issue["runs"]=json!([run]);
                groups.insert(key,issue);
            }
        }
    }
    let mut groups:Vec<_>=groups.into_values().collect();
    groups.sort_by_key(|x|(std::cmp::Reverse(x["runs"].as_array().unwrap().len()),
                               x["reason"]=="pending",x["key"].to_string()));
    Ok(json!({"day":day,"total":total,"bound":bound,"affected":live_affected,"applied":applied.len(),
              "audit":at.status,"rule":at.rule,"groups":groups}))
}

fn class_for(code:&str)->&'static str{
    match code.as_bytes().first(){Some(b'G')=>"fast",Some(b'D'|b'C'|b'S')=>"mixed",_=>"classic"}
}
fn class_in(tag:&str)->Option<&'static str>{
    let tag=tag.trim_start_matches("turns-v1:").trim_start_matches("evidence-v1:");
    ["fast","mixed","classic"].into_iter().find(|p|tag.strip_prefix(*p)
        .is_some_and(|suffix|suffix.is_empty()||suffix.starts_with([':', '+', '-'])))
}

fn station_index(db:&Connection)->Result<HashMap<String,Value>> {
    Ok(db.prepare("SELECT id,name,rail_id,x,y,match FROM station")?.query_map([],|r|Ok((
        r.get::<_,String>(0)?,json!([r.get::<_,String>(1)?,r.get::<_,Option<String>>(2)?,
            r.get::<_,Option<f64>>(3)?,r.get::<_,Option<f64>>(4)?,r.get::<_,String>(5)?]))))?
        .collect::<rusqlite::Result<_>>()?)
}

fn candidates(db:&Connection,pack:&Connection,id:&str)->Result<Value> {
    let all=station_index(db)?;
    let base=all.get(id).context("时刻表站点不存在")?;
    let name=base[0].as_str().context("缺车站名称")?;
    let name=name.trim_end_matches('站');
    let key=name.strip_prefix("成都").filter(|x|x.chars().count()>=2).unwrap_or(name);
    let mut lookup=pack.prepare("SELECT e.id,e.name,g.min_x,g.min_y,g.max_x,g.max_y,
      e.source_ref FROM entity e JOIN geometry g ON g.entity_id=e.id
      WHERE e.kind='station' AND e.class='rail_station' AND (e.name=?1 OR e.name=?1||'站' OR e.name=?2 OR e.name=?2||'站')
      ORDER BY CASE WHEN e.name=?1 THEN 0 ELSE 1 END,e.id LIMIT 25")?;
    let rows=lookup.query_map(params![name,key],|r|Ok(json!({"id":r.get::<_,String>(0)?,"name":r.get::<_,String>(1)?,
      "point":[(r.get::<_,f64>(2)?+r.get::<_,f64>(4)?)/2.,(r.get::<_,f64>(3)?+r.get::<_,f64>(5)?)/2.],
      "source":r.get::<_,String>(6)?})))?.collect::<rusqlite::Result<Vec<_>>>()?;
    let coincident=all.iter().filter(|(key,v)|*key!=id&&v[2]==base[2]&&v[3]==base[3]&&!v[2].is_null())
        .map(|(key,v)|json!({"id":key,"name":v[0],"entity":v[1]})).collect::<Vec<_>>();
    Ok(json!({"original":base,"choices":rows,"coincident":coincident}))
}

#[derive(Clone)]
struct Track {id:String, a:String,b:String,forward:bool,reverse:bool,sequence:i64,role:String, one:[f64;2],two:[f64;2]}
fn connection(a:&Track,b:&Track,reverse:bool)->(bool,bool) {
    let (a,b)=if reverse{(b,a)}else{(a,b)};
    let mut shared=false;
    let mut directed=false;
    for (x,f) in [(&a.b,a.forward),(&a.a,a.reverse)] {for (y,g) in [(&b.a,b.forward),(&b.b,b.reverse)]{if x==y{shared=true;directed|=f&&g}}}
    (shared,directed)
}
fn line(db:&Connection,id:&str)->Result<Value> {
    let name:String=db.query_row("SELECT name FROM entity WHERE id=? AND kind='line'",[id],|r|r.get(0))?;
    let mut stmt=db.prepare("SELECT e.id,e.from_node,e.to_node,e.forward,e.reverse,m.sequence,m.role,
        a.longitude,a.latitude,b.longitude,b.latitude FROM line_member m JOIN edge e ON e.id=m.member_id
        JOIN entity t ON t.id=e.id JOIN node a ON a.id=e.from_node JOIN node b ON b.id=e.to_node
        WHERE m.line_id=? AND t.kind='rail' AND t.status='operating' ORDER BY m.sequence,m.position")?;
    let tracks=stmt.query_map([id],|r|Ok(Track{id:r.get(0)?,a:r.get(1)?,b:r.get(2)?,
      forward:r.get(3)?,reverse:r.get(4)?,sequence:r.get(5)?,role:r.get(6)?,
      one:[r.get(7)?,r.get(8)?],two:[r.get(9)?,r.get(10)?]}))?.collect::<rusqlite::Result<Vec<_>>>()?;
    let mut rows=Vec::new();
    for (dir,reverse) in [("relation_forward",false),("relation_reverse",true)] {
        let mut selected=tracks.iter().filter(|t|!matches!((t.role.as_str(),reverse),("forward",true)|("backward",false)))
            .collect::<Vec<_>>();
        if reverse {selected.reverse()}
        for pair in selected.windows(2) {
            let (a,b)=(pair[0],pair[1]);
            let (shared,directed)=connection(a,b,false);
            let mut pairs=[(&a.a,a.one,&b.a,b.one),(&a.a,a.one,&b.b,b.two),(&a.b,a.two,&b.a,b.one),(&a.b,a.two,&b.b,b.two)];
            pairs.sort_by(|p,q|(p.1[0]-p.3[0]).hypot(p.1[1]-p.3[1]).total_cmp(&(q.1[0]-q.3[0]).hypot(q.1[1]-q.3[1])));
            let contact=pairs[0];
            rows.push(json!({"direction":dir,"sequence":a.sequence,"next_sequence":b.sequence,"tracks":[a.id,b.id],
                "reason":if directed {"ordered_pair_connected"} else if shared {"direction_constraints"} else {"line_contact_unconfirmed"},
                "points":if shared {json!([{"node":contact.0,"point":contact.1}])}
                         else {json!([{"node":contact.0,"point":contact.1},{"node":contact.2,"point":contact.3}])}}));
        }
    }
    Ok(json!({"id":id,"name":name,"track_count":tracks.len(),"sections":rows}))
}

#[derive(Clone,Deserialize)]
struct Clip(String,bool,f64,f64);
#[derive(Clone)]
struct Port {clip:Clip,node:String,way:String}
fn probe_port(pack:&Connection,clip:Clip,arrival:bool)->Result<Option<Port>> {
    let edge=pack.query_row("SELECT t.from_node,t.to_node,t.forward,t.reverse,e.source_ref
       FROM edge t JOIN entity e ON e.id=t.id WHERE t.id=? AND e.kind='rail' AND e.status='operating'",[&clip.0],
       |r|Ok((r.get::<_,String>(0)?,r.get::<_,String>(1)?,r.get::<_,bool>(2)?,r.get::<_,bool>(3)?,r.get::<_,String>(4)?))).optional()?;
    Ok(edge.filter(|e|if clip.1{e.2}else{e.3}).map(|e|{
        let node=if arrival==clip.1 {e.1}else{e.0};
        Port{clip,node,way:e.4}
    }))
}
fn probe(db:&Connection,pack:&Connection,day:&str,id:&str)->Result<Value>{
    let code:String=db.query_row("SELECT code FROM run WHERE id=? AND day=? AND record='dated_plan'",params![id,day],|r|r.get(0))
        .context("此运营日无该运行实例")?;
    let class=match code.as_bytes().first(){Some(b'G')=>"fast",Some(b'D'|b'C'|b'S')=>"mixed",_=>"classic"};
    let mut stmt=db.prepare("SELECT s.seq,s.station,t.name,s.arrival,s.departure FROM stop s JOIN station t ON t.id=s.station WHERE s.run=? ORDER BY s.seq")?;
    let stops=stmt.query_map([id],|r|Ok((r.get::<_,u32>(0)?,r.get::<_,String>(1)?,r.get::<_,String>(2)?,r.get::<_,Option<i64>>(3)?,r.get::<_,Option<i64>>(4)?)))?
        .collect::<rusqlite::Result<Vec<_>>>()?;
    let mut legs=Vec::new();
    let mut details=Vec::new();
    for pair in stops.windows(2) {
        let (a,b)=(&pair[0],&pair[1]);
        let mut q=db.prepare("SELECT edges FROM leg WHERE origin=? AND destination=? AND instr(profile,?)>0 ORDER BY id LIMIT 81")?;
        let clips=q.query_map(params![a.1,b.1,class],|r|r.get::<_,String>(0))?.collect::<rusqlite::Result<Vec<_>>>()?;
        let mut ports=Vec::new();
        let limited=clips.len()>80;
        let mut rejected=0;
        for raw in clips.into_iter().take(80){
            let Some(list)=serde_json::from_str::<Vec<Clip>>(&raw).ok().filter(|v|!v.is_empty()) else {continue};
            let first=probe_port(pack,list[0].clone(),false)?;
            let end=probe_port(pack,list.last().unwrap().clone(),true)?;
            if let (Some(first),Some(end))=(first,end){ports.push((first,end))}else{rejected+=1}
        }
        details.push(json!({"seq":a.0,"from":a.2,"to":b.2,"from_id":a.1,"to_id":b.1,"candidates":ports.len(),"rejected_ports":rejected,
            "limited":limited,"seconds":a.4.zip(b.3).map(|(d,a)|a-d)}));
        legs.push(ports);
    }
    let mut joins=Vec::new();
    for (i,pair) in legs.windows(2).enumerate(){
        let (before,after)=(&pair[0],&pair[1]);
        let station=&stops[i+1];
        let mut contacts=BTreeSet::new();
        let mut plausible=0;
        for (_,incoming) in before{for (outgoing,_) in after{
            let a=&incoming.clip; let b=&outgoing.clip;
            let same_track=a.0==b.0&&a.1==b.1&&(a.3-b.2).abs()<1e-7;
            let same_way=incoming.node==outgoing.node&&incoming.way==outgoing.way&&
                (a.3-f64::from(u8::from(a.1))).abs()<1e-7&&(b.2-f64::from(u8::from(!b.1))).abs()<1e-7;
            if same_track||same_way {plausible+=1} else if contacts.len()<30 {
                contacts.insert((a.0.clone(),a.1,incoming.node.clone(),b.0.clone(),b.1,outgoing.node.clone()));
            }
        }}
        joins.push(json!({"seq":station.0,"station":station.2,"arrival_candidates":before.len(),"departure_candidates":after.len(),
            "continuation_witnesses":plausible,"unproven_contacts":contacts,"reason":if !before.is_empty()&&!after.is_empty()&&plausible==0{
                "两侧存在候选，尚无同股道连续位置或同线路源节点证据"
            }else{"基于已编译区间的站端复查"}}));
    }
    Ok(json!({"day":day,"id":id,"intervals":details,"joins":joins,"scope":"仅查询既有区间及当前轨道端口。完整编排仍须通过运行覆盖验证。"}))
}

pub fn execute(path:&Path,canonical_path:&Path,canonical:&Connection,work:&mut Connection,scope:&str,snapshot:&str,request:Request)->Result<Value> {
    if let Request::Line{id}=request {return line(canonical,&id)}
    let db=Connection::open_with_flags(path,OpenFlags::SQLITE_OPEN_READ_ONLY)?;
    let pinned:String=db.query_row("SELECT value FROM meta WHERE key='snapshot'",[],|r|r.get(0))?;
    match request {
        Request::Board {day}=>{
            ensure!(chrono::NaiveDate::parse_from_str(&day,"%Y-%m-%d").is_ok(),"运营日格式无效");
            let dir=std::env::var_os("RAILSCOPE_REPAIR_AUDIT").map(std::path::PathBuf::from);
            board(&db,work,&day,scope,audit(dir.as_deref(),&day,fingerprint(canonical_path).ok().as_deref(),pinned==snapshot))
        }
        Request::Station{id}=>candidates(&db,canonical,&id),
        Request::Probe{day,id}=>probe(&db,canonical,&day,&id),
        Request::Draft{day,id,issue}=>{
            table(work)?;
            Ok(work.query_row("SELECT revision,source,proposed FROM national_repair_draft WHERE scope=? AND day=? AND run=? AND issue=? ORDER BY revision DESC LIMIT 1",
                params![scope,day,id,issue],|r|Ok(json!({"revision":r.get::<_,u32>(0)?,"source":r.get::<_,String>(1)?,
                    "proposed":serde_json::from_str::<Value>(&r.get::<_,String>(2)?).unwrap_or(Value::Null)}))).optional()?.unwrap_or(Value::Null))
        }
        Request::Save{day,id,issue,kind,source,original,proposed,expected}=>{
            ensure!(pinned==snapshot,"时刻表和当前拓扑版本不同");
            ensure!(!source.trim().is_empty()&&source.len()<=2000&&issue.len()<=500&&proposed.to_string().len()<=16000,"请补齐修复证据");
            ensure!(matches!(kind.as_str(),"station"|"topology"|"timetable"|"evidence"),"未知草稿类型");
            ensure!(db.query_row("SELECT EXISTS(SELECT 1 FROM run WHERE day=? AND id=? AND record='dated_plan')",
                       params![day,id],|r|r.get::<_,bool>(0))?,"运行实例与运营日不符");
            if kind=="topology" {
                let edges=proposed["edges"].as_array().filter(|v|v.len()==2&&v[0]!=v[1]).context("请选择两条不同的现有运营轨道")?;
                for edge in edges {
                    let id=edge.as_str().context("轨道必须使用稳定 ID")?;
                    let exists:bool=canonical.query_row("SELECT EXISTS(SELECT 1 FROM edge t JOIN entity e ON e.id=t.id
                      WHERE t.id=? AND e.kind='rail' AND e.status='operating')",[id],|r|r.get(0))?;
                    ensure!(exists,"轨道不在当前快照中或未运营");
                }
            }
            if kind=="station" {
                let id=proposed["choice"]["id"].as_str().context("缺少国铁站实体")?;
                let exists:bool=canonical.query_row("SELECT EXISTS(SELECT 1 FROM entity WHERE id=? AND kind='station' AND class='rail_station')",
                  [id],|r|r.get(0))?;
                ensure!(exists,"站点草稿须引用当前快照的国铁站");
            }
            table(work)?;
            let tx=work.transaction_with_behavior(rusqlite::TransactionBehavior::Immediate)?;
            let revision:u32=tx.query_row("SELECT coalesce(max(revision),0) FROM national_repair_draft
                WHERE scope=? AND day=? AND run=? AND issue=?",params![scope,day,id,issue],|r|r.get(0)).optional()?.unwrap_or(0);
            ensure!(revision==expected,"草稿已在另一会话更新，请刷新");
            tx.execute("INSERT INTO national_repair_draft(scope,day,run,issue,revision,kind,source,original,proposed)
              VALUES(?,?,?,?,?,?,?,?,?)",params![scope,day,id,issue,revision+1,kind,source,original.to_string(),proposed.to_string()])?;
            tx.commit()?;
            Ok(json!({"revision":revision+1,"status":"draft"}))
        }
        Request::Line{..}|Request::Local{..}=>unreachable!()
    }
}
