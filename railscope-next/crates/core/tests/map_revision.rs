use anyhow::{Context, Result};
use railscope_next_core::{
    catalog, line_display, line_history,
    pack::Pack,
    station_layout,
    workspace::{self, Override},
};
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

    let jinghu = "018e93ad-93a7-57f5-a251-a0469eeaf47a";
    let history = line_history::read(
        &db,
        &national.manifest.snapshot,
        jinghu,
        Override::default(),
    )?;
    assert_eq!(history["events"][0]["date"], "2008-04-18");
    assert_eq!(history["events"][1]["date"], "2011-06-30");
    assert!(history["edges"].as_object().unwrap().len() > 1000);
    let marks = national.focus_station_marks(&[jinghu.to_owned()], &[])?;
    assert!(
        marks
            .as_array()
            .unwrap()
            .iter()
            .any(|mark| mark["name"] == "北京南")
    );

    let shanghai = Pack::open(&packs.join("shanghai-osm-202609-v4"))?;
    let db = shanghai.connection()?;
    let workspace = rusqlite::Connection::open_in_memory()?;
    workspace::initialize(&workspace)?;
    let snapshot = &shanghai.manifest.snapshot;
    let index = serde_json::to_value(line_history::metro_index(&db, &workspace, snapshot)?)?;
    let line7 = "bbf6ad05-8266-5fa5-990f-f585dae1745f";
    let named: Vec<_> = index
        .as_array()
        .unwrap()
        .iter()
        .filter(|line| line["name"] == "上海地铁7号线")
        .collect();
    assert_eq!(named.len(), 1);
    assert_eq!(named[0]["aliases"].as_array().unwrap().len(), 2);
    let line7 = line_history::read(&db, snapshot, line7, Override::default())?;
    let events = line7["events"].as_array().unwrap();
    assert_eq!(events.len(), 3);
    assert_eq!(events[0]["status"], "construction");
    assert_eq!(events[0]["edge_ids"], events[1]["edge_ids"]);
    let drawing = line7["drawing_edges"].as_object().unwrap();
    let cut = drawing
        .values()
        .find(|edge| edge["interval"].is_array())
        .unwrap();
    assert!(
        cut["edge_id"].is_string() && cut["from_node"].is_string() && cut["to_node"].is_string()
    );
    assert_eq!(events[2]["date"], "2010-12-28");
    assert!(line7["missing_edges"].as_array().unwrap().is_empty());

    let hongqiao = station_layout::read(&shanghai, "8806f39b-9cd5-5bf3-b216-36690d6f59d5", 1500)?;
    let layout = serde_json::to_value(hongqiao)?;
    let objects = layout["objects"].as_array().unwrap();
    let line = &layout["lines"][jinghu];
    assert_eq!(line["origin"], "北京南");
    assert_eq!(line["destination"], "上海虹桥");
    assert!(
        line["edges"]
            .as_array()
            .unwrap()
            .iter()
            .all(|id| objects.iter().any(|part| part["id"] == *id))
    );
    let atlas = serde_json::to_value(railscope_next_core::metro_atlas::read(&shanghai)?)?;
    assert!(!atlas["base"].as_array().unwrap().is_empty());
    for kind in ["operating", "construction"] {
        assert!(
            atlas["tracks"]
                .as_array()
                .unwrap()
                .iter()
                .any(|track| track["name"] == "上海地铁12号线" && track["status"] == kind)
        );
    }
    for pack in [&national, &shanghai] {
        let twelve = line_history::read(
            &pack.connection()?,
            &pack.manifest.snapshot,
            "bc9d7875-285b-5eb0-956f-8b34bc711473",
            Override::default(),
        )?;
        assert_eq!(twelve["events"][3]["date"], "2022-12-16");
        assert_eq!(twelve["events"][3]["status"], "construction");
        assert_eq!(twelve["missing_edges"].as_array().map(Vec::len), Some(0));
    }
    for track in objects.iter().filter(|part| part["meters"].is_number()) {
        assert!(layout["nodes"][track["from_node"].as_str().unwrap()].is_array());
        assert!(layout["nodes"][track["to_node"].as_str().unwrap()].is_array());
    }
    assert!(!layout["truncated"].as_bool().unwrap());
    assert!(objects.iter().any(|part| part["kind"] == "switch"));
    assert!(
        objects
            .iter()
            .any(|part| part["kind"] == "switch" && part["node_id"].is_string())
    );
    assert!(objects.iter().any(|part| part["meters"].is_number()
        && part["from_node"].is_string()
        && part["to_node"].is_string()));
    assert!(objects.iter().any(|part| part["kind"] == "platform"));
    assert!(
        objects
            .iter()
            .filter(|part| part["kind"] == "platform")
            .all(|part| matches!(
                part["geometry"]["type"].as_str(),
                Some("Polygon" | "MultiPolygon")
            ) && part["source_ref"].is_string()
                && part["source_version"].is_number())
    );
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
    let line = "7d0ac3c7-b38a-5428-9515-7afb3f89bce0";
    let history = line_history::read(&db, &shanghai.manifest.snapshot, line, Override::default())?;
    assert_eq!(history["events"][0]["date"], "2000-12-26");
    assert_eq!(history["events"][1]["date"], "2006-12-18");
    let left = history["events"][0]["edge_ids"]
        .as_array()
        .unwrap()
        .last()
        .unwrap()
        .as_str()
        .unwrap();
    let right = history["events"][1]["edge_ids"]
        .as_array()
        .unwrap()
        .last()
        .unwrap()
        .as_str()
        .unwrap();
    assert!(left.contains('@') && right.contains('@'));
    assert_eq!(
        history["edges"][left]["coordinates"]
            .as_array()
            .unwrap()
            .last(),
        history["edges"][right]["coordinates"]
            .as_array()
            .unwrap()
            .first()
    );

    let lines = line_display::service_group(&db, line)?
        .into_iter()
        .map(|item| item.id)
        .collect::<Vec<_>>();
    let marks = shanghai.focus_station_marks(&lines, &[])?;
    let marks = marks.as_array().unwrap();
    assert!(marks.len() >= 29);
    for name in ["上海南站", "江湾镇", "江杨北路"] {
        assert!(
            marks
                .iter()
                .any(|mark| mark["name"] == name && mark["mode"] == "metro"),
            "{name}"
        );
    }
    for line in [
        "a840959e-97d3-55c2-8aed-ecf47bc6062d",
        "2325b1c6-40d9-5b08-83b7-6aa8a26e4268",
    ] {
        let history =
            line_history::read(&db, &shanghai.manifest.snapshot, line, Override::default())?;
        assert_eq!(history["events"].as_array().unwrap().len(), 4);
        assert_eq!(history["events"][2]["status"], "construction");
        assert_eq!(history["events"][3]["date"], "2018-12-30");
        assert_eq!(history["missing_edges"].as_array().unwrap().len(), 0);
    }
    Ok(())
}
