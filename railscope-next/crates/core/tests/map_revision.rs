use anyhow::{Context, Result};
use railscope_next_core::{catalog, line_display, line_history, pack::Pack, workspace::Override};
use serde_json::Value;
use std::{env, path::PathBuf};

#[test]
#[ignore = "requires the local nationwide v3 and Shanghai v4 packs"]
fn real_map_lines_and_boundary_history_use_snapshot_ids() -> Result<()> {
    let packs = PathBuf::from(env::var("RAILSCOPE_TEST_PACKS")?);
    let national = Pack::open(&packs.join("china-osm-202609-v3"))?;
    let db = national.connection()?;
    let edge = "011c338a-4a89-50ee-a491-cd58efc6ac2f";
    let line = "c44a5095-e082-58df-a277-d1c738113afd";
    let inspected = catalog::get(&national, edge)?.context("missing test edge")?;
    assert!(!inspected.memberships.iter().any(|item| item.id == line));
    let inferred = inspected
        .map_line_reference
        .context("missing map association")?;
    assert_eq!(inferred.line.id, line);
    assert_eq!(inferred.verification_status, "automatic_reference");
    assert_eq!(inferred.snapshot, national.manifest.snapshot);
    let raw = catalog::geometry(&db, line)?.unwrap();
    let full = line_display::geometry(&db, line)?.unwrap();
    let missing_part = catalog::geometry(&db, edge)?.unwrap();
    let parts = full["geometries"].as_array().unwrap();
    assert!(parts.len() > raw["geometries"].as_array().unwrap().len());
    assert!(parts.contains(&missing_part));

    let regions = national.admin_boundary("安徽", None)?;
    let regions = regions.as_array().context("missing boundary catalog")?;
    let region = regions
        .iter()
        .find(|item| item["name"] == "安徽省")
        .unwrap();
    let shape = national.admin_boundary("", region["id"].as_i64())?;
    assert!(matches!(
        shape["geometry"]["type"].as_str(),
        Some("Polygon" | "MultiPolygon")
    ));
    let marks = national.export_station_labels([114.8, 29.3, 119.7, 34.7])?;
    assert!(
        marks
            .as_array()
            .unwrap()
            .iter()
            .any(|mark| mark["mode"] == "rail")
    );

    let shanghai = Pack::open(&packs.join("shanghai-osm-202609-v4"))?;
    let db = shanghai.connection()?;
    let line = "e3c340f6-6f02-56dd-8229-cdad35f17efe";
    assert_eq!(line_display::service_group(&db, line)?.len(), 4);
    assert!(
        line_display::geometry(&db, line)?.unwrap()["geometries"]
            .as_array()
            .unwrap()
            .len()
            > 50
    );
    let history = line_history::read(&db, &shanghai.manifest.snapshot, line, Override::default())?;
    assert_eq!(history["events"].as_array().unwrap().len(), 7);
    assert_eq!(history["events"][0]["status"], "construction");
    assert_eq!(history["events"][6]["date"], "2007-12-29");
    assert_eq!(history["missing_edges"].as_array().map(Vec::len), Some(0));
    assert!(
        history["edges"]
            .as_object()
            .unwrap()
            .values()
            .all(|value: &Value| value["type"] == "LineString")
    );
    Ok(())
}
