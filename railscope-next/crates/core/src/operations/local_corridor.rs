//! Rechecks a bounded set of edited rows without resolving or rewriting the other rows.
use super::*;
use std::collections::{BTreeMap, BTreeSet};

#[derive(Clone, Deserialize, Serialize)]
pub(crate) struct Patch {
    index: usize,
    from: String,
    to: String,
    line: String,
    tracks: Vec<(String, bool)>,
}

#[derive(Deserialize)]
pub struct Query {
    pub(crate) day: String,
    pub(crate) line: Option<String>,
    pub(crate) run: Option<String>,
    #[serde(skip)]
    pub(crate) archive_join: Option<Value>,
    origin: Option<String>,
    version: Option<u32>,
    edits: Option<Vec<Patch>>,
    expected: Option<u32>,
    #[serde(default)]
    save: bool,
    #[serde(default)]
    publish: bool,
    source: Option<String>,
}

#[derive(Clone, Default)]
struct Row {
    from_name: String,
    to_name: String,
    from_station: Option<String>,
    to_station: Option<String>,
    from: String,
    to: String,
    line: String,
    tracks: Vec<(String, bool)>,
    display_tracks: Vec<(String,bool)>,
    points: Vec<[f64; 2]>,
    original_candidates: Vec<Vec<(String, bool)>>,
    reason: &'static str,
}

fn rail_profile(code: &str) -> &'static str {
    match code.as_bytes().first() {
        Some(b'G') => "fast",
        Some(b'D' | b'C' | b'S') => "mixed",
        _ => "classic",
    }
}

const PROFILE: &str = "replace(replace(l.profile,'turns-v1:',''),'evidence-v1:','')";

