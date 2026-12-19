use crate::{catalog, pack::Pack};
use anyhow::{Context, Result, ensure};
use geozero::{ToJson, wkb::Wkb};
use rusqlite::{OptionalExtension, params};
use serde::{Deserialize, Serialize};
use serde_json::Value;
use std::collections::{BTreeMap, HashMap};

#[derive(Clone, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum Stroke {
    Natural,
    Straight,
    Angled,
    Rounded,
}

#[derive(Clone, Serialize, Deserialize)]
pub struct PortNote {
    pub left: Option<String>,
    pub right: Option<String>,
}

#[derive(Clone, Serialize, Deserialize)]
pub struct DrawingSettings {
    pub axis_deg: Option<f64>,
    pub body_start_m: Option<f64>,
    pub body_end_m: Option<f64>,
    pub body_scale: f64,
    pub left_scale: f64,
    pub right_scale: f64,
    pub track_spacing: f64,
    pub straighten: f64,
    #[serde(default)]
    pub strokes: BTreeMap<String, Stroke>,
    #[serde(default)]
    pub directions: BTreeMap<String, PortNote>,
    #[serde(default)]
    pub learn: bool,
    #[serde(default)]
    pub pins: BTreeMap<String, [f64; 2]>,
    #[serde(default)]
    pub detail: Option<f64>,
    #[serde(default)]
    pub free_alignment: bool,
    #[serde(default)]
    pub turnout_angle: Option<u8>,
    #[serde(default)]
    pub style: Option<Stroke>,
}

impl DrawingSettings {
    pub(crate) fn validate(&self) -> Result<()> {
        ensure!(
            self.turnout_angle.is_none_or(|v| matches!(v, 30 | 45 | 60))
                && self.pins.len() <= 128
                && self
                    .pins
                    .values()
                    .flatten()
                    .all(|v| (-2500.0..=2500.0).contains(v))
                && self.detail.is_none_or(|v| (0.0..=1.0).contains(&v))
                && self.strokes.len() <= 1800
                && self.directions.len() <= 500
                && self
                    .strokes
                    .keys()
                    .chain(self.directions.keys())
                    .chain(self.pins.keys())
                    .all(|id| !id.is_empty()
                        && id.len() <= 128
                        && !id.chars().any(char::is_control))
                && self
                    .directions
                    .values()
                    .all(
                        |note| [&note.left, &note.right].into_iter().flatten().all(|s| s
                            .chars()
                            .count()
                            <= 32
                            && !s.chars().any(char::is_control))
                    ),
            "站场线型或去向标注无效"
        );
        ensure!(
            self.axis_deg.is_none_or(|a| (-90.0..=90.0).contains(&a))
                && (0.35..=2.0).contains(&self.body_scale)
                && (0.35..=3.0).contains(&self.left_scale)
                && (0.35..=3.0).contains(&self.right_scale)
                && (0.75..=3.0).contains(&self.track_spacing)
                && (0.0..=1.0).contains(&self.straighten),
            "站场图面参数超出范围"
        );
        match (self.body_start_m, self.body_end_m) {
            (None, None) => Ok(()),
            (Some(start), Some(end))
                if (-5000.0..=4900.0).contains(&start)
                    && (start + 100.0..=5000.0).contains(&end) =>
            {
                Ok(())
            }
            _ => anyhow::bail!("两条站身界线须相差至少 100 米"),
        }
    }
}

#[derive(Serialize)]
pub struct Layout {
    station_id: String,
    name: String,
    snapshot: String,
    mode: &'static str,
    center: [f64; 2],
    radius_m: u32,
    objects: Vec<LayoutObject>,
    nodes: BTreeMap<String, [f64; 2]>,
    lines: BTreeMap<String, LayoutLine>,
    truncated: bool,
}

