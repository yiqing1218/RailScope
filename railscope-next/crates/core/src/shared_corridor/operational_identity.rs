//! More specific operational route relations can overlap physically named rails.
//! Only an anchored route-relation boundary can supersede the track name.
use super::*;

pub(super) type Boundaries=BTreeMap<usize,Value>;

pub(super) fn timetable_boundaries(b:&Connection,g:&Connection,day:&str,run:&str,corridor:&str,parts:&str,path:&[Clip])->Result<Boundaries>{
    let stops=timetable_stops(b,run)?;
    let calls=stops.iter().map(|s|(s.id.clone(),s.arrival,s.departure)).collect::<Vec<_>>();
    let ids=crate::research::reference_leg_ids(b,run,day,corridor,parts,&calls)?;
    if ids.len()+1!=stops.len(){return Ok(Boundaries::new())}
    let mut stmt=b.prepare_cached("SELECT origin,destination,edges FROM leg WHERE id=?")?;
    let mut raw=Vec::new();
    let mut legs=Vec::new();
    for (i,id) in ids.iter().enumerate(){
        let (a,z,text):(String,String,String)=stmt.query_row([id],|r|Ok((r.get(0)?,r.get(1)?,r.get(2)?)))?;
        if a!=stops[i].id||z!=stops[i+1].id{return Ok(Boundaries::new())}
        let clips:Vec<Clip>=serde_json::from_str(&text)?;
        raw.extend(clips.iter().cloned());
        legs.push(clips);
    }
    if normalize(&raw)!=path{return Ok(Boundaries::new())}
    let mut result=Boundaries::new();
    for (i,pair) in legs.windows(2).enumerate(){
        let (Some(a),Some(z))=(pair[0].last(),pair[1].first())else{continue};
        let s=&stops[i+1];
        let Some(place)=s.rail.as_deref()else{continue};
        let actual:bool=g.query_row("SELECT EXISTS(SELECT 1 FROM entity WHERE id=? AND kind='station' AND class='rail_station' AND status NOT IN ('construction','planned','disused'))",[place],|r|r.get(0))?;
        if !actual||!meaningful_name(&s.name){continue}
        let hits=path.iter().enumerate().filter(|(_,p)|p.0==a.0&&p.1==a.1&&a.3>=p.2.min(p.3)-1e-8&&a.3<=p.2.max(p.3)+1e-8).collect::<Vec<_>>();
        let [(index,clip)]=hits.as_slice()else{continue};
        let boundary=index+1;
        if boundary>=path.len(){continue}
        let same_call=a.0==z.0&&a.1==z.1&&(a.3-z.2).abs()<1e-8;
        let exact_boundary=(a.3-clip.3).abs()<1e-8&&z.0==path[boundary].0&&z.1==path[boundary].1&&(z.2-path[boundary].2).abs()<1e-8;
        if !same_call&&!exact_boundary{continue}
        let meters:f64=g.query_row("SELECT meters FROM edge WHERE id=?",[&clip.0],|r|r.get(0))?;
        let remainder=meters*(a.3-clip.3).abs();
        // A small remainder of the very same signed rail is exact linear
        // evidence, not an attribution to a geographically nearest station.
        if remainder>2. {continue}
        result.insert(boundary,json!({"name":s.name,"place_id":place,"edge":a.0,"forward":a.1,"fraction":a.3,
            "reference_leg":ids[i],"remaining_meters":remainder,"basis":"timetable_line_boundary"}));
    }
    Ok(result)
}

struct Candidate {start:usize,end:usize,id:String,name:String,missing:Vec<Clip>,coverage:f64}

fn actual_boundary(g:&Connection,assets:&HashMap<String,Track>,path:&[Clip],anchors:&Boundaries,index:usize)->Option<Value>{
    if index==0||index==path.len(){return Some(Value::Null)}
    if let Some(anchor)=anchors.get(&index){return Some(anchor.clone())}
    let clip=&path[index];
    if (clip.2-if clip.1{0.}else{1.}).abs()>1e-8{return None}
    let node=oriented(assets.get(&clip.0)?,clip.1).0;
    let (id,name)=node_place(g,node).ok().flatten()?;
    Some(json!({"name":name,"place_id":id,"basis":"mapped_place","node":node}))
}