fn library(db: &Connection, work: &Connection, canonical: &Connection, snapshot: &str, q: &Query) -> Result<Value> {
    let line = q.line.as_deref().context("请先选择国铁线路")?;
    identifier(line)?;
    let line_tracks=canonical.prepare("SELECT DISTINCT t.id FROM line_member m JOIN edge t ON t.id=m.member_id
        JOIN entity e ON e.id=t.id WHERE m.line_id=? AND e.kind='rail' AND e.status='operating'")?
        .query_map([line],|r|r.get::<_,String>(0))?.collect::<rusqlite::Result<BTreeSet<_>>>()?;
    let corridor_versions = work.prepare(
        "SELECT c.payload FROM ops_corridor c WHERE c.snapshot=?1 AND
        NOT EXISTS(SELECT 1 FROM ops_corridor_archive a WHERE a.id=c.id) ORDER BY c.id,c.version DESC"
    )?.query_map([snapshot],|r|r.get::<_,String>(0))?
        .collect::<rusqlite::Result<Vec<_>>>()?.into_iter().filter_map(|x|serde_json::from_str::<Corridor>(&x).ok())
        .filter(|c|c.intent.iter().any(|step|step.line_id.as_deref()==Some(line))
            ||c.edge_refs.iter().any(|e|line_tracks.contains(&e.edge_id)))
        .map(|c|json!({"id":c.id,"version":c.version,"name":c.name})).collect::<Vec<_>>();

    let stations = canonical.prepare("SELECT DISTINCT e.id FROM line_member m JOIN entity e ON e.id=m.member_id
        WHERE m.line_id=? AND e.kind='station' AND e.class='rail_station'")?
        .query_map([line], |r| r.get::<_,String>(0))?.collect::<rusqlite::Result<Vec<_>>>()?;
    let station_ids=serde_json::to_string(&stations)?;
    let mut plans=db.prepare("WITH lined AS MATERIALIZED (
        SELECT t.id FROM station t JOIN json_each(?2) j ON j.value=t.rail_id)
        SELECT r.id,r.code,r.origin,r.destination,r.corridor FROM run r
        WHERE r.day=?1 AND r.record='dated_plan' AND r.corridor IS NOT NULL
          AND EXISTS(SELECT 1 FROM stop s JOIN lined ON lined.id=s.station WHERE s.run=r.id)
        ORDER BY r.code,r.id")?;
    let mut query=plans.query(params![q.day,station_ids])?;
    let mut course=db.prepare("SELECT e.value ->> 0 FROM corridor c JOIN json_each(c.edges) e WHERE c.id=?")?;
    let mut match_cache=BTreeMap::new();
    let mut published=Vec::new();
    while published.len()<60 {
        let Some(row)=query.next()? else {break};
        let id:String=row.get(4)?;
        let matches=if let Some(matched)=match_cache.get(&id){*matched}else{
            let mut edges=course.query([&id])?;
            let mut found=false;
            while let Some(edge)=edges.next()? {
                if line_tracks.contains(&edge.get::<_,String>(0)?){found=true;break}
            }
            match_cache.insert(id.clone(),found);
            found
        };
        if matches {
            published.push(json!({"id":row.get::<_,String>(0)?,"code":row.get::<_,String>(1)?,
                "origin":row.get::<_,String>(2)?,"destination":row.get::<_,String>(3)?,"corridor":id}));
        }
    }
    let sql = format!("WITH lined AS (
        SELECT st.id,st.name FROM station st JOIN json_each(?2) m ON m.value=st.rail_id
      )
      SELECT a.station,x.name,b.station,y.name,r.id,r.code,a.seq,
        CASE substr(r.code,1,1) WHEN 'G' THEN 'fast' WHEN 'D' THEN 'mixed'
           WHEN 'C' THEN 'mixed' WHEN 'S' THEN 'mixed' ELSE 'classic' END AS profile
      FROM run r JOIN stop a ON a.run=r.id JOIN stop b ON b.run=r.id AND b.seq=a.seq+1
      JOIN lined x ON x.id=a.station JOIN lined y ON y.id=b.station
      WHERE r.day=?1 AND r.record='dated_plan' AND r.corridor IS NULL AND r.reason!='source_time_conflict'
      AND a.station!=b.station AND NOT EXISTS(SELECT 1 FROM leg l WHERE l.origin=a.station AND l.destination=b.station
          AND {PROFILE} GLOB ((CASE substr(r.code,1,1) WHEN 'G' THEN 'fast' WHEN 'D' THEN 'mixed' WHEN 'C' THEN 'mixed' WHEN 'S' THEN 'mixed' ELSE 'classic' END) || '*') AND json_array_length(l.edges)>0)
      ORDER BY r.code,r.id");
    let mut stmt = db.prepare(&sql)?;
    let mut result: BTreeMap<(String,String,String), (String,String,BTreeMap<String,Value>)> = BTreeMap::new();
    let mut records = stmt.query(params![q.day, station_ids])?;
    while let Some(r) = records.next()? {
        let key = (r.get(0)?,r.get(2)?,r.get(7)?);
        let row = result.entry(key).or_insert((r.get(1)?,r.get(3)?,BTreeMap::new()));
        let id: String = r.get(4)?;
        row.2.insert(id.clone(), json!({"id":id,"code":r.get::<_,String>(5)?,"index":r.get::<_,u32>(6)?}));
    }
    let mut gaps: Vec<_> = result.into_iter().map(|((a,b,profile),(from,to,runs))|
        json!({"from_id":a,"to_id":b,"from":from,"to":to,"profile":profile,"affected":runs.len(),"runs":runs.into_values().collect::<Vec<_>>()})).collect();
    gaps.sort_by_key(|v| std::cmp::Reverse(v["affected"].as_u64().unwrap_or(0)));
    Ok(json!({"corridors":corridor_versions,"gaps":gaps,"published":published}))
}

fn saved_rows(canonical:&Connection, corridor:&Corridor) -> Result<Vec<Row>> {
    let mut rows = Vec::new();
    let mut refs = corridor.edge_refs.iter();
    for ns in corridor.intent.windows(2) {
        let mut row = Row{from:ns[0].node_id.clone(),to:ns[1].node_id.clone(),
            line:ns[0].line_id.clone().unwrap_or_default(), ..Row::default()};
        for edge in refs.by_ref() {
            row.tracks.push((edge.edge_id.clone(), edge.forward));
            if oriented(&track(canonical,&edge.edge_id)?,edge.forward).1==row.to {
                break;
            }
        }
        rows.push(row);
    }
    if rows.is_empty() {
        rows.push(Row{from:corridor.origin_node_id.clone(),to:corridor.destination_node_id.clone(),
            tracks:corridor.edge_refs.iter().map(|r|(r.edge_id.clone(),r.forward)).collect(), ..Row::default()});
    }
    ensure!(refs.next().is_none() || corridor.intent.is_empty(), "通道原有控制点与物理区段不一致");
    Ok(rows)
}

type Call = (String,String,Option<String>,Option<f64>,Option<f64>,Option<i64>,Option<i64>);
type Clip = (String,bool,f64,f64);

#[derive(Clone)]
struct CompiledLeg {
    origin: String,
    destination: String,
    clips: Vec<Clip>,
    points: Vec<[f64;2]>,
}

struct CompiledRoute {
    id: String,
    source: String,
    verification: String,
    parts: Vec<CompiledLeg>,
}

fn compiled_leg(row:&rusqlite::Row<'_>, column:usize) -> rusqlite::Result<(String,String,String,String)> {
    Ok((row.get(column)?,row.get(column+1)?,row.get(column+2)?,row.get(column+3)?))
}

fn parse_compiled_leg((origin,destination,edges,points):(String,String,String,String))->Result<CompiledLeg> {
    Ok(CompiledLeg{origin,destination,clips:serde_json::from_str(&edges)?,
        points:serde_json::from_str::<Vec<[f64;3]>>(&points)?.into_iter().map(|[x,y,_]|[x,y]).collect()})
}

/// Load the actual split used for dated playback, or the pinned corridor's own ordered part IDs.
fn compiled_route(db:&Connection,day:&str,run:&str,id:&str,calls:&[Call])->Result<CompiledRoute> {
    let (parts,source,verification):(String,String,String)=db.query_row(
        "SELECT parts,source,verification FROM corridor WHERE id=?",[id],|r|Ok((r.get(0)?,r.get(1)?,r.get(2)?)))?;
    let times=calls.iter().map(|v|(v.0.clone(),v.5,v.6)).collect::<Vec<_>>();
    let ids=serde_json::to_string(&crate::research::reference_leg_ids(db,run,day,id,&parts,&times)?)?;
    let mut stmt=db.prepare("SELECT l.origin,l.destination,l.edges,l.points FROM json_each(?) j JOIN leg l ON l.id=j.value ORDER BY CAST(j.key AS INTEGER)")?;
    let parts=stmt.query_map([ids],|r|compiled_leg(r,0))?.map(|r|parse_compiled_leg(r?)).collect::<Result<Vec<_>>>()?;
    Ok(CompiledRoute{id:id.into(),source,verification,parts})
}

fn whole_clip_nodes(canonical:&Connection,row:&mut Row,clips:&[Clip]) {
    let (Some(first),Some(last))=(clips.first(),clips.last())else{return};
    // Trimming at arrival/departure remains part of the existing plan reference.
    if clips.iter().all(|(_,f,a,b)| (a-f64::from(u8::from(!*f))).abs()<1e-7 && (b-f64::from(u8::from(*f))).abs()<1e-7)
        && let (Ok(first_track),Ok(last_track))=(track(canonical,&first.0),track(canonical,&last.0)) {
        row.from=oriented(&first_track,first.1).0.to_owned();
        row.to=oriented(&last_track,last.1).1.to_owned();
        row.tracks=clips.iter().map(|(id,forward,_,_)|(id.clone(),*forward)).collect();
    }
}

fn archive_rows(db:&Connection, canonical:&Connection, day:&str, run:&str) -> Result<(String,Vec<Row>,bool,Option<Value>)> {
    let (code,reason,corridor):(String,String,Option<String>)=db.query_row("SELECT code,reason,corridor FROM run WHERE id=? AND day=? AND record='dated_plan'",
        params![run,day], |r| Ok((r.get(0)?,r.get(1)?,r.get(2)?))).context("找不到所选运营日的计划车次")?;
    let calls = db.prepare("SELECT s.station,t.name,t.rail_id,t.x,t.y,s.arrival,s.departure
        FROM stop s JOIN station t ON t.id=s.station WHERE s.run=? ORDER BY s.seq")?
        .query_map([run], |r| Ok((r.get(0)?,r.get(1)?,r.get(2)?,r.get(3)?,r.get(4)?,r.get(5)?,r.get(6)?)))?
        .collect::<rusqlite::Result<Vec<Call>>>()?;
    let compiled=corridor.as_deref().map(|id|compiled_route(db,day,run,id,&calls)).transpose()?;
    let mut clock = reason=="source_time_conflict" || calls.len()<2;
    let mut rows = Vec::new();
    let sql = format!("SELECT l.edges,l.points FROM leg l WHERE l.origin=?1 AND l.destination=?2
        AND {PROFILE} GLOB (?3 || '*') AND json_array_length(l.edges)>0 ORDER BY l.id LIMIT 9");
    let mut find = db.prepare(&sql)?;
    for (index,pair) in calls.windows(2).enumerate() {
        let (a,b) = (&pair[0],&pair[1]);
        let time_conflict = a.5.zip(a.6).is_some_and(|(arr,dep)|arr>dep)
            || b.5.zip(b.6).is_some_and(|(arr,dep)|arr>dep)
            || a.6.zip(b.5).is_none_or(|(dep,arr)|arr<=dep);
        clock |= time_conflict;
        let mut row = Row { from_name:a.1.clone(), to_name:b.1.clone(), from_station:a.2.clone(),
            to_station:b.2.clone(), ..Row::default() };
        if let Some(bound)=&compiled {
            if let Some(leg)=bound.parts.get(index).filter(|leg|bound.parts.len()+1==calls.len()
                    && leg.origin==a.0 && leg.destination==b.0 && leg.points.len()>1 && !leg.clips.is_empty()) {
                row.reason="bound";
                row.points=leg.points.clone();
                row.display_tracks=leg.clips.iter().map(|(id,forward,_,_)|(id.clone(),*forward)).collect();
                whole_clip_nodes(canonical,&mut row,&leg.clips);
            } else {
                row.reason="bound_unaligned";
            }
            rows.push(row);
            continue;
        }
        let mut candidates:Vec<(Vec<Clip>,Vec<[f64;2]>)> = Vec::new();
        let mut out=find.query(params![a.0,b.0,rail_profile(&code)])?;
        while let Some(r)=out.next()? {
            let clips:Vec<Clip>=serde_json::from_str(&r.get::<_,String>(0)?)?;
            if candidates.iter().any(|(old,_)|*old==clips) {continue}
            let shape=serde_json::from_str::<Vec<[f64;3]>>(&r.get::<_,String>(1)?)?
                .into_iter().map(|p|[p[0],p[1]]).collect();
            candidates.push((clips,shape));
        }
        row.original_candidates=candidates.iter().map(|(clips,_)|
            clips.iter().map(|(id,forward,_,_)|(id.clone(),*forward)).collect()).collect();
        row.reason = if time_conflict { "clock" } else if a.2.is_none() || b.2.is_none() { "station" }
            else if candidates.is_empty() { "missing" } else { "candidate" };
        if let [(clips,points)]=candidates.as_slice() {
            row.points=points.clone();
            whole_clip_nodes(canonical,&mut row,clips);
        }
        rows.push(row);
    }
    let reference=compiled.map(|x|json!({"id":x.id,"source":x.source,"verification":x.verification}));
    Ok((code,rows,clock||reason=="source_time_conflict",reference))
}

fn physical_row(canonical:&Connection, row:&Row) -> Result<Vec<Track>> {
    ensure!(!row.from.is_empty()&&!row.to.is_empty()&&!row.tracks.is_empty(), "请指定真实起终节点和有向轨道");
    if !row.line.is_empty() {
        identifier(&row.line)?;
    }
    let mut tracks=Vec::new();
    let mut prior=row.from.clone();
    let mut seen=BTreeSet::from([row.from.clone()]);
    let mut last_edge:Option<&str>=None;
    let mut contains=canonical.prepare_cached("SELECT EXISTS(SELECT 1 FROM line_member WHERE line_id=? AND member_id=?)")?;
    for (id,forward) in &row.tracks {
        let edge=track(canonical,id)?;
        usable(&edge,"rail",*forward)?;
        if !row.line.is_empty() {
            ensure!(contains.query_row(params![row.line,id],|r|r.get::<_,bool>(0))?, "轨道 {} 不属于所选线路", id);
        }
        let (a,b)=oriented(&edge,*forward);
        ensure!(prior==a, "轨道 {} 的进入节点 {} 与前一端点 {} 不相同",id,a,prior);
        if let Some(previous)=last_edge {check_transfer(canonical,previous,id,a)?;}
        last_edge=Some(id);
        ensure!(seen.insert(b.to_owned()), "节点 {} 重复或发生缺少许可的折返",b);
        prior=b.to_owned();
        tracks.push(edge);
    }
    ensure!(prior==row.to,"最后轨道未到达指定终点 {}",row.to);
    Ok(tracks)
}

fn check_transfer(canonical:&Connection,a:&str,b:&str,node:&str)->Result<()> {
    ensure!(a!=b,"重复轨道或折返需要单独许可");
    ensure!(!is_diamond(canonical,node)?,"节点 {} 为交叉，缺少站内转接证据",node);
    let (degree, switch, same_source):(u32,bool,bool)=canonical.query_row(
        "SELECT (SELECT count(*) FROM edge t JOIN entity e ON e.id=t.id WHERE (t.from_node=?1 OR t.to_node=?1) AND e.kind='rail' AND e.status='operating'),
         EXISTS(SELECT 1 FROM node n JOIN source_object s ON s.ref=n.source_ref WHERE n.id=?1 AND json_extract(s.tags,'$.railway')='switch'),
         EXISTS(SELECT 1 FROM entity p JOIN entity n ON n.source_ref=p.source_ref WHERE p.id=?2 AND n.id=?3)",
        params![node,a,b],|r|Ok((r.get(0)?,r.get(1)?,r.get(2)?)))?;
    ensure!(degree<=2||switch||same_source,"节点 {} 有多股道且没有同源连续或道岔证据",node);
    Ok(())
}

fn boundary(canonical:&Connection,left:&Row,right:&Row)->Result<()> {
    ensure!(left.to==right.from, "前行出站节点 {} 与后行进站节点 {} 不同",left.to,right.from);
    let previous=&left.tracks.last().context("缺少到达轨道")?.0;
    let next=&right.tracks.first().context("缺少出发轨道")?.0;
    check_transfer(canonical,previous,next,&left.to)?;
    Ok(())
}

fn point(canonical:&Connection,id:&str) -> Result<Option<[f64;2]>> {
    Ok(canonical.query_row("SELECT longitude,latitude FROM node WHERE id=?",[id],
       |r|Ok([r.get(0)?,r.get(1)?])).optional()?)
}

fn drafts(work:&Connection,scope:&str,key:&str) -> Result<(u32,Vec<Patch>)> {
    work.execute_batch("CREATE TABLE IF NOT EXISTS ops_local_corridor_patch(
       scope TEXT NOT NULL, origin TEXT NOT NULL, revision INTEGER NOT NULL,
       source TEXT NOT NULL, edits TEXT NOT NULL, created TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
       PRIMARY KEY(scope,origin,revision))")?;
    let draft:Option<(u32,String)>=work.query_row(
        "SELECT revision,edits FROM ops_local_corridor_patch WHERE scope=? AND origin=? ORDER BY revision DESC LIMIT 1",
        params![scope,key],|r|Ok((r.get(0)?,r.get(1)?))).optional()?;
    match draft {Some((revision,text))=>Ok((revision,serde_json::from_str(&text)?)),None=>Ok((0,Vec::new()))}
}

pub(crate) fn execute(db:&Connection, work:&mut Connection, canonical:&Connection, snapshot:&str, scope:&str, q:Query) -> Result<Value> {
    NaiveDate::parse_from_str(&q.day,"%Y-%m-%d")?;
    let pinned:String=db.query_row("SELECT value FROM meta WHERE key='snapshot'",[],|r|r.get(0))?;
    ensure!(pinned==snapshot,"计划库和拓扑快照不一致");
    if q.origin.is_none() && q.run.is_none() {return library(db,work,canonical,snapshot,&q)}
    let (base,name,mut rows,clock,key,reference)=if let Some(id)=&q.origin {
        let version=q.version.context("必须明确选择通道版本")?;
        let corridor:Corridor=from_row(work,"SELECT payload FROM ops_corridor WHERE snapshot=? AND id=? AND version=?",
            params![snapshot,id,version])?.context("找不到所选通道版本")?;
        let rows=saved_rows(canonical,&corridor)?;
        let name=corridor.name.clone();
        let reference=json!({"id":id,"version":version,"source":corridor.provenance.source_url_or_reference,
            "verification":corridor.verification_status});
        (Some(corridor),name,rows,false,format!("corridor:{id}:{version}"),Some(reference))
    }else{
        let run=q.run.as_deref().context("请选择运行实例")?;
        let (name,rows,clock,reference)=archive_rows(db,canonical,&q.day,run)?;
        let label=if reference.is_some(){"当前参考径路"}else{"局部修复"};
        (None,format!("{name} {label}"),rows,clock,format!("run:{}:{run}",q.day),reference)
    };
    let (revision,existing)=drafts(work,scope,&key)?;
    let edits=q.edits.unwrap_or(existing);
    ensure!(edits.len()<=48,"一次最多记录 48 行修复");
    let mut changed=BTreeSet::new();
    let originals=rows.clone();
    for edit in &edits {
        let row=rows.get_mut(edit.index).context("修复行超出原序列")?;
        ensure!(changed.insert(edit.index)&&edit.tracks.len()<=1500,"修复行重复，或轨道数量超限");
        row.from=edit.from.trim().into();
        row.to=edit.to.trim().into();
        row.line=edit.line.trim().into();
        row.tracks=edit.tracks.clone();
        row.display_tracks.clear();
        row.reason=if row.line.is_empty() {"needs_line"}else{""};
    }
    let mut views=Vec::new();
    let mut checks=Vec::new();
    for (index,row) in rows.iter().enumerate() {
        let verified=physical_row(canonical,row);
        let status=match (row.reason,&verified) {
            ("bound",_)=>("bound","已入库，使用当前车次回放区间".to_owned()),
            ("bound_unaligned",_)=>("unknown","整趟已有径路，当前停站与已有分段待对齐".to_owned()),
            ("needs_line",_)=>("failed","请填写有证据的经由线路".to_owned()),
            ("clock",_)=>("separate","时刻冲突，须独立核对".to_owned()),
            ("station",_)=>("unknown","缺站点绑定".to_owned()),
            ("missing",_)=>("failed","当前计划缺同方向区间候选，物理断点待定位".to_owned()),
            ("candidate",Err(_))=>("unknown","已存局部候选，未确认进出站端".to_owned()),
            (_,Err(e))=>("failed",e.to_string()),
            (_,Ok(_))=>("ok","方向及物理边连续".to_owned()),
        };
        let shapes=if row.reason=="bound"||row.reason=="candidate" {
            if row.points.len()>1 {vec![row.points.clone()]}else{Vec::new()}
        }else{
            verified.as_ref().map(|tracks|tracks.iter().map(|v|v.shape.clone()).collect::<Vec<_>>()).unwrap_or_default()
        };
        let raw=&originals[index];
        let points=if row.reason=="bound" {
            [row.points.first().copied(),row.points.last().copied()].into_iter().flatten().collect::<Vec<_>>()
        }else{
            [point(canonical,&row.from)?,point(canonical,&row.to)?].into_iter().flatten().collect::<Vec<_>>()
        };
        views.push(json!({"index":index,"status":status.0,"reason":status.1,"from_name":row.from_name,"to_name":row.to_name,
            "from_station":row.from_station,"to_station":row.to_station,"from":row.from,"to":row.to,"line":row.line,"tracks":row.tracks,
            "display_tracks":row.display_tracks,"candidates":raw.original_candidates,"points":points,
            "geometry":{"type":"MultiLineString","coordinates":shapes},
            "original":{ "from":raw.from,"to":raw.to,"line":raw.line,"tracks":raw.tracks }}));
        checks.push(status.0);
    }
    let mut joins=Vec::new();
    for (i,pair) in rows.windows(2).enumerate() {
        if checks[i]=="bound" && checks[i+1]=="bound" {
            joins.push(json!({"index":i,"status":"bound","reason":"沿用已入库的同车次参考接续"}));
        } else if checks[i]=="ok" && checks[i+1]=="ok" {
            let result=boundary(canonical,&pair[0],&pair[1]);
            joins.push(json!({"index":i,"status":if result.is_ok(){"ok"}else{"failed"},
                "reason":result.err().map(|e|e.to_string()), "arrival":pair[0].to, "departure":pair[1].from,
                "points":[point(canonical,&pair[0].to)?,point(canonical,&pair[1].from)?]}));
        } else {
            let untouched=!changed.contains(&i)&&!changed.contains(&(i+1));
            let known=q.archive_join.as_ref().filter(|j|q.origin.is_none()&&untouched&&j["index"]==i);
            joins.push(known.cloned().unwrap_or_else(||json!({"index":i,"status":"unknown","reason":"一侧股道或端点仍待核实"})));
        }
    }
    let failed=checks.iter().filter(|x|**x=="failed").count()+joins.iter().filter(|v|v["status"]=="failed").count();
    let ready=!clock&&!rows.is_empty()&&checks.iter().all(|v|*v=="ok")&&joins.iter().all(|x|x["status"]=="ok");
    let mut publish_error=None;
    let mut assembled=None;
    if ready && !changed.is_empty() {
        let refs=rows.iter().flat_map(|r|&r.tracks).enumerate().map(|(sequence,(id,forward))|EdgeRef {
            edge_id:id.clone(),sequence,forward:*forward,start_distance_m:0.,end_distance_m:0.,
        }).collect();
        let mut corridor=Corridor{id:base.as_ref().map(|c|c.id.clone()).unwrap_or_default(),
            version:base.as_ref().map(|c|c.version).unwrap_or(0),name:name.clone(),snapshot_id:snapshot.into(),
            origin_node_id:String::new(),destination_node_id:String::new(),
            edge_refs:refs,verification_status:"automatic_reference".into(),resolution_mode:"manual".into(),
            source_id:"local-corridor-repair".into(),provenance:Provenance{
                source_kind:"user_defined".into(),source_url_or_reference:q.source.clone().unwrap_or_else(||"工作区局部编排草稿".into()),
                source_timestamp:None,confidence:None,verified_by:None},warnings:Vec::new(),candidates:Vec::new(),
            intent:Vec::new()};
        if rows.len()<=17&&rows.iter().all(|r|!r.line.is_empty()) {
            corridor.intent=rows.iter().map(|r|corridors::ControlStep{node_id:r.from.clone(),line_id:Some(r.line.clone()),via_edge:None})
                .chain(std::iter::once(corridors::ControlStep{node_id:rows.last().unwrap().to.clone(),line_id:None,via_edge:None})).collect();
        }
        let unique=corridor.edge_refs.iter().map(|r|&r.edge_id).collect::<BTreeSet<_>>().len()==corridor.edge_refs.len();
        match (unique,validate_corridor(canonical,snapshot,&mut corridor).and_then(|_|corridors::validate_intent(canonical,&corridor))) {
            (true,Ok(_))=>assembled=Some(corridor),
            (false,_)=>publish_error=Some("重复轨道或折返需要单独许可".to_owned()),
            (_,Err(e))=>publish_error=Some(e.to_string()),
        }
    }
    let mut saved_revision=revision;
    let mut published=None;
    if q.save || q.publish {
        let source=q.source.as_deref().map(str::trim).filter(|s|!s.is_empty()&&s.len()<=1200).context("请记录证据来源")?;
        ensure!(q.expected==Some(revision),"草稿已在其他会话更新");
        let tx=work.transaction_with_behavior(rusqlite::TransactionBehavior::Immediate)?;
        let (current,_)=drafts(&tx,scope,&key)?;
        ensure!(current==revision,"草稿已在其他会话更新");
        if q.publish {
            let corridor=assembled.clone().context("仍有缺口或时刻冲突，不能发布完整通道")?;
            published=Some(save_corridor_in_snapshot(&tx,canonical,snapshot,corridor)?);
        }
        saved_revision+=1;
        tx.execute("INSERT INTO ops_local_corridor_patch(scope,origin,revision,source,edits) VALUES(?,?,?,?,?)",
            params![scope,key,saved_revision,source,serde_json::to_string(&edits)?])?;
        tx.commit()?;
    }
    Ok(json!({"name":name,"scope":scope,"reference":reference,"rows":views,"joins":joins,"failed":failed,"clock_conflict":clock,
        "revision":saved_revision,"changed":changed,"edits":edits,"ready":assembled.is_some(),
        "publish_error":publish_error,"published":published}))
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::research;

    const DAY:&str="2026-12-03";
    const SNAP:&str="fixture";
    const SCOPE:&str="fixture:sha";

    fn id(n:usize)->String {format!("12340000-0000-0000-0000-{n:012}")}
    fn patch(i:usize,edge:usize,forward:bool)->Patch {
        Patch {index:i,from:id(i+1),to:id(i+2),line:id(80),tracks:vec![(id(edge),forward)]}
    }
    fn command(edits:Option<Vec<Patch>>,revision:Option<u32>,save:bool,publish:bool)->Query {
        Query{day:DAY.into(),line:None,run:Some("r".into()),archive_join:None,origin:None,version:None,
            edits,expected:revision,save,publish,source:Some("controlled test".into())}
    }
    #[test]
    fn bound_run_uses_its_stored_clipped_parts_in_order() -> Result<()> {
        let db=Connection::open_in_memory()?;
        let canonical=Connection::open_in_memory()?;
        let mut work=Connection::open_in_memory()?;
        db.execute_batch("CREATE TABLE meta(key,value); INSERT INTO meta VALUES('snapshot','fixture');
            CREATE TABLE run(id,day,code,record,reason,corridor);
            INSERT INTO run VALUES('r','2026-12-03','D1','dated_plan','','pinned');
            CREATE TABLE station(id,name,rail_id,x,y);
            INSERT INTO station VALUES('a','A',NULL,1,1),('b','B',NULL,2,2),('c','C',NULL,3,3);
            CREATE TABLE stop(run,seq,station,arrival,departure);
            INSERT INTO stop VALUES('r',0,'a',100,100),('r',1,'b',200,220),('r',2,'c',300,300);
            CREATE TABLE corridor(id,parts,source,verification);
            INSERT INTO corridor VALUES('pinned','[12,11]','exact replay fixture','automatic_reference');
            CREATE TABLE motion(day,run,start,end,stationary,leg);
            CREATE TABLE leg(id,profile,origin,destination,edges,points);")?;
        canonical.execute_batch("CREATE TABLE node(id,longitude,latitude);")?;
        for (i,start,end,x) in [(12,"a","b",1.0),(11,"b","c",2.0),(10,"a","b",50.0)] {
            db.execute("INSERT INTO leg VALUES(?,'mixed',?,?,?,?)",params![i,start,end,
                json!([[id(i as usize),true,0.4,0.8]]).to_string(),json!([[x,1.,0.],[x+1.,2.,100.]]).to_string()])?;
        }
        let result=execute(&db,&mut work,&canonical,SNAP,SCOPE,command(None,None,false,false))?;
        assert_eq!(result["reference"]["id"],"pinned");
        assert_eq!(result["failed"],0);
        assert_eq!(result["rows"][0]["status"],"bound");
        assert_eq!(result["rows"][1]["status"],"bound");
        assert_eq!(result["rows"][0]["display_tracks"],json!([[id(12),true]]));
        assert_eq!(result["rows"][0]["geometry"]["coordinates"][0],json!([[1.,1.],[2.,2.]]));
        assert_eq!(result["joins"][0]["status"],"bound");
        assert_eq!(result["rows"][0]["from"],"");
        db.execute_batch("INSERT INTO run VALUES('old','2026-12-02','D1','dated_plan','','pinned');
            CREATE TABLE train_motion_reuse(target_run,target_day,source_run,source_day);
            INSERT INTO train_motion_reuse VALUES('r','2026-12-03','old','2026-12-02');
            UPDATE corridor SET parts='[10,11]' WHERE id='pinned';
            INSERT INTO motion VALUES('2026-12-02','old',100,200,0,12),('2026-12-02','old',220,300,0,11);")?;
        let reused=execute(&db,&mut work,&canonical,SNAP,SCOPE,command(None,None,false,false))?;
        assert_eq!(reused["rows"],result["rows"]);
        Ok(())
    }

    #[test]
    fn local_patch_preserves_unedited_rows_and_uses_dated_replay() -> Result<()> {
        let dir=tempfile::tempdir()?;
        let path=dir.path().join("isolated.sqlite");
        let db=Connection::open(&path)?;
        let canonical=Connection::open_in_memory()?;
        let mut work=Connection::open_in_memory()?;
        initialize(&work)?;
        db.execute_batch("CREATE TABLE meta(key,value); INSERT INTO meta VALUES('snapshot','fixture'),('schema','1');
            CREATE TABLE run(id TEXT,day TEXT,code TEXT,aliases TEXT,category TEXT,record TEXT,origin TEXT,destination TEXT,departure INT,arrival INT,corridor TEXT,reason TEXT,stop_count INT,source TEXT);
            INSERT INTO run VALUES('r','2026-12-03','N80',NULL,'N','dated_plan','A','E',100,500,NULL,'',5,NULL),
              ('clock','2026-12-03','N81',NULL,'N','dated_plan','A','E',100,500,NULL,'source_time_conflict',5,NULL),
              ('other','2026-12-04','N80',NULL,'N','dated_plan','A','E',100,500,NULL,'',5,NULL);
            CREATE TABLE stop(run TEXT,seq INT,station TEXT,code TEXT,arrival INT,departure INT,evidence TEXT);
            CREATE TABLE station(id TEXT,name TEXT,rail_id TEXT,x REAL,y REAL);
            CREATE TABLE source(id TEXT,label TEXT,url TEXT,version TEXT);
            CREATE TABLE leg(id INT,profile TEXT,origin TEXT,destination TEXT,edges TEXT,points TEXT);
            CREATE TABLE motion(day TEXT,bucket INT,start INT,end INT,stationary INT,run TEXT,leg INT);")?;
        canonical.execute_batch("CREATE TABLE source_object(ref TEXT,tags TEXT);
          CREATE TABLE node(id TEXT,source_ref TEXT,network TEXT,longitude REAL,latitude REAL);
          CREATE TABLE entity(id TEXT,kind TEXT,status TEXT,class TEXT,source_ref TEXT);
          CREATE TABLE edge(id TEXT,from_node TEXT,to_node TEXT,forward INT,reverse INT,meters REAL);
          CREATE TABLE line_member(line_id TEXT,member_id TEXT);
          CREATE TABLE geometry(entity_id TEXT,wgs84_wkb BLOB);")?;
        let pos=|n:usize|120.+0.01*(if n==6{2}else{n}) as f64;
        for n in 1..=6 {
            let name=(64+n as u8) as char;
            canonical.execute("INSERT INTO source_object VALUES(?,?)",params![format!("node{n}"),if n==3{r#"{"railway":"switch"}"#}else{"{}"}])?;
            canonical.execute("INSERT INTO node VALUES(?,?,'rail',?,30)",params![id(n),format!("node{n}"),pos(n)])?;
            if n<=5 {
                db.execute("INSERT INTO station VALUES(?,?,?,?,30)",params![format!("s{n}"),name.to_string(),id(n),pos(n)])?;
                for run in ["r","clock","other"] {
                    db.execute("INSERT INTO stop VALUES(?,?,?,'N80',?,?,'plan')",params![run,(n-1) as i64,format!("s{n}"),(100*n) as i64,(100*n) as i64])?;
                }
            }
        }
        let edges=[(101,1,2),(102,2,3),(103,3,4),(104,4,5),(106,6,3)];
        for (e,a,b) in edges {
            canonical.execute("INSERT INTO source_object VALUES(?,'{}')",[format!("edge{e}")])?;
            canonical.execute("INSERT INTO entity VALUES(?,'rail','operating','conventional',?)",params![id(e),format!("edge{e}")])?;
            canonical.execute("INSERT INTO edge VALUES(?,?,?,1,0,1000)",params![id(e),id(a),id(b)])?;
            canonical.execute("INSERT INTO line_member VALUES(?,?)",params![id(80),id(e)])?;
            let mut wkb=vec![1,2,0,0,0,2,0,0,0];
            for v in [pos(a),30.,pos(b),30.] {wkb.extend(v.to_le_bytes());}
            canonical.execute("INSERT INTO geometry VALUES(?,?)",params![id(e),wkb])?;
            if [101,103].contains(&e) {
                db.execute("INSERT INTO leg VALUES(?,'classic',?,?,?,?)",params![e as i64,format!("s{a}"),format!("s{b}"),
                    json!([[id(e),true,0.,1.]]).to_string(),json!([[pos(a),30,0.],[pos(b),30,1000.]]).to_string()])?;
            }
        }
        let run_query=|work:&mut Connection,q|execute(&db,work,&canonical,SNAP,SCOPE,q);
        let baseline=run_query(&mut work,command(None,None,false,false))?;
        assert_eq!(baseline["failed"],2);
        let first=run_query(&mut work,command(Some(vec![patch(1,102,true)]),Some(0),true,false))?;
        assert_eq!(first["failed"],1);
        assert_eq!(first["rows"][0],baseline["rows"][0]);
        assert_eq!(first["rows"][2],baseline["rows"][2]);
        assert_eq!(first["rows"][3],baseline["rows"][3]);
        assert_eq!(first["changed"],json!([1]));
        assert_eq!(first["joins"][0]["status"],"ok");
        assert_eq!(first["joins"][1]["status"],"ok");
        assert!(run_query(&mut work,command(Some(vec![patch(1,102,true)]),Some(1),false,true)).is_err());
        assert!(run_query(&mut work,command(None,Some(0),true,false)).is_err());
        let mut wrong=patch(1,102,false);
        let rejected=run_query(&mut work,command(Some(vec![wrong.clone()]),None,false,false))?;
        assert!(rejected["rows"][1]["reason"].as_str().unwrap().contains("方向"));
        wrong.from=id(6); wrong.tracks=vec![(id(106),true)];
        let near=run_query(&mut work,command(Some(vec![wrong]),None,false,false))?;
        assert_eq!(near["rows"][1]["status"],"ok");
        assert_eq!(near["rows"][0]["status"],"ok");
        assert_eq!(near["joins"][0]["status"],"failed");
        let batch_window=run_query(&mut work,command(Some(vec![patch(0,101,true),patch(1,102,true),patch(2,103,true)]),None,false,false))?;
        assert_eq!(batch_window["changed"],json!([0,1,2]));
        assert_eq!(batch_window["rows"][3],baseline["rows"][3]);
        assert_eq!(batch_window["failed"],1);
        let edits=vec![patch(1,102,true),patch(3,104,true)];
        let mut conflict=command(Some(edits.clone()),Some(0),false,true);
        conflict.run=Some("clock".into());
        assert!(run_query(&mut work,conflict).is_err());
        let fixed=run_query(&mut work,command(Some(edits),Some(1),false,true))?;
        assert_eq!(fixed["failed"],0);
        let next=fixed["published"]["id"].as_str().unwrap();
        use research::{OverrideRequest,OverrideTarget,Request as Read};
        let target=|id:&str|serde_json::from_value::<OverrideTarget>(json!({"id":id,"day":DAY})).unwrap();
        let commit=|runs|OverrideRequest::Commit{corridor_id:next.into(),version:1,targets:runs,
            expected:[("r".into(),0),("clock".into(),0)].into_iter().collect(),source:"controlled test".into()};
        assert!(research::change(&path,&mut work,&canonical,SNAP,SCOPE,commit(vec![target("r"),target("clock")])).is_err());
        assert!(research::project(&path,&work,SCOPE,Read::Run{id:"r".into()})?["manual_corridor"].is_null());
        research::change(&path,&mut work,&canonical,SNAP,SCOPE,commit(vec![target("r")]))?;
        assert_eq!(research::project(&path,&work,SCOPE,Read::Run{id:"r".into()})?["manual_corridor"]["id"],next);
        let frame=||Read::Frame{day:DAY.into(),seconds:250};
        assert_eq!(research::project(&path,&work,SCOPE,frame())?[0]["id"],"r");
        assert!(research::project(&path,&work,SCOPE,Read::Run{id:"other".into()})?["manual_corridor"].is_null());
        research::change(&path,&mut work,&canonical,SNAP,SCOPE,OverrideRequest::Undo{
            targets:vec![target("r")],expected:[("r".into(),1)].into_iter().collect()})?;
        assert_eq!(research::project(&path,&work,SCOPE,frame())?,json!([]));
        Ok(())
    }
}
