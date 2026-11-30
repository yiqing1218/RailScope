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
}

#[derive(Deserialize, Serialize)]
struct History {
    source: Option<Source>,
    events: Vec<Event>,
}

const SHANGHAI_LINE_1: [&str; 4] = [
    "ac200889-1ad7-5bd3-834c-78cf69253edc",
    "e3c340f6-6f02-56dd-8229-cdad35f17efe",
    "0d28e39d-a311-5e85-b03e-5e603acbb774",
    "408e1caa-58f5-5cc5-b0b5-48d0633616df",
];

/// Date and lifecycle are attached to stable edges independently of service
/// timetables. One edge may change state as successive events take effect.
pub fn read(db: &Connection, snapshot: &str, line_id: &str, value: Override) -> Result<Value> {
    let name: Option<String> = db
        .query_row(
            "SELECT name FROM entity WHERE id=? AND kind='line'",
            [line_id],
            |row| row.get(0),
        )
        .optional()?;
    let Some(name) = name else {
        return Ok(Value::Null);
    };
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
                });
            }
            for event in section.events {
                history.events.push(Event {
                    code: section.code.clone(),
                    name: event.label.unwrap_or_else(|| section.name.clone()),
                    date: event.date,
                    status: event.status,
                    edge_ids: section.edge_ids.clone(),
                });
            }
        }
    } else if matches!(snapshot, "shanghai-osm-202609-v4" | "china-osm-202609-v3")
        && SHANGHAI_LINE_1.contains(&line_id)
    {
        history = serde_json::from_str(include_str!("line_history/shanghai-line-1.json"))?;
        display_name = "上海地铁1号线".into();
    }
    if history.events.is_empty() {
        return Ok(Value::Null);
    }
    history
        .events
        .sort_by(|a, b| a.date.cmp(&b.date).then(a.code.cmp(&b.code)));
    let mut edges = BTreeMap::new();
    let mut missing = Vec::new();
    let mut seen = BTreeSet::new();
    let mut bytes = 0;
    for id in history.events.iter().flat_map(|event| &event.edge_ids) {
        if seen.insert(id) {
            if let Some(geometry) = catalog::geometry(db, id)? {
                bytes += geometry.to_string().len();
                ensure!(bytes <= 16 * 1024 * 1024, "线路历史几何超过 16 MiB");
                edges.insert(id, geometry);
            } else {
                missing.push(id);
            }
        }
    }
    Ok(serde_json::json!({
        "name": display_name,
        "snapshot": snapshot, "source": history.source,
        "events": history.events, "edges": edges, "missing_edges": missing,
    }))
}