/// The returned metadata records missing relation memberships. It does not
/// promote the physical edges or rewrite the formal path or source line table.
pub(super) fn select(g:&Connection,assets:&mut HashMap<String,Track>,path:&[Clip],anchors:&Boundaries)->(BTreeMap<usize,Value>,Boundaries){
    let mut by_line:BTreeMap<String,(String,Vec<usize>)>=BTreeMap::new();
    let mut lengths=Vec::with_capacity(path.len()+1);
    lengths.push(0.);
    let mut multiplicity=HashMap::new();
    for (i,clip) in path.iter().enumerate(){
        *multiplicity.entry(clip.0.as_str()).or_insert(0usize)+=1;
        let meters=assets.get(&clip.0).map_or(0.,|t|t.meters*(clip.3-clip.2).abs());
        lengths.push(lengths.last().copied().unwrap_or(0.)+meters);
        if let Some(t)=assets.get(&clip.0){
            for (id,name) in &t.memberships {
                if !connector_name(name)&&!name.starts_with("(原)")&&!name.starts_with("原")&&meaningful_name(name){
                    by_line.entry(id.clone()).or_insert((name.clone(),Vec::new())).1.push(i);
                }
            }
        }
    }
    let mut candidates=Vec::new();
    let mut boundaries:HashMap<usize,Option<Value>>=HashMap::new();
    for (id,(name,indices)) in by_line {
        let mut offset=0;
        while offset<indices.len(){
            let first=offset;offset+=1;
            while offset<indices.len(){
                let prev=indices[offset-1];let next=indices[offset];
                if next-prev>9||lengths[next]-lengths[prev+1]>5_000.{break}
                offset+=1;
            }
            let start=indices[first];let end=indices[offset-1]+1;
            let total=lengths[end]-lengths[start];
            if total<5_000.||start==0&&end==path.len()||path[start..end].iter().any(|c|multiplicity[c.0.as_str()]!=1){continue}
            let covered=indices[first..offset].iter().map(|i|lengths[i+1]-lengths[*i]).sum::<f64>();
            if covered/total<0.95{continue}
            let primary=path[start..end].iter().filter_map(|c|assets.get(&c.0))
                .filter(|t|t.lines.len()==1).flat_map(|t|t.lines.keys()).collect::<BTreeSet<_>>();
            if primary.len()==1 {
                let main=*primary.first().unwrap();
                if main==&id {continue}
                // An overlapping subsection must not create a change along a
                // continuing, already identified main railway (e.g. old
                // sectional relations of one numbered railway).
                let continues=[start.checked_sub(1),(end<path.len()).then_some(end)].into_iter().flatten()
                    .any(|i|assets.get(&path[i].0).is_some_and(|t|t.lines.contains_key(main)));
                if continues{continue}
            }
            if boundaries.entry(start).or_insert_with(||actual_boundary(g,assets,path,anchors,start)).is_none()
                ||boundaries.entry(end).or_insert_with(||actual_boundary(g,assets,path,anchors,end)).is_none(){continue}
            let missing=path[start..end].iter().filter(|c|assets.get(&c.0).is_none_or(|t|!t.memberships.contains_key(&id))).cloned().collect();
            candidates.push(Candidate{start,end,id:id.clone(),name:name.clone(),missing,coverage:covered/total});
        }
    }
    candidates.sort_by_key(|s|(s.end-s.start,s.start,s.id.clone()));
    let mut occupied=BTreeSet::new();
    let mut sections=BTreeMap::new();
    let mut selected_boundaries=Boundaries::new();
    let mut probe=Network::new(g);
    for candidate in &candidates {
        let Candidate{start,end,id,name,missing,coverage}=candidate;
        if candidates.iter().filter(|s|s.start==*start&&s.end==*end).count()!=1
            ||(*start..*end).any(|i|occupied.contains(&i)){continue}
        if !path[*start..*end].iter().all(|c|direction(assets.get(&c.0),c.1))
            ||!path[*start..*end].windows(2).all(|p|probe.contact(&p[0],&p[1]).is_ok()){continue}
        let physical=candidate_railway_names(g,&path[*start..*end]);
        for i in *start..*end {
            occupied.insert(i);
            if let Some(t)=assets.get_mut(&path[i].0){t.lines=BTreeMap::from([(id.clone(),name.clone())]);}
        }
        for index in [*start,*end]{
            if let Some(Some(value))=boundaries.get(&index)&&!value.is_null(){selected_boundaries.insert(index,value.clone());}
        }
        sections.insert(*start,json!({"id":id,"name":name,"end_index":end,"coverage":coverage,"missing_member_clips":missing,
            "physical_lines":physical,"evidence":"明确线路关系沿有向参考径路覆盖；实际站所或精确运行参考停点处有线路关系边界"}));
    }
    (sections,selected_boundaries)
}

pub(super) fn set_boundary(port:&mut Value,boundary:Option<&Value>){
    let Some(b)=boundary else{return};
    if verified_owner(port)&&port["place_id"].is_string()&&port["place_id"]!=b["place_id"]{return}
    port["name"]=b["name"].clone();port["place_id"]=b["place_id"].clone();
    port["name_basis"]=b["basis"].clone();port["line_boundary_evidence"]=b.clone();
}
