//! Exact directed port inspection and bounded search for local corridor drafts.
//! Diagnostic counterfactuals never escape this module as publishable tracks.
use super::*;
use std::{cmp::Ordering,collections::{BinaryHeap,BTreeMap,BTreeSet}};

const LIMIT:usize=6_000;
const MAX_DISTANCE:f64=160_000.;
type Edge=(String,bool);
type Key=(usize,String,Option<Edge>);

#[derive(Clone, Debug, Deserialize, Serialize, PartialEq)]
pub struct Control {
    pub node:String,
    #[serde(default)]
    pub line:Option<String>,
    #[serde(default)]
    pub via:Option<Edge>,
    #[serde(default)]
    pub label:Option<String>,
    #[serde(default,skip_serializing_if="Option::is_none")]
    pub offset:Option<f64>,
}

#[derive(Clone, Debug, Deserialize)]
pub struct Anchor { pub id:String, #[serde(default)] pub group:bool }

#[derive(Debug,Deserialize)]
pub struct ChannelStep {
    pub entry:String,
    pub exit:String,
    pub line:Option<String>,
    #[serde(default)]
    pub connector:Vec<Edge>,
}

#[derive(Deserialize)]
#[serde(tag="operation",rename_all="snake_case")]
pub enum Query {
    Track { id:String },
    JunctionTrace { clips:Vec<(String,bool,f64,f64)> },
    VerifySignedClips { clips:Vec<(String,bool,f64,f64)> },
    TraceGeometry { clips:Vec<(String,bool,f64,f64)> },
    SearchNodes { name:String },
    SearchPlaces { name:String },
    ComposeChannel { name:String, steps:Vec<ChannelStep> },
    AnchorPorts { place:Anchor, incoming:Option<String>, outgoing:Option<String> },
    AnchorLines { from:Option<Anchor>, to:Option<Anchor>, name:Option<String> },
    DraftLineChoices { from:Option<Anchor>, to:Option<Anchor>, name:Option<String>,
        line_id:Option<String>, edge_id:Option<String> },
    LinePlaces { line:String, from:Option<String>, name:Option<String> },
    TransferPoints { incoming:String, outgoing:String, group:Option<Anchor> },
    PlacePorts { id:String, departure:bool, line:Option<String> },
    OwnedEndpoints { place_id:String },
    Preview { controls:Vec<Control>, previous:Option<Edge>, next:Option<Edge> },
    BranchChoices { from:Anchor,to:Option<Anchor>,line:Option<String>,max_meters:u32,
        from_port:Option<super::branch_search::Port>,to_port:Option<super::branch_search::Port> },
}

#[derive(Clone, Copy, PartialEq, Eq)]
enum Mode { Strict, Direction, Lifecycle }
#[derive(Clone, Debug)]
struct State { key:Key, cost:f64 }
impl PartialEq for State {fn eq(&self,o:&Self)->bool{self.cmp(o)==Ordering::Equal}}
impl Eq for State {}
impl PartialOrd for State {fn partial_cmp(&self,o:&Self)->Option<Ordering>{Some(self.cmp(o))}}
impl Ord for State {
    fn cmp(&self,o:&Self)->Ordering {o.cost.total_cmp(&self.cost).then_with(||self.key.cmp(&o.key))}
}

enum Found { Path(Vec<Edge>), Missing, Limited }

fn point(db:&Connection,node:&str) -> Result<Option<[f64;2]>> {
    Ok(db.query_row("SELECT longitude,latitude FROM node WHERE id=?",[node],|r|Ok([r.get(0)?,r.get(1)?])).optional()?)
}

fn lines(db:&Connection,id:&str)->Result<Vec<Value>> {
    Ok(db.prepare_cached("SELECT DISTINCT e.id,e.name FROM line_member m JOIN entity e ON m.line_id=e.id WHERE m.member_id=? AND e.kind='line' ORDER BY e.name,e.id")?
        .query_map([id],|r|Ok(json!({"id":r.get::<_,String>(0)?,"name":r.get::<_,String>(1)?})))?
        .collect::<rusqlite::Result<_>>()?)
}

fn track_info(db:&Connection,id:&str)->Result<Value>{
    let t=track(db,id)?;
    ensure!(t.kind=="rail","仅能选用国铁轨道");
    let (name,source,tags):(String,String,String)=db.query_row(
      "SELECT COALESCE(e.name,''),e.source_ref,COALESCE(o.tags,'{}') FROM entity e JOIN source_object o ON e.source_ref=o.ref WHERE e.id=?",
      [id],|r|Ok((r.get(0)?,r.get(1)?,r.get(2)?)))?;
    let (from,to)=(point(db,&t.from)?,point(db,&t.to)?);
    let lines=lines(db,id)?;
    Ok(json!({"id":id,"name":name,"source":source,"tags":serde_json::from_str::<Value>(&tags)?,"class":t.class,"status":t.status,
        "from":t.from,"to":t.to,"from_point":from,"to_point":to,"forward":t.forward,"reverse":t.reverse,"geometry":t.shape,"lines":lines}))
}

fn junction_trace(db:&Connection,clips:&[(String,bool,f64,f64)])->Result<Value>{
    ensure!(!clips.is_empty()&&clips.len()<=128,"接轨轨段超过详情上限");
    let mut out=Vec::new();
    let mut probe=super::seam::Network::new(db);
    let mut stmt=db.prepare_cached("SELECT e.source_ref,t.from_node,t.to_node,t.forward,t.reverse,
      fn.source_ref,tn.source_ref,e.status,e.class,coalesce(json_extract(s.tags,'$.name'),'') FROM edge t JOIN entity e ON e.id=t.id
      JOIN node fn ON fn.id=t.from_node JOIN node tn ON tn.id=t.to_node
      LEFT JOIN source_object s ON s.ref=e.source_ref
      WHERE t.id=? AND e.kind='rail'")?;
    for (i,c) in clips.iter().enumerate() {
        identifier(&c.0)?;
        ensure!((0.0..=1.0).contains(&c.2)&&(0.0..=1.0).contains(&c.3)&&c.1==(c.3>c.2)&&c.3!=c.2,
          "接轨裁片位置或方向不合法");
        let (way,a,b,forward,reverse,sa,sb,status,class,name):(String,String,String,bool,bool,String,String,String,String,String)=stmt.query_row([&c.0],
            |r|Ok((r.get(0)?,r.get(1)?,r.get(2)?,r.get(3)?,r.get(4)?,r.get(5)?,r.get(6)?,r.get(7)?,r.get(8)?,r.get(9)?)))?;
        let reject=if status!="operating"||class=="unknown"||!(if c.1{forward}else{reverse}){
            Some("当前图包方向或运营状态不可用于接续")
        }else if i>0{probe.contact(&clips[i-1],c).err()}else{None};
        let (from,to,from_source,to_source)=if c.1{(a,b,sa,sb)}else{(b,a,sb,sa)};
        out.push(json!({"edge":c.0,"forward":c.1,"start":c.2,"end":c.3,"way":way,"from":from,
          "to":to,"from_source":from_source,"to_source":to_source,"rejection":reject,"name":name,"class":class,"lines":lines(db,&c.0)?}));
    }
    Ok(json!(out))
}

// Check the physical path already stored on a corridor row. Fractional first
// and last clips are legal; rebuilding a route between their graph nodes is not
// equivalent to checking the saved path.
fn verify_signed_clips(db:&Connection,clips:&[(String,bool,f64,f64)])->Result<Value>{
    ensure!(!clips.is_empty()&&clips.len()<=60_000,"行轨段数量超出核验范围");
    let mut issues=Vec::new();
    for start in (0..clips.len()).step_by(127){
        let begin=start.saturating_sub(1);
        let trace=junction_trace(db,&clips[begin..(start+127).min(clips.len())])?;
        for (offset,item) in trace.as_array().unwrap().iter().enumerate(){
            let index=begin+offset;
            if index<start{continue}
            if let Some(reason)=item["rejection"].as_str(){
                issues.push(json!({"index":index,"reason":reason,"edge":clips[index].0}));
                if issues.len()>=20{break}
            }
        }
        if issues.len()>=20{break}
    }
    Ok(json!({"ok":issues.is_empty(),"checked":clips.len(),"issues":issues}))
}

fn trace_geometry(db:&Connection,clips:&[(String,bool,f64,f64)])->Result<Value>{
    ensure!(clips.len()<=60_000,"参考轨迹超过显示上限");
    let mut shapes=Vec::<Vec<[f64;2]>>::new();
    for (id,forward,start,end) in clips {
        ensure!((0.0..=1.0).contains(start)&&(0.0..=1.0).contains(end)&&*forward==(*end>*start)&&start!=end,"无效的有向裁片");
        let t=track(db,id)?;
        usable(&t,"rail",*forward)?;
        let mut shape=if start.min(*end)==0.&&start.max(*end)==1. {t.shape}else{
            let g=crate::line_history::clip_line(json!({"type":"LineString","coordinates":t.shape}),start.min(*end),start.max(*end))?;
            serde_json::from_value(g["coordinates"].clone())?
        };
        if !*forward {shape.reverse();}
        // Keep separate physical clips, so gaps never turn into display lines.
        shapes.push(shape);
    }
    Ok(json!({"type":"MultiLineString","coordinates":shapes}))
}

fn node_search(db:&Connection,q:&str)->Result<Value>{
    let search=q.trim();
    ensure!(!search.is_empty()&&search.chars().count()<=60,"输入 1–60 字的站场、线路所或道岔名称");
    // Search graph nodes only. A named cartography object cannot alias a graph
    // port unless it has the exact source reference or exact canonical ID.
    let xml=db.prepare_cached("SELECT n.id,COALESCE(e.name,json_extract(s.tags,'$.name'),''),n.longitude,n.latitude,
       COALESCE(json_extract(s.tags,'$.railway'),''),n.source_ref
       FROM node n LEFT JOIN source_object s ON s.ref=n.source_ref LEFT JOIN entity e ON e.id=n.id
       WHERE n.network='rail' AND ((instr(COALESCE(e.name,''),?1)>0) OR instr(COALESCE(json_extract(s.tags,'$.name'),''),?1)>0)
         AND EXISTS(SELECT 1 FROM edge t WHERE t.from_node=n.id OR t.to_node=n.id)
       ORDER BY CASE WHEN COALESCE(e.name,json_extract(s.tags,'$.name'))=?1 THEN 0 ELSE 1 END, n.id LIMIT 45")?
       .query_map([search],|r|Ok(json!({"id":r.get::<_,String>(0)?,"name":r.get::<_,String>(1)?,"point":[r.get::<_,f64>(2)?,r.get::<_,f64>(3)?],
            "kind":r.get::<_,String>(4)?,"source":r.get::<_,String>(5)?})))?
       .collect::<rusqlite::Result<Vec<_>>>()?;
    Ok(json!(xml))
}

fn search_places(db:&Connection,text:&str)->Result<Value>{
    let name=text.trim();
    ensure!(!name.is_empty()&&name.chars().count()<=45,"输入车站或线路所名称");
    let high=format!("{name}{}",char::MAX);
    // Prefix range is indexed by (kind,name,id). Never enumerate the graph to populate a picker.
    let mut stmt=db.prepare_cached("WITH names AS MATERIALIZED (
       SELECT id,name,class,source_ref FROM entity INDEXED BY entity_catalog
        WHERE kind='station' AND name>=?1 AND name<?2 AND class='rail_station' AND status NOT IN ('planned','construction','disused')
       UNION ALL
       SELECT id,name,class,source_ref FROM entity INDEXED BY entity_catalog
        WHERE kind='facility' AND name>=?1 AND name<?2 AND instr(name,'线路所')>0
          AND class IN ('junction','crossover','spur_junction','signal_box') AND status NOT IN ('planned','construction','disused'))
       SELECT x.id,x.name,x.class,(g.min_x+g.max_x)*.5,(g.min_y+g.max_y)*.5
       FROM names x CROSS JOIN geometry g ON g.entity_id=x.id LEFT JOIN source_object s ON s.ref=x.source_ref
       WHERE x.class<>'rail_station' OR
         ((json_extract(s.tags,'$.railway') IN ('station','halt') OR json_extract(s.tags,'$.train')='yes')
          AND (coalesce(json_extract(s.tags,'$.bus'),'')<>'yes' OR json_extract(s.tags,'$.train')='yes'))
       ORDER BY (x.name<>?1),length(x.name),x.name,x.id LIMIT 12")?;
    let out=stmt.query_map(params![name,high],|r|Ok(json!({"id":r.get::<_,String>(0)?,"name":r.get::<_,String>(1)?,
        "kind":if r.get::<_,String>(2)?=="rail_station" {"station"}else{"junction"},
        "point":[r.get::<_,f64>(3)?,r.get::<_,f64>(4)?]})))?.collect::<rusqlite::Result<Vec<_>>>()?;
    Ok(json!(out))
}

fn place_ports(db:&Connection,id:&str,departure:bool,line:Option<&str>)->Result<Value>{
    identifier(id)?;
    if let Some(l)=line{identifier(l)?;}
    let (label,kind,x,y):(String,String,f64,f64)=db.query_row("SELECT e.name,e.kind,(g.min_x+g.max_x)*.5,(g.min_y+g.max_y)*.5
        FROM entity e JOIN geometry g ON g.entity_id=e.id WHERE e.id=? AND
        ((e.kind='station' AND e.class='rail_station') OR
         (e.kind='facility' AND instr(e.name,'线路所')>0 AND e.class IN ('junction','crossover','spur_junction','signal_box')))",
        [id],|r|Ok((r.get(0)?,r.get(1)?,r.get(2)?,r.get(3)?))).optional()?
        .context("请选择车站或线路所，不要填写轨道节点编号")?;
    let mut controls=corridors::controls(db,id)?.as_array().cloned().unwrap_or_default();
    if controls.is_empty()&&kind=="facility"{
        // A lineside map label is often not itself a track node. Suggest only
        // actual branching nodes in the local field; never assert association
        // or use proximity to create connectivity.
        let radius=320.;
        let sx=111200.*y.to_radians().cos().abs().max(0.1);
        let bx=radius/sx;
        let by=radius/111200.;
        let mut nearby=db.prepare_cached("WITH rails AS MATERIALIZED (
           SELECT a.id,a.from_node,a.to_node FROM spatial s CROSS JOIN geometry g ON g.rowid=s.rowid
           JOIN edge a ON a.id=g.entity_id JOIN entity e ON e.id=a.id
           WHERE s.max_x>=?1 AND s.max_y>=?2 AND s.min_x<=?3 AND s.min_y<=?4
             AND e.kind='rail' AND e.status='operating' AND e.class NOT IN ('unknown','yard','spur','freight')),
           branches AS (SELECT from_node AS node,id FROM rails UNION ALL SELECT to_node,id FROM rails)
           SELECT n.id,n.longitude,n.latitude FROM branches b CROSS JOIN node n ON n.id=b.node
           WHERE n.longitude BETWEEN ?1 AND ?3 AND n.latitude BETWEEN ?2 AND ?4
           GROUP BY n.id HAVING count(DISTINCT b.id)>=3 ORDER BY n.id LIMIT 60")?;
        let mut options=nearby.query_map(params![x-bx,y-by,x+bx,y+by],|r|{
          let (px,py):(f64,f64)=(r.get(1)?,r.get(2)?);
          Ok((((px-x)*sx).hypot((py-y)*111200.),r.get::<_,String>(0)?,[px,py]))
        })?.collect::<rusqlite::Result<Vec<_>>>()?;
        options.retain(|o|o.0<=radius);
        options.sort_by(|a,b|a.0.total_cmp(&b.0));
        controls.extend(options.into_iter().take(12).map(|(meters,id,point)|
          json!({"id":id,"point":point,"meters":meters,"evidence":"nearby_track_reference"})));
    }
    let mut values=Vec::new();
    let mut stmt=db.prepare_cached("SELECT t.id,1 FROM edge t WHERE t.from_node=?1
        UNION ALL SELECT t.id,0 FROM edge t WHERE t.to_node=?1")?;
    let mut membership=db.prepare_cached("SELECT EXISTS(SELECT 1 FROM line_member WHERE member_id=?1 AND line_id=?2)")?;
    for control in &controls {
        let Some(node)=control["id"].as_str() else{continue};
        let mut hits=stmt.query([node])?;
        let mut count=0;let mut matching=false;
        while let Some(h)=hits.next()?{
            let edge:String=h.get(0)?;
            let forward=h.get::<_,bool>(1)?==departure;
            let t=track(db,&edge)?;
            if t.kind!="rail"||matches!(t.class.as_str(),"unknown"|"spur"|"yard"|"freight")||usable(&t,"rail",forward).is_err(){continue}
            count+=1;
            if let Some(l)=line{matching|=membership.query_row(params![edge,l],|r|r.get::<_,bool>(0))?;}
        }
        if count==0{continue}
        let nearby=control["evidence"]=="nearby_track_reference";
        values.push(json!({"id":node,"name":label,"point":control["point"],"meters":control["meters"],
          "nearby":nearby,"line_matches":matching,"edges":count}));
    }
    values.sort_by_key(|v|(!v["line_matches"].as_bool().unwrap_or(false),v["nearby"].as_bool().unwrap_or(true)));
    let preferred=if values.iter().filter(|v|v["line_matches"]==true&&v["nearby"]==false).count()==1 {
        values.iter().find(|v|v["line_matches"]==true&&v["nearby"]==false).cloned()
    }else if values.len()==1&&values[0]["nearby"]==false&&line.is_none(){Some(values[0].clone())}else{None};
    values.truncate(12);
    Ok(json!({"place":label,"options":values,"preferred":preferred,
      "note":"仅按源关联、选定线路和方向筛选；路径连通与时刻仍须预览"}))
}

fn ownership_connection(scope:&str)->Result<Option<Connection>>{
    let path=std::env::var_os("RAILSCOPE_NEXT_ENDPOINT_OWNERSHIP")
        .map(std::path::PathBuf::from).or_else(||std::env::var_os("RAILSCOPE_NEXT_RESEARCH")
            .map(|p|std::path::PathBuf::from(p).with_file_name("endpoint-ownership-v1.sqlite")));
    let path=path.map(|p|if p.is_dir(){
        p.join(format!("endpoint-ownership-{}.sqlite",scope.split(':').next().unwrap_or("")))
    }else{p});
    let Some(path)=path.filter(|p|p.is_file()) else{return Ok(None)};
    let owners=Connection::open_with_flags(path,rusqlite::OpenFlags::SQLITE_OPEN_READ_ONLY)?;
    let stored:Option<String>=owners.query_row("SELECT value FROM metadata WHERE key='scope'",[],|r|r.get(0)).optional()?;
    Ok((stored.as_deref()==Some(scope)).then_some(owners))
}

fn owned_endpoints(db:&Connection,scope:&str,place_id:&str)->Result<Value>{
    identifier(place_id)?;
    let mut exact=Vec::new();let mut signed=Vec::new();let mut automated=Vec::new();
    let owners=ownership_connection(scope)?;
    let available=owners.is_some();
    if let Some(owners)=owners{
            let mut q=owners.prepare("SELECT node_id,evidence FROM place_endpoint WHERE place_id=? ORDER BY node_id")?;
            exact=q.query_map([place_id],|r|Ok(json!({"id":r.get::<_,String>(0)?,"evidence":r.get::<_,String>(1)?})))?
                .collect::<rusqlite::Result<Vec<_>>>()?;
            if owners.query_row("SELECT EXISTS(SELECT 1 FROM sqlite_schema WHERE type='table' AND name='auto_line_office_endpoint')",[],|r|r.get::<_,bool>(0))? {
                let mut q=owners.prepare("SELECT node_id,distance_m,evidence FROM auto_line_office_endpoint WHERE place_id=? ORDER BY distance_m,node_id")?;
                automated=q.query_map([place_id],|r|Ok(json!({"id":r.get::<_,String>(0)?,
                    "distance_m":r.get::<_,f64>(1)?,"basis":r.get::<_,String>(2)?})))?.collect::<rusqlite::Result<Vec<_>>>()?;
            }
            let mut q=owners.prepare("SELECT node_id,in_edge,in_forward,out_edge,out_forward,relation FROM signed_endpoint WHERE place_id=? ORDER BY node_id,in_edge,out_edge")?;
            signed=q.query_map([place_id],|r|Ok(json!({"id":r.get::<_,String>(0)?,"incoming":[r.get::<_,String>(1)?,r.get::<_,bool>(2)?],
                "outgoing":[r.get::<_,String>(3)?,r.get::<_,bool>(4)?],"relation":r.get::<_,String>(5)?})))?
                .collect::<rusqlite::Result<Vec<_>>>()?;
    }
    let label:Option<String>=db.query_row("SELECT name FROM entity WHERE id=?",[place_id],|r|r.get(0)).optional()?;
    Ok(json!({"place_id":place_id,"name":label,"exact":exact,"signed":signed,"automated":automated,"scope":scope,"available":available}))
}

// A named endpoint is the union of its mapped members, never its centroid.
fn anchor_nodes(db:&Connection,a:&Anchor)->Result<BTreeSet<String>>{
    identifier(&a.id)?;
    if !a.group {
        return Ok(point(db,&a.id)?.map(|_|a.id.clone()).into_iter().collect());
    }
    super::super::shared_corridor::place_members(db,&a.id)
}

fn incident_lines(db:&Connection,nodes:&BTreeSet<String>,departure:bool)->Result<BTreeMap<String,String>>{
    if nodes.is_empty(){return Ok(BTreeMap::new())}
    let list=serde_json::to_string(nodes)?;
    let mut stmt=db.prepare_cached("WITH ports AS MATERIALIZED (SELECT value id FROM json_each(?1)),
      legal AS MATERIALIZED (SELECT t.id FROM ports p CROSS JOIN edge t ON t.from_node=p.id WHERE
          CASE WHEN ?2 THEN t.forward ELSE t.reverse END
          UNION SELECT t.id FROM ports p CROSS JOIN edge t ON t.to_node=p.id WHERE
          CASE WHEN ?2 THEN t.reverse ELSE t.forward END)
      SELECT DISTINCT l.id,l.name FROM legal q CROSS JOIN entity e ON e.id=q.id
      CROSS JOIN line_member m ON m.member_id=q.id CROSS JOIN entity l ON l.id=m.line_id
      WHERE e.kind='rail' AND e.status='operating' AND e.class NOT IN ('unknown','yard','spur','siding','freight')
        AND l.kind='line' AND l.class='railway' AND l.status NOT IN ('planned','construction','disused') AND l.name<>'' ORDER BY l.name,l.id")?;
    Ok(stmt.query_map(params![list,departure],|r|Ok((r.get(0)?,r.get(1)?)))?
        .collect::<rusqlite::Result<_>>()?)
}

#[cfg(test)]
fn anchor_ports(db:&Connection,place:&Anchor,incoming:Option<&str>,outgoing:Option<&str>)->Result<Value>{
    anchor_ports_scoped(db,place,incoming,outgoing,None)
}
fn anchor_ports_scoped(db:&Connection,place:&Anchor,incoming:Option<&str>,outgoing:Option<&str>,owned:Option<&BTreeSet<String>>)->Result<Value>{
    if let (Some(a),Some(b))=(incoming,outgoing){return transfer_points_scoped(db,a,b,Some(place),owned)}
    for id in [incoming,outgoing].into_iter().flatten(){identifier(id)?}
    let nodes=match owned {Some(nodes)=>nodes.clone(),None=>anchor_nodes(db,place)?};
    let mut options=Vec::new();
    for node in &nodes {
        let n=BTreeSet::from([node.clone()]);
        if incoming.is_some_and(|l|!incident_lines(db,&n,false).is_ok_and(|v|v.contains_key(l)))
            ||outgoing.is_some_and(|l|!incident_lines(db,&n,true).is_ok_and(|v|v.contains_key(l))){continue}
        if incoming.is_none()&&outgoing.is_none()&&incident_lines(db,&n,true)?.is_empty()
            &&incident_lines(db,&n,false)?.is_empty(){continue}
        if let Some(p)=point(db,node)?{
            let details=super::super::shared_corridor::node_place(db,node)?;
            options.push(json!({"id":node,"point":p,"name":details.map(|x|x.1).unwrap_or_else(||format!("内部端口 {}",options.len()+1)),"place_id":place.id}));
        }
    }
    if options.is_empty()&&nodes.is_empty()&&place.group {
        if let Some(line)=incoming.or(outgoing){
            let nearby=nearby_draft_ports(db,&place.id,line,outgoing.is_some())?;
            return Ok(json!({"options":nearby,"limited":false}));
        }
    }
    Ok(json!({"options":options,"limited":false}))
}

fn anchor_lines(db:&Connection,from:Option<&Anchor>,to:Option<&Anchor>,name:Option<&str>)->Result<Value>{
    let from=from.map(|a|anchor_nodes(db,a)).transpose()?;
    let to=to.map(|a|anchor_nodes(db,a)).transpose()?;
    let prefix=name.unwrap_or("").trim();
    ensure!(prefix.chars().count()<=45,"线路搜索名称过长");
    let choices=match (&from,&to) {
        (Some(a),_)=>incident_lines(db,a,true)?,
        (None,Some(b))=>incident_lines(db,b,false)?,
        (None,None) if prefix.is_empty()=>BTreeMap::new(),
        (None,None)=>{
            let hi=format!("{prefix}{}",char::MAX);
            let mut q=db.prepare_cached("SELECT l.id,l.name FROM entity l WHERE l.kind='line' AND l.class='railway'
                AND l.status NOT IN ('planned','construction','disused') AND l.name>=?1 AND l.name<?2
                AND EXISTS (SELECT 1 FROM line_member m JOIN entity t ON t.id=m.member_id
                  JOIN edge e ON e.id=t.id WHERE m.line_id=l.id AND t.kind='rail' AND t.status='operating'
                  AND t.class NOT IN ('unknown','yard','spur','siding','freight') AND (e.forward OR e.reverse))
                ORDER BY l.name,l.id LIMIT 49")?;
            q.query_map(params![prefix,hi],|r|Ok((r.get(0)?,r.get(1)?)))?.collect::<rusqlite::Result<_>>()?
        },
    };
    let targets=to.as_ref().filter(|_|from.is_some()&&!choices.is_empty()).map(|b|incident_lines(db,b,false)).transpose()?;
    let mut out=Vec::new();let mut limited=false;
    for (id,label) in choices {
        if !prefix.is_empty()&&!label.contains(prefix){continue}
        if let (Some(a),Some(b),Some(t))=(&from,&to,&targets){
            if !t.contains_key(&id){continue}
            // All member endpoints participate in a single bounded,
            // direction-aware walk. No projected-distance joins.
            match reaches(db,&id,a,b)? {
                Reach::Yes=>(),Reach::No=>continue,Reach::Limit=>{limited=true;continue;}
            }
        }
        out.push(json!({"id":id,"name":label}));
    }
    out.sort_by(|a,b|a["name"].as_str().cmp(&b["name"].as_str()).then(a["id"].as_str().cmp(&b["id"].as_str())));
    if out.len()>48 { limited=true;out.truncate(48); }
    Ok(json!({"options":out,"limited":limited}))
}


/// The first line constrains the next named endpoint. Relation-member order
/// describes the line catalogue; it is not a claim about train stops or a
/// direction-valid path to a particular platform.
fn line_places(db:&Connection,line:&str,from:Option<&str>,name:Option<&str>)->Result<Value>{
    identifier(line)?;
    if let Some(from)=from{identifier(from)?}
    let term=name.unwrap_or("").trim();
    ensure!(term.chars().count()<=45,"输入车站或线路所名称");
    type Place=(String,String,String,f64,f64,i64);
    let mut direct=db.prepare_cached("SELECT e.id,e.name,e.kind,(g.min_x+g.max_x)*.5,(g.min_y+g.max_y)*.5,m.sequence
      FROM line_member m CROSS JOIN entity e ON e.id=m.member_id CROSS JOIN geometry g ON g.entity_id=e.id
      WHERE m.line_id=?1 AND e.name<>'' AND e.status NOT IN ('planned','construction','disused')
      AND (e.kind='station' AND e.class='rail_station' OR e.kind='facility' AND instr(e.name,'线路所')>0
           AND e.class IN ('junction','crossover','spur_junction','signal_box'))
      ORDER BY m.sequence,m.position,e.id")?;
    let place=|r:&rusqlite::Row|Ok((r.get(0)?,r.get(1)?,r.get(2)?,r.get(3)?,r.get(4)?,r.get(5)?));
    let mut rows=direct.query_map([line],place)?.collect::<rusqlite::Result<Vec<Place>>>()?;
    let from_pos=rows.iter().find(|x|Some(x.0.as_str())==from).map(|x|x.5);
    // Many junction objects are not station-role members of a line relation;
    // include only those that share a real named graph node with a member edge.
    let mut graph=db.prepare_cached("WITH rails AS MATERIALIZED (
      SELECT a.from_node,a.to_node,m.sequence FROM line_member m CROSS JOIN edge a ON a.id=m.member_id
      CROSS JOIN entity t ON t.id=a.id WHERE m.line_id=?1 AND t.kind='rail' AND t.status='operating'
      AND t.class NOT IN ('unknown','yard','spur','siding','freight') AND (a.forward OR a.reverse)),
      nodes AS MATERIALIZED (SELECT from_node id,min(sequence) i FROM rails GROUP BY from_node
        UNION SELECT to_node id,min(sequence) i FROM rails GROUP BY to_node)
      SELECT e.id,e.name,e.kind,n.longitude,n.latitude,min(q.i)
      FROM nodes q CROSS JOIN node n ON n.id=q.id CROSS JOIN entity e ON e.source_ref=n.source_ref
      WHERE n.network='rail' AND e.name<>'' AND e.status NOT IN ('planned','construction','disused')
        AND (e.kind='station' AND e.class='rail_station' OR e.kind='facility' AND instr(e.name,'线路所')>0
             AND e.class IN ('junction','crossover','spur_junction','signal_box'))
      GROUP BY e.id ORDER BY min(q.i),e.id")?;
    let members=rows.iter().map(|x|x.0.clone()).collect::<BTreeSet<_>>();
    rows.extend(graph.query_map([line],place)?.collect::<rusqlite::Result<Vec<Place>>>()?);
    // Give named members after the selected start first, then the other
    // direction and exact graph-only waypoints. The caller can filter by name.
    if let Some(at)=from_pos{
        rows.sort_by_key(|x|(!members.contains(&x.0),x.5<=at,x.5.abs_diff(at)));
    }
    let mut used=BTreeSet::new();
    let mut options=rows.into_iter().filter_map(|(id,label,kind,x,y,_i)|{
        if Some(id.as_str())==from||(!term.is_empty()&&!label.contains(term))||!used.insert(id.clone()){return None}
        let evidence=if members.contains(&id){"line_member"}else{"track_node"};
        Some(json!({"id":id,"name":label,"point":[x,y],"kind":if kind=="station"{"station"}else{"junction"},"evidence":evidence}))
    }).collect::<Vec<_>>();
    let limited=options.len()>48;
    options.truncate(48);
    Ok(json!({"options":options,"limited":limited}))
}

/// In the editor only, a station without mapped members may expose physical
/// rail nodes near its marker after the user picks a line. These references
/// never enter anchor_nodes, and never assert a verified stop/berth.
fn nearby_draft_ports(db:&Connection,place:&str,line:&str,departure:bool)->Result<Vec<Value>>{
    let place0:Option<(String,f64,f64)>=db.query_row("SELECT e.name,(g.min_x+g.max_x)*.5,(g.min_y+g.max_y)*.5
        FROM entity e CROSS JOIN geometry g ON g.entity_id=e.id WHERE e.id=? AND
        e.kind='station' AND e.class='rail_station'",[place],|r|Ok((r.get(0)?,r.get(1)?,r.get(2)?))).optional()?;
    let Some((label,x,y))=place0 else{return Ok(Vec::new())};
    let sx=111200.*y.to_radians().cos().abs().max(0.1);
    let bx=450./sx;let by=450./111200.;
    let mut stmt=db.prepare_cached("WITH nearby AS MATERIALIZED
        (SELECT g.entity_id FROM spatial s CROSS JOIN geometry g ON g.rowid=s.rowid
          WHERE s.max_x>=?1 AND s.max_y>=?2 AND s.min_x<=?3 AND s.min_y<=?4),
      tracks AS MATERIALIZED (SELECT a.from_node,a.to_node,a.forward,a.reverse
        FROM nearby n CROSS JOIN edge a ON a.id=n.entity_id CROSS JOIN entity e ON e.id=a.id
        WHERE e.kind='rail' AND e.status='operating' AND e.class NOT IN ('unknown','yard','spur','siding','freight')
        AND EXISTS(SELECT 1 FROM line_member WHERE line_id=?5 AND member_id=a.id)),
      nodes AS MATERIALIZED (SELECT from_node id FROM tracks WHERE CASE WHEN ?6 THEN forward ELSE reverse END
          UNION SELECT to_node FROM tracks WHERE CASE WHEN ?6 THEN reverse ELSE forward END)
      SELECT n.id,n.longitude,n.latitude FROM nodes q CROSS JOIN node n ON n.id=q.id
      WHERE n.longitude BETWEEN ?1 AND ?3 AND n.latitude BETWEEN ?2 AND ?4")?;
    let mut options=stmt.query_map(params![x-bx,y-by,x+bx,y+by,line,departure],|r|{
        let (px,py):(f64,f64)=(r.get(1)?,r.get(2)?);
        Ok((((px-x)*sx).hypot((py-y)*111200.),r.get::<_,String>(0)?,[px,py]))
    })?.collect::<rusqlite::Result<Vec<_>>>()?;
    options.retain(|o|o.0<=450.);
    options.sort_by(|a,b|a.0.total_cmp(&b.0).then(a.1.cmp(&b.1)));
    Ok(options.into_iter().take(12).map(|(meters,id,p)|json!({"id":id,"point":p,"place_id":place,
        "name":format!("{}附近股道 · {:.0} m",label,meters),"nearby":true})).collect())
}

/// Some rail facilities list several infrastructure lines by their source
/// kilometer positions even if only one track was mapped into the stop_area.
fn source_place_lines(db:&Connection,place:&str)->Result<BTreeMap<String,String>> {
    let tags:Option<String>=db.query_row("SELECT o.tags FROM entity e
        JOIN source_object o ON o.ref=e.source_ref WHERE e.id=? AND (
         e.kind='station' AND e.class='rail_station' OR
         e.kind='facility' AND instr(e.name,'线路所')>0 AND e.class IN ('junction','crossover','spur_junction','signal_box'))",
        [place],|r|r.get(0)).optional()?;
    let Some(tags)=tags else{return Ok(BTreeMap::new())};
    let tags=serde_json::from_str::<Value>(&tags)?;
    let mut out=BTreeMap::new();
    let mut q=db.prepare_cached("SELECT l.id,l.name FROM entity l WHERE l.kind='line' AND l.class='railway'
       AND l.status NOT IN ('planned','construction','disused') AND l.name>=?1 AND l.name<=?2
       AND EXISTS(SELECT 1 FROM line_member m JOIN edge a ON a.id=m.member_id JOIN entity t ON t.id=a.id
          WHERE m.line_id=l.id AND t.kind='rail' AND t.status='operating' AND (a.forward OR a.reverse))
       ORDER BY length(l.name),l.id LIMIT 25")?;
    for key in tags.as_object().into_iter().flat_map(|m|m.keys()) {
        let Some(name)=key.strip_prefix("railway:position:exact:").and_then(|n|n.split(':').next())else{continue};
        if name.chars().count()<2 || name.chars().count()>45 {continue}
        let high=format!("{name}{}",char::MAX);
        let matches=q.query_map(params![name,high],|r|Ok((r.get::<_,String>(0)?,r.get::<_,String>(1)?)))?
            .collect::<rusqlite::Result<Vec<_>>>()?;
        let expected_name=format!("{name}线");
        let suffix_matches=matches.iter().filter(|(_,l)|l==name||*l==expected_name).collect::<Vec<_>>();
        let exact=if suffix_matches.len()==1 {suffix_matches.first().copied()}
            else if suffix_matches.is_empty()&&matches.len()==1{matches.first()} else{None};
        if let Some((id,label))=exact{out.insert(id.clone(),label.clone());}
    }
    Ok(out)
}

/// Search nearby *line memberships*, not graph connectivity. Geo lookup is
/// bounded and uses the existing spatial index; only precise geometry within
/// the existing station reference radius can suggest a line.
fn nearby_draft_lines(db:&Connection,place:&str)->Result<Vec<(String,String)>>{
    let center:Option<(f64,f64)>=db.query_row("SELECT (g.min_x+g.max_x)*.5,(g.min_y+g.max_y)*.5
        FROM entity e CROSS JOIN geometry g ON g.entity_id=e.id WHERE e.id=? AND
        (e.kind='station' AND e.class='rail_station' OR e.kind='facility' AND instr(e.name,'线路所')>0)",
        [place],|r|Ok((r.get(0)?,r.get(1)?))).optional()?;
    let Some((x,y))=center else{return Ok(Vec::new())};
    let radius=450.;
    let sx=111200.*y.to_radians().cos().abs().max(0.1);
    let bx=radius/sx;
    let by=radius/111200.;
    let mut q=db.prepare_cached("WITH nearby AS MATERIALIZED (
        SELECT g.entity_id FROM spatial s CROSS JOIN geometry g ON g.rowid=s.rowid
        WHERE s.max_x>=?1 AND s.max_y>=?2 AND s.min_x<=?3 AND s.min_y<=?4)
      SELECT DISTINCT a.id,l.id,l.name FROM nearby n
      CROSS JOIN edge a ON a.id=n.entity_id CROSS JOIN entity e ON e.id=a.id
      CROSS JOIN line_member m ON m.member_id=a.id CROSS JOIN entity l ON l.id=m.line_id
      WHERE e.kind='rail' AND e.status='operating' AND e.class NOT IN ('unknown','yard','spur','siding','freight')
      AND (a.forward OR a.reverse) AND l.kind='line' AND l.class='railway' AND l.name<>''
      AND l.status NOT IN ('planned','construction','disused')")?;
    let mut measured=BTreeMap::<String,f64>::new();
    let mut choices=BTreeMap::<String,(String,f64)>::new();
    let mut rows=q.query(params![x-bx,y-by,x+bx,y+by])?;
    while let Some(v)=rows.next()?{
        let edge:String=v.get(0)?;
        let d=if let Some(d)=measured.get(&edge){*d}else{
            let shape=track(db,&edge)?.shape;
            let d=shape.windows(2).map(|p|{
                let ax=(p[0][0]-x)*sx;let ay=(p[0][1]-y)*111200.;
                let dx=(p[1][0]-p[0][0])*sx;let dy=(p[1][1]-p[0][1])*111200.;
                let ratio=(-(ax*dx+ay*dy)/(dx*dx+dy*dy).max(1e-12)).clamp(0.,1.);
                (ax+ratio*dx).hypot(ay+ratio*dy)
            }).fold(f64::INFINITY,f64::min);
            measured.insert(edge,d);d
        };
        if d>radius{continue}
        let id:String=v.get(1)?;let label:String=v.get(2)?;
        choices.entry(id).and_modify(|r|r.1=r.1.min(d)).or_insert((label,d));
    }
    let mut ranked=choices.into_iter().map(|(id,(label,d))|(d,label,id)).collect::<Vec<_>>();
    ranked.sort_by(|a,b|a.0.total_cmp(&b.0).then(a.1.cmp(&b.1)).then(a.2.cmp(&b.2)));
    Ok(ranked.into_iter().map(|(_,label,id)|(id,label)).collect())
}

// Draft choices describe evidence, not connectivity. The strict anchor_lines
// and compose_channel contracts remain unchanged for validation and publishing.
fn draft_line_choices(db:&Connection,from:Option<&Anchor>,to:Option<&Anchor>,name:Option<&str>,
    line_id:Option<&str>,edge_id:Option<&str>)->Result<Value>{
    let name=name.unwrap_or("").trim();
    ensure!(name.chars().count()<=45,"线路搜索名称过长");
    let mut selected=BTreeMap::<String,String>::new();
    for id in [line_id,edge_id].into_iter().flatten(){identifier(id)?}
    if let Some(edge)=edge_id {
        let active=db.query_row("SELECT EXISTS(SELECT 1 FROM edge a JOIN entity e ON e.id=a.id
          WHERE a.id=? AND e.kind='rail' AND e.status='operating' AND e.class NOT IN ('unknown','freight')
          AND (a.forward OR a.reverse))",[edge],|r|r.get::<_,bool>(0))?;
        if active {
            for l in lines(db,edge)? {
                if let Some(id)=l["id"].as_str(){selected.insert(id.into(),l["name"].as_str().unwrap_or("").into());}
            }
        }
    } else if let Some(id)=line_id {
        selected.insert(id.into(),String::new());
    }
    let map_pick=edge_id.is_some()||line_id.is_some();
    let mut options=Vec::new();
    let mut added=BTreeSet::new();
    let exact=anchor_lines(db,from,to,Some(name))?;
    let limited=exact["limited"].as_bool().unwrap_or(false);
    let mut add=|id:&str,label:&str,evidence:&str|{
        if (name.is_empty()||label.contains(name))&&(!map_pick||selected.contains_key(id))&&added.insert(id.to_string()){
            options.push(json!({"id":id,"name":label,"evidence":evidence}));
        }
    };
    if let Some(rows)=exact["options"].as_array(){
        for v in rows {
            if let (Some(id),Some(label))=(v["id"].as_str(),v["name"].as_str()) {
                add(id,label,if from.is_some()&&to.is_some(){"connected"}
                    else if from.is_some(){"departing"}else if to.is_some(){"arriving"}else{"catalog"});
            }
        }
    }
    // Even with both endpoints set, the row is editable before the intermediate
    // transfer points exist. Offer real departure lines, not just same-line through routes.
    if let Some(a)=from {
        let known=anchor_nodes(db,a)?;
        let outgoing=incident_lines(db,&known,true)?;
        for (id,label) in &outgoing {add(id,label,"departing");}
        if a.group {
            // A named station can have both exact members and additional lines
            // with incomplete source membership. Do not hide all of the other
            // lines just because one platform has been attributed to this place.
            for (id,label) in incident_lines(db,&known,false)?{add(&id,&label,"arriving");}
            for (id,label) in source_place_lines(db,&a.id)?{add(&id,&label,"station_record");}
            for (id,label) in nearby_draft_lines(db,&a.id)?{add(&id,&label,"nearby");}
        }
    } else if let Some(b)=to {
        let known=anchor_nodes(db,b)?;
        let inbound=incident_lines(db,&known,false)?;
        if inbound.is_empty()&&b.group {
            for (id,label) in nearby_draft_lines(db,&b.id)?{add(&id,&label,"nearby");}
        }
    }
    if map_pick {
        for id in selected.keys(){
            let row:Option<String>=db.query_row("SELECT l.name FROM entity l WHERE l.id=? AND l.kind='line'
                AND l.class='railway' AND l.status NOT IN ('planned','construction','disused') AND l.name<>''
                AND EXISTS(SELECT 1 FROM line_member m JOIN edge a ON a.id=m.member_id JOIN entity e ON e.id=a.id
                    WHERE m.line_id=l.id AND e.kind='rail' AND e.status='operating'
                    AND e.class NOT IN ('unknown','yard','spur','siding','freight') AND (a.forward OR a.reverse))",
                [id],|r|r.get(0)).optional()?;
            if let Some(label)=row {add(id,&label,"catalog");}
        }
    }
    let mut catalog_limited=false;
    if !map_pick&&!name.is_empty(){
        // An explicit search can discover the second line before a transfer
        // point is picked. Never let one unrelated local match hide the named
        // catalogue line, but keep all local/connected choices ordered first.
        let catalog=anchor_lines(db,None,None,Some(name))?;
        catalog_limited=catalog["limited"].as_bool().unwrap_or(false);
        if let Some(rows)=catalog["options"].as_array(){
            for v in rows {
                if let (Some(id),Some(label))=(v["id"].as_str(),v["name"].as_str()){
                    if added.insert(id.to_string()){
                        options.push(json!({"id":id,"name":label,"evidence":"catalog"}));
                    }
                }
            }
        }
    }
    let limited=limited||catalog_limited||options.len()>48;
    options.truncate(48);
    Ok(json!({"options":options,"limited":limited}))
}

enum Reach{Yes,No,Limit}
fn reaches(db:&Connection,line:&str,from:&BTreeSet<String>,to:&BTreeSet<String>)->Result<Reach>{
    use std::collections::{HashSet,VecDeque};
    let mut net=seam::Network::new(db);
    let mut queue=from.iter().cloned().map(|node|(node,None::<Edge>)).collect::<VecDeque<_>>();
    let mut seen=HashSet::new();let mut checks=0;
    let mut q=db.prepare_cached("SELECT t.id,1,t.to_node FROM edge t
       WHERE t.from_node=?1 AND t.forward AND EXISTS(SELECT 1 FROM line_member m WHERE m.line_id=?2 AND m.member_id=t.id)
       UNION ALL SELECT t.id,0,t.from_node FROM edge t
       WHERE t.to_node=?1 AND t.reverse AND EXISTS(SELECT 1 FROM line_member m WHERE m.line_id=?2 AND m.member_id=t.id)")?;
    if to.is_empty(){return Ok(Reach::No)}
    while let Some((node,incoming))=queue.pop_front() {
        if incoming.is_some()&&to.contains(&node){return Ok(Reach::Yes)}
        let mut list=q.query(params![node,line])?;
        while let Some(r)=list.next()?{
            let id:String=r.get(0)?;let forward:bool=r.get(1)?;
            let a=(id,forward);let next:String=r.get(2)?;
            if seen.contains(&a){continue}
            checks+=1;if checks>LIMIT{return Ok(Reach::Limit)}
            if !track(db,&a.0).is_ok_and(|v|edge_allowed(&v,forward,Mode::Strict)){continue}
            if incoming.as_ref().is_some_and(|b|!exact_join(db,&mut net,b,&a,&node)){continue}
            seen.insert(a.clone());
            queue.push_back((next,Some(a)));
        }
    }
    Ok(Reach::No)
}

const CROSSOVER_SQL:&str="WITH RECURSIVE
  a AS MATERIALIZED (
    SELECT e.id,e.forward,e.reverse,e.from_node,e.to_node FROM line_member m
    JOIN edge e ON e.id=m.member_id JOIN entity t ON t.id=e.id
    WHERE m.line_id=?1 AND t.kind='rail' AND t.status='operating'
      AND t.class NOT IN ('unknown','yard','siding','spur','freight')),
  b AS MATERIALIZED (
    SELECT e.id,e.forward,e.reverse,e.from_node,e.to_node FROM line_member m
    JOIN edge e ON e.id=m.member_id JOIN entity t ON t.id=e.id
    WHERE m.line_id=?2 AND t.kind='rail' AND t.status='operating'
      AND t.class NOT IN ('unknown','yard','siding','spur','freight')),
  arriving AS MATERIALIZED (SELECT id,1 f,to_node node FROM a WHERE forward
      UNION ALL SELECT id,0,from_node FROM a WHERE reverse),
  departing AS MATERIALIZED (SELECT id,1 f,from_node node FROM b WHERE forward
      UNION ALL SELECT id,0,to_node FROM b WHERE reverse),
  walk(entry,exit,last_edge,arr,dir,path,visited,meters,depth) AS (
    SELECT node,node,id,id,f,json_array(),json_array(node),0.0,0 FROM arriving
      WHERE ?3 IS NULL OR node IN (SELECT value FROM json_each(?3))
    UNION ALL
    SELECT w.entry,CASE WHEN x.from_node=w.exit THEN x.to_node ELSE x.from_node END,x.id,w.arr,w.dir,
      json_insert(w.path,'$[#]',json_array(x.id,x.from_node=w.exit)),
      json_insert(w.visited,'$[#]',CASE WHEN x.from_node=w.exit THEN x.to_node ELSE x.from_node END),w.meters+x.meters,w.depth+1
    FROM walk w CROSS JOIN edge x ON (x.from_node=w.exit AND x.forward OR x.to_node=w.exit AND x.reverse)
    CROSS JOIN entity t ON t.id=x.id
    WHERE w.depth<3 AND x.id<>w.last_edge AND w.meters+x.meters<=600.0
      AND t.kind='rail' AND t.status='operating' AND t.class='crossover'
      AND NOT EXISTS (SELECT 1 FROM json_each(w.visited) j
        WHERE j.value=CASE WHEN x.from_node=w.exit THEN x.to_node ELSE x.from_node END)
      AND NOT EXISTS(SELECT 1 FROM line_member m WHERE m.member_id=x.id AND m.line_id IN (?1,?2))
  )
  SELECT DISTINCT w.entry,w.exit,w.arr,w.dir,b.id,b.f,w.path,w.meters
  FROM walk w JOIN departing b ON b.node=w.exit AND w.last_edge<>b.id
  WHERE w.depth>0 AND (?3 IS NULL OR w.exit IN (SELECT value FROM json_each(?3)))
  ORDER BY w.meters,w.entry,w.exit,w.path LIMIT 2001";

fn crossover_options(db:&Connection,net:&mut seam::Network<'_>,incoming:&str,outgoing:&str,restrict:Option<&str>)->Result<(Vec<Value>,bool)>{
    if incoming==outgoing{return Ok((Vec::new(),false))}
    let mut stmt=db.prepare_cached(CROSSOVER_SQL)?;
    let mapped=stmt.query_map(params![incoming,outgoing,restrict],|r|Ok((
        r.get::<_,String>(0)?,r.get::<_,String>(1)?,(r.get::<_,String>(2)?,r.get::<_,bool>(3)?),
        (r.get::<_,String>(4)?,r.get::<_,bool>(5)?),r.get::<_,String>(6)?,r.get::<_,f64>(7)?
    )))?.collect::<rusqlite::Result<Vec<_>>>()?;
    let mut out:Vec<Value>=Vec::new();
    let mut by_path=HashMap::new();
    for (entry,exit,a,b,text,meters) in &mapped{
        let path=serde_json::from_str::<Vec<(String,u8)>>(text)?.into_iter().map(|(id,d)|(id,d==1)).collect::<Vec<_>>();
        let mut node=entry.clone();let mut previous=a;
        let mut okay=true;
        for edge in &path{
            let t=track(db,&edge.0)?;
            let (from,to)=oriented(&t,edge.1);
            if from!=node||!exact_join(db,net,previous,edge,&node){okay=false;break}
            previous=edge;node=to.into();
        }
        if !okay||node!=*exit||!exact_join(db,net,previous,b,exit){continue}
        let id=(entry.clone(),exit.clone(),text.clone());
        if let Some(i)=by_path.get(&id).copied(){
            let row:&mut Value=&mut out[i];
            row["pairs"].as_array_mut().unwrap().push(json!([a,b]));
            continue
        }
        let entry_place=super::super::shared_corridor::node_place(db,entry)?;
        let exit_place=super::super::shared_corridor::node_place(db,exit)?;
        let owner=entry_place.filter(|a|exit_place.as_ref().is_some_and(|b|a.0==b.0));
        let name=owner.as_ref().map(|p|p.1.clone()).unwrap_or_default();
        by_path.insert(id,out.len());
        out.push(json!({"id":exit,"entry":entry,"choice_key":format!("connector:{}",out.len()),
          "point":point(db,entry)?,"exit_point":point(db,exit)?,"name":name,"location_pending":name.is_empty(),"location_hint":format!("渡线 {:.0} m",meters),
          "place_id":owner.map(|p|p.0),"connector":path,"meters":meters,"pairs":[[a,b]]}));
    }
    let limited=mapped.len()>2000||out.len()>48;
    out.truncate(48);
    Ok((out,limited))
}

// A short section of a third, named line must be an explicit channel row.
// Do not encode it as a crossover, link nearby coordinates, or bypass contact.
fn intermediate_lines(db:&Connection,net:&mut seam::Network<'_>,incoming:&str,outgoing:&str,
    restrict:Option<&str>)->Result<(Vec<Value>,bool)>{
    if incoming==outgoing{return Ok((Vec::new(),false))}
    let mut q=db.prepare_cached("WITH RECURSIVE
      a AS MATERIALIZED (
        SELECT e.id,e.forward,e.reverse,e.from_node,e.to_node FROM line_member m
        JOIN edge e ON e.id=m.member_id JOIN entity t ON t.id=e.id
        WHERE m.line_id=?1 AND t.kind='rail' AND t.status='operating'
          AND t.class NOT IN ('unknown','yard','siding','spur','freight')),
      b AS MATERIALIZED (
        SELECT e.id,e.forward,e.reverse,e.from_node,e.to_node FROM line_member m
        JOIN edge e ON e.id=m.member_id JOIN entity t ON t.id=e.id
        WHERE m.line_id=?2 AND t.kind='rail' AND t.status='operating'
          AND t.class NOT IN ('unknown','yard','siding','spur','freight')),
      arriving AS (SELECT id,1 f,to_node node FROM a WHERE forward
        UNION ALL SELECT id,0,from_node FROM a WHERE reverse),
      departing AS (SELECT id,1 f,from_node node FROM b WHERE forward
        UNION ALL SELECT id,0,to_node FROM b WHERE reverse),
      walk(entry,exit,arr,dir,last,line,path,visited,meters,depth) AS (
        SELECT a.node,CASE WHEN x.from_node=a.node THEN x.to_node ELSE x.from_node END,
          a.id,a.f,x.id,m.line_id,json_array(json_array(x.id,x.from_node=a.node)),
          json_array(a.node,CASE WHEN x.from_node=a.node THEN x.to_node ELSE x.from_node END),x.meters,1
        FROM arriving a CROSS JOIN edge x ON (x.from_node=a.node AND x.forward OR x.to_node=a.node AND x.reverse)
        CROSS JOIN entity t ON t.id=x.id
        CROSS JOIN line_member m ON m.member_id=x.id
        CROSS JOIN entity l ON l.id=m.line_id
        WHERE a.id<>x.id AND x.meters<=600
          AND (?3 IS NULL OR a.node IN (SELECT value FROM json_each(?3)))
          AND t.kind='rail' AND t.status='operating' AND t.class NOT IN ('unknown','yard','siding','spur','freight')
          AND l.kind='line' AND l.class='railway' AND l.status NOT IN ('planned','construction','disused') AND l.name<>''
          AND m.line_id NOT IN (?1,?2)
          AND NOT EXISTS(SELECT 1 FROM line_member z WHERE z.member_id=x.id AND z.line_id IN (?1,?2))
        UNION
        SELECT w.entry,CASE WHEN x.from_node=w.exit THEN x.to_node ELSE x.from_node END,
          w.arr,w.dir,x.id,w.line,json_insert(w.path,'$[#]',json_array(x.id,x.from_node=w.exit)),
          json_insert(w.visited,'$[#]',CASE WHEN x.from_node=w.exit THEN x.to_node ELSE x.from_node END),
          w.meters+x.meters,w.depth+1
        FROM walk w CROSS JOIN edge x ON (x.from_node=w.exit AND x.forward OR x.to_node=w.exit AND x.reverse)
        CROSS JOIN entity t ON t.id=x.id
        WHERE w.depth<8 AND w.meters+x.meters<=600 AND x.id<>w.last
          AND t.kind='rail' AND t.status='operating' AND t.class NOT IN ('unknown','yard','siding','spur','freight')
          AND EXISTS(SELECT 1 FROM line_member m WHERE m.member_id=x.id AND m.line_id=w.line)
          AND NOT EXISTS(SELECT 1 FROM line_member m WHERE m.member_id=x.id AND m.line_id IN (?1,?2))
          AND NOT EXISTS(SELECT 1 FROM json_each(w.visited) v WHERE v.value=CASE WHEN x.from_node=w.exit THEN x.to_node ELSE x.from_node END)
        LIMIT 20001
      )
      SELECT DISTINCT w.entry,w.exit,w.arr,w.dir,b.id,b.f,w.line,l.name,w.path,w.meters,
         (SELECT count(*) FROM walk)>=20001
      FROM walk w JOIN departing b ON b.node=w.exit AND b.id<>w.last JOIN entity l ON l.id=w.line
      ORDER BY w.meters,w.entry,w.exit,w.line,w.path LIMIT 513")?;
    let mut rows=q.query(params![incoming,outgoing,restrict])?;
    let mut out=Vec::new();let mut seen=BTreeSet::new();let mut limited=false;let mut checked=0;
    while let Some(r)=rows.next()?{
        checked+=1;
        if checked>512{limited=true;break}
        limited|=r.get::<_,bool>(10)?;
        let entry:String=r.get(0)?;let exit:String=r.get(1)?;
        let a=(r.get::<_,String>(2)?,r.get::<_,bool>(3)?);
        let b=(r.get::<_,String>(4)?,r.get::<_,bool>(5)?);
        let line:String=r.get(6)?;let label:String=r.get(7)?;
        let path=serde_json::from_str::<Vec<(String,u8)>>(&r.get::<_,String>(8)?)?
            .into_iter().map(|(id,d)|(id,d==1)).collect::<Vec<_>>();
        let mut current=entry.clone();let mut prev=&a;let mut ok=true;
        for e in &path {
            let t=track(db,&e.0)?;
            let (from,to)=oriented(&t,e.1);
            if from!=current||!edge_allowed(&t,e.1,Mode::Strict)||!exact_join(db,net,prev,e,&current){
                ok=false;break
            }
            current=to.into();prev=e;
        }
        if !ok||current!=exit||!exact_join(db,net,prev,&b,&exit){continue}
        if !seen.insert((entry.clone(),exit.clone(),line.clone())){continue}
        if out.len()>=12{limited=true;break}
        let description=|node:&str,fallback:&str| -> Result<Value> {
            let owner=super::super::shared_corridor::node_place(db,node)?;
            let tags:Option<(String,String)>=db.query_row("SELECT n.source_ref,s.tags FROM node n
                JOIN source_object s ON s.ref=n.source_ref WHERE n.id=?",[node],|r|Ok((r.get(0)?,r.get(1)?))).optional()?;
            let (source,tag)=tags.unwrap_or_default();
            let raw=serde_json::from_str::<Value>(&tag).unwrap_or(Value::Null);
            let node_type=match raw["railway"].as_str(){Some("switch")=>"实体道岔",Some("signal")=>"实际线路分界",_=>"共享轨端"};
            let name=owner.as_ref().map(|p|p.1.as_str()).unwrap_or("");
            let hint=raw["name:zh"].as_str().or(raw["name"].as_str()).unwrap_or(fallback);
            Ok(json!({"id":node,"name":name,"point":point(db,node)?,
                "place_id":owner.as_ref().map(|p|&p.0),"location_pending":owner.is_none(),"location_hint":hint,"evidence":node_type,"source_ref":source,
                "reference":raw["ref"].as_str()}))
        };
        out.push(json!({"line":{"id":line,"name":label},"first":description(&entry,"接入端点")?,
            "second":description(&exit,"接出端点")?,"tracks":path,"incoming":a,"outgoing":b,"meters":r.get::<_,f64>(9)?}));
    }
    if checked==0 {
        // The bound can be reached before any destination is found. Avoid a
        // misleading exhaustive result in this fallback by treating empty as
        // "nothing evidenced in the searched window" in the presenting layer.
        return Ok((out,true))
    }
    Ok((out,limited))
}

// An explicit node can hold multiple port pairings. List it once and let
// the user choose; neither coordinates nor two line labels prove a junction.
#[cfg(test)]
fn transfer_points(db:&Connection,incoming:&str,outgoing:&str,group:Option<&Anchor>)->Result<Value>{
    transfer_points_scoped(db,incoming,outgoing,group,None)
}
fn transfer_points_scoped(db:&Connection,incoming:&str,outgoing:&str,group:Option<&Anchor>,owned:Option<&BTreeSet<String>>)->Result<Value>{
    identifier(incoming)?;identifier(outgoing)?;
    let restrict=match owned {Some(nodes)=>Some(nodes.clone()),None=>group.map(|a|anchor_nodes(db,a)).transpose()?};
    let restrict_json=restrict.as_ref().map(serde_json::to_string).transpose()?;
    let mut q=db.prepare_cached("WITH in_tracks AS MATERIALIZED (
      SELECT t.*,EXISTS(SELECT 1 FROM line_member x WHERE x.line_id=?2 AND x.member_id=t.id) also_out
      FROM line_member m JOIN edge t ON t.id=m.member_id JOIN entity e ON e.id=t.id
      WHERE m.line_id=?1 AND e.kind='rail' AND e.status='operating' AND e.class NOT IN ('unknown','yard','spur','siding','freight')),
      out_tracks AS MATERIALIZED (
      SELECT t.*,EXISTS(SELECT 1 FROM line_member x WHERE x.line_id=?1 AND x.member_id=t.id) also_in
      FROM line_member m JOIN edge t ON t.id=m.member_id JOIN entity e ON e.id=t.id
      WHERE m.line_id=?2 AND e.kind='rail' AND e.status='operating' AND e.class NOT IN ('unknown','yard','spur','siding','freight')),
      a AS (SELECT id,1 f,to_node n,also_out FROM in_tracks WHERE forward UNION ALL SELECT id,0,from_node,also_out FROM in_tracks WHERE reverse),
      b AS (SELECT id,1 f,from_node n,also_in FROM out_tracks WHERE forward UNION ALL SELECT id,0,to_node,also_in FROM out_tracks WHERE reverse)
      SELECT DISTINCT a.n,a.id,a.f,b.id,b.f FROM a JOIN b ON a.n=b.n AND a.id<>b.id
      WHERE (?1=?2 OR NOT(a.also_out AND b.also_in)) AND (?3 IS NULL OR a.n IN (SELECT value FROM json_each(?3)))
      ORDER BY a.n,a.id,b.id LIMIT 2001")?;
    let pairs=q.query_map(params![incoming,outgoing,restrict_json],|r|Ok((r.get::<_,String>(0)?,
        (r.get::<_,String>(1)?,r.get::<_,bool>(2)?),(r.get::<_,String>(3)?,r.get::<_,bool>(4)?))))?
        .collect::<rusqlite::Result<Vec<_>>>()?;
    let mut net=seam::Network::new(db);let mut options=BTreeMap::new();
    for (node,a,b) in &pairs{
        if !exact_join(db,&mut net,a,b,node){continue}
        if let Some(pt)=point(db,node)?{
            let entry=options.entry(node.clone()).or_insert_with(||json!({"id":node,"point":pt,"pairs":[]}));
            entry["pairs"].as_array_mut().unwrap().push(json!([a,b]));
        }
    }
    let limited=pairs.len()>2000||options.len()>48;
    let mut out=options.into_iter().take(48).map(|(node,mut item)| -> Result<Value>{
        let grouped=super::super::shared_corridor::node_place(db,&node)?;
        let named:Option<String>=db.query_row("SELECT coalesce(json_extract(s.tags,'$.name:zh'),json_extract(s.tags,'$.name'))
             FROM node n JOIN source_object s ON s.ref=n.source_ref WHERE n.id=?",[node],|r|r.get(0)).optional()?.flatten();
        item["name"]=json!(grouped.as_ref().map(|p|p.1.clone()).unwrap_or_default());
        item["location_pending"]=json!(grouped.is_none());
        item["location_hint"]=json!(named);
        item["place_id"]=json!(grouped.map(|p|p.0));
        Ok(item)
    }).collect::<Result<Vec<_>>>()?;
    let direct_count=out.len();
    let (crossovers,capped)=crossover_options(db,&mut net,incoming,outgoing,restrict_json.as_deref())?;
    let crossover_count=crossovers.len();
    out.extend(crossovers);
    let limited=limited||capped||out.len()>48;
    out.truncate(48);
    // Run the bounded third-line fallback only when no direct/short crossover
    // is established. Its results are never returned as direct options.
    let (intermediates,intermediate_limited)=if out.is_empty() {
        intermediate_lines(db,&mut net,incoming,outgoing,restrict_json.as_deref())?
    } else {(Vec::new(),false)};
    Ok(json!({"options":out,"limited":limited,"direct_count":direct_count,"crossover_count":crossover_count,
        "intermediates":intermediates,"intermediate_limited":intermediate_limited}))
}

fn compose_edges(db:&Connection,steps:&[ChannelStep])->Result<Vec<Edge>>{
    ensure!((2..=384).contains(&steps.len()),"通道需要 2–384 个端点");
    ensure!(steps.last().is_some_and(|s|s.line.is_none())&&steps[0].connector.is_empty()&&steps.last().unwrap().connector.is_empty(),
        "首末站不能是渡线中间接点，末行不可填写线路");
    let mut net=seam::Network::new(db);
    let mut path=Vec::new();
    let check_membership=db.prepare_cached("SELECT EXISTS(SELECT 1 FROM line_member WHERE member_id=?1 AND line_id IN (?2,?3))")?;
    let mut check_membership=check_membership;
    for (i,step) in steps.iter().enumerate(){
        identifier(&step.entry)?;identifier(&step.exit)?;
        let mut current=step.entry.clone();let mut meters=0.;let mut prev:Option<&Edge>=None;
        ensure!(step.connector.len()<=3,"渡线候选上限为 3 个连续轨段");
        for edge in &step.connector{
            identifier(&edge.0)?;
            let t=track(db,&edge.0)?;
            let (from,to)=oriented(&t,edge.1);
            ensure!(t.class=="crossover"&&edge_allowed(&t,edge.1,Mode::Strict)&&from==current
                &&prev.is_none_or(|a|exact_join(db,&mut net,a,edge,from)),
                "渡线与轨道方向或明确道岔接续不符");
            let a=steps.get(i.wrapping_sub(1)).and_then(|s|s.line.as_deref()).context("渡线缺来向线路")?;
            let b=step.line.as_deref().context("渡线缺去向线路")?;
            ensure!(!check_membership.query_row(params![edge.0,a,b],|r|r.get::<_,bool>(0))?,"渡线不能重复替代相邻线路轨道");
            meters+=t.meters;current=to.into();prev=Some(edge);
        }
        ensure!(current==step.exit&&meters<=600.,"渡线端口未接续或超过限定长度");
    }
    for (i,pair) in steps.windows(2).enumerate(){
        let a=&pair[0];let b=&pair[1];
        let line=a.line.as_ref().with_context(||format!("第 {} 行还没有线路",i+1))?;
        identifier(line)?;
        ensure!(a.exit!=b.entry,"第 {} 行的端点相同",i+1);
        let controls=vec![
            Control{node:a.exit.clone(),line:Some(line.clone()),via:None,label:None,offset:None},
            Control{node:b.entry.clone(),line:None,via:None,label:None,offset:None},
        ];
        let previous=path.last();
        let next=b.connector.first();
        let route=match solve(db,&controls,previous,next,Mode::Strict,None)?{
            Found::Path(p) if !p.is_empty()=>p,
            Found::Limited=>bail!("第 {} 行达到搜索上限，未判定无解",i+1),
            _=>bail!("第 {} 行未找到满足方向与相邻端口的连续径路",i+1),
        };
        path.extend(route);
        path.extend(b.connector.iter().cloned());
    }
    ensure!(path.iter().map(|e|&e.0).collect::<BTreeSet<_>>().len()==path.len(),
        "重复轨道或换向必须有独立的运行证据");
    Ok(path)
}
fn compose_channel(db:&Connection,scope:&str,name:String,steps:&[ChannelStep])->Result<Value>{
    let snapshot=scope.split_once(':').map_or(scope,|x|x.0);
    let path=compose_edges(db,steps)?;
    let mut corridor=Corridor{id:String::new(),version:0,name,snapshot_id:snapshot.into(),
        origin_node_id:String::new(),destination_node_id:String::new(),
        edge_refs:path.into_iter().enumerate().map(|(sequence,(edge_id,forward))|EdgeRef{
            edge_id,sequence,forward,start_distance_m:0.,end_distance_m:0.,
        }).collect(),
        verification_status:"automatic_reference".into(),resolution_mode:"manual".into(),
        source_id:"canonical-track-graph".into(),provenance:Provenance{
            source_kind:"user_defined".into(),source_url_or_reference:"有向两列通道（实际线路与渡线端口编排）".into(),
            source_timestamp:None,confidence:None,verified_by:None},
        warnings:vec!["仅为有向拓扑参考，需复核逐站时刻和乘降证据".into()],candidates:Vec::new(),intent:Vec::new()};
    corridors::preview(db,snapshot,&mut corridor)
}

fn edge_allowed(t:&Track,d:bool,mode:Mode)->bool {
    if t.kind!="rail" {return false}
    if mode!=Mode::Lifecycle && (t.status!="operating"||matches!(t.class.as_str(),"unknown"|"spur"|"yard"|"siding"|"freight")) {return false}
    mode!=Mode::Strict||usable(t,"rail",d).is_ok()
}

fn exact_join(db:&Connection,net:&mut seam::Network<'_>,a:&Edge,b:&Edge,node:&str)->bool{
    let aclip=(a.0.clone(),a.1,if a.1{0.}else{1.},if a.1{1.}else{0.});
    let bclip=(b.0.clone(),b.1,if b.1{0.}else{1.},if b.1{1.}else{0.});
    local_corridor::check_transfer(db,&a.0,&b.0,node).is_ok() && net.contact(&aclip,&bclip).is_ok()
}

fn solve(db:&Connection,controls:&[Control],previous:Option<&Edge>,next:Option<&Edge>,mode:Mode,banned:Option<&str>)->Result<Found>{
    let mut net=seam::Network::new(db);
    let start=(0,controls[0].node.clone(),previous.cloned());
    let mut queue=BinaryHeap::from([State{key:start.clone(),cost:0.}]);
    let mut best=HashMap::from([(start.clone(),0.)]);
    let mut parents:HashMap<Key,Key>=HashMap::new();
    let mut count=0;
    let mut capped=false;
    let mut local:HashMap<String,Track>=HashMap::new();
    let mut neighbors=db.prepare_cached("SELECT t.id,1 FROM edge t CROSS JOIN entity e ON e.id=t.id
        WHERE t.from_node=?1 AND e.kind='rail' AND (?2 IS NULL OR EXISTS(SELECT 1 FROM line_member m WHERE m.line_id=?2 AND m.member_id=t.id))
        UNION ALL SELECT t.id,0 FROM edge t CROSS JOIN entity e ON e.id=t.id
        WHERE t.to_node=?1 AND e.kind='rail' AND (?2 IS NULL OR EXISTS(SELECT 1 FROM line_member m WHERE m.line_id=?2 AND m.member_id=t.id))
        ORDER BY 1,2")?;
    while let Some(State{key,cost})=queue.pop() {
        if best.get(&key).is_some_and(|p|*p<cost){continue}
        let (i,node,incoming)=(&key.0,&key.1,&key.2);
        if *i+1==controls.len() {
            if next.is_some_and(|n|incoming.as_ref().is_none_or(|a|!exact_join(db,&mut net,a,n,node))){continue}
            let mut out=Vec::new();
            let mut step=key;
            while step!=start {
                out.push(step.2.clone().context("径路搜索状态缺少来向")?);
                step=parents.remove(&step).context("径路搜索回溯中断")?;
            }
            out.reverse();
            return Ok(Found::Path(out));
        }
        count+=1;
        if count>LIMIT{return Ok(Found::Limited)}
        let control=&controls[*i];
        let pinned=if &control.node==node {control.via.as_ref()}else{None};
        let target=&controls[*i+1].node;
        let mut rows=neighbors.query(params![node,control.line])?;
        while let Some(row)=rows.next()? {
            let id:String=row.get(0)?;
            let dir:bool=row.get(1)?;
            if banned==Some(id.as_str())||pinned.is_some_and(|p|p.0!=id||p.1!=dir) {continue}
            let t=if let Some(t)=local.get(&id){t.clone()}else {
                let Ok(t)=track(db,&id) else {continue};
                local.insert(id.clone(),t.clone());
                t
            };
            if !edge_allowed(&t,dir,mode){continue}
            let step=(id,dir);
            if incoming.as_ref().is_some_and(|a|!exact_join(db,&mut net,a,&step,node)){continue}
            let exit=oriented(&t,dir).1;
            let distance=cost+t.meters;
            if !distance.is_finite()||distance<=cost {continue}
            if distance>MAX_DISTANCE {capped=true;continue}
            let state=(if exit==target{*i+1}else{*i},exit.into(),Some(step));
            if best.get(&state).is_none_or(|c|distance<*c){
                let mut ancestor=&key;
                let mut looped=ancestor.1==exit;
                while !looped {
                    let Some(old)=parents.get(ancestor) else {break};
                    looped=old.1==exit;
                    ancestor=old;
                }
                if looped {continue}
                best.insert(state.clone(),distance);parents.insert(state.clone(),key.clone());queue.push(State{key:state,cost:distance});
            }
        }
    }
    Ok(if capped {Found::Limited}else{Found::Missing})
}

/// Adapt exact named groups/clip anchors to the same bounded core used for
/// surgical directed search. A missing group never falls back to proximity.
fn branch_choices(db:&Connection,from:&Anchor,to:Option<&Anchor>,line:Option<&str>,
    max_meters:u32,from_port:Option<&super::branch_search::Port>,
    to_port:Option<&super::branch_search::Port>)->Result<Value>{
    use super::branch_search as branch;
    ensure!(to.is_some()^line.is_some(),"选择终点或线路其中一项");
    ensure!((100..=60_000).contains(&max_meters),"搜索范围限 100 米到 60 公里");
    let start=if let Some(port)=from_port {
        branch::Anchor::Ports{ports:vec![port.clone()]}
    }else{
        branch::Anchor::Nodes{ids:anchor_nodes(db,from)?.into_iter().collect()}
    };
    let finish=if let Some(port)=to_port{
        ensure!(to.is_some(),"股道端点需配属终点");
        branch::Anchor::Ports{ports:vec![port.clone()]}
    }else if let Some(a)=to{
        branch::Anchor::Nodes{ids:anchor_nodes(db,a)?.into_iter().collect()}
    }else{
        branch::Anchor::Line{line_id:line.unwrap().into(),nearby_ports:Vec::new()}
    };
    if [&start,&finish].iter().any(|x|matches!(x,branch::Anchor::Nodes{ids} if ids.is_empty())) {
        return Ok(json!({"options":[],"reason":"anchor_has_no_exact_port","limited":false,"visited":0}))
    }
    let result=branch::search(db,&start,&finish,branch::Limits{
        max_meters:f64::from(max_meters),..Default::default()
    },&std::sync::atomic::AtomicBool::new(false))?;
    let mut names=HashMap::<String,Vec<Value>>::new();
    let mut options=Vec::new();
    for path in &result.candidates{
        let mut runs=Vec::<Vec<Value>>::new();
        for c in &path.clips {
            let row=match names.entry(c.0.clone()){
                std::collections::hash_map::Entry::Occupied(e)=>e.into_mut(),
                std::collections::hash_map::Entry::Vacant(e)=>e.insert(lines(db,&c.0)?),
            };
            if !row.is_empty()&&runs.last()!=Some(row){runs.push(row.clone());}
        }
        options.push(json!({"meters":path.meters,"tracks":path.clips,"line_runs":runs,"evidence":"directed_topology_only"}));
    }
    let limited=result.state_limit||result.length_limit||result.depth_limit||result.candidate_limit;
    Ok(json!({"options":options,"limited":limited,"visited":result.expanded,
        "state_limit":result.state_limit,"length_limit":result.length_limit,"depth_limit":result.depth_limit,
        "candidate_limit":result.candidate_limit,
        "reason":if !options.is_empty() {"branches"} else if limited {"search_limited"} else {"no_directed_branch"}}))
}

fn valid_controls(db:&Connection,controls:&[Control])->Result<()>{
    ensure!((2..=18).contains(&controls.len()),"请选择 2–18 个轨道端点");
    let mut seen=BTreeSet::new();
    for (i,port) in controls.iter().enumerate() {
        identifier(&port.node)?;
        ensure!(seen.insert(&port.node),"不支持重复端点；折返必须单独核实");
        ensure!(point(db,&port.node)?.is_some(),"端点不存在于当前图版本");
        if let Some(line)=&port.line {identifier(line)?;}
        if let Some((edge,_))=&port.via {identifier(edge)?;}
        if let Some(offset)=port.offset {
            ensure!(i>0&&i+1<controls.len()&&(0.<offset&&offset<1.)&&offset.is_finite(),
                "轨内定位点只允许在通道中间，且不得超出轨段");
            let (edge,forward)=port.via.as_ref().context("轨内定位点必须固定实际轨道及方向")?;
            let t=track(db,edge)?;
            ensure!(oriented(&t,*forward).0==port.node,"轨内定位点不在指定端口的出发轨道");
            ensure!(controls[i-1].line==port.line,"轨内定位点不是道岔，不得在这里切换线路");
        }

        ensure!(port.label.as_ref().is_none_or(|x|x.chars().count()<=120),"端点描述过长");
        ensure!(i+1<controls.len()||port.line.is_none()&&port.via.is_none(),"终点不能再指定出发线路");
    }
    Ok(())
}

fn stable_motion_path(db:&Connection,controls:&[Control],tracks:&[Edge])->Result<()> {
    valid_controls(db,controls)?;
    ensure!(!tracks.is_empty()&&tracks.len()<=1500,"请选择已预览的物理路径");
    let mut i=0;
    let mut cursor=controls[0].node.clone();
    let mut net=seam::Network::new(db);
    let mut prior=None;
    let mut exact_nodes=BTreeSet::from([cursor.clone()]);
    for edge in tracks {
        ensure!(i+1<controls.len(),"径路超过指定终点");
        let start=&controls[i];
        let track=track(db,&edge.0)?;
        ensure!(edge_allowed(&track,edge.1,Mode::Strict),"轨道方向或营业类别不允许");
        let (a,b)=oriented(&track,edge.1);
        ensure!(a==cursor,"轨道未使用同一物理节点衔接");
        if a==start.node && let Some(via)=&start.via {ensure!(via==edge,"指定的出发股道与候选不一致");}
        if let Some(line)=&start.line {
            ensure!(db.query_row("SELECT EXISTS(SELECT 1 FROM line_member WHERE line_id=? AND member_id=?)",params![line,edge.0],|r|r.get::<_,bool>(0))?,
                "候选没有沿用户选定的线路");
        }
        if let Some(old)=prior {ensure!(exact_join(db,&mut net,old,edge,a),"指定轨道间没有已证实的物理转接");}
        ensure!(exact_nodes.insert(b.into()),"候选重复经过物理节点");
        if b==controls[i+1].node {i+=1;} cursor=b.into();
        prior=Some(edge);
    }
    ensure!(i+1==controls.len(),"候选遗漏一个或多个控制端点");
    Ok(())
}

pub(crate) fn verify(db:&Connection,controls:&[Control],tracks:&[Edge])->Result<()>{
    stable_motion_path(db,controls,tracks)
}

fn nearby_track_context(db:&Connection,used:&BTreeSet<&str>,b:[f64;4])->Result<Vec<Value>>{
    if b[2]-b[0]>0.027||b[3]-b[1]>0.027 {return Ok(Vec::new())}
    if !db.query_row("SELECT EXISTS(SELECT 1 FROM sqlite_master WHERE name='spatial')",[],|r|r.get::<_,bool>(0))?{
        return Ok(Vec::new())
    }
    let pad=0.004;
    let mut sql=db.prepare_cached("SELECT DISTINCT e.id,g.wgs84_wkb FROM spatial s
        CROSS JOIN geometry g ON g.rowid=s.rowid JOIN entity e ON e.id=g.entity_id
        WHERE s.max_x>=? AND s.max_y>=? AND s.min_x<=? AND s.min_y<=?
          AND e.kind='rail' AND e.status='operating' LIMIT 220")?;
    let mut query=sql.query(params![b[0]-pad,b[1]-pad,b[2]+pad,b[3]+pad])?;
    let mut context=Vec::new();
    while let Some(r)=query.next()? {
        let id=r.get::<_,String>(0)?;
        if used.contains(id.as_str()){continue}
        let Ok(Geometry::LineString(shape))=Wkb(r.get::<_,Vec<u8>>(1)?).to_geo() else {continue};
        let coords:Vec<_>=shape.0.iter().map(|v|[v.x,v.y]).collect();
        if coords.len()>1 {context.push(json!({"type":"Feature","geometry":{"type":"LineString","coordinates":coords},
            "properties":{"role":"context","edge":id}}));}
    }
    Ok(context)
}

fn payload(db:&Connection,tracks:&[Edge],diagnostic:bool)->Result<Value>{
    let mut features=Vec::new();
    let mut bounds=[f64::INFINITY,f64::INFINITY,f64::NEG_INFINITY,f64::NEG_INFINITY];
    let mut conflicts=Vec::new();
    for (edge,f) in tracks {
        let t=track(db,edge)?;
        let info=track_info(db,edge)?;
        let dangerous=!edge_allowed(&t,*f,Mode::Strict);
        let coords:Vec<_>=if *f {t.shape}else{t.shape.into_iter().rev().collect()};
        for [x,y] in &coords {
            bounds[0]=bounds[0].min(*x);bounds[1]=bounds[1].min(*y);
            bounds[2]=bounds[2].max(*x);bounds[3]=bounds[3].max(*y);
        }
        let bearing=coords.windows(2).find_map(|p|{
            let (a,b)=(p[0],p[1]);
            let east=(b[0]-a[0])*a[1].to_radians().cos();
            let north=b[1]-a[1];
            (east.hypot(north)>1e-8).then(||east.atan2(north).to_degrees())
        });
        features.push(json!({"type":"Feature","geometry":{"type":"LineString","coordinates":coords},
            "properties":{"role":if dangerous{"conflict"}else if diagnostic{"alternative"}else{"departure"},"edge":edge,
                "forward":f}}));
        if let Some(heading)=bearing {features.push(json!({"type":"Feature","geometry":{"type":"Point","coordinates":coords[coords.len()/2]},
            "properties":{"role":"direction","heading":heading}}));}
        if dangerous {conflicts.push(json!({"track":info,"forward":f}));}
    }
    if bounds.iter().all(|x|x.is_finite()) {
        features.extend(nearby_track_context(db,&tracks.iter().map(|(id,_)|id.as_str()).collect(),bounds)?);
    }
    Ok(json!({"tracks":if diagnostic{None}else{Some(tracks)},"conflicts":conflicts,
        "geometry":{"type":"FeatureCollection","features":features}}))
}

// Ownership only broadens the pool of named physical nodes. All options
// still pass the independent directed-track, line and switch checks.
fn scoped_ports(db:&Connection,scope:&str,place:&Anchor,incoming:Option<&str>,outgoing:Option<&str>)->Result<Value>{
    if !place.group{return anchor_ports_scoped(db,place,incoming,outgoing,None)}
    let ownership=owned_endpoints(db,scope,&place.id)?;
    let mut nodes=anchor_nodes(db,place)?;
    let exact=ownership["exact"].as_array().unwrap();
    let automated=ownership["automated"].as_array().unwrap();
    for row in exact.iter().chain(automated) {
        if let Some(id)=row["id"].as_str(){nodes.insert(id.into());}
    }
    let mut result=anchor_ports_scoped(db,place,incoming,outgoing,Some(&nodes))?;
    if let Some(options)=result["options"].as_array_mut(){
        for option in options {
            if let Some(row)=exact.iter().find(|r|r["id"]==option["id"]){
                option["owner_evidence"]=row["evidence"].clone();
            }else if let Some(row)=automated.iter().find(|r|r["id"]==option["id"]){
                option["owner_evidence"]=json!("auto_nearby_line_office");
                option["owner_distance_m"]=row["distance_m"].clone();
                // Never erase a previously proven owner.
                if option["place_id"].is_null()||option["place_id"]==place.id {
                    option["place_id"]=json!(place.id);
                    option["name"]=ownership["name"].clone();
                    option["location_pending"]=json!(false);
                }
            }
        }
    }
    result["ownership"]=ownership;
    Ok(result)
}

fn label_automatic_owners(db:&Connection,scope:&str,result:&mut Value)->Result<()>{
    let Some(options)=result["options"].as_array_mut() else{return Ok(())};
    if !options.iter().any(|e|e["place_id"].is_null()){return Ok(())}
    let Some(owners)=ownership_connection(scope)? else{return Ok(())};
    if !owners.query_row("SELECT EXISTS(SELECT 1 FROM sqlite_schema WHERE type='table' AND name='auto_line_office_endpoint')",
        [],|r|r.get::<_,bool>(0))? {return Ok(())}
    let mut query=owners.prepare("SELECT min(place_id),min(distance_m) FROM auto_line_office_endpoint WHERE node_id=? HAVING count(*)=1")?;
    for option in options.iter_mut().filter(|e|e["place_id"].is_null()){
        let Some(node)=option["id"].as_str() else{continue};
        let matched:Option<(String,f64)>=query.query_row([node],|r|Ok((r.get(0)?,r.get(1)?))).optional()?;
        let Some((owner,meters))=matched else{continue};
        let label:Option<String>=db.query_row("SELECT name FROM entity WHERE id=?",[&owner],|r|r.get(0)).optional()?;
        if let Some(label)=label.filter(|s|!s.is_empty()){
            option["place_id"]=json!(owner);
            option["name"]=json!(label);
            option["location_pending"]=json!(false);
            option["owner_evidence"]=json!("auto_nearby_line_office");
            option["owner_distance_m"]=json!(meters);
        }
    }
    Ok(())
}

pub(crate) fn execute(db:&Connection,scope:&str,q:Query)->Result<Value>{
    match q {
        Query::Track{id}=>track_info(db,&id),
        Query::JunctionTrace{clips}=>junction_trace(db,&clips),
        Query::VerifySignedClips{clips}=>verify_signed_clips(db,&clips),
        Query::TraceGeometry{clips}=>trace_geometry(db,&clips),
        Query::SearchNodes{name}=>node_search(db,&name),
        Query::SearchPlaces{name}=>search_places(db,&name),
        Query::ComposeChannel{name,steps}=>compose_channel(db,scope,name,&steps),
        Query::AnchorPorts{place,incoming,outgoing}=>{
            scoped_ports(db,scope,&place,incoming.as_deref(),outgoing.as_deref())
        },
        Query::AnchorLines{from,to,name}=>anchor_lines(db,from.as_ref(),to.as_ref(),name.as_deref()),
        Query::DraftLineChoices{from,to,name,line_id,edge_id}=>draft_line_choices(db,from.as_ref(),to.as_ref(),name.as_deref(),line_id.as_deref(),edge_id.as_deref()),
        Query::LinePlaces{line,from,name}=>line_places(db,&line,from.as_deref(),name.as_deref()),
        Query::TransferPoints{incoming,outgoing,group}=>match group{
            Some(place)=>scoped_ports(db,scope,&place,Some(&incoming),Some(&outgoing)),
            None=>{
                let mut result=transfer_points_scoped(db,&incoming,&outgoing,None,None)?;
                label_automatic_owners(db,scope,&mut result)?;
                Ok(result)
            }
        },
        Query::BranchChoices{from,to,line,max_meters,from_port,to_port}=>
            branch_choices(db,&from,to.as_ref(),line.as_deref(),max_meters,from_port.as_ref(),to_port.as_ref()),
        Query::PlacePorts{id,departure,line}=>place_ports(db,&id,departure,line.as_deref()),
        Query::OwnedEndpoints{place_id}=>owned_endpoints(db,scope,&place_id),
        Query::Preview{controls,previous,next}=>{
            valid_controls(db,&controls)?;
            let from=&controls[0].node;
            let to=&controls.last().unwrap().node;
            if let Some((id,f))=&previous {let t=track(db,id)?;ensure!(edge_allowed(&t,*f,Mode::Strict)&&oriented(&t,*f).1==from,"来向端口与起点不一致");}
            if let Some((id,f))=&next {let t=track(db,id)?;ensure!(edge_allowed(&t,*f,Mode::Strict)&&oriented(&t,*f).0==to,"出向端口与终点不一致");}
            let exact=solve(db,&controls,previous.as_ref(),next.as_ref(),Mode::Strict,None)?;
            if let Found::Path(first)=exact {
                stable_motion_path(db,&controls,&first)?;
                let mut variants=vec![payload(db,&first,false)?];
                let mut seen=BTreeSet::from([first.clone()]);
                let mut limited=false;
                for (edge,_) in first.iter().take(8) {
                    match solve(db,&controls,previous.as_ref(),next.as_ref(),Mode::Strict,Some(edge))? {
                        Found::Path(alt) if seen.insert(alt.clone()) => {
                            if stable_motion_path(db,&controls,&alt).is_ok(){variants.push(payload(db,&alt,false)?);}
                        }
                        Found::Limited=>limited=true,
                        _=>{}
                    }
                    if variants.len()>=3 {break}
                }
                return Ok(json!({"scope":scope,"physical":"connected","direction":"matched","use_evidence":"unverified",
                    "whole":"not_checked","alternative_search_limited":limited||first.len()>8,"variants":variants}));
            }
            if matches!(exact,Found::Limited) {return Ok(json!({"scope":scope,"physical":"unknown","direction":"search_limit","use_evidence":"unverified","whole":"not_checked","variants":[]}));}
            for (mode,why) in [(Mode::Direction,"direction_conflict"),(Mode::Lifecycle,"classification_conflict")] {
                match solve(db,&controls,previous.as_ref(),next.as_ref(),mode,None)? {
                    Found::Path(path)=>return Ok(json!({"scope":scope,"physical":"connected","direction":why,"use_evidence":"unverified",
                        "whole":"not_checked","variants":[],"diagnostic":payload(db,&path,true)?})),
                    Found::Limited=>return Ok(json!({"scope":scope,"physical":"unknown","direction":"search_limit","use_evidence":"unverified","whole":"not_checked","variants":[]})),
                    Found::Missing=>{}
                }
            }
            Ok(json!({"scope":scope,"physical":"no_shared_path","direction":"unknown","use_evidence":"unverified","whole":"not_checked","variants":[]}))
        }
    }
}



#[cfg(test)]
mod tests {
    use super::*;

    fn id(i:usize)->String {format!("11110000-0000-0000-0000-{i:012}")}
    fn geometry(a:[f64;2],b:[f64;2])->Vec<u8>{
        let mut w=vec![1,2,0,0,0,2,0,0,0];
        for n in a.into_iter().chain(b){w.extend(n.to_le_bytes());}
        w
    }
    fn fixture()->Result<Connection>{
        let d=Connection::open_in_memory()?;
        d.execute_batch("CREATE TABLE node(id,longitude,latitude,network,source_ref);
            CREATE TABLE edge(id,from_node,to_node,forward,reverse,meters);
            CREATE TABLE entity(id,name,source_ref,kind,status,class);
            CREATE TABLE geometry(entity_id,wgs84_wkb);
            CREATE TABLE source_object(ref,tags);
            CREATE TABLE line_member(line_id,member_id)")?;
        let pts=[[121.,31.],[121.001,31.],[121.002,31.],[121.003,31.], [121.001,31.],[121.002,31.0001]];
        for (i,[x,y]) in pts.iter().copied().enumerate() {
            let src=format!("n{i}");
            d.execute("INSERT INTO source_object VALUES(?,?)",params![src,if i==1{r#"{"railway":"switch","name":"线路所"}"#}else{"{}"}])?;
            d.execute("INSERT INTO node VALUES(?1,?2,?3,'rail',?4)",params![id(i),x,y,src])?;
        }
        for (j,a,b,direction,speed) in [(10,0,1,true,"ordinary"),(11,1,2,false,"ordinary"),(12,2,3,true,"ordinary"),(13,4,5,true,"ordinary")] {
            let src=format!("w{j}");
            d.execute("INSERT INTO source_object VALUES(?,?)",params![src,if direction{"{}"}else{r#"{"oneway":"yes"}"#}])?;
            d.execute("INSERT INTO edge VALUES(?1,?2,?3,?4,?5,100)",params![id(j),id(a),id(b),direction,!direction])?;
            d.execute("INSERT INTO entity VALUES(?1,?2,?3,'rail','operating',?4)",params![id(j),format!("track {j}"),src,speed])?;
            d.execute("INSERT INTO geometry VALUES(?,?)",params![id(j),geometry(pts[a],pts[b])])?;
        }
        for (line,edge) in [(60,10),(61,11),(61,12),(61,13)] {
            d.execute("INSERT INTO line_member VALUES(?,?)",params![id(line),id(edge)])?;
        }
        Ok(d)
    }
    fn c(i:usize,line:Option<usize>)->Control {Control {node:id(i),line:line.map(id),via:None,label:None,offset:None}}
    fn preview(d:&Connection,controls:Vec<Control>)->Result<Value>{
        execute(d,"snapshot:digest",Query::Preview{controls,previous:None,next:None})
    }

    #[test]
    fn saved_fractional_clips_still_reject_wrong_direction() -> Result<()> {
        let d=fixture()?;
        let good=verify_signed_clips(&d,&[(id(10),true,0.25,0.75)])?;
        assert_eq!(good["ok"],true);
        let wrong=verify_signed_clips(&d,&[(id(10),false,0.75,0.25)])?;
        assert_eq!(wrong["ok"],false);
        assert_eq!(wrong["issues"][0]["index"],0);
        Ok(())
    }

    #[test]
    fn two_column_choices_require_same_node_and_legal_direction() -> Result<()> {
        let d=fixture()?;
        for (i,name) in [(60,"A"),(61,"B")] {
            d.execute("INSERT INTO entity VALUES(?1,?2,'','line','unknown','railway')",params![id(i),name])?;
        }
        assert_eq!(transfer_points(&d,&id(60),&id(61),None)?["options"],json!([]));
        d.execute("UPDATE edge SET forward=1 WHERE id=?",[id(11)])?;
        let points=transfer_points(&d,&id(60),&id(61),None)?;
        assert_eq!(points["options"].as_array().unwrap().len(),1);
        assert_eq!(points["options"][0]["id"],id(1));
        let a=Anchor{id:id(1),group:false}; let b=Anchor{id:id(3),group:false};
        assert_eq!(anchor_lines(&d,Some(&a),Some(&b),None)?["options"][0]["id"],id(61));
        let coincident=Anchor{id:id(4),group:false};
        assert_eq!(anchor_lines(&d,Some(&coincident),Some(&b),None)?["options"],json!([]));
        d.execute("UPDATE source_object SET tags=? WHERE ref='n1'",[r#"{"railway":"railway_crossing"}"#])?;
        assert_eq!(transfer_points(&d,&id(60),&id(61),None)?["options"],json!([]));
        Ok(())
    }

    #[test]
    fn draft_line_choices_keep_real_departures_when_destination_requires_other_lines()->Result<()> {
        let d=fixture()?;
        for (i,name,kind) in [(60,"广深线","railway"),(61,"广深港高速线","railway"),(62,"地铁18号线","metro")] {
            d.execute("INSERT INTO entity VALUES(?1,?2,'','line','unknown',?3)",params![id(i),name,kind])?;
        }
        d.execute("INSERT INTO line_member VALUES(?,?)",params![id(62),id(10)])?;
        let a=Anchor{id:id(0),group:false};let z=Anchor{id:id(3),group:false};
        assert!(anchor_lines(&d,Some(&a),Some(&z),None)?["options"].as_array().unwrap().is_empty());
        let d0=draft_line_choices(&d,Some(&a),Some(&z),Some("广深"),None,None)?;
        assert_eq!(d0["options"],json!([{"id":id(60),"name":"广深线","evidence":"departing"},
            {"id":id(61),"name":"广深港高速线","evidence":"catalog"}]));
        let pick=draft_line_choices(&d,Some(&a),Some(&z),None,None,Some(&id(10)))?;
        assert_eq!(pick["options"],json!([d0["options"][0].clone()]));
        let catalog=draft_line_choices(&d,Some(&a),Some(&z),Some("广深港"),None,None)?;
        assert_eq!(catalog["options"][0]["evidence"],"catalog");
        let narrow=draft_line_choices(&d,Some(&a),Some(&Anchor{id:id(1),group:false}),None,None,None)?;
        assert_eq!(narrow["options"][0]["evidence"],"connected");
        Ok(())
    }

    #[test]
    fn real_guangzhou_east_line_choices_if_map_supplied()->Result<()>{
        let Some(path)=std::env::var_os("RAILSCOPE_TEST_CANONICAL") else{return Ok(())};
        let d=Connection::open_with_flags(path,rusqlite::OpenFlags::SQLITE_OPEN_READ_ONLY)?;
        let a=Anchor{id:"946e5bd7-116b-58a9-8890-ddb6ec71159f".into(),group:true};
        let z=Anchor{id:"d3416d25-4d9b-5a3c-a3b8-208c6b1986a2".into(),group:true};
        assert!(anchor_nodes(&d,&a)?.is_empty());
        assert!(anchor_lines(&d,Some(&a),Some(&z),Some("广深"))?["options"].as_array().unwrap().is_empty());
        let q=draft_line_choices(&d,Some(&a),Some(&z),Some("广深"),None,None)?;
        assert!(q["options"].as_array().unwrap().iter().any(|v|v["name"]=="广深线"&&v["evidence"]=="nearby"),"{q}");
        let line=q["options"].as_array().unwrap().iter().find(|v|v["name"]=="广深线").unwrap()["id"].as_str().unwrap();
        let ports=anchor_ports(&d,&a,None,Some(line))?;
        assert!(ports["options"].as_array().unwrap().iter().any(|v|v["nearby"]==true),"{ports}");
        assert!(anchor_nodes(&d,&a)?.is_empty(),"reference points must not create verified station ownership");
        let stops=line_places(&d,line,Some(&a.id),None)?;
        let opts=stops["options"].as_array().unwrap();
        let index=|name:&str|opts.iter().position(|v|v["name"]==name).unwrap();
        assert!(index("广州新塘")<index("常平"),"{stops}");
        assert!(!opts.iter().any(|v|v["id"]==a.id||v["name"]=="香港西九龙"));
        let cp=line_places(&d,line,Some(&a.id),Some("常平"))?;
        assert_eq!(cp["options"][0]["id"],"4d571058-c8e1-500b-8737-555242087a39");
        for (a,z) in [
            ("1a3884cc-9fc3-5c27-979b-46e1aec28c9b","4d571058-c8e1-500b-8737-555242087a39"),
            ("4d571058-c8e1-500b-8737-555242087a39","2fe2b62f-07e7-5080-942a-9d422318a77b"),
        ]{
            let a=Anchor{id:a.into(),group:true};let z=Anchor{id:z.into(),group:true};
            let q=draft_line_choices(&d,Some(&a),Some(&z),None,None,None)?;
            assert!(q["options"].as_array().unwrap().iter().any(|v|v["name"]=="广深线"),"{q}");
        }
        Ok(())
    }

    #[test]
    fn named_station_group_unions_real_members_and_ignores_nearby_nodes() -> Result<()> {
        let d=fixture()?;
        for (i,name) in [(60,"A"),(61,"B")] {
            d.execute("INSERT INTO entity VALUES(?1,?2,'','line','unknown','railway')",params![id(i),name])?;
        }
        d.execute_batch(r#"CREATE TABLE source_relation_member(relation_ref,member_ref,role);
          INSERT INTO source_object VALUES ('area','{"public_transport":"stop_area"}');
          INSERT INTO source_relation_member VALUES ('area','main-station','station'),('area','n0','stop'),('area','n4','stop');"#)?;
        d.execute("INSERT INTO entity VALUES(?1,'Group','main-station','station','operating','rail_station')",[id(70)])?;
        let a=Anchor{id:id(70),group:true};
        assert_eq!(anchor_nodes(&d,&a)?,BTreeSet::from([id(0),id(4)]));
        assert_eq!(super::super::super::shared_corridor::node_place(&d,&id(4))?,Some((id(70),"Group".into())));
        assert!(super::super::super::shared_corridor::node_place(&d,&id(1))?.is_none());
        let all=anchor_lines(&d,Some(&a),None,None)?;
        assert_eq!(all["options"].as_array().unwrap().len(),2);
        let z=Anchor{id:id(5),group:false};
        let line=anchor_lines(&d,Some(&a),Some(&z),None)?;
        assert_eq!(line["options"].as_array().unwrap().len(),1);
        assert_eq!(line["options"][0]["id"],id(61));
        Ok(())
    }

    #[test]
    fn two_column_crossover_keeps_both_real_ends_and_composes_the_path()->Result<()> {
        let d=fixture()?;
        d.execute("UPDATE entity SET class='crossover' WHERE id=?",[id(11)])?;
        d.execute("UPDATE edge SET forward=1,reverse=0 WHERE id=?",[id(11)])?;
        d.execute("DELETE FROM line_member WHERE member_id=?",[id(11)])?;
        let result=transfer_points(&d,&id(60),&id(61),None)?;
        assert_eq!(result["direct_count"],0);
        let x=&result["options"][0];
        assert_eq!(x["entry"],id(1));
        assert_eq!(x["id"],id(2));
        assert_eq!(x["connector"],json!([[id(11),true]]));
        let mut steps=vec![
            ChannelStep{entry:id(0),exit:id(0),line:Some(id(60)),connector:vec![]},
            ChannelStep{entry:id(1),exit:id(2),line:Some(id(61)),connector:vec![(id(11),true)]},
            ChannelStep{entry:id(3),exit:id(3),line:None,connector:vec![]},
        ];
        assert_eq!(compose_edges(&d,&steps)?,vec![(id(10),true),(id(11),true),(id(12),true)]);
        steps[1].connector[0].1=false;
        assert!(compose_edges(&d,&steps).is_err());
        d.execute("UPDATE entity SET class='yard' WHERE id=?",[id(11)])?;
        assert_eq!(transfer_points(&d,&id(60),&id(61),None)?["options"],json!([]));
        Ok(())
    }

    #[test]
    fn intermediate_named_track_is_an_explicit_row_not_a_virtual_crossover()->Result<()> {
        let d=fixture()?;
        d.execute("INSERT INTO entity VALUES(?1,'中间营业线','','line','operating','railway')",[id(62)])?;
        d.execute("UPDATE edge SET forward=1,reverse=0 WHERE id=?",[id(11)])?;
        d.execute("DELETE FROM line_member WHERE member_id=?",[id(11)])?;
        d.execute("INSERT INTO line_member VALUES(?1,?2)",params![id(62),id(11)])?;
        let result=transfer_points(&d,&id(60),&id(61),None)?;
        assert_eq!(result["options"],json!([]));
        let x=&result["intermediates"][0];
        assert_eq!(x["line"]["id"],id(62));
        assert_eq!(x["first"]["id"],id(1));
        assert_eq!(x["second"]["id"],id(2));
        assert_eq!(x["tracks"],json!([[id(11),true]]));
        let rows=[
            ChannelStep{entry:id(0),exit:id(0),line:Some(id(60)),connector:vec![]},
            ChannelStep{entry:id(1),exit:id(1),line:Some(id(62)),connector:vec![]},
            ChannelStep{entry:id(2),exit:id(2),line:Some(id(61)),connector:vec![]},
            ChannelStep{entry:id(3),exit:id(3),line:None,connector:vec![]},
        ];
        assert_eq!(compose_edges(&d,&rows)?,vec![(id(10),true),(id(11),true),(id(12),true)]);
        d.execute("UPDATE source_object SET tags=? WHERE ref='n1'",[r#"{"railway":"railway_crossing"}"#])?;
        assert_eq!(transfer_points(&d,&id(60),&id(61),None)?["intermediates"],json!([]));
        Ok(())
    }

    #[test]
    #[ignore = "requires the read-only national map"]
    fn live_beijing_west_station_choice_lists_other_fields_not_only_xichang()->Result<()> {
        let db=Connection::open_with_flags(std::env::var("RS_PORT_TEST_CANONICAL")?,rusqlite::OpenFlags::SQLITE_OPEN_READ_ONLY)?;
        let id=db.query_row("SELECT id FROM entity WHERE kind='station' AND class='rail_station' AND name='北京西'",[],|r|r.get(0))?;
        let q=draft_line_choices(&db,Some(&Anchor{id,group:true}),None,None,None,None)?;
        let options=q["options"].as_array().unwrap();
        for name in ["北京直通线","京广高速京西联络线","京雄城际线"] {
            assert!(options.iter().any(|x| x["name"]==name),"{name}: {options:?}");
        }
        eprintln!("{}",q);
        Ok(())
    }

    #[test]
    #[ignore = "requires the read-only national map"]
    fn live_ating_north_junction_does_not_collapse_to_anting_north_station()->Result<()> {
        let db=Connection::open_with_flags(std::env::var("RS_PORT_TEST_CANONICAL")?,rusqlite::OpenFlags::SQLITE_OPEN_READ_ONLY)?;
        let id=db.query_row("SELECT id FROM entity WHERE kind='facility' AND name='安亭北线路所' AND
            class IN ('junction','crossover','spur_junction','signal_box')",[],|r|r.get(0))?;
        let passenger:String=db.query_row("SELECT id FROM entity WHERE kind='station' AND class='rail_station' AND name='安亭北'",[],|r|r.get(0))?;
        let a=Anchor{id,group:true};
        assert_ne!(a.id,passenger);
        let q=draft_line_choices(&db,Some(&a),None,None,None,None)?;
        let options=q["options"].as_array().unwrap();
        assert!(options.iter().any(|x|x["name"].as_str().is_some_and(|v|v.contains("沪宁"))),"{options:?}");
        Ok(())
    }

    #[test]
    #[ignore = "requires the read-only national map"]
    fn live_beijing_connecting_line_reaches_the_tunnel_via_jinghu()->Result<()> {
        let db=Connection::open_with_flags(std::env::var("RS_PORT_TEST_CANONICAL")?,rusqlite::OpenFlags::SQLITE_OPEN_READ_ONLY)?;
        let line=|name:&str| -> Result<String>{
            Ok(db.query_row("SELECT id FROM entity WHERE kind='line' AND name=?",[name],|r|r.get(0))?)
        };
        let result=transfer_points(&db,&line("北京联络线")?,&line("北京直通线")?,None)?;
        let transfers=result["intermediates"].as_array().context("missing intermediate results")?;
        let x=transfers.iter().find(|r|r["line"]["name"]=="京沪线").context("北京站出站缺少可验证京沪线接续")?;
        assert_ne!(x["first"]["id"],x["second"]["id"]);
        assert!(x["tracks"].as_array().is_some_and(|v|!v.is_empty()));
        eprintln!("{}",x);
        Ok(())
    }

    #[test]
    fn scoped_branch_search_discovers_paths_with_partial_constraints() -> Result<()> {
        let d=fixture()?;
        for (i,name) in [(60,"A"),(61,"B")] {
            d.execute("INSERT INTO entity VALUES(?1,?2,'','line','operating','railway')",params![id(i),name])?;
        }
        let start=Anchor{id:id(0),group:false};let end=Anchor{id:id(3),group:false};
        d.execute("UPDATE edge SET forward=1 WHERE id=?",[id(11)])?;
        let path=json!([[id(10),true,0.0,1.0],[id(11),true,0.0,1.0],[id(12),true,0.0,1.0]]);
        let q=branch_choices(&d,&start,Some(&end),None,1000,None,None)?;
        assert_eq!(q["options"][0]["tracks"],path);
        let r=branch_choices(&d,&start,None,Some(&id(61)),1000,None,None)?;
        assert_eq!(r["options"][0]["tracks"],json!([[id(10),true,0.0,1.0],[id(11),true,0.0,1.0]]));
        d.execute("UPDATE source_object SET tags=? WHERE ref='n1'",[r#"{"railway":"railway_crossing"}"#])?;
        assert_eq!(branch_choices(&d,&start,Some(&end),None,1000,None,None)?["options"],json!([]));
        assert!(branch_choices(&d,&start,None,None,1000,None,None).is_err());
        assert!(branch_choices(&d,&start,Some(&end),None,60_001,None,None).is_err());
        Ok(())
    }

    #[test]
    fn named_junction_in_two_lines_does_not_change_train_stops() -> Result<()> {
        let d=fixture()?;
        let nodes=execute(&d,"s",Query::SearchNodes{name:"线路所".into()})?;
        assert_eq!(nodes[0]["id"],id(1));
        d.execute("UPDATE edge SET forward=1 WHERE id=?",[id(11)])?;
        let controls=vec![c(0,Some(60)),c(1,Some(61)),c(3,None)];
        let result=preview(&d,controls.clone())?;
        assert_eq!(result["scope"],"snapshot:digest");
        assert_eq!(result["direction"],"matched");
        let tracks:Vec<Edge>=serde_json::from_value(result["variants"][0]["tracks"].clone())?;
        assert_eq!(tracks,vec![(id(10),true),(id(11),true),(id(12),true)]);
        verify(&d,&controls,&tracks)?;
        assert!(verify(&d,&[c(0,Some(60)),c(3,None)],&tracks).is_err());
        assert_eq!(result["use_evidence"],"unverified");
        assert_eq!(result["whole"],"not_checked");
        Ok(())
    }

    #[test]
    fn directed_conflict_reports_source_and_forbids_saving_candidate() -> Result<()> {
        let d=fixture()?;
        let controls=vec![c(0,Some(60)),c(1,Some(61)),c(3,None)];
        let result=preview(&d,controls.clone())?;
        assert_eq!(result["physical"],"connected");
        assert_eq!(result["direction"],"direction_conflict");
        assert_eq!(result["diagnostic"]["conflicts"][0]["track"]["source"],"w11");
        assert_eq!(result["diagnostic"]["conflicts"][0]["track"]["tags"]["oneway"],"yes");
        assert!(result["diagnostic"]["tracks"].is_null());
        assert_eq!(result["variants"],json!([]));
        assert!(verify(&d,&controls,&[(id(10),true),(id(11),true),(id(12),true)]).is_err());
        Ok(())
    }

    #[test]
    fn equal_coordinates_do_not_connect_distinct_nodes() -> Result<()> {
        let d=fixture()?;
        let result=preview(&d,vec![c(0,None),c(5,None)])?;
        assert_eq!(result["physical"],"no_shared_path");
        assert_eq!(result["variants"],json!([]));
        Ok(())
    }

    #[test]
    fn reject_both_diamond_transfer_and_unproved_yard_for_publication() -> Result<()> {
        let d=fixture()?;
        let controls=vec![c(0,None),c(3,None)];
        d.execute("UPDATE edge SET forward=1 WHERE id=?",[id(11)])?;
        d.execute("UPDATE entity SET class='yard' WHERE id=?",[id(11)])?;
        let result=preview(&d,controls.clone())?;
        assert_eq!(result["direction"],"classification_conflict");
        assert!(result["diagnostic"]["tracks"].is_null());
        d.execute("UPDATE source_object SET tags=? WHERE ref='n1'",[r#"{"railway":"railway_crossing"}"#])?;
        assert_eq!(preview(&d,controls)?["physical"],"no_shared_path");
        Ok(())
    }

    #[test]
    #[ignore = "requires the read-only national map"]
    fn live_c101_crossover_choices_are_distinct_real_directed_ports()->Result<()> {
        let db=Connection::open_with_flags(std::env::var("RS_PORT_TEST_CANONICAL")?,rusqlite::OpenFlags::SQLITE_OPEN_READ_ONLY)?;
        let line=|name:&str| -> Result<String>{
            Ok(db.query_row("SELECT id FROM entity WHERE kind='line' AND name=?",[name],|r|r.get(0))?)
        };
        let a=line("绥佳线")?;let b=line("哈佳线")?;
        let search=anchor_lines(&db,None,None,Some("绥佳"))?;
        assert!(search["options"].as_array().unwrap().iter().any(|r|r["id"]==a));
        for (before,after) in [(&a,&b),(&b,&a)] {
            let time=std::time::Instant::now();
            let val=transfer_points(&db,before,after,None)?;
            assert_eq!(val["direct_count"],0);
            let x=val["options"].as_array().unwrap().iter().find(|r|r["connector"].as_array().unwrap().iter()
                .any(|v|v[0]=="25d46bf7-5eaa-5143-b590-df9b98b714c5")).context("缺少 91 m 佳木斯实体渡线")?;
            assert_ne!(x["entry"],x["id"]);
            assert!(x["place_id"].is_null());
            eprintln!("佳木斯候选 {} 条，查询 {} ms",val["crossover_count"],time.elapsed().as_millis());
        }
        Ok(())
    }

    #[test]
    #[ignore = "requires the read-only national map test snapshot"]
    fn live_hongqiao_direction_counterfactual_is_never_publishable()->Result<()> {
        let path=std::env::var("RS_PORT_TEST_CANONICAL")?;
        let db=Connection::open_with_flags(path,rusqlite::OpenFlags::SQLITE_OPEN_READ_ONLY)?;
        let anchor=|source:&str| -> Result<String> {
            Ok(db.query_row("SELECT id FROM node WHERE source_ref=? AND network='rail'",[source],|r|r.get(0))?)
        };
        let a=anchor("osm:node:1944212447")?;
        let z=anchor("osm:node:3488419734")?;
        let close=anchor("osm:node:3488419732")?;
        let edge:String=db.query_row("SELECT t.id FROM edge t JOIN entity e ON e.id=t.id WHERE e.source_ref='osm:way:1160950973' AND t.to_node=?",
            [&a],|r|r.get(0))?;
        let r=preview(&db,vec![Control{node:a,line:None,via:Some((edge,false)),label:Some("虹桥北咽喉".into()),offset:None},
            Control{node:close,line:None,via:None,label:Some("渡线接入端".into()),offset:None},
            Control{node:z,line:None,via:None,label:Some("虹安端口".into()),offset:None}])?;
        eprintln!("{}",json!({"physical":r["physical"],"direction":r["direction"],"sources":r["diagnostic"]["conflicts"].as_array().map(|c|
            c.iter().map(|x|x["track"]["source"].clone()).collect::<Vec<_>>())}));
        assert_eq!(r["direction"],"direction_conflict");
        let conflicts=r["diagnostic"]["conflicts"].as_array().context("no direction evidence")?;
        let ways=conflicts.iter().filter_map(|x|x["track"]["source"].as_str()).collect::<BTreeSet<_>>();
        assert_eq!(ways,BTreeSet::from(["osm:way:1160950973","osm:way:406263721"]));
        assert!(r["diagnostic"]["tracks"].is_null());
        assert_eq!(r["variants"],json!([]));
        Ok(())
    }
}
