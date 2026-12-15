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
    let id = found["items"][0]["id"].as_str().context("no run id")?;
    assert_eq!(id, "GTFS:20261203:270000V58600");
    let detail = research::read(&p, Request::Run { id: id.into() })?;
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
    Ok(())
}