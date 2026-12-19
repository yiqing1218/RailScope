use crate::{catalog, external_data::Source, workspace::Override};
use anyhow::{Result, ensure};
use rusqlite::{Connection, OptionalExtension};
use serde::{Deserialize, Serialize};
use serde_json::Value;
use std::collections::{BTreeMap, BTreeSet};

#[derive(Deserialize, Serialize)]
struct Event {
    code: String,
    name: String,
    date: String,
    status: String,
    edge_ids: Vec<String>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    source: Option<Source>,
    #[serde(default, skip_serializing)]
    partial_edges: Vec<PartialEdge>,
}

#[derive(Deserialize)]
struct PartialEdge {
    edge_id: String,
    start: f64,
    end: f64,
}

#[derive(Serialize)]
struct DrawingEdge {
    edge_id: String,
    from_node: String,
    to_node: String,
    #[serde(skip_serializing_if = "Option::is_none")]
    interval: Option<[f64; 2]>,
}

#[derive(Deserialize, Serialize)]
struct History {
    source: Option<Source>,
    events: Vec<Event>,
}

#[derive(Deserialize)]
struct Seed {
    title: String,
    snapshots: Vec<String>,
    line_ids: Vec<String>,
    #[serde(default)]
    whole_line: bool,
    #[serde(flatten)]
    history: History,
}

const BUILT_IN: &[&str] = &[
    include_str!("line_history/shanghai-line-1.json"),
    include_str!("line_history/shanghai-line-3.json"),
    include_str!("line_history/shanghai-line-5.json"),
    include_str!("line_history/shanghai-line-7.json"),
    include_str!("line_history/shanghai-line-12.json"),
    include_str!("line_history/jinghu-high-speed.json"),
];

#[derive(Serialize)]
pub struct HistoryEntry {
    id: String,
    name: String,
    aliases: Vec<String>,
}

pub fn metro_index(
    db: &Connection,
    workspace: &Connection,
    snapshot: &str,
) -> Result<Vec<HistoryEntry>> {
    history_index(db, workspace, snapshot, Some([120.6, 30.5, 122.3, 31.9]), true)
}

pub fn history_index(
    db: &Connection,
    workspace: &Connection,
    snapshot: &str,
    bounds: Option<[f64; 4]>,
    urban_only: bool,
) -> Result<Vec<HistoryEntry>> {
    let [west, south, east, north] = bounds.unwrap_or([-180., -90., 180., 90.]);
    let mut available = db.prepare(
        "SELECT e.name FROM entity e JOIN geometry g ON g.entity_id=e.id
         WHERE e.id=?1 AND e.kind='line' AND (NOT ?2 OR e.class IN ('subway','light_rail','tram','monorail'))
         AND g.max_x>=?3 AND g.max_y>=?4 AND g.min_x<=?5 AND g.min_y<=?6",
    )?;
    let mut find = |id: &str| available.query_row(
        rusqlite::params![id,urban_only,west,south,east,north], |r| r.get::<_, String>(0)
    ).optional();
    let mut query = workspace.prepare(
        "SELECT entity, nullif(json_extract(payload,'$.name'),'') FROM overrides WHERE snapshot=?
         AND EXISTS (SELECT 1 FROM json_each(payload,'$.profile.sections') phase
           WHERE json_array_length(phase.value,'$.edge_ids')>0
             AND (json_extract(phase.value,'$.opened_on') IS NOT NULL
               OR json_array_length(phase.value,'$.events')>0))
         ORDER BY entity",
    )?;
    let mut overrides = BTreeMap::new();
    for row in query.query_map([snapshot], |row| {
        Ok((row.get::<_, String>(0)?, row.get::<_, Option<String>>(1)?))
    })? {
        let (id, name) = row?;
        if let Some(original) = find(&id)? {
            overrides.insert(id, name.unwrap_or(original));
        }
    }
    let mut result = Vec::new();
    for json in BUILT_IN {
        let seed: Seed = serde_json::from_str(json)?;
        if !seed.snapshots.iter().any(|id| id == snapshot) {
            continue;
        }
        let mut aliases = Vec::new();
        for id in seed.line_ids {
            if find(&id)?.is_some() {
                aliases.push(id);
            }
        }
        let Some(id) = aliases
            .iter()
            .find(|id| overrides.contains_key(*id))
            .or(aliases.first())
            .cloned()
        else {
            continue;
        };
        let name = overrides.remove(&id).unwrap_or(seed.title);
        aliases.retain(|alias| !overrides.contains_key(alias));
        result.push(HistoryEntry { id, name, aliases });
    }
    result.extend(overrides.into_iter().map(|(id, name)| HistoryEntry {
        aliases: vec![id.clone()],
        id,
        name,
    }));
    Ok(result)
}

