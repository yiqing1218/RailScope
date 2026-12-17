use anyhow::Result;
use railscope_next_core::repair::{Request, execute};
use rusqlite::{Connection, OpenFlags};
use std::{path::PathBuf, time::Instant};

#[test]
#[ignore = "uses the local read-only December rail snapshot and audit sample"]
fn live_plan_coverage_and_case_diagnostics() -> Result<()> {
    let started=Instant::now();
    let root=PathBuf::from(std::env::var("RAILSCOPE_REPAIR_DATA")?);
    let snap="china-osm-202609-v3";
    let canonical=root.join("packs").join(snap).join("canonical.sqlite");
    let timetable=root.join("research/research.sqlite");
    let db=Connection::open_with_flags(&canonical,OpenFlags::SQLITE_OPEN_READ_ONLY)?;
    let mut workspace=Connection::open_in_memory()?;
    let mut command=|r|execute(&timetable,&canonical,&db,&mut workspace,"test-snapshot",snap,r);
    let board=command(Request::Board{day:"2026-12-03".into()})?;
    let schedule=Connection::open_with_flags(&timetable,OpenFlags::SQLITE_OPEN_READ_ONLY)?;
    let (total,bound):(i64,i64)=schedule.query_row(
        "SELECT count(*),count(corridor) FROM run WHERE day='2026-12-03' AND record='dated_plan'",
        [],|row|Ok((row.get(0)?,row.get(1)?)))?;
    assert!(bound>0 && total>bound);
    assert_eq!(board["total"],total);
    assert_eq!(board["bound"],bound);
    assert_eq!(board["affected"],total-bound);
    let groups=board["groups"].as_array().unwrap();
    assert!(groups.iter().any(|g|g["reason"]=="pending"||g["reason"]=="pending_pair"));
    assert!(groups.iter().any(|g|g["reason"]=="transfer_incompatible"&&g["via"]=="CWQ"));
    assert!(!groups.iter().any(|g|g["runs"].as_array().unwrap().iter().any(|r|r["id"]=="GTFS:20261203:8d000D264803")));
    let station=command(Request::Station{id:"CEE".into()})?;
    let mut coincident=schedule.prepare("SELECT b.id FROM station a JOIN station b ON b.x=a.x AND b.y=a.y
        WHERE a.id='CEE' AND b.id!=a.id")?;
    let expected=coincident.query_map([],|row|row.get::<_,String>(0))?
        .collect::<rusqlite::Result<std::collections::BTreeSet<_>>>()?;
    let actual=station["coincident"].as_array().unwrap().iter()
        .filter_map(|v|v["id"].as_str().map(str::to_owned)).collect::<std::collections::BTreeSet<_>>();
    assert_eq!(actual,expected);
    let next=command(Request::Board{day:"2026-12-04".into()})?;
    assert_eq!(next["audit"],"other_day");
    assert!(next["groups"].as_array().unwrap().iter().flat_map(|g|g["runs"].as_array().unwrap()).all(|r|r["day"]=="2026-12-04"));
    let probe=command(Request::Probe{day:"2026-12-03".into(),id:"GTFS:20261203:64000G606109".into()})?;
    let changsha=probe["joins"].as_array().unwrap().iter().find(|v|v["station"]=="长沙南").unwrap();
    let lines=[("bbacba71-fcf1-50f2-94e5-f3614215d0ad","陇海线"),("9fc71066-944c-562f-a077-376ebf930cbe","徐兰高速线")];
    for (id,name) in lines {
        let line=command(Request::Line{id:id.into()})?;
        assert_eq!(line["name"],name);
        assert!(line["sections"].as_array().unwrap().iter().any(|r|r["direction"]=="relation_reverse"));
    }
    eprintln!("real data {:?}, {} groups, Chengdu {:?}, Changsha {}",started.elapsed(),groups.len(),station["coincident"],changsha);
    Ok(())
}
