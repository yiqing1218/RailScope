//! Shared physical rail corridors are independent of train-day schedules.
use anyhow::{Context,Result,ensure};
use rusqlite::{Connection,OptionalExtension,params};
use serde_json::{Value,json};
use sha2::{Digest,Sha256};
use std::collections::{BTreeMap,BTreeSet,HashMap};

type Clip=(String,bool,f64,f64);
#[derive(Clone,Debug,Default)]
struct Track {
    from:String,to:String,forward:bool,reverse:bool,active:bool,meters:f64,
    lines:BTreeMap<String,String>,
}

fn normalize(p:&[Clip])->Vec<Clip>{
    let mut out:Vec<Clip>=Vec::new();
    for x in p.iter().filter(|v| (v.2-v.3).abs()>1e-8){
        if let Some(prev)=out.last_mut().filter(|r|r.0==x.0&&r.1==x.1&&(r.3-x.2).abs()<1e-8){
            prev.3=x.3;
        }else{out.push(x.clone());}
    }
    out
}

fn read_tracks(g:&Connection,path:&[Clip])->Result<HashMap<String,Track>> {
    let ids=serde_json::to_string(&path.iter().map(|x|x.0.as_str()).collect::<BTreeSet<_>>())?;
    let mut stmt=g.prepare_cached(
        "SELECT t.id,t.from_node,t.to_node,t.forward,t.reverse,
         e.kind='rail' AND e.status='operating' AND e.class NOT IN ('unknown','yard','spur','freight'),
         l.id,l.name,t.meters
         FROM json_each(?1) j JOIN edge t ON t.id=j.value JOIN entity e ON e.id=t.id
         LEFT JOIN line_member m ON m.member_id=t.id
         LEFT JOIN entity l ON l.id=m.line_id AND l.kind='line' AND l.class='railway' AND l.status NOT IN ('construction','planned','disused')")?;
    let mut rows=stmt.query([ids])?;let mut out=HashMap::new();
    while let Some(r)=rows.next()?{
        let key:String=r.get(0)?;
        if !out.contains_key(&key){out.insert(key.clone(),Track{from:r.get(1)?,to:r.get(2)?,forward:r.get(3)?,reverse:r.get(4)?,active:r.get(5)?,meters:r.get(8)?,lines:BTreeMap::new()});}
        if let (Some(id),Some(name))=(r.get::<_,Option<String>>(6)?,r.get::<_,Option<String>>(7)?) {
            if !name.trim().is_empty(){out.get_mut(&key).unwrap().lines.insert(id,name);}
        }
    }
    Ok(out)
}

fn end(g:&Connection,id:&str,label:Option<&str>,clip:&Clip,arrival:bool)->Result<Value>{
    let r:Option<(f64,f64,Option<String>)>=g.query_row(
        "SELECT n.longitude,n.latitude,coalesce(nullif(json_extract(o.tags,'$.name:zh'),''),nullif(json_extract(o.tags,'$.name'),''))
         FROM node n LEFT JOIN source_object o ON o.ref=n.source_ref WHERE n.id=?",
         [id],|r|Ok((r.get(0)?,r.get(1)?,r.get(2)?))).optional()?;
    let f=if arrival{clip.3}else{clip.2};
    let clipped=(f-if clip.1==arrival{1.}else{0.}).abs()>1e-8;
    let precise=r.as_ref().and_then(|x|x.2.as_deref());
    let name=label.or(precise).map(str::to_owned).unwrap_or_else(||
        if clipped{"股道内定位点".into()}else{format!("换线点 {}",id.get(..8).unwrap_or(id))});
    Ok(json!({"id":id,"name":name,"point":r.map(|(x,y,_)|[x,y]),"clip":clipped,
        "track":clip.0,"forward":clip.1,"fraction":f}))
}
fn direction(t:Option<&Track>,d:bool)->bool{
    t.is_some_and(|x|x.active&&(if d{x.forward}else{x.reverse}))
}
fn oriented(t:&Track,d:bool)->(&str,&str){if d{(&t.from,&t.to)}else{(&t.to,&t.from)}}
fn continuous(t:&HashMap<String,Track>,a:&Clip,b:&Clip)->bool{
    let (Some(l),Some(r))=(t.get(&a.0),t.get(&b.0))else{return false};
    a.0==b.0&&a.1==b.1&&(a.3-b.2).abs()<1e-8 ||
    oriented(l,a.1).1==oriented(r,b.1).0
       &&(a.3-if a.1{1.}else{0.}).abs()<1e-8&&(b.2-if b.1{0.}else{1.}).abs()<1e-8
}

// Consume the longest span for which one source line is common to every known
// member. Station yards without relation membership are not inferred to belong
// to either adjacent line. Multiple surviving identities remain explicit.
fn spans(path:&[Clip],t:&HashMap<String,Track>)->Vec<(usize,usize,BTreeMap<String,String>,bool)>{
    let empty=BTreeMap::new();
    let mut out=Vec::new();let mut i=0;
    while i<path.len(){
        let good=direction(t.get(&path[i].0),path[i].1)&&(i==0||continuous(t,&path[i-1],&path[i]));
        let mut choices=t.get(&path[i].0).map_or_else(BTreeMap::new,|v|v.lines.clone());
        let mut z=i+1;
        while z<path.len() {
            let pass=direction(t.get(&path[z].0),path[z].1)&&continuous(t,&path[z-1],&path[z]);
            if good!=pass{break}
            let next=t.get(&path[z].0).map_or(&empty,|v|&v.lines);
            if choices.is_empty()&&next.is_empty(){z+=1;continue}
            let common=choices.iter().filter(|(k,_)|next.contains_key(*k)).map(|(k,v)|(k.clone(),v.clone())).collect::<BTreeMap<_,_>>();
            if common.is_empty(){break} choices=common;z+=1;
        }
        out.push((i,z,choices,good));i=z;
    }
    out
}
fn cover_internal_station_gaps(path:&[Clip],tracks:&mut HashMap<String,Track>){
    let mut i=1;
    while i<path.len() {
        if !tracks.get(&path[i].0).is_some_and(|t|t.lines.is_empty()) {i+=1;continue}
        let a=i;let mut meters=0.;
        while i<path.len() {
            let Some(t)=tracks.get(&path[i].0)else{break};
            if !t.lines.is_empty(){break}
            meters+=t.meters*(path[i].3-path[i].2).abs();i+=1;
        }
        if i==a{i+=1;continue}
        if i==path.len()||meters>1800.||i-a>24||!path[a-1..=i].windows(2).all(|p|continuous(tracks,&p[0],&p[1])){continue}
        let (Some(left),Some(right))=(tracks.get(&path[a-1].0),tracks.get(&path[i].0))else{continue};
        let common=left.lines.iter().filter(|(k,_)|right.lines.contains_key(*k)).map(|(k,v)|(k.clone(),v.clone())).collect::<BTreeMap<_,_>>();
        if common.len()!=1{continue}
        for r in &path[a..i]{if let Some(t)=tracks.get_mut(&r.0){t.lines=common.clone();}}
    }
}
fn project(g:&Connection,path:&[Clip],start:Option<&str>,finish:Option<&str>,known:bool)->Result<Vec<Value>> {
    let mut assets=read_tracks(g,path)?;
    cover_internal_station_gaps(path,&mut assets);
    let mut out=Vec::new();
    for (i,z,choices,valid) in spans(path,&assets){
        let a=&path[i];let b=&path[z-1];
        let from=assets.get(&a.0).map_or("",|v|oriented(v,a.1).0);
        let to=assets.get(&b.0).map_or("",|v|oriented(v,b.1).1);
        let label=if choices.len()==1 {choices.values().next().cloned()}else{None};
        let id=if choices.len()==1 {choices.keys().next().cloned()}else{None};
        out.push(json!({"from":end(g,from,(i==0).then_some(start).flatten(),a,false)?,
          "to":end(g,to,(z==path.len()).then_some(finish).flatten(),b,true)?,
          "line_id":id,"line_name":label,"line_options":choices,
          "status":if !valid&&known{"failed"}else if !known||choices.len()!=1{"candidate"}else{"bound"},
          "reason":if !valid{"当前图包方向、用途或接续未通过"}else if choices.is_empty(){"原参考轨道未归属到唯一线路"}else if choices.len()>1{"有多条来源线路重叠"}else if !known{"局部参考，未验证整趟"}else{""},
          "track_count":z-i,"trace":known.then(||path[i..z].iter().map(|x|(&x.0,x.1)).collect::<Vec<_>>())}));
    }
    Ok(out)
}
pub(crate) fn execute(b:&Connection,g:&Connection,day:&str,run:&str,scope:&str,local:Option<Value>)->Result<Value>{
    chrono::NaiveDate::parse_from_str(day,"%Y-%m-%d")?;
    let (name,a,z,corridor):(String,String,String,Option<String>)=b.query_row(
        "SELECT r.code,coalesce(a.name,r.origin),coalesce(z.name,r.destination),r.corridor FROM run r
         LEFT JOIN station a ON a.id=r.origin LEFT JOIN station z ON z.id=r.destination
         WHERE r.day=? AND r.id=? AND r.record='dated_plan'",
        params![day,run],|r|Ok((r.get(0)?,r.get(1)?,r.get(2)?,r.get(3)?)))?;
    if let Some(cid)=corridor{
        let (serialized,source):(String,String)=b.query_row("SELECT edges,source FROM corridor WHERE id=?",[&cid],|r|Ok((r.get(0)?,r.get(1)?)))?;
        let raw:Vec<Clip>=serde_json::from_str(&serialized).context("参考通道轨段格式错误")?;
        ensure!(raw.len()<=60000,"参考通道轨段超出安全上限");
        let path=normalize(&raw);
        let group_id=format!("{:x}",Sha256::digest(serde_json::to_vec(&(scope,&path))?));
        // Legacy duplicate IDs may contain exactly the same directed clips.
        // Matching geography never transfers a timetable or a dispatch claim.
        let mut unique=b.prepare("SELECT r.code,r.id FROM run r JOIN corridor c ON c.id=r.corridor
          WHERE r.day=?1 AND r.record='dated_plan' AND c.edges=?2 ORDER BY r.code,r.id LIMIT 501")?;
        let refs=unique.query_map(params![day,serialized],|r|Ok(json!({"code":r.get::<_,String>(0)?,"run":r.get::<_,String>(1)?})))?
            .collect::<rusqlite::Result<Vec<_>>>()?;
        let rows=project(g,&path,Some(&a),Some(&z),true)?;
        return Ok(json!({"day":day,"run":run,"code":name,"group":group_id,
            "corridor":cid,"reference_source":source,"refs":refs,"rows":rows,"first":a,"last":z}));
    }
    let mut rows=Vec::new();
    if let Some(v)=local {
        let mut combined:Vec<Clip>=Vec::new();let mut from:Option<String>=None;let mut to:Option<String>=None;
        let flush=|combined:&mut Vec<Clip>,from:&mut Option<String>,to:&mut Option<String>,rows:&mut Vec<Value>| -> Result<()> {
            rows.extend(project(g,&normalize(combined),from.as_deref(),to.as_deref(),false)?);
            combined.clear();*from=None;*to=None;Ok(())
        };
        if let Some(rr)=v["rows"].as_array(){
            for (i,r) in rr.iter().enumerate(){
                let left=r["from_name"].as_str();let right=r["to_name"].as_str();
                let fault=r["status"]=="failed"||v["joins"].get(i).is_some_and(|j|j["status"]=="failed");
                let p=r["candidates"].as_array().and_then(|s|if s.len()==1&&!fault {
                    serde_json::from_value::<Vec<(String,bool)>>(s[0].clone()).ok()
                }else{None});
                if let Some(p)=p.filter(|q|!q.is_empty()){
                    if from.is_none(){from=left.map(str::to_owned);}
                    to=right.map(str::to_owned);
                    combined.extend(p.into_iter().map(|(id,d)|(id,d,if d{0.}else{1.},if d{1.}else{0.})));
                }else{
                    flush(&mut combined,&mut from,&mut to,&mut rows)?;
                    if !fault&&rows.last().is_some_and(|s|s["status"]=="pending") {
                        if let Some(last)=rows.last_mut(){last["to"]["name"]=json!(right);}
                    }else{
                        rows.push(json!({"from":{"id":"","name":left},"to":{"id":"","name":right},
                          "status":if fault{"failed"}else{"pending"},"reason":r["reason"],"local_index":i}));
                    }
                }
            }
        }
        flush(&mut combined,&mut from,&mut to,&mut rows)?;
    }
    Ok(json!({"day":day,"run":run,"code":name,"group":null,"refs":[],"rows":rows,"first":a,"last":z}))
}

#[cfg(test)]
mod tests{
 use super::*;
 fn t(a:&str,b:&str,line:&str)->Track{
     Track{from:a.into(),to:b.into(),forward:true,reverse:false,active:true,meters:100.,lines:BTreeMap::from([(line.into(),line.into())])}
 }
 #[test]
 fn stops_do_not_split_track_sequence_but_switch_and_opposing_direction_do(){
    let p=vec![("a".into(),true,0.,0.4),("a".into(),true,0.4,1.),("b".into(),true,0.,1.),("c".into(),true,0.,1.),("d".into(),false,1.,0.)];
    let d=HashMap::from([("a".into(),t("n0","n1","R1")),("b".into(),t("n1","n2","R1")),("c".into(),t("n2","n3","R2")),("d".into(),t("n4","n3","R2"))]);
    let n=normalize(&p);assert_eq!(n.len(),4);
    assert_eq!(spans(&n,&d).iter().map(|(a,b,_,v)|(*a,*b,*v)).collect::<Vec<_>>(),vec![(0,2,true),(2,3,true),(3,4,false)]);
    let mut gap=d.clone();
    gap.get_mut("b").unwrap().lines.clear();
    cover_internal_station_gaps(&n,&mut gap);
    assert!(gap["b"].lines.is_empty(),"a gap between different lines must not invent a membership");
    gap.get_mut("c").unwrap().lines=BTreeMap::from([("R1".into(),"R1".into())]);
    cover_internal_station_gaps(&n,&mut gap);
    assert_eq!(spans(&n,&gap)[0].1,3,"an unnamed station throat within one line is not a new row");
 }
}
