//! Snapshot-scoped facility names for presentation only. No graph state,
//! station binding, dated itinerary or route acceptance is written here.
use rusqlite::{Connection,OpenFlags,OptionalExtension};
use serde_json::{json,Value};
use std::{collections::HashMap,path::PathBuf};

fn named(rows:Vec<Value>)->Vec<Value>{
    rows.into_iter().filter(|r|r["name"].as_str().is_some_and(|s|{
        let s=s.trim();
        !s.is_empty()&&!matches!(s,"铁路设施"|"轨道设施"|"车站"|"铁路车站"|"站场"|"铁路站场"|"车场"|"线路所"|"车辆段"|"机务段"|"动车所"|"停车场"|"信号楼"|"股道"|"未命名接轨点")
            && !matches!(s.to_ascii_lowercase().as_str(),"railway facility"|"railway station"|"rail yard"|"unknown")
    })).collect()
}

struct Labels { db:Connection, cache:HashMap<String,Vec<Value>> }
impl Labels {
    fn open(scope:&str)->Option<Self>{
        let path=PathBuf::from(std::env::var_os("RAILSCOPE_NEXT_ENDPOINT_OWNERSHIP")?);
        let path=if path.is_dir(){path.join(format!("endpoint-ownership-{}.sqlite",scope.split(':').next()?))}else{path};
        let db=Connection::open_with_flags(path,OpenFlags::SQLITE_OPEN_READ_ONLY).ok()?;
        Self::from_db(db,scope)
    }
    fn from_db(db:Connection,scope:&str)->Option<Self>{
        let found:Option<String>=db.query_row("SELECT value FROM metadata WHERE key='scope'",[],|r|r.get(0)).optional().ok()?;
        if found.as_deref()!=Some(scope){return None}
        db.prepare("SELECT node_id,place_id,name,facility_type,distance_m,radius_m FROM facility_radius_candidate LIMIT 0").ok()?;
        Some(Self{db,cache:HashMap::new()})
    }
    fn for_node(&mut self,node:&str)->Vec<Value>{
        if let Some(rows)=self.cache.get(node){return rows.clone()}
        let mapped=(||{
            let mut q=self.db.prepare_cached("SELECT place_id,min(name),min(facility_type)
                 FROM facility_polygon_support WHERE node_id=?1
                 AND facility_type NOT IN ('metro_station','dep_metro') GROUP BY place_id ORDER BY place_id")?;
            let rows=q.query_map([node],|r|Ok(json!({"id":r.get::<_,String>(0)?,
                "name":r.get::<_,String>(1)?,"type":r.get::<_,String>(2)?,"evidence":"polygon_connected_track"
            })))?;
            rows.collect::<rusqlite::Result<Vec<_>>>()
        })().unwrap_or_default();
        let mapped=named(mapped);
        if !mapped.is_empty(){
            self.cache.insert(node.into(),mapped.clone());
            return mapped
        }
        let result=(||{
            let mut q=self.db.prepare_cached("SELECT place_id,name,facility_type,distance_m,radius_m
                 FROM facility_radius_candidate WHERE node_id=?1 AND distance_m>=0 AND distance_m<=radius_m
                 AND radius_m>0 AND facility_type NOT IN ('metro_station','dep_metro')
                 ORDER BY distance_m,place_id")?;
            let rows=q.query_map([node],|r|Ok(json!({
                "id":r.get::<_,String>(0)?,"name":r.get::<_,String>(1)?,"type":r.get::<_,String>(2)?,
                "distance_m":r.get::<_,f64>(3)?,"radius_m":r.get::<_,f64>(4)?,"evidence":"facility_radius"
            })))?;
            rows.collect::<rusqlite::Result<Vec<_>>>()
        })().unwrap_or_default();
        let result=named(result);
        self.cache.insert(node.into(),result.clone());
        result
    }
    fn apply(&mut self,port:&mut Value){
        if port["clip"]==true||port["fractional_junction"]==true||port["nearby"]==true||port["group"]==true{return}
        if !port["point"].is_array(){return}
        if port["place_id"].is_string()||port["name"].as_str().is_some_and(|v|!v.trim().is_empty())
            ||matches!(port["name_basis"].as_str(),Some("timetable_outer"|"timetable_call"|"timetable_line_boundary"|"audited_signed_pair"|"mapped_place"|"named_source_node")){return}
        let Some(node)=port["id"].as_str() else{return};
        let matches=self.for_node(node);
        if matches.is_empty(){return}
        let unique=matches.len()==1;
        if unique{
            port["name"]=matches[0]["name"].clone();
            port["name_basis"]=json!("facility_radius");
            port["location_pending"]=json!(false);
            port["facility_label_evidence"]=matches[0]["evidence"].clone();
            // Do not set place_id: radius association must not supply an
            // operational station anchor or influence path verification.
        }
        port["facility_radius_candidates"]=json!(matches);
    }
}
pub(crate) fn route(scope:&str, result:&mut Value){
    let Some(mut labels)=Labels::open(scope) else{return};
    for key in ["rows","projection"] {
        if let Some(rows)=result[key].as_array_mut(){
            for row in rows{
                labels.apply(&mut row["from"]);
                labels.apply(&mut row["to"]);
                if row["junction"].is_object(){
                    labels.apply(&mut row["junction"]["entry"]);labels.apply(&mut row["junction"]["exit"]);
                    // Keep the directed junction's own authoritative label.
                }
                if let Some(parts)=row["gap_windows"].as_array_mut(){
                    for part in parts{labels.apply(&mut part["from"]);labels.apply(&mut part["to"]);}
                }
            }
        }
    }
}
pub(crate) fn options(scope:&str,result:&mut Value){
    let Some(options)=result["options"].as_array_mut() else{return};
    let Some(mut labels)=Labels::open(scope) else{return};
    for opt in options{
        // A transfer suggestion is a directed endpoint, unlike a facility
        // autocomplete item or a raw map-nearest point.
        if opt["pairs"].is_array()||opt["connector"].is_array(){labels.apply(opt);}
    }
}

#[cfg(test)]
mod tests{
use super::*;
fn fixture()->Connection{
 let d=Connection::open_in_memory().unwrap();
 d.execute_batch("CREATE TABLE metadata(key,value);INSERT INTO metadata VALUES('scope','snapshot:hash');
 CREATE TABLE facility_radius_candidate(node_id,place_id,name,facility_type,distance_m,radius_m);
 INSERT INTO facility_radius_candidate VALUES('a','X','Office X','line_office',20,1000),
 ('b','X','Office X','line_office',20,1000),('b','Y','Yard Y','general_yard',200,1500),
 ('c','Z','Metro Z','metro_station',50,1000),('a','C','Out of circle','rail_station',2500,2000);").unwrap();
 d
}
#[test]
fn radius_changes_name_not_place_or_track(){
 let mut labels=Labels::from_db(fixture(),"snapshot:hash").unwrap();
 let mut v=json!({"id":"a","name":"","point":[1,2],"track":"keep","forward":false,"location_pending":true});
 labels.apply(&mut v);
 assert_eq!(v["name"],"Office X");assert_eq!(v["track"],"keep");assert_eq!(v["forward"],false);
 assert!(v["place_id"].is_null());assert_eq!(v["facility_radius_candidates"].as_array().unwrap().len(),1);
}
#[test]
fn actual_facility_area_with_tracks_takes_precedence_over_circles(){
 let d=fixture();d.execute_batch("CREATE TABLE facility_polygon_support(node_id,place_id,name,facility_type,evidence);
 INSERT INTO facility_polygon_support VALUES('b','Q','Actual Yard','general_yard','two connected heavy rail sides'),('a','M','铁路设施','station_area','generic');").unwrap();
 let mut labels=Labels::from_db(d,"snapshot:hash").unwrap();
 let mut v=json!({"id":"b","name":"","point":[1,2]});labels.apply(&mut v);
 assert_eq!(v["name"],"Actual Yard");assert_eq!(v["facility_label_evidence"],"polygon_connected_track");
 assert!(v["place_id"].is_null());
 let mut fallback=json!({"id":"a","name":"","point":[1,2]});labels.apply(&mut fallback);
 assert_eq!(fallback["name"],"Office X");
}
#[test]
fn preserve_names_and_fail_closed_for_uncertainty(){
 assert!(Labels::from_db(fixture(),"other:hash").is_none());
 let mut labels=Labels::from_db(fixture(),"snapshot:hash").unwrap();
 let mut v=json!({"id":"b","name":"","point":[1,2]});labels.apply(&mut v);
 assert_eq!(v["name"],"");assert_eq!(v["facility_radius_candidates"].as_array().unwrap().len(),2);
 for v in [json!({"id":"a","name":"Timetable","point":[1,2],"name_basis":"timetable_call"}),
 json!({"id":"a","name":"","point":[1,2],"clip":true}),json!({"id":"a","name":"","point":[1,2],"place_id":"prior"}),
 json!({"id":"c","name":"","point":[1,2]}),json!({"id":"d","name":"","point":[1,2]})]{
  let mut after=v.clone();labels.apply(&mut after);assert_eq!(v,after)
 }
}
}