#[derive(Serialize)]
struct LayoutLine {
    origin_point: Option<[f64; 2]>,
    destination_point: Option<[f64; 2]>,
    name: String,
    origin: Option<String>,
    destination: Option<String>,
    source_ref: String,
    source_version: u32,
    verification: String,
    confidence: String,
    edges: Vec<String>,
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
    node_id: Option<String>,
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
           src.source_version,src.tags,ed.from_node,ed.to_node,ed.meters,g.wgs84_wkb,
           from_n.longitude,from_n.latitude,to_n.longitude,to_n.latitude,from_n.source_ref,to_n.source_ref
         FROM spatial s CROSS JOIN geometry g ON g.rowid=s.rowid
         JOIN entity e ON e.id=g.entity_id JOIN source_object src ON src.ref=e.source_ref
         LEFT JOIN edge ed ON ed.id=e.id
         LEFT JOIN node from_n ON from_n.id=ed.from_node
         LEFT JOIN node to_n ON to_n.id=ed.to_node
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
    let mut nodes = BTreeMap::new();
    let mut equipment_nodes: HashMap<String, Option<String>> = HashMap::new();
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
        let from_node: Option<String> = row.get(10)?;
        let to_node: Option<String> = row.get(11)?;
        for (node, offset) in [(&from_node, 14), (&to_node, 16)] {
            if let Some(node) = node {
                nodes.insert(node.clone(), [row.get(offset)?, row.get(offset + 1)?]);
                let source = row.get::<_, String>(18 + (offset - 14) / 2)?;
                let entry = equipment_nodes
                    .entry(source)
                    .or_insert_with(|| Some(node.clone()));
                if entry.as_ref() != Some(node) {
                    *entry = None;
                }
            }
        }
        bytes += geometry_json.len();
        objects.push(LayoutObject {
            node_id: None,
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
            from_node,
            to_node,
            meters: row.get(12)?,
            geometry,
        });
    }
    for object in &mut objects {
        if matches!(object.kind, "switch" | "signal" | "buffer_stop") {
            object.node_id = equipment_nodes.get(&object.source_ref).cloned().flatten();
        }
    }
    // Membership is explicit. A nearby or intersecting line provides no evidence.
    let ids: Vec<_> = objects
        .iter()
        .filter(|object| object.meters.is_some())
        .map(|o| &o.id)
        .collect();
    let mut lines: BTreeMap<String, LayoutLine> = BTreeMap::new();
    let mut membership = db.prepare(
        "SELECT DISTINCT l.id,l.name,json_extract(src.tags,'$.from'),json_extract(src.tags,'$.to'),
            l.source_ref,src.source_version,l.verification,l.confidence,m.member_id
         FROM json_each(?1) item CROSS JOIN line_member m ON m.member_id=item.value
         JOIN entity l ON l.id=m.line_id JOIN source_object src ON src.ref=l.source_ref
         WHERE l.class IN ('railway','subway','tram','light_rail') ORDER BY l.id,m.member_id",
    )?;
    let mut rows = membership.query([serde_json::to_string(&ids)?])?;
    while let Some(row) = rows.next()? {
        let line = lines.entry(row.get(0)?).or_insert(LayoutLine {
            origin_point: None,
            destination_point: None,
            name: row.get(1)?,
            origin: row.get(2)?,
            destination: row.get(3)?,
            source_ref: row.get(4)?,
            source_version: row.get(5)?,
            verification: row.get(6)?,
            confidence: row.get(7)?,
            edges: Vec::new(),
        });
        line.edges.push(row.get(8)?);
    }
    // Station names can repeat. Only use a geographically unambiguous cluster
    // inside the actual line envelope to orient its two public endpoint names.
    let mut endpoint = db.prepare(
        "SELECT (min(g.min_x)+max(g.max_x))/2,(min(g.min_y)+max(g.max_y))/2
         FROM entity e JOIN geometry g ON g.entity_id=e.id JOIN geometry line ON line.entity_id=?1
         WHERE e.kind='station' AND e.name IN (?2,?2||'站')
           AND g.min_x<=line.max_x+0.012 AND g.max_x>=line.min_x-0.012
           AND g.min_y<=line.max_y+0.012 AND g.max_y>=line.min_y-0.012
         HAVING count(*)>0 AND max(g.max_x)-min(g.min_x)<0.02 AND max(g.max_y)-min(g.min_y)<0.02",
    )?;
    for (key, line) in &mut lines {
        let mut locate = |name: Option<&str>| -> rusqlite::Result<Option<[f64; 2]>> {
            let Some(name) = name.filter(|s| !s.is_empty()) else {
                return Ok(None);
            };
            endpoint
                .query_row(params![key, name], |r| Ok([r.get(0)?, r.get(1)?]))
                .optional()
        };
        line.origin_point = locate(line.origin.as_deref())?;
        line.destination_point = locate(line.destination.as_deref())?;
    }
    Ok(Layout {
        lines,
        station_id: station.id,
        name: station.name,
        snapshot: pack.manifest.snapshot.clone(),
        mode,
        center,
        radius_m,
        objects,
        nodes,
        truncated,
    })
}
