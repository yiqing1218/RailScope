use super::*;

fn id(n:usize)->String { format!("00000000-0000-0000-0000-{n:012}") }
fn wkb(a:[f64;2],b:[f64;2])->Vec<u8>{
    let mut v=vec![1,2,0,0,0,2,0,0,0];
    for f in a.into_iter().chain(b){v.extend_from_slice(&f.to_le_bytes());}
    v
}
fn fixture()->Result<Connection>{
    let db=Connection::open_in_memory()?;
    db.execute_batch("CREATE TABLE node(id,longitude,latitude,network,source_ref);
        CREATE TABLE edge(id,from_node,to_node,forward,reverse,meters);
        CREATE TABLE entity(id,name,source_ref,kind,status,class);
        CREATE TABLE geometry(entity_id,wgs84_wkb);
        CREATE TABLE source_object(ref,tags);
        CREATE TABLE line_member(line_id,member_id);")?;
    let pts=[[117.,32.],[117.001,32.],[117.002,32.0001],[117.003,32.],
             [117.002,31.9999],[117.004,32.],[117.003,32.],[117.004,32.]];
    for (i,[x,y]) in pts.into_iter().enumerate(){
        let r=format!("n{i}");
        db.execute("INSERT INTO source_object VALUES(?,?)",params![r,if i==1||i==3{r#"{"railway":"switch"}"#}else{"{}"}])?;
        db.execute("INSERT INTO node VALUES(?,?,?,'rail',?)",params![id(i),x,y,r])?;
    }
    // 10 and 15 are boundary lines 60 and 61. Both middle alternatives
    // are a third real line 62, which the true physical search must not prune.
    for (e,a,b,l,m,cls) in [(10,0,1,60,100.,"ordinary"),(11,1,2,62,120.,"ordinary"),
        (12,2,3,62,120.,"ordinary"),(13,1,4,62,125.,"ordinary"),(14,4,3,62,125.,"ordinary"),
        (15,3,5,61,100.,"ordinary"),(16,6,7,61,100.,"ordinary"),
        (17,1,3,62,80.,"yard")]{
        let r=format!("w{e}");
        db.execute("INSERT INTO source_object VALUES(?,?)",params![r,r#"{"maxspeed":"60"}"#])?;
        db.execute("INSERT INTO entity VALUES(?,'',?,'rail','operating',?)",params![id(e),r,cls])?;
        db.execute("INSERT INTO edge VALUES(?,?,?,1,0,?)",params![id(e),id(a),id(b),m])?;
        db.execute("INSERT INTO geometry VALUES(?,?)",params![id(e),wkb(pts[a],pts[b])])?;
        db.execute("INSERT INTO line_member VALUES(?,?)",params![id(l),id(e)])?;
    }
    Ok(db)
}
fn b(edge:usize,fraction:f64)->Boundary{
    Boundary{id:format!("source-{edge}"),edge:id(edge),forward:true,fraction}
}
fn stage(a:Vec<Boundary>,b:Vec<Boundary>)->Stage{
    Stage{inbound:a,outbound:b,limits:Limits{max_wall_ms:4000,..Limits::default()}}
}
fn req(stages:Vec<Stage>)->Request{
    Request{stages,operating_day:Some("2026-12-03".into()),fast:false}
}
fn r(db:&Connection,stages:Vec<Stage>)->Result<SearchResult>{
    search(db,&req(stages),&AtomicBool::new(false))
}
#[test]
fn exact_disconnected_hint_does_not_hide_two_physical_alternatives_and_a_third_line()->Result<()>{
    let db=fixture()?;
    let out=r(&db,vec![stage(vec![b(999,0.2),b(10,0.25)],vec![b(16,0.5),b(15,0.5)])])?;
    assert_eq!(out.status,"candidates");assert!(out.read_only);
    assert_eq!(out.stages[0].rejected_boundaries[0].reason,"stale_or_missing_edge");
    assert_eq!(out.candidates.len(),2);
    let keys:Vec<_>=out.candidates.iter().map(|x|x.clips.iter().map(|z|z.0.clone()).collect::<Vec<_>>()).collect();
    assert_eq!(keys,vec![vec![id(10),id(11),id(12),id(15)],vec![id(10),id(13),id(14),id(15)]]);
    assert_eq!(out.candidates[0].inbound.fraction,0.25);
    assert_eq!(out.candidates[0].outbound.fraction,0.5);
    assert_eq!(out.candidates[0].meters,365.);
    assert!((out.candidates[0].minimum_running_seconds-21.9).abs()<1e-7);
    assert!(out.candidates[0].geodesic_meters>100.);
    Ok(())
}
#[test]
fn stage_widening_is_physical_and_stops_after_first_success()->Result<()>{
    let db=fixture()?;
    let out=r(&db,vec![stage(vec![b(10,1.)],vec![b(16,0.5)]),stage(vec![b(10,1.)],vec![b(15,0.)]),
      stage(vec![b(14,0.5)],vec![b(15,0.5)])])?;
    assert_eq!(out.stages.len(),2);
    assert_eq!(out.stages[0].candidates,0);
    assert_eq!(out.candidates.len(),2);
    for c in out.candidates {
        assert_eq!(c.stage,1);
        assert_eq!(c.clips.len(),2); // zero boundary clips are checks, never physical movement.
        assert_ne!(c.clips[0].0,id(10));assert_ne!(c.clips.last().unwrap().0,id(15));
    }
    Ok(())
}
#[test]
fn true_crossing_and_coincident_unrelated_node_do_not_create_turns()->Result<()>{
    let db=fixture()?;
    db.execute("UPDATE source_object SET tags=? WHERE ref='n1'",[r#"{"railway":"railway_crossing"}"#])?;
    let out=r(&db,vec![stage(vec![b(10,0.7)],vec![b(15,0.2),b(16,0.2)])])?;
    assert_eq!(out.status,"no_path_within_search_scope");
    assert!(out.candidates.is_empty());
    Ok(())
}
#[test]
fn exact_limits_are_reported_and_next_stage_can_expand()->Result<()>{
    let db=fixture()?;
    let mut short=stage(vec![b(10,0.)],vec![b(15,1.)]);
    short.limits.max_depth=2;short.limits.max_running_seconds=10.;
    let mut limited=short.clone();limited.limits.max_depth=50;limited.limits.max_running_seconds=200.;limited.limits.max_states=1;
    let out=r(&db,vec![short,limited,stage(vec![b(10,0.)],vec![b(15,1.)])])?;
    assert_eq!(out.stages.len(),3);
    assert!(out.stages[0].runtime_limit);
    assert!(out.stages[1].state_limit);
    assert_eq!(out.candidates.len(),2);
    Ok(())
}
#[test]
fn stale_direction_and_future_ports_do_not_block_other_stages()->Result<()>{
    let db=fixture()?;
    db.execute("UPDATE source_object SET tags=? WHERE ref='w16'",[r#"{"maxspeed":"70","start_date":"2027-12-31"}"#])?;
    let mut rev=b(10,0.4);rev.forward=false;
    let out=r(&db,vec![stage(vec![rev,b(10,0.4)],vec![b(16,0.5),b(15,0.5)])])?;
    assert_eq!(out.stages[0].rejected_boundaries.len(),2);
    assert!(out.stages[0].rejected_boundaries.iter().all(|x|x.reason=="not_an_eligible_directed_port"));
    assert_eq!(out.candidates.len(),2);
    Ok(())
}
#[test]
fn callbacks_only_further_restrict_and_cancel_is_reported()->Result<()>{
    let db=fixture()?;
    let q=req(vec![stage(vec![b(10,0.4)],vec![b(15,0.7)])]);
    let cancel=AtomicBool::new(false);
    let out=search_with_guard(&db,&q,&cancel,|_,_,r|r.0!=id(11))?;
    assert_eq!(out.candidates.len(),1);
    let cancelled=search(&db,&q,&AtomicBool::new(true))?;
    assert_eq!(cancelled.status,"cancelled");
    assert!(cancelled.stages[0].cancelled);
    Ok(())
}
#[test]
fn inline_same_track_uses_signed_fraction_not_a_synthetic_node()->Result<()>{
    let db=fixture()?;
    let out=r(&db,vec![stage(vec![b(10,0.2)],vec![b(10,0.5)])])?;
    assert_eq!(out.candidates.len(),1);
    assert_eq!(out.candidates[0].clips,vec![(id(10),true,0.2,0.5)]);
    Ok(())
}

#[test]
#[ignore="requires a read-only national canonical pack"]
fn live_tianjin_north_exact_two_line_turn()->Result<()>{
    let p=std::env::var("RS_DUAL_BOUNDARY_MAP").unwrap_or_else(|_|
        r"D:\RailScope\data\processed\railscope-next\packs\china-osm-202609-v3\canonical.sqlite".into());
    let db=Connection::open_with_flags(p,rusqlite::OpenFlags::SQLITE_OPEN_READ_ONLY)?;
    let known=Boundary{id:"west-line-known-directed-cut".into(),edge:"06bdd320-d658-5349-bc72-eef6f5d8de01".into(),forward:false,fraction:0.6};
    let next=Boundary{id:"mountain-line-correct-directed-cut".into(),edge:"5da7bf6d-9899-5006-8726-4d0de59b41e6".into(),forward:false,fraction:0.4};
    let case=Stage{inbound:vec![b(999999,0.5),known.clone()],outbound:vec![next.clone()],
        limits:Limits{max_meters:1100.,max_states:2500,max_running_seconds:210.,..Limits::default()}};
    let source=stage(vec![known.clone()],vec![next.clone()]);
    let q=req(vec![case,source]);let out=search(&db,&q,&AtomicBool::new(false))?;
    let found=out.candidates.iter().find(|c|c.clips==vec![
        (known.edge.clone(),false,0.6,0.),(next.edge.clone(),false,1.,0.4)]);
    assert_eq!(out.stages[0].rejected_boundaries[0].reason,"stale_or_missing_edge");
    assert!(found.is_some(),"{out:#?}");
    let c=found.unwrap(); eprintln!("strict real 天津北: {:.3} m, floor {:.3} s, {} legal alternatives",c.meters,c.minimum_running_seconds,out.candidates.len());
    Ok(())
}

#[test]
fn unlabeled_physical_junction_not_a_rejection_but_diamond_still_blocks()->Result<()>{
    use crate::operations::local_corridor::{transfer_evidence,TransferEvidence::*};
    let db=fixture()?;
    db.execute("UPDATE source_object SET tags='{}' WHERE ref='n1'",[])?;
    let before=(id(10),true,0.25,1.);
    let after=(id(11),true,0.,1.);
    // Exact signed archived clips are continuous, even if the switch label is absent.
    assert!(Network::new(&db).contact(&before,&after).is_ok());
    assert_eq!(transfer_evidence(&db,&before.0,&after.0,&id(1))?,Supported);
    assert!(!r(&db,vec![stage(vec![b(10,0.25)],vec![b(15,0.5)])])?.candidates.is_empty());
    db.execute("UPDATE source_object SET tags=? WHERE ref='n1'",[r#"{"railway":"railway_crossing"}"#])?;
    assert_eq!(transfer_evidence(&db,&before.0,&after.0,&id(1))?,DiamondTurn);
    assert!(Network::new(&db).contact(&before,&after).is_err());
    db.execute("UPDATE source_object SET tags=? WHERE ref='n1'",[r#"{"railway":"switch"}"#])?;
    assert_eq!(transfer_evidence(&db,&before.0,&after.0,&id(1))?,Supported);
    assert!(!r(&db,vec![stage(vec![b(10,0.25)],vec![b(15,0.5)])])?.candidates.is_empty());
    Ok(())
}
#[test]
fn exploration_consults_real_facility_and_keeps_proximity_from_authorizing_crossing()->Result<()> {
    let db=fixture()?;
    db.execute_batch("ALTER TABLE geometry ADD COLUMN min_x; ALTER TABLE geometry ADD COLUMN min_y;
      ALTER TABLE geometry ADD COLUMN max_x; ALTER TABLE geometry ADD COLUMN max_y;
      CREATE VIRTUAL TABLE spatial USING rtree(rowid,min_x,max_x,min_y,max_y);")?;
    db.execute("INSERT INTO entity VALUES(?1,'Exact signal office','n1','facility','operating','signal_box')",[id(80)])?;
    db.execute("INSERT INTO entity VALUES(?1,'Nearby station, no attachment','not-n1','station','operating','rail_station')",[id(81)])?;
    db.execute("INSERT INTO geometry(entity_id,min_x,max_x,min_y,max_y) VALUES(?1,117.0012,117.0012,32.,32.)",[id(81)])?;
    db.execute_batch("INSERT INTO spatial SELECT rowid,min_x,max_x,min_y,max_y FROM geometry WHERE min_x IS NOT NULL;")?;
    let stages=vec![stage(vec![b(10,0.2)],vec![b(15,0.5)])];
    let ok=r(&db,stages)?;
    assert_eq!(ok.candidates.len(),2);
    let joined=ok.stages[0].switch_facilities.iter().find(|x|x.node==id(1)).expect("branch consulted");
    assert_eq!(joined.exact[0].id,id(80));
    assert_eq!(joined.exact[0].association,"identical_raw_node");
    assert_eq!(joined.proximity_hints[0].id,id(81));
    assert_eq!(joined.proximity_hints[0].association,"distance_hint_not_attachment");
    assert!(ok.stages[0].consulted_switch_nodes>0);
    db.execute("UPDATE source_object SET tags=? WHERE ref='n1'",[r#"{"railway":"railway_crossing"}"#])?;
    let blocked=r(&db,vec![stage(vec![b(10,0.2)],vec![b(15,0.5)])])?;
    assert!(blocked.candidates.is_empty(),"neither exact nor nearby facility creates track connectivity");
    Ok(())
}