fn built_in(db: &Connection, snapshot: &str, line_id: &str) -> Result<Option<Seed>> {
    for json in BUILT_IN {
        let mut seed: Seed = serde_json::from_str(json)?;
        if !seed.snapshots.iter().any(|id| id == snapshot)
            || !seed.line_ids.iter().any(|id| id == line_id)
        {
            continue;
        }
        if seed.whole_line {
            let mut query = db.prepare_cached(
                "SELECT DISTINCT e.id FROM line_member m JOIN entity e ON e.id=m.member_id
                 JOIN edge ON edge.id=e.id JOIN source_object s ON s.ref=e.source_ref
                 WHERE m.line_id=? AND e.kind='rail' AND e.status='operating'
                 AND COALESCE(json_extract(s.tags,'$.service'),'')='' ORDER BY e.id",
            )?;
            let edges = query
                .query_map([line_id], |row| row.get::<_, String>(0))?
                .collect::<rusqlite::Result<Vec<_>>>()?;
            ensure!(!edges.is_empty(), "当前快照没有可显示的线路历史区段");
            for event in &mut seed.history.events {
                event.edge_ids.clone_from(&edges);
            }
        }
        return Ok(Some(seed));
    }
    Ok(None)
}

/// Clip only the displayed alignment where the published phase boundary is
/// inside a physical edge. The canonical edge remains whole.
pub(crate) fn clip_line(geometry: Value, start: f64, end: f64) -> Result<Value> {
    ensure!(
        start >= 0.0 && start < end && end <= 1.0 && geometry["type"] == "LineString",
        "线路历史区段裁切引用无效"
    );
    let points: Vec<[f64; 2]> = serde_json::from_value(geometry["coordinates"].clone())?;
    let lengths = points
        .windows(2)
        .map(|pair| (pair[1][0] - pair[0][0]).hypot(pair[1][1] - pair[0][1]))
        .collect::<Vec<_>>();
    let total = lengths.iter().sum::<f64>();
    ensure!(total.is_finite() && total > 0., "线路历史区段几何为空");
    let mut result = Vec::new();
    let mut offset = 0.;
    for (pair, length) in points.windows(2).zip(lengths) {
        if length == 0. {
            continue;
        }
        let a = (start * total - offset).clamp(0., length) / length;
        let b = (end * total - offset).clamp(0., length) / length;
        if a < b {
            let point = |ratio: f64| {
                [
                    pair[0][0] + (pair[1][0] - pair[0][0]) * ratio,
                    pair[0][1] + (pair[1][1] - pair[0][1]) * ratio,
                ]
            };
            if result.is_empty() {
                result.push(point(a));
            }
            result.push(point(b));
        }
        offset += length;
    }
    ensure!(result.len() >= 2, "线路历史区段无法显示");
    Ok(serde_json::json!({"type":"LineString","coordinates":result}))
}

