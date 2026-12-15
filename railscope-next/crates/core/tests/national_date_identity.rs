use anyhow::{Context, Result};
use railscope_next_core::research::{self, Request};
use std::path::PathBuf;

#[test]
#[ignore = "requires the local additive national research candidate"]
fn verifies_the_date_boundary_and_real_number_change() -> Result<()> {
    let p = PathBuf::from(std::env::var("RAILSCOPE_TEST_RESEARCH")?);
    let search = |day: &str, query: &str| research::read(&p, Request::Runs {
        day: day.into(), query: query.into(), category: String::new(), offset: 0,
    });
    let found = search("2026-12-03", "V587")?;
    assert_eq!(found["total"], 1);
    assert_eq!(found["items"][0]["display_code"],"V586/V587");
    assert_eq!(search("2026-12-03","V586/V587")?["total"],1);
    let reverse=search("2026-12-03","V588/V585")?;
    assert_eq!(reverse["total"],1);
    assert_eq!(reverse["items"][0]["display_code"],"V588/V585");
    let reverse_id=reverse["items"][0]["id"].as_str().context("no reverse run")?;
    let reverse_detail=research::read(&p,Request::Run {id:reverse_id.into()})?;
    let stop=reverse_detail["stops"].as_array().context("no stops")?.iter().find(|s|s["name"]=="阳泉北").context("no Yangquanbei")?;
    assert_eq!(stop["arrival_code"],"V588");
    assert_eq!(stop["departure_code"],"V585");
    let id = found["items"][0]["id"].as_str().context("no run id")?;
    assert_eq!(id, "GTFS:20261203:270000V58600");
    let detail = research::read(&p, Request::Run { id: id.into() })?;
    assert_eq!(detail["display_code"],"V586/V587");
    let seq = &detail["stops"][1];
    assert_eq!(seq["name"], "阳泉北");
    assert_eq!(seq["arrival_code"], "V586");
    assert_eq!(seq["departure_code"], "V587");
    assert_eq!(seq["arrival"], 70800);
    assert_eq!(seq["departure"], 70980);
    assert!(detail["corridor"].is_null()); // Never invent a playback path.
    assert_eq!(detail["identity_events"].as_array().context("missing identity events")?.len(), 1);
    assert_eq!(detail["identity_events"][0]["kind"], "number_change");
    let d = research::read(&p, Request::Status)?;
    assert_eq!(d["days"].as_array().context("missing date index")?.len(),97);
    assert_eq!(search("2026-12-03", "")?["total"],10614); // 10,613 plans plus the separately labelled freight record.
    assert_eq!(search("2026-12-27", "")?["total"],10883);
    assert_eq!(search("2026-12-28", "")?["total"],2799);
    assert_eq!(search("2027-01-04", "")?["total"],2823);
    assert_eq!(search("2027-03-06", "")?["total"],1);
    assert_eq!(search("2027-03-07", "")?["total"],0);
    use rusqlite::{Connection, OpenFlags};
    let db=Connection::open_with_flags(&p,OpenFlags::SQLITE_OPEN_READ_ONLY)?;
    let uses:u32=db.query_row("SELECT count(*) FROM train_motion_reuse",[],|r|r.get(0))?;
    assert_eq!(uses,160994);
    let mapped:u32=db.query_row("SELECT count(*) FROM train_motion_reuse WHERE target_day='2026-12-28'",[],|r|r.get(0))?;
    assert_eq!(mapped,598);
    let (target,source,source_day,at):(String,String,String,i64)=db.query_row(
        "SELECT rr.target_run,rr.source_run,rr.source_day,m.start+(m.end-m.start)/2
         FROM train_motion_reuse rr JOIN motion m ON rr.source_run=m.run AND rr.source_day=m.day
         WHERE rr.target_day='2026-12-28' AND m.stationary=0 AND m.end-m.start>30 LIMIT 1",
         [],|r|Ok((r.get(0)?,r.get(1)?,r.get(2)?,r.get(3)?)))?;
    let own = |day:&str,run:&str| -> Result<serde_json::Value> {
        let data=research::read(&p,Request::Frame {day:day.into(),seconds:at})?;
        let matching:Vec<_>=data.as_array().context("missing map frame train list")?
            .iter().filter(|t| t["id"].as_str()==Some(run)).collect();
        assert_eq!(matching.len(),1);
        Ok(matching[0]["point"].clone())
    };
    assert_eq!(own("2026-12-28",&target)?,own(&source_day,&source)?);
    Ok(())
}