//! Display-only urban rail snapshot layers.
use crate::pack::Pack;
use anyhow::Result;
use geozero::{ToJson, wkb::Wkb};
use serde::Serialize;
use serde_json::Value;
type Bounds = [f64; 4];

const SHANGHAI: Bounds = [120.6, 30.5, 122.3, 31.9];

#[derive(Serialize)]
pub struct PaletteRoute {
    id: String,
    name: String,
    code: String,
    network: String,
    colors: Vec<PaletteSource>,
}

#[derive(Serialize)]
struct PaletteSource {
    color: String,
    source: String,
}

/// Read the same route and route-master colors used by the map's service layers.
pub fn urban_palette(pack: &Pack) -> Result<Vec<PaletteRoute>> {
    let db = pack.connection()?;
    let has_tracks = pack.manifest.source_schema >= 3;
    let sql = if has_tracks {
        "WITH paint AS MATERIALIZED (
            SELECT DISTINCT service_id,colour,COALESCE(colour_source_ref,route_ref) AS source
            FROM metro_service_track WHERE colour IS NOT NULL
         )
         SELECT e.id,e.name,coalesce(json_extract(o.tags,'$.ref'),''),
                paint.colour,paint.source,json_extract(o.tags,'$.colour'),o.ref,
                coalesce(nullif(json_extract(o.tags,'$.network:zh'),''),nullif(json_extract(o.tags,'$.network'),''),
                         json_extract(o.tags,'$.operator'),'')
         FROM entity e JOIN source_object o ON o.ref=e.source_ref
         LEFT JOIN paint ON paint.service_id=e.id"
    } else {
        "SELECT e.id,e.name,coalesce(json_extract(o.tags,'$.ref'),''),
                NULL,NULL,json_extract(o.tags,'$.colour'),o.ref,
                coalesce(nullif(json_extract(o.tags,'$.network:zh'),''),nullif(json_extract(o.tags,'$.network'),''),
                         json_extract(o.tags,'$.operator'),'')
         FROM entity e JOIN source_object o ON o.ref=e.source_ref"
    };
    let mut query = db.prepare(&format!(
        "{sql}
         WHERE e.kind='line' AND (e.class IN ('subway','light_rail','monorail','tram')
           OR (e.class IN ('train','railway') AND (e.name LIKE '上海磁浮%'
             OR e.name LIKE '市域机场线%' OR e.name LIKE '崇明线%'
             OR json_extract(o.tags,'$.network') LIKE '上海市域%')))
         ORDER BY e.id"
    ))?;
    let mut rows = query.query([])?;
    let mut routes = Vec::<PaletteRoute>::new();
    while let Some(row) = rows.next()? {
        let id: String = row.get(0)?;
        if routes.last().is_none_or(|route| route.id != id) {
            routes.push(PaletteRoute {
                id,
                name: row.get(1)?,
                code: row.get(2)?,
                network: row.get(7)?,
                colors: vec![],
            });
        }
        let map_color = row.get::<_, Option<String>>(3)?;
        let route_color = row.get::<_, Option<String>>(5)?;
        let map = map_color
            .as_deref()
            .and_then(crate::precision::normalized_colour);
        let route = route_color
            .as_deref()
            .and_then(crate::precision::normalized_colour);
        let source = if map.is_some() {
            row.get::<_, String>(4)?
        } else {
            row.get::<_, String>(6)?
        };
        if let Some(color) = map.or(route) {
            if let Some(record) = routes.last_mut() {
                if !record
                    .colors
                    .iter()
                    .any(|entry| entry.color == color && entry.source == source)
                {
                    record.colors.push(PaletteSource { color, source });
                }
            }
        }
    }
    Ok(routes)
}

#[derive(Serialize)]
pub struct Network {
    name: String,
    bounds: Bounds,
    lines: u32,
}

pub fn networks(pack: &Pack) -> Result<Vec<Network>> {
    let db = pack.connection()?;
    let mut query = db.prepare(
        "WITH routes AS (
          SELECT coalesce(nullif(json_extract(s.tags,'$.network:zh'),''),nullif(json_extract(s.tags,'$.network'),''),nullif(json_extract(s.tags,'$.operator'),'')) AS system,
            coalesce(nullif(json_extract(s.tags,'$.ref'),''),e.name) AS line,g.min_x,g.min_y,g.max_x,g.max_y
          FROM entity e JOIN source_object s ON s.ref=e.source_ref JOIN geometry g ON g.entity_id=e.id
          WHERE e.kind='line' AND e.class IN ('subway','light_rail','tram','monorail'))
         SELECT system,min(min_x),min(min_y),max(max_x),max(max_y),count(DISTINCT line)
         FROM routes WHERE system IS NOT NULL GROUP BY system ORDER BY system")?;
    let rows = query
        .query_map([], |r| {
            Ok(Network {
                name: r.get(0)?,
                bounds: [r.get(1)?, r.get(2)?, r.get(3)?, r.get(4)?],
                lines: r.get(5)?,
            })
        })?
        .collect::<rusqlite::Result<Vec<_>>>()?;
    Ok(rows)
}

#[derive(Serialize)]
pub struct Atlas {
    snapshot: String,
    tracks: Vec<Track>,
    base: Vec<Layer>,
    truncated: bool,
}