/// Date and lifecycle are attached to stable edges independently of service
/// timetables. One edge may change state as successive events take effect.
pub fn read(db: &Connection, snapshot: &str, line_id: &str, value: Override) -> Result<Value> {
    let row: Option<(String, Option<String>)> = db
        .query_row(
            "SELECT e.name,json_extract(s.tags,'$.colour') FROM entity e
             JOIN source_object s ON s.ref=e.source_ref WHERE e.id=? AND e.kind='line'",
            [line_id],
            |row| Ok((row.get(0)?, row.get(1)?)),
        )
        .optional()?;
    let Some((name, color)) = row else {
        return Ok(Value::Null);
    };
    let color = if value.color.is_empty() {
        color
    } else {
        Some(value.color.clone())
    };
    let has_name_override = !value.name.is_empty();
    let mut display_name = if value.name.is_empty() {
        name
    } else {
        value.name
    };
    let mut history = History {
        source: value.import_sources.get("sections").cloned(),
        events: Vec::new(),
    };
    if !value.profile.sections.is_empty() {
        for section in value.profile.sections {
            if let Some(date) = section
                .opened_on
                .filter(|date| !section.events.iter().any(|e| &e.date == date))
            {
                history.events.push(Event {
                    code: section.code.clone(),
                    name: section.name.clone(),
                    date,
                    status: "operating".into(),
                    edge_ids: section.edge_ids.clone(),
                    source: None,
                    partial_edges: Vec::new(),
                });
            }
            for event in section.events {
                history.events.push(Event {
                    code: section.code.clone(),
                    name: event.label.unwrap_or_else(|| section.name.clone()),
                    date: event.date,
                    status: event.status,
                    edge_ids: section.edge_ids.clone(),
                    source: None,
                    partial_edges: Vec::new(),
                });
            }
        }
    } else if let Some(seed) = built_in(db, snapshot, line_id)? {
        history = seed.history;
        if !has_name_override {
            display_name = seed.title;
        }
    }
    if history.events.is_empty() {
        return Ok(Value::Null);
    }
    history
        .events
        .sort_by(|a, b| a.date.cmp(&b.date).then(a.code.cmp(&b.code)));
    let mut edges = BTreeMap::new();
    let mut drawing_edges = BTreeMap::new();
    let mut endpoints = db.prepare_cached("SELECT from_node,to_node FROM edge WHERE id=?")?;
    let mut index_edge = |key: &str, id: &str, interval| -> Result<()> {
        if let Some((from_node, to_node)) = endpoints
            .query_row([id], |row| Ok((row.get(0)?, row.get(1)?)))
            .optional()?
        {
            drawing_edges.insert(
                key.to_owned(),
                DrawingEdge {
                    edge_id: id.to_owned(),
                    from_node,
                    to_node,
                    interval,
                },
            );
        }
        Ok(())
    };
    let mut missing = Vec::new();
    let mut seen = BTreeSet::new();
    let mut bytes = 0;
    for id in history.events.iter().flat_map(|event| &event.edge_ids) {
        if seen.insert(id) {
            if let Some(geometry) = catalog::geometry(db, id)? {
                bytes += geometry.to_string().len();
                ensure!(bytes <= 16 * 1024 * 1024, "线路历史几何超过 16 MiB");
                index_edge(id, id, None)?;
                edges.insert(id.clone(), geometry);
            } else {
                missing.push(id.clone());
            }
        }
    }
    for event in &mut history.events {
        for partial in &event.partial_edges {
            let key = format!(
                "{}@{:.8}-{:.8}",
                partial.edge_id, partial.start, partial.end
            );
            if edges.contains_key(&key) {
                event.edge_ids.push(key);
                continue;
            }
            let Some(geometry) = catalog::geometry(db, &partial.edge_id)? else {
                missing.push(partial.edge_id.clone());
                continue;
            };
            let geometry = clip_line(geometry, partial.start, partial.end)?;
            bytes += geometry.to_string().len();
            ensure!(bytes <= 16 * 1024 * 1024, "线路历史几何超过 16 MiB");
            index_edge(&key, &partial.edge_id, Some([partial.start, partial.end]))?;
            edges.insert(key.clone(), geometry);
            event.edge_ids.push(key);
        }
    }
    missing.sort_unstable();
    missing.dedup();
    Ok(serde_json::json!({
        "name": display_name, "color":color,
        "snapshot": snapshot, "source": history.source,
        "events": history.events, "edges": edges, "drawing_edges": drawing_edges, "missing_edges": missing,
    }))
}
