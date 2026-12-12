//! Display-only Shanghai reference layers. They never enter the operating graph.
use crate::pack::Pack;
use anyhow::Result;
use geozero::{ToJson, wkb::Wkb};
use serde::Serialize;
use serde_json::Value;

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
}

#[derive(Serialize)]
struct Layer {
    kind: String,
    geometry: Value,
}

pub fn read(pack: &Pack) -> Result<Atlas> {
    let db = pack.connection()?;
    let mut atlas = Atlas {
        snapshot: pack.manifest.snapshot.clone(),
        tracks: vec![],
        base: vec![],
        truncated: false,
    };
    // Limit lookup by the indexed entity name, even for nationwide snapshots.
    let mut query=db.prepare(
        "SELECT e.id,e.name,e.status,e.source_ref,src.source_version,e.verification,e.confidence,g.wgs84_wkb
         FROM entity e JOIN geometry g ON e.id=g.entity_id JOIN edge ed ON ed.id=e.id
         JOIN source_object src ON e.source_ref=src.ref
         WHERE e.kind='metro' AND e.name GLOB '上海*号线' AND e.status IN ('construction','operating')
         AND g.min_x>=120.6 AND g.max_x<=122.3 AND g.min_y>=30.5 AND g.max_y<=31.9
         AND coalesce(json_extract(src.tags,'$.service'),'')=''
         ORDER BY e.name,e.id LIMIT 3001")?;
    let mut rows = query.query([])?;
    let mut bytes = 0;
    while let Some(row) = rows.next()? {
        let geometry = Wkb(row.get::<_, Vec<u8>>(7)?).to_json()?;
        bytes += geometry.len();
        if atlas.tracks.len() >= 3000 || bytes > 6 * 1024 * 1024 {
            atlas.truncated = true;
            break;
        }
        atlas.tracks.push(Track {
            id: row.get(0)?,
            name: row.get(1)?,
            status: row.get(2)?,
            source_ref: row.get(3)?,
            source_version: row.get(4)?,
            verification: row.get(5)?,
            confidence: row.get(6)?,
            geometry: serde_json::from_str(&geometry)?,
        });
    }
    if pack.manifest.source_schema < 3 {
        return Ok(atlas);
    }
    let mut query=db.prepare(
        "SELECT f.kind,f.wkb FROM base_spatial s CROSS JOIN base_feature f ON f.id=s.id
         WHERE s.max_x>=120.9 AND s.min_x<=122.0 AND s.max_y>=30.7 AND s.min_y<=31.65
         AND ((f.kind='base_water' AND (f.class='river' OR (f.class='water' AND s.max_x-s.min_x>0.012)))
           OR (f.kind='base_admin' AND f.class='6')
           OR (f.kind='base_road' AND f.class IN ('trunk','primary') AND (s.max_x-s.min_x+s.max_y-s.min_y)>0.007)
           OR (f.kind='base_green' AND f.class='park' AND s.max_x-s.min_x>0.004))
         ORDER BY f.kind='base_road',s.max_x-s.min_x+s.max_y-s.min_y DESC,f.id LIMIT 6501")?;
    let mut rows = query.query([])?;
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