#[derive(Serialize)]
struct Track {
    id: String,
    name: String,
    status: String,
    source_ref: String,
    source_version: u32,
    verification: String,
    confidence: String,
    geometry: Value,
    from_node: String,
    to_node: String,
    start_date: Option<String>,
    color: Option<String>,
}

#[derive(Serialize)]
struct Layer {
    kind: String,
    geometry: Value,
}

pub fn read(pack: &Pack) -> Result<Atlas> {
    read_area(pack, SHANGHAI, true, true)
}

pub fn read_area(pack: &Pack, bounds: Bounds, shanghai: bool, include_base: bool) -> Result<Atlas> {
    let [west, south, east, north] = bounds;
    anyhow::ensure!(
        bounds.iter().all(|v| v.is_finite())
            && west >= -180.
            && east <= 180.
            && south >= -85.
            && north <= 85.
            && west < east
            && south < north
            && east - west <= 6.
            && north - south <= 6.,
        "请选择城市或将地图放大到市域范围"
    );
    let db = pack.connection()?;
    let mut atlas = Atlas {
        snapshot: pack.manifest.snapshot.clone(),
        tracks: vec![],
        base: vec![],
        truncated: false,
    };
    // The Shanghai overlay admits specific suburban projects tagged as rail,
    // not national main lines crossing the same map bounds.
    let mut query=db.prepare(
        "SELECT e.id,e.name,e.status,e.source_ref,src.source_version,e.verification,e.confidence,g.wgs84_wkb,
                ed.from_node,ed.to_node,CAST(json_extract(src.tags,'$.start_date') AS TEXT),CAST(json_extract(src.tags,'$.colour') AS TEXT)
         FROM spatial s CROSS JOIN geometry g ON g.rowid=s.rowid
         JOIN entity e ON e.id=g.entity_id JOIN edge ed ON ed.id=e.id
         JOIN source_object src ON e.source_ref=src.ref
         WHERE s.max_x>=?1 AND s.max_y>=?2 AND s.min_x<=?3 AND s.min_y<=?4
           AND (e.kind='metro' OR (?5 AND e.kind='rail' AND e.class<>'high_speed' AND
             (e.name IN ('嘉闵线','南枫线','上海轨道交通南枫线','上海示范区线','崇明线','金山铁路','沪苏嘉城际铁路',
                '南汇线','南汇线东站支线')
              OR e.name LIKE '%机场联络线%' OR e.name LIKE '%南汇支线%' OR e.name LIKE '%两港快线%')))
           AND coalesce(json_extract(src.tags,'$.service'),'')=''
         ORDER BY e.status NOT IN ('construction','planned'),e.name,e.id LIMIT 16001")?;
    let mut rows = query.query(rusqlite::params![west, south, east, north, shanghai])?;
    let mut bytes = 0;
    while let Some(row) = rows.next()? {
        let geometry = Wkb(row.get::<_, Vec<u8>>(7)?).to_json()?;
        bytes += geometry.len();
        if atlas.tracks.len() >= 16000 || bytes > 18 * 1024 * 1024 {
            atlas.truncated = true;
            break;
        }
        let status: String = row.get(2)?;
        let date: Option<String> = row.get(10)?;
        let start_date = date.filter(|d| {
            status == "operating"
                && d.len() == 10
                && chrono::NaiveDate::parse_from_str(d, "%Y-%m-%d").is_ok()
        });
        atlas.tracks.push(Track {
            id: row.get(0)?,
            name: row.get(1)?,
            status,
            source_ref: row.get(3)?,
            source_version: row.get(4)?,
            verification: row.get(5)?,
            confidence: row.get(6)?,
            geometry: serde_json::from_str(&geometry)?,
            from_node: row.get(8)?,
            to_node: row.get(9)?,
            start_date,
            color: row.get(11)?,
        });
    }
    if !include_base || pack.manifest.source_schema < 3 {
        return Ok(atlas);
    }
    let mut query=db.prepare(
        "SELECT f.kind,f.wkb FROM base_spatial s CROSS JOIN base_feature f ON f.id=s.id
         WHERE s.max_x>=?1 AND s.max_y>=?2 AND s.min_x<=?3 AND s.min_y<=?4
         AND ((f.kind='base_water' AND (f.class='river' OR (f.class='water' AND s.max_x-s.min_x>0.012)))
           OR (f.kind='base_admin' AND f.class='6')
           OR (f.kind='base_road' AND f.class IN ('trunk','primary') AND (s.max_x-s.min_x+s.max_y-s.min_y)>0.007)
           OR (f.kind='base_green' AND f.class='park' AND s.max_x-s.min_x>0.004))
         ORDER BY f.kind='base_road',s.max_x-s.min_x+s.max_y-s.min_y DESC,f.id LIMIT 6501")?;
    let mut rows = query.query(rusqlite::params![west, south, east, north])?;
    let mut size = 0;
    while let Some(row) = rows.next()? {
        let geometry = Wkb(row.get::<_, Vec<u8>>(1)?).to_json()?;
        size += geometry.len();
        if atlas.base.len() >= 6500 || size > 6 * 1024 * 1024 {
            atlas.truncated = true;
            break;
        }
        atlas.base.push(Layer {
            kind: row.get(0)?,
            geometry: serde_json::from_str(&geometry)?,
        });
    }
    Ok(atlas)
}
