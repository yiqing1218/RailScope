use crate::{catalog, pack::Pack};
use anyhow::{Context, Result, ensure};
use geozero::{ToJson, wkb::Wkb};
use rusqlite::params;
use serde::Serialize;
use serde_json::Value;
use std::collections::HashMap;

#[derive(Serialize)]
pub struct Layout {
    station_id: String,
    name: String,
    snapshot: String,
    mode: &'static str,
    center: [f64; 2],
    radius_m: u32,
    objects: Vec<LayoutObject>,
    truncated: bool,
}

#[derive(Serialize)]
struct LayoutObject {
    id: String,
    kind: &'static str,
    mode: Option<String>,
    name: String,
    reference: Option<String>,
    status: String,
    source_ref: String,
    source_version: u32,
    verification: String,
    confidence: String,
    station_evidence: Option<String>,
    from_node: Option<String>,
    to_node: Option<String>,
    meters: Option<f64>,
    geometry: Value,
}

fn track_kind(tags: &Value) -> &'static str {
    match (tags["service"].as_str(), tags["usage"].as_str()) {
        (Some("yard"), _) => "yard",
        (Some("siding"), _) => "siding",
        (Some("spur"), _) => "spur",
        (Some("crossover"), _) => "crossover",
        (None | Some(""), Some("main")) => "main",
        _ => "track",
    }
}

/// A survey window around a catalogued site. Membership is displayed only
/// where the catalog has evidence. Track linework never creates a connection.
pub fn read(pack: &Pack, id: &str, radius_m: u32) -> Result<Layout> {
    ensure!(
        (500..=4000).contains(&radius_m),
        "站场范围应在 500 至 4000 米之间"
    );
    let site = catalog::get(pack, id)?
        .and_then(|entity| entity.site.map(|site| (entity.summary, site)))
        .context("当前快照没有可用的铁路场站")?;
    let (station, site) = site;
    let mode = if site.role == "metro" {
        "metro"
    } else {
        "rail"
    };
    let [west, south, east, north] = station.bounds;
    let center = [(west + east) * 0.5, (south + north) * 0.5];
    let delta_lat = f64::from(radius_m) / 111_195.0;
    let delta_lon = delta_lat / center[1].to_radians().cos().max(0.1);
    let associated: HashMap<_, _> = site
        .areas
        .into_iter()
        .map(|area| (area.object.id, area.evidence.to_owned()))
        .collect();
    let db = pack.connection()?;
    let mut query = db.prepare(
        "SELECT e.id,e.kind,e.class,e.name,e.status,e.source_ref,e.verification,e.confidence,
           src.source_version,src.tags,ed.from_node,ed.to_node,ed.meters,g.wgs84_wkb
         FROM spatial s CROSS JOIN geometry g ON g.rowid=s.rowid
         JOIN entity e ON e.id=g.entity_id JOIN source_object src ON src.ref=e.source_ref
         LEFT JOIN edge ed ON ed.id=e.id
         WHERE s.max_x>=?1 AND s.max_y>=?2 AND s.min_x<=?3 AND s.min_y<=?4
           AND g.wgs84_wkb IS NOT NULL AND
           ((e.kind IN ('rail','metro') AND ed.id IS NOT NULL) OR
           (e.kind IN ('station','facility') AND e.class IN
            ('platform','switch','signal','buffer_stop','station_building','station_area','railway_land'))
           OR e.id=?5)
         ORDER BY CASE WHEN e.id=?5 THEN 0 WHEN ed.id IS NULL THEN 1 ELSE 2 END,
           abs((g.min_x+g.max_x)/2-?6)*?8+abs((g.min_y+g.max_y)/2-?7),e.id
         LIMIT 1801",
    )?;
    let mut rows = query.query(params![
        center[0] - delta_lon,
        center[1] - delta_lat,
        center[0] + delta_lon,
        center[1] + delta_lat,
        id,
        center[0],
        center[1],
        center[1].to_radians().cos(),
    ])?;
    let mut objects = Vec::new();
    let mut bytes = 0;
    let mut truncated = false;
    while let Some(row) = rows.next()? {
        if objects.len() >= 1800 || bytes >= 5 * 1024 * 1024 {
            truncated = true;
            break;
        }
        let id: String = row.get(0)?;
        let kind: String = row.get(1)?;
        let class: String = row.get(2)?;
        let tags: Value = serde_json::from_str(&row.get::<_, String>(9)?)?;
        let object_mode = match kind.as_str() {
            "rail" | "metro" => Some(kind.clone()),
            _ if tags["subway"] == "yes" || tags["station"] == "subway" => Some("metro".into()),
            _ if tags["train"] == "yes" => Some("rail".into()),
            _ => None,
        };
        let geometry_json = Wkb(row.get::<_, Vec<u8>>(13)?).to_json()?;
        if bytes + geometry_json.len() > 5 * 1024 * 1024 {
            truncated = true;
            continue;
        }
        let geometry: Value = serde_json::from_str(&geometry_json)?;
        let shape = geometry["type"].as_str().unwrap_or("");
        let kind = match (kind.as_str(), class.as_str(), shape) {
            ("rail" | "metro", _, "LineString") => track_kind(&tags),
            (_, "platform", "Polygon" | "MultiPolygon") => "platform",
            (_, "platform", "LineString" | "MultiLineString" | "Point") => "platform_source",
            (_, "station_building", "Polygon" | "MultiPolygon") => "building",
            (_, "station_area", "Polygon" | "MultiPolygon") => "boundary",
            (_, "railway_land", "Polygon" | "MultiPolygon") => "railway_land",
            (_, "switch", "Point") => "switch",
            (_, "signal", "Point") => "signal",
            (_, "buffer_stop", "Point") => "buffer_stop",
            (_, _, "Point") if id == station.id => "station",
            (_, _, "Polygon" | "MultiPolygon") if id == station.id => "boundary",
            _ => continue,
        };
        let station_evidence = associated.get(&id).cloned();
        bytes += geometry_json.len();
        objects.push(LayoutObject {
            id,
            kind,
            mode: object_mode,
            name: row.get(3)?,
            reference: tags["ref"]
                .as_str()
                .filter(|r| !r.is_empty())
                .map(str::to_owned),
            status: row.get(4)?,
            source_ref: row.get(5)?,
            verification: row.get(6)?,
            confidence: row.get(7)?,
            source_version: row.get(8)?,
            station_evidence,
            from_node: row.get(10)?,
            to_node: row.get(11)?,
            meters: row.get(12)?,
            geometry,
        });
    }
    Ok(Layout {
        station_id: station.id,
        name: station.name,
        snapshot: pack.manifest.snapshot.clone(),
        mode,
        center,
        radius_m,
        objects,
        truncated,
    })
}
