//! Indexed, read-only imports of the dated plan and published development records.
use anyhow::{Result, ensure};
use rusqlite::{Connection, OpenFlags, OptionalExtension, Row, params};
use serde::Deserialize;
use serde_json::{Value, json};
use std::path::Path;

#[derive(Deserialize)]
#[serde(tag = "action", rename_all = "snake_case")]
pub enum Request {
    Status,
    Runs {
        day: String,
        query: String,
        category: String,
        offset: u32,
    },
    Run {
        id: String,
    },
    Frame {
        day: String,
        seconds: i64,
    },
    History {
        city: Option<String>,
    },
    Line {
        id: String,
    },
    StationEvidence { name: String, line_ids: Vec<String> },
    StationDay {
        id: String,
        day: String,
        offset: u32,
        snapshot: Option<String>,
        line_id: Option<String>,
    },
}

fn read_json(row: &Row<'_>, col: usize) -> rusqlite::Result<Value> {
    let text: Option<String> = row.get(col)?;
    Ok(text
        .and_then(|value| serde_json::from_str(&value).ok())
        .unwrap_or(Value::Null))
}

fn column(row: &Row<'_>, col: usize) -> rusqlite::Result<Option<String>> {
    row.get(col)
}

fn dates(db: &Connection) -> Result<Value> {
    let mut stmt = db.prepare("SELECT day,count(*),sum(corridor IS NOT NULL) FROM run WHERE record='dated_plan' GROUP BY day ORDER BY day")?;
    let days = stmt
        .query_map([], |r| {
            Ok(json!({"day":column(r,0)?,"runs":r.get::<_,u32>(1)?,"bound":r.get::<_,u32>(2)?}))
        })?
        .collect::<rusqlite::Result<Vec<_>>>()?;
    let mut stmt = db
        .prepare("SELECT DISTINCT category FROM run WHERE record='dated_plan' ORDER BY category")?;
    let categories = stmt
        .query_map([], |r| r.get::<_, String>(0))?
        .collect::<rusqlite::Result<Vec<_>>>()?;
    let mut stmt = db.prepare("SELECT DISTINCT city FROM line WHERE mode='metro' ORDER BY city")?;
    let cities = stmt
        .query_map([], |r| r.get::<_, String>(0))?
        .collect::<rusqlite::Result<Vec<_>>>()?;
    let mut stmt = db.prepare(
        "SELECT day,reason,count(*) FROM run WHERE record='dated_plan' AND corridor IS NULL
         GROUP BY day,reason ORDER BY day,count(*) DESC,reason",
    )?;
    let gaps = stmt
        .query_map([], |r| {
            Ok(json!({"day":column(r,0)?,"reason":column(r,1)?,"count":r.get::<_,u32>(2)?}))
        })?
        .collect::<rusqlite::Result<Vec<_>>>()?;
    Ok(json!({"days":days,"categories":categories,"cities":cities,"gaps":gaps}))
}

fn has_motion_reuse(db: &Connection) -> Result<bool> {
    Ok(db.query_row(
        "SELECT EXISTS(SELECT 1 FROM sqlite_schema WHERE type='table' AND name='train_motion_reuse')",
        [],
        |row| row.get(0),
    )?)
}

fn station_day(db: &Connection, id: &str, day: &str, offset: u32, line_tracks: Option<&str>) -> Result<Value> {
    const PAGE: u32 = 24;
    let has_aliases: bool = db.query_row(
        "SELECT EXISTS(SELECT 1 FROM sqlite_schema WHERE name='station_map_alias')",
        [],
        |row| row.get(0),
    )?;
    let aliases = if has_aliases {
        " OR EXISTS(SELECT 1 FROM station_map_alias a WHERE a.entity=?1 AND a.station=st.id)"
    } else {
        ""
    };
    let (reuse_join, motion_day, motion_run) = if line_tracks.is_some() && has_motion_reuse(db)? {
        ("LEFT JOIN train_motion_reuse x ON x.target_run=r.id AND x.target_day=r.day
          AND NOT EXISTS(SELECT 1 FROM motion actual WHERE actual.run=r.id AND actual.day=r.day)",
         "coalesce(x.source_day,r.day)", "coalesce(x.source_run,r.id)")
    } else {
        ("", "r.day", "r.id")
    };
    let route_filter = if line_tracks.is_some() {
        // Inspect the assigned corridor at this stop. Trains joining the line later
        // in their journey do not belong on this station's line board.
        format!("AND EXISTS (
            SELECT 1 FROM motion m
            JOIN leg l ON l.id=m.leg
            JOIN json_each(l.edges) edge
            WHERE r.corridor IS NOT NULL AND m.day={motion_day} AND m.run={motion_run} AND m.stationary=0
            AND m.bucket IN (s.departure/600, (s.arrival-1)/600)
            AND ((l.origin=s.station AND m.start=s.departure AND m.bucket=s.departure/600 AND edge.key<18) OR
                 (l.destination=s.station AND m.end=s.arrival AND m.bucket=(s.arrival-1)/600
                  AND edge.key>=json_array_length(l.edges)-18))
            AND json_extract(edge.value,'$[0]') IN (SELECT value FROM json_each(?5))
            GROUP BY l.id
            HAVING count(DISTINCT json_extract(edge.value,'$[0]')) >= min(3,json_array_length(l.edges))
        )")
    } else { "AND ?5 IS NULL".to_owned() };
    let mut stmt = db.prepare(&format!(
        "WITH calls AS (
          SELECT r.id,r.day,r.code,r.origin,r.destination,s.arrival,s.departure,
                 CAST(julianday(?2)-julianday(r.day) AS INTEGER)*86400 AS shift
          FROM run r JOIN stop s ON s.run=r.id JOIN station st ON st.id=s.station
          {reuse_join}
          WHERE r.day BETWEEN date(?2,'-2 day') AND ?2 AND r.record='dated_plan'
            AND (st.rail_id=?1 {aliases}) AND r.reason<>'source_time_conflict' {route_filter}
        )
        SELECT id,day,code,origin,destination,arrival-shift,departure-shift
        FROM calls WHERE (arrival-shift) BETWEEN 0 AND 86399 OR (departure-shift) BETWEEN 0 AND 86399
        ORDER BY MAX(0,COALESCE(arrival-shift,departure-shift)),id LIMIT ?3 OFFSET ?4",
    ))?;
    let mut items = stmt
        .query_map(params![id, day, PAGE + 1, offset, line_tracks], |r| {
            Ok(
                json!({"id":column(r,0)?,"day":column(r,1)?,"code":column(r,2)?,
                "origin":column(r,3)?,"destination":column(r,4)?,
                "arrival":r.get::<_,Option<i64>>(5)?,"departure":r.get::<_,Option<i64>>(6)?}),
            )
        })?
        .collect::<rusqlite::Result<Vec<_>>>()?;
    let next = (items.len() > PAGE as usize).then(|| offset.saturating_add(PAGE));
    items.truncate(PAGE as usize);
    Ok(json!({"items":items,"next":next}))
}

fn has_train_identity(db: &Connection) -> Result<bool> {
    Ok(db.query_row(
        "SELECT count(*)=5 FROM sqlite_master WHERE name IN (
         'train_number_section','train_identity_event','train_identity_evidence','train_operating_stop','train_operating_instance')",
        [],
        |r| r.get(0),
    )?)
}

fn set_display_code(db: &Connection, item: &mut Value) -> Result<()> {
    let Some(run) = item["id"].as_str() else { return Ok(()); };
    let mut query = db.prepare_cached(
        "SELECT n.code FROM train_operating_instance i
         JOIN train_number_section n USING(instance_id)
         WHERE i.representative_run=? AND n.evidence_id IS NOT NULL
         GROUP BY n.code ORDER BY min(n.from_seq),n.code"
    )?;
    let codes = query.query_map([run], |r| r.get::<_,String>(0))?
        .collect::<rusqlite::Result<Vec<_>>>()?;
    if codes.len()>1 {
        item["display_code"] = json!(codes.join("/"));
    }
    Ok(())
}

const RUN_COLUMNS: &str = "id,day,code,aliases,category,record,origin,destination,departure,arrival,corridor,reason,stop_count";
fn run_row(r: &Row<'_>) -> rusqlite::Result<Value> {
    Ok(
        json!({"id":column(r,0)?,"day":column(r,1)?,"code":column(r,2)?,"aliases":column(r,3)?,"category":column(r,4)?,
        "record":column(r,5)?,"origin":column(r,6)?,"destination":column(r,7)?,
        "departure":r.get::<_,Option<i64>>(8)?,"arrival":r.get::<_,Option<i64>>(9)?,"corridor":column(r,10)?,
        "reason":column(r,11)?,"stop_count":r.get::<_,u32>(12)?}),
    )
}

fn runs(db: &Connection, day: &str, query: &str, category: &str, offset: u32) -> Result<Value> {
    ensure!(
        query.chars().count() <= 100 && category.chars().count() <= 80,
        "筛选文字过长"
    );
    let identity = has_train_identity(db)?;
    let number_filter = if identity {
        "OR EXISTS (SELECT 1 FROM train_operating_instance i JOIN train_number_section n USING(instance_id)
          WHERE i.representative_run=run.id AND n.code=upper(?2) AND n.evidence_id IS NOT NULL)
        OR (instr(?2,'/')>0 AND upper(replace(?2,' ',''))=(
          SELECT group_concat(ordered.code,'/') FROM (
            SELECT n.code FROM train_operating_instance i JOIN train_number_section n USING(instance_id)
            WHERE i.representative_run=run.id AND n.evidence_id IS NOT NULL
            GROUP BY n.code ORDER BY min(n.from_seq),n.code) ordered))"
    } else { "" };
    let clause = format!("WHERE day=?1 AND (?3='' OR category=?3)
      AND (?2='' OR instr(upper(code),upper(?2)) OR instr(coalesce(upper(aliases),''),upper(?2))
      {number_filter} OR instr(origin,?2) OR instr(destination,?2)
      OR EXISTS (SELECT 1 FROM stop p JOIN station st ON st.id=p.station WHERE p.run=run.id AND instr(st.name,?2)))");
    let total: u32 = db.query_row(
        &format!("SELECT count(*) FROM run {clause}"),
        params![day, query, category],
        |r| r.get(0),
    )?;
    let mut stmt = db.prepare(&format!(
        "SELECT {RUN_COLUMNS} FROM run {clause} ORDER BY record,code,id LIMIT 80 OFFSET ?4"
    ))?;
    let mut items = stmt
        .query_map(params![day, query, category, offset], run_row)?
        .collect::<rusqlite::Result<Vec<_>>>()?;
    if identity {
        for item in &mut items { set_display_code(db,item)?; }
    }
    Ok(
        json!({"total":total,"items":items,"next":(offset.saturating_add(80)<total).then(||offset+80)}),
    )
}

fn stops(db: &Connection, id: &str) -> Result<Vec<Value>> {
    let (codes, join) = if has_train_identity(db)? {
        ("coalesce(t.arrival_code,s.code),coalesce(t.departure_code,s.code)",
         "LEFT JOIN train_operating_instance i ON i.representative_run=s.run
          LEFT JOIN train_operating_stop t ON t.instance_id=i.instance_id AND t.seq=s.seq")
    } else { ("s.code,s.code", "") };
    let sql = format!("SELECT st.id,st.name,st.rail_id,st.x,st.y,s.seq,s.code,s.arrival,s.departure,s.evidence,{codes}
       FROM stop s JOIN station st ON st.id=s.station {join} WHERE s.run=? ORDER BY s.seq");
    let mut stmt = db.prepare(&sql)?;
    let points=stmt.query_map([id],|r| Ok(json!({"station_id":column(r,0)?,"name":column(r,1)?,"rail_id":column(r,2)?,
        "x":r.get::<_,Option<f64>>(3)?,"y":r.get::<_,Option<f64>>(4)?,"seq":r.get::<_,u32>(5)?,"code":column(r,6)?,
        "arrival":r.get::<_,Option<i64>>(7)?,"departure":r.get::<_,Option<i64>>(8)?,"evidence":column(r,9)?,
        "arrival_code":column(r,10)?,"departure_code":column(r,11)?})))?
       .collect::<rusqlite::Result<Vec<_>>>()?;
    Ok(points)
}

fn missing_intervals(db: &Connection, id: &str, code: &str) -> Result<Vec<Value>> {
    let profile = match code.as_bytes().first() {
        Some(b'G') => "fast",
        Some(b'D' | b'C' | b'S') => "mixed",
        _ => "classic",
    };
    let mut query = db.prepare(
        "WITH ordered AS (
           SELECT p.station AS a, st.name AS a_name, st.rail_id AS a_id,
                  LEAD(p.station) OVER w AS b, LEAD(st.name) OVER w AS b_name,
                  LEAD(st.rail_id) OVER w AS b_id, p.seq
           FROM stop p JOIN station st ON st.id=p.station WHERE p.run=?1 WINDOW w AS (ORDER BY p.seq)
         ) SELECT a,a_name,a_id,b,b_name,b_id,
           CASE WHEN a_id IS NULL OR b_id IS NULL THEN 'station_identity' ELSE 'missing_candidate' END
         FROM ordered p WHERE b IS NOT NULL AND (a_id IS NULL OR b_id IS NULL OR NOT EXISTS (
           SELECT 1 FROM leg l WHERE l.origin=p.a AND l.destination=p.b
           AND rtrim(replace(replace(l.profile,'turns-v1:',''),'evidence-v1:',''))
               GLOB (?2 || '*') AND json_array_length(l.edges)>0
         )) ORDER BY seq",
    )?;
    let items = query.query_map(params![id, profile], |r| Ok(json!({
        "from_code":column(r,0)?,"from_name":column(r,1)?,"from_id":column(r,2)?,
        "to_code":column(r,3)?,"to_name":column(r,4)?,"to_id":column(r,5)?,"reason":column(r,6)?,
    })))?.collect::<rusqlite::Result<Vec<_>>>()?;
    Ok(items)
}

fn run(db: &Connection, id: &str) -> Result<Value> {
    let mut result = db
        .query_row(
            &format!("SELECT {RUN_COLUMNS} FROM run WHERE id=?"),
            [id],
            run_row,
        )
        .optional()?;
    let Some(result) = result.as_mut() else {
        return Ok(Value::Null);
    };
    result["stops"] = json!(stops(db, id)?);
    if has_train_identity(db)? {
        set_display_code(db,result)?;
        let mut stmt = db.prepare("SELECT ev.seq,ev.kind,e.source_url,e.note
            FROM train_operating_instance i JOIN train_identity_event ev USING(instance_id)
            JOIN train_identity_evidence e USING(evidence_id)
            WHERE i.representative_run=? ORDER BY ev.seq,ev.kind")?;
        result["identity_events"] = json!(stmt.query_map([id], |r| Ok(json!({
            "seq":r.get::<_,u32>(0)?,"kind":column(r,1)?,"url":column(r,2)?,"note":column(r,3)?
        })))?.collect::<rusqlite::Result<Vec<_>>>()?);
    }
    let source = db
        .query_row(
            "SELECT s.label,s.url,s.version FROM run r JOIN source s ON s.id=r.source WHERE r.id=?",
            [id],
            |r| Ok(json!({"label":column(r,0)?,"url":column(r,1)?,"version":column(r,2)?})),
        )
        .optional()?;
    result["source"] = json!(source);
    let Some(corridor) = result["corridor"].as_str() else {
        if matches!(result["reason"].as_str(), Some("incomplete_topology" | "station_track_discontinuity" | "unresolved_track_turn")) {
            result["missing_intervals"] = json!(missing_intervals(db, id, result["code"].as_str().unwrap_or_default())?);
        }
        return Ok(result.clone());
    };
    let (parts, meters, edges, reference): (String, f64, u32, Value) = db.query_row(
        "SELECT parts,meters,json_array_length(edges),source,verification,
                (SELECT value FROM meta WHERE key='snapshot') FROM corridor WHERE id=?",
        [corridor],
        |r| {
            Ok((
                r.get(0)?,
                r.get(1)?,
                r.get(2)?,
                json!({"source":column(r,3)?,
                "verification":column(r,4)?,"snapshot":column(r,5)?}),
            ))
        },
    )?;
    let mut stmt=db.prepare(
        "SELECT l.points FROM json_each(?1) p JOIN leg l ON l.id=p.value ORDER BY CAST(p.key AS INT)")?;
    let parts = stmt
        .query_map([parts], |r| {
            let points: String = r.get(0)?;
            Ok(serde_json::from_str::<Vec<[f64; 3]>>(&points)
                .unwrap_or_default()
                .into_iter()
                .map(|[x, y, _]| [x, y])
                .collect::<Vec<_>>())
        })?
        .collect::<rusqlite::Result<Vec<_>>>()?;
    let mut compare=db.prepare("SELECT id,code FROM run WHERE day=?1 AND corridor=?2 AND id<>?3 ORDER BY departure LIMIT 55")?;
    let comparable = compare
        .query_map(params![result["day"].as_str(), corridor, id], |r| {
            Ok((r.get::<_, String>(0)?, r.get::<_, String>(1)?))
        })?
        .collect::<rusqlite::Result<Vec<_>>>()?;
    result["parallel"] = json!(
        comparable
            .into_iter()
            .map(|(id, code)| Ok(json!({"id":id,"code":code,"stops":stops(db,&id)?})))
            .collect::<Result<Vec<_>>>()?
    );
    result["geometry"] = json!({"type":"MultiLineString","coordinates":parts});
    result["meters"] = json!(meters);
    result["edges"] = json!(edges);
    result["reference"] = reference;
    Ok(result.clone())
}

fn point_at(rail: &[[f64; 3]], fraction: f64) -> Option<[f64; 2]> {
    let length = rail.last()?[2];
    let offset = length * fraction.clamp(0., 1.);
    let hi = rail.partition_point(|p| p[2] < offset);
    if hi == 0 {
        return Some([rail[0][0], rail[0][1]]);
    }
    let a = rail[hi - 1];
    let b = rail[hi.min(rail.len() - 1)];
    let f = (offset - a[2]) / (b[2] - a[2]).max(1e-9);
    Some([a[0] + (b[0] - a[0]) * f, a[1] + (b[1] - a[1]) * f])
}

fn frame(db: &Connection, day: &str, seconds: i64) -> Result<Value> {
    ensure!((0..=259200).contains(&seconds), "时刻超出范围");
    let code = if has_train_identity(db)? {
        "coalesce((SELECT n.code FROM train_operating_instance i JOIN train_number_section n USING(instance_id)
          JOIN stop s ON s.run=i.representative_run AND s.seq=n.from_seq
          WHERE i.representative_run=r.id AND n.evidence_id IS NOT NULL AND s.departure<=c.t
          ORDER BY n.from_seq DESC LIMIT 1),r.code)"
    } else { "r.code" };
    // Reuse only source motion; identity, date and label belong to the target run.
    let reuse = if has_motion_reuse(db)? {
        format!("UNION ALL
         SELECT r.id,{code},m.start,m.end,m.stationary,l.points,c.t
         FROM clocks c
         CROSS JOIN train_motion_reuse x ON x.target_day=c.day
         CROSS JOIN run r ON r.id=x.target_run AND r.day=x.target_day
         CROSS JOIN motion m ON m.run=x.source_run AND m.day=x.source_day
         CROSS JOIN leg l ON l.id=m.leg
         WHERE c.t>=0 AND m.bucket=c.t/600 AND m.start<=c.t AND m.end>c.t
           AND NOT EXISTS(SELECT 1 FROM motion actual WHERE actual.run=r.id AND actual.day=r.day)")
    } else {
        String::new()
    };
    let mut stmt = db.prepare(&format!(
        "WITH offsets(n) AS (VALUES(-2),(-1),(0),(1),(2),(3)),
         clocks(day,t) AS (SELECT date(?1,printf('%+d days',n)),?2-n*86400 FROM offsets)
         SELECT r.id,{code},m.start,m.end,m.stationary,l.points,c.t
         FROM clocks c CROSS JOIN motion m CROSS JOIN run r ON r.id=m.run
         CROSS JOIN leg l ON l.id=m.leg
         WHERE c.t>=0 AND m.day=c.day AND m.bucket=c.t/600 AND m.start<=c.t AND m.end>c.t
         {reuse}
         ORDER BY 1 LIMIT 6501",
    ))?;
    let rows = stmt.query_map(params![day, seconds], |r| {
        Ok((
            r.get::<_, String>(0)?,
            r.get::<_, String>(1)?,
            r.get::<_, i64>(2)?,
            r.get::<_, i64>(3)?,
            r.get::<_, i64>(4)?,
            r.get::<_, String>(5)?,
            r.get::<_, i64>(6)?,
        ))
    })?;
    let mut result = vec![];
    for row in rows {
        let (id, label, start, end, stationary, shape, clock) = row?;
        let shape: Vec<[f64; 3]> = serde_json::from_str(&shape)?;
        let fraction = match stationary {
            1 => 0.,
            2 => 1.,
            _ => (clock - start) as f64 / (end - start) as f64,
        };
        if let Some(point) = point_at(&shape, fraction) {
            result.push(json!({"id":id,"label":label,"point":point}));
        }
    }
    Ok(json!(result))
}

const LINE_COLUMNS: &str =
    "l.id,l.mode,l.city,l.name,l.class,l.status,l.origin,l.destination,l.operator,l.color";
fn line_row(r: &Row<'_>) -> rusqlite::Result<Value> {
    Ok(
        json!({"id":column(r,0)?,"mode":column(r,1)?,"city":column(r,2)?,"name":column(r,3)?,"class":column(r,4)?,
        "status":column(r,5)?,"origin":column(r,6)?,"destination":column(r,7)?,"operator":column(r,8)?,"color":column(r,9)?}),
    )
}

fn station_evidence(db: &Connection, name: &str, line_ids: &[String]) -> Result<Value> {
    let exists: bool = db.query_row(
        "SELECT EXISTS(SELECT 1 FROM sqlite_schema WHERE name='collection_station_detail')",
        [], |row| row.get(0),
    )?;
    if !exists || line_ids.is_empty() || line_ids.len() > 128 || name.is_empty() {
        return Ok(json!([]));
    }
    let mut stmt = db.prepare(
        "WITH linked AS (
           SELECT DISTINCT l.mode,l.city,l.name FROM line l
           WHERE l.id IN (SELECT value FROM json_each(?2))
              OR EXISTS(SELECT 1 FROM line_entity a WHERE a.line=l.id
                    AND a.entity IN (SELECT value FROM json_each(?2)))
         )
         SELECT DISTINCT d.city,d.name,d.station_type,d.opened_on,d.station_code,d.former_names,
           d.operator,d.levels,d.platform_count,d.track_count,d.accessibility,s.url,s.version,s.label
         FROM collection_station_detail d JOIN linked l ON l.city=d.city AND l.mode=d.mode
           AND d.station_type=l.name||'站点' JOIN source s ON s.id=d.source
         WHERE d.name=?1 AND (SELECT count(*) FROM (SELECT DISTINCT mode,city FROM linked))=1
         ORDER BY d.station_type,s.url",
    )?;
    let ids = serde_json::to_string(line_ids)?;
    let rows = stmt.query_map(params![name, ids], |r| Ok(json!({
       "city":column(r,0)?,"name":column(r,1)?,"station_type":column(r,2)?,
       "opened_on":column(r,3)?,"station_code":column(r,4)?,"former_names":column(r,5)?,
       "operator":column(r,6)?,"levels":column(r,7)?,"platform_count":column(r,8)?,
       "track_count":column(r,9)?,"accessibility":column(r,10)?,"url":column(r,11)?,
       "source_date":column(r,12)?,"source_locator":column(r,13)?,
    })))?.collect::<rusqlite::Result<Vec<_>>>()?;
    Ok(json!(rows))
}

fn milestones(db: &Connection, id: &str, geometry: bool) -> Result<Vec<Value>> {
    let mut stmt = db.prepare(
        "SELECT m.date,m.precision,m.kind,m.status,m.forecast,m.label,m.locator,
      sec.id,sec.name,sec.origin,sec.destination,s.label,s.url,s.version,
      CASE WHEN ?2 AND m.forecast=0 AND m.date IS NOT NULL AND m.status IS NOT NULL
           THEN sec.geometry END, sec.geometry_source
      FROM milestone m LEFT JOIN section sec ON sec.id=m.section LEFT JOIN source s ON s.id=m.source
      WHERE m.line=?1 ORDER BY m.date IS NULL,m.date,m.id",
    )?;
    let events=stmt.query_map(params![id,geometry],|r| Ok(json!({"date":column(r,0)?,"precision":column(r,1)?,
       "kind":column(r,2)?,"status":column(r,3)?,"forecast":r.get::<_,bool>(4)?,"label":column(r,5)?,"locator":column(r,6)?,
       "section":column(r,7)?,"section_name":column(r,8)?,"origin":column(r,9)?,"destination":column(r,10)?,
       "source":column(r,11)?,"url":column(r,12)?,"version":column(r,13)?,
       "geometry":read_json(r,14)?,"geometry_source":column(r,15)?})))?.collect::<rusqlite::Result<Vec<_>>>()?;
    Ok(events)
}

fn history(db: &Connection, city: Option<String>) -> Result<Value> {
    let sql = format!(
        "SELECT {LINE_COLUMNS} FROM line l WHERE ?1 IS NULL OR l.city=?1 ORDER BY l.mode,l.city,l.name,l.id"
    );
    let mut stmt = db.prepare(&sql)?;
    let mut lines = stmt
        .query_map([city], line_row)?
        .collect::<rusqlite::Result<Vec<_>>>()?;
    // Older compiled archives remain readable without the context table.
    let has_context: bool = db.query_row(
        "SELECT EXISTS(SELECT 1 FROM sqlite_master WHERE type='table' AND name='line_context')",
        [],
        |row| row.get(0),
    )?;
    let mut context = if has_context {
        Some(db.prepare("SELECT geometry FROM line_context WHERE line=?1")?)
    } else {
        None
    };
    for line in &mut lines {
        if let Some(stmt) = context.as_mut() {
            let id = line["id"].as_str().unwrap_or_default();
            if let Some(shape) = stmt.query_row([id], |row| read_json(row, 0)).optional()? {
                line["context"] = shape;
            }
        }
        line["events"] = json!(milestones(
            db,
            line["id"].as_str().unwrap_or_default(),
            true
        )?);
    }
    Ok(json!(lines))
}

fn line(db: &Connection, id: &str) -> Result<Value> {
    let sql = format!(
        "SELECT {LINE_COLUMNS} FROM line l LEFT JOIN line_entity a ON a.line=l.id
       WHERE l.id=?1 OR a.entity=?1 GROUP BY l.id ORDER BY l.id=?1 DESC,
       (SELECT count(*) FROM milestone m WHERE m.line=l.id) DESC LIMIT 1"
    );
    let Some(mut value) = db.query_row(&sql, [id], line_row).optional()? else {
        return Ok(Value::Null);
    };
    let key = value["id"].as_str().unwrap_or_default();
    let mut stmt=db.prepare("SELECT s.name,s.origin,s.destination,s.status,s.geometry_source FROM section s WHERE s.line=? ORDER BY s.id")?;
    let sections = stmt
        .query_map([key], |r| {
            Ok(
                json!({"name":column(r,0)?,"origin":column(r,1)?,"destination":column(r,2)?,
       "status":column(r,3)?,"geometry_source":column(r,4)?}),
            )
        })?
        .collect::<rusqlite::Result<Vec<_>>>()?;
    let mut stmt=db.prepare("SELECT ls.name,sec.name,ls.seq,ls.x,ls.y,(ls.source='urban:current-overlay' OR ls.source LIKE 'collection:%'),ss.url,ss.version,ss.label,ls.section FROM line_station ls LEFT JOIN section sec ON sec.id=ls.section
      LEFT JOIN source ss ON ss.id=ls.source WHERE ls.line=? ORDER BY ls.section,ls.seq")?;
    let stations=stmt.query_map([key],|r| Ok(json!({"name":column(r,0)?,"section":column(r,1)?,"seq":r.get::<_,u32>(2)?,
       "x":r.get::<_,Option<f64>>(3)?,"y":r.get::<_,Option<f64>>(4)?,"current":r.get::<_,Option<bool>>(5)?.unwrap_or(false),"url":column(r,6)?,"source_date":column(r,7)?,"source_locator":column(r,8)?,"section_id":column(r,9)?})))?.collect::<rusqlite::Result<Vec<_>>>()?;
    let has_station_events: bool = db.query_row(
        "SELECT EXISTS(SELECT 1 FROM sqlite_schema WHERE name='station_history_event')", [], |r| r.get(0),
    )?;
    let station_events = if has_station_events {
        let mut events = db.prepare("SELECT e.section,e.seq,e.date,e.precision,e.kind,e.name,s.url,e.previous_name
            FROM station_history_event e JOIN source s ON s.id=e.source WHERE e.line=? ORDER BY e.date,e.kind")?;
        events.query_map([key], |r| Ok(json!({"section_id":column(r,0)?,"seq":r.get::<_,u32>(1)?,
            "date":column(r,2)?,"precision":column(r,3)?,"kind":column(r,4)?,"name":column(r,5)?,"url":column(r,6)?,"previous_name":column(r,7)?})))?
            .collect::<rusqlite::Result<Vec<_>>>()?
    } else { Vec::new() };
    let mut stmt=db.prepare("SELECT p.label,p.value,p.date,s.label,s.url FROM profile p LEFT JOIN source s ON s.id=p.source
      WHERE p.line=? ORDER BY p.date DESC,p.label LIMIT 24")?;
    let profile = stmt
        .query_map([key], |r| {
            Ok(
                json!({"label":column(r,0)?,"value":column(r,1)?,"date":column(r,2)?,
       "source":column(r,3)?,"url":column(r,4)?}),
            )
        })?
        .collect::<rusqlite::Result<Vec<_>>>()?;
    let timeline = milestones(db, key, false)?;
    let mut stmt =
        db.prepare("SELECT entity FROM line_entity WHERE line=? ORDER BY entity LIMIT 16")?;
    let catalog_ids = stmt
        .query_map([key], |r| r.get::<_, String>(0))?
        .collect::<rusqlite::Result<Vec<_>>>()?;
    value["events"] = json!(timeline);
    value["sections"] = json!(sections);
    value["stations"] = json!(stations);
    value["station_events"] = json!(station_events);
    value["profile"] = json!(profile);
    value["catalog_ids"] = json!(catalog_ids);
    Ok(value)
}

pub fn read(path: &Path, request: Request) -> Result<Value> {
    read_with_tracks(path, request, None)
}

pub(crate) fn read_with_tracks(path: &Path, request: Request, line_tracks: Option<&str>) -> Result<Value> {
    if !path.is_file() {
        return Ok(match request {
            Request::History { .. } | Request::StationEvidence { .. } => json!([]),
            _ => Value::Null,
        });
    }
    let db = Connection::open_with_flags(path, OpenFlags::SQLITE_OPEN_READ_ONLY)?;
    let version: String = db.query_row("SELECT value FROM meta WHERE key='schema'", [], |r| {
        r.get(0)
    })?;
    ensure!(version == "1", "资料编译版本不兼容");
    match request {
        Request::Status => dates(&db),
        Request::Runs {
            day,
            query,
            category,
            offset,
        } => runs(&db, &day, &query, &category, offset),
        Request::Run { id } => run(&db, &id),
        Request::Frame { day, seconds } => frame(&db, &day, seconds),
        Request::History { city } => history(&db, city),
        Request::Line { id } => line(&db, &id),
        Request::StationEvidence { name, line_ids } => station_evidence(&db, &name, &line_ids),
        Request::StationDay { id, day, offset, .. } => station_day(&db, &id, &day, offset, line_tracks),
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn number_changes_remain_one_run_and_switch_map_label_at_departure() -> Result<()> {
        let db = Connection::open_in_memory()?;
        db.execute_batch(
            r#"CREATE TABLE run(id TEXT,day TEXT,code TEXT,aliases TEXT,category TEXT,record TEXT,
                       origin TEXT,destination TEXT,departure INT,arrival INT,corridor TEXT,reason TEXT,
                       stop_count INT,source TEXT);
               CREATE TABLE station(id TEXT,name TEXT,rail_id TEXT,x REAL,y REAL);
               CREATE TABLE stop(run TEXT,seq INT,station TEXT,code TEXT,arrival INT,departure INT,evidence TEXT);
               CREATE TABLE source(id TEXT,label TEXT,url TEXT,version TEXT);
               CREATE TABLE leg(id INT,points TEXT);
               CREATE TABLE motion(day TEXT,bucket INT,start INT,end INT,stationary INT,run TEXT,leg INT);
               INSERT INTO run VALUES('v','2026-12-03','V586','','普速','dated_plan','甲','丙',
                     86100,87100,NULL,'',3,NULL);
               INSERT INTO station VALUES('a','甲',NULL,120,30),('b','乙',NULL,121,30),('c','丙',NULL,122,30);
               INSERT INTO stop VALUES('v',0,'a','V586',86100,86100,'plan'),
                ('v',1,'b','V586',86390,86520,'plan'),('v',2,'c','V586',87100,87100,'plan');
               INSERT INTO leg VALUES(1,'[[120,30,0],[121,30,600]]'),
                  (2,'[[121,30,0],[122,30,600]]');
               INSERT INTO motion VALUES('2026-12-03',143,86390,86520,2,'v',1),
                  ('2026-12-03',144,86390,86520,2,'v',1),
                  ('2026-12-03',144,86520,87000,0,'v',2);
               CREATE TABLE train_operating_instance(instance_id TEXT,representative_run TEXT);
               CREATE TABLE train_number_section(instance_id TEXT,code TEXT,from_seq INT,to_seq INT,evidence_id TEXT);
               CREATE TABLE train_identity_event(instance_id TEXT,seq INT,kind TEXT,evidence_id TEXT);
               CREATE TABLE train_identity_evidence(evidence_id TEXT,source_url TEXT,note TEXT);
               INSERT INTO train_operating_instance VALUES('v','v');
               INSERT INTO train_number_section VALUES('v','V586',0,1,'ev'),('v','V587',1,2,'ev');
               INSERT INTO train_identity_event VALUES('v',1,'number_change','ev');
               INSERT INTO train_identity_evidence VALUES('ev','https://example.test','测试证据');
               CREATE VIEW train_operating_stop AS
                SELECT 'v' AS instance_id,1 AS seq,'V586' AS arrival_code,'V587' AS departure_code;"#,
        )?;
        let page = runs(&db, "2026-12-03", "v587", "", 0)?;
        assert_eq!(page["total"], 1);
        assert_eq!(page["items"][0]["id"], "v");
        assert_eq!(runs(&db, "2026-12-04", "V587", "", 0)?["total"], 0);
        let d = run(&db, "v")?;
        assert_eq!(d["stops"][1]["arrival_code"], "V586");
        assert_eq!(d["stops"][1]["departure_code"], "V587");
        assert_eq!(d["identity_events"][0]["kind"], "number_change");
        for (seconds, code) in [(119, "V586"), (120, "V587")] {
            let mark = frame(&db, "2026-12-04", seconds)?;
            assert_eq!(mark.as_array().unwrap().len(), 1);
            assert_eq!(mark[0]["id"], "v");
            assert_eq!(mark[0]["label"], code);
        }
        Ok(())
    }

    #[test]
    fn published_plan_interpolation_uses_curved_alignment() {
        let curve = [[120., 30., 0.], [120., 31., 100.], [121., 31., 200.]];
        assert_eq!(point_at(&curve, 0.75), Some([120.5, 31.]));
        assert_eq!(point_at(&curve, 1.0), Some([121., 31.]));
    }

    #[test]
    fn station_board_uses_the_calendar_day_and_the_station_id() -> Result<()> {
        let db = Connection::open_in_memory()?;
        db.execute_batch(
            "CREATE TABLE run(id TEXT, day TEXT, code TEXT, origin TEXT, destination TEXT,
                 record TEXT, reason TEXT);
             CREATE TABLE stop(run TEXT,station TEXT,arrival INT,departure INT);
             CREATE TABLE station(id TEXT,rail_id TEXT);
             INSERT INTO station VALUES('import-a','catalog-a'),('import-b','catalog-b');
             INSERT INTO run VALUES
                 ('night','2026-12-02','K1','甲','乙','dated_plan',''),
                 ('other','2026-12-03','G1','丙','丁','dated_plan','');
             INSERT INTO stop VALUES('night','import-a',87000,87100),('other','import-b',3200,3300);",
        )?;
        let page = station_day(&db, "catalog-a", "2026-12-03", 0, None)?;
        assert_eq!(page["items"].as_array().unwrap().len(), 1);
        assert_eq!(page["items"][0]["arrival"], 600);
        assert_eq!(page["items"][0]["departure"], 700);
        assert_eq!(page["items"][0]["code"], "K1");
        Ok(())
    }

    #[test]
    fn line_board_uses_the_run_leg_at_the_call() -> Result<()> {
        let db = Connection::open_in_memory()?;
        db.execute_batch(
            r#"CREATE TABLE run(id TEXT,day TEXT,code TEXT,origin TEXT,destination TEXT,
                 record TEXT,reason TEXT,corridor TEXT);
               CREATE TABLE stop(run TEXT,station TEXT,arrival INT,departure INT);
               CREATE TABLE station(id TEXT,rail_id TEXT);
               CREATE TABLE leg(id INT,origin TEXT,destination TEXT,edges TEXT);
               CREATE TABLE motion(day TEXT,bucket INT,start INT,end INT,run TEXT,leg INT,stationary INT);
               INSERT INTO station VALUES('call-a','catalog-a');
               INSERT INTO run VALUES
                 ('joins-later','2026-12-03','G1','甲','乙','dated_plan','','route'),
                 ('serves-line','2026-12-03','G2','甲','乙','dated_plan','','route');
               INSERT INTO stop VALUES('joins-later','call-a',29800,30000),('serves-line','call-a',29800,30000);
               INSERT INTO leg VALUES
                 (1,'call-a','call-b','[["different-track",true,0,1]]'),
                 (2,'call-b','call-c','[["line-track",true,0,1]]'),
                 (3,'call-a','call-d','[["line-track",true,0,1]]');
               INSERT INTO motion VALUES ('2026-12-03',50,30000,36000,'joins-later',1,0),
                 ('2026-12-03',60,36000,39000,'joins-later',2,0),
                 ('2026-12-03',50,30000,36000,'serves-line',3,0);"#,
        )?;
        let page = station_day(&db, "catalog-a", "2026-12-03", 0, Some(r#"["line-track"]"#))?;
        assert_eq!(page["items"].as_array().unwrap().len(), 1);
        assert_eq!(page["items"][0]["code"], "G2");
        Ok(())
    }

    #[test]
    fn verified_motion_reuse_preserves_target_identity_and_calendar() -> Result<()> {
        let db = Connection::open_in_memory()?;
        db.execute_batch(
            r#"CREATE TABLE run(id TEXT PRIMARY KEY,day TEXT,code TEXT,origin TEXT,destination TEXT,
                 record TEXT,reason TEXT,corridor TEXT);
               CREATE TABLE stop(run TEXT,station TEXT,arrival INT,departure INT);
               CREATE TABLE station(id TEXT,rail_id TEXT);
               CREATE TABLE leg(id INT,origin TEXT,destination TEXT,points TEXT,edges TEXT);
               CREATE TABLE motion(day TEXT,bucket INT,start INT,end INT,run TEXT,leg INT,stationary INT);
               CREATE TABLE train_motion_reuse(target_run TEXT PRIMARY KEY REFERENCES run(id),
                   target_day TEXT,source_run TEXT REFERENCES run(id),source_day TEXT,proof_sha256 TEXT);
               INSERT INTO run VALUES
                 ('source','2026-12-03','K1','A','B','dated_plan','','route'),
                 ('target','2026-12-28','K2','A','B','dated_plan','','route');
               INSERT INTO station VALUES('a','catalog-a');
               INSERT INTO stop VALUES('source','a',86400,86400),('target','a',86400,86400);
               INSERT INTO leg VALUES
                 (1,'a','b','[[120,30,0],[121,30,600]]','[["line-track",true,0,1]]'),
                 (2,'a','b','[[120,30,0],[122,30,600]]','[["other-track",true,0,1]]');
               INSERT INTO motion VALUES('2026-12-03',144,86400,87000,'source',1,0);
               INSERT INTO train_motion_reuse VALUES('target','2026-12-28','source','2026-12-03','proof');"#,
        )?;
        let src = frame(&db, "2026-12-04", 300)?;
        let dst = frame(&db, "2026-12-29", 300)?;
        assert_eq!(src.as_array().unwrap().len(), 1);
        assert_eq!(src[0]["id"], "source");
        assert_eq!(dst.as_array().unwrap().len(), 1);
        assert_eq!(dst[0]["id"], "target");
        assert_eq!(dst[0]["label"], "K2");
        assert_eq!(dst[0]["point"], src[0]["point"]);
        assert_eq!(frame(&db, "2026-12-28", 86700)?, dst);
        assert_eq!(frame(&db, "2026-12-28", 300)?, json!([]));
        assert_eq!(db.query_row("SELECT count(*) FROM motion", [], |r| r.get::<_,u32>(0))?, 1);
        let tracks = Some(r#"["line-track"]"#);
        assert_eq!(station_day(&db, "catalog-a", "2026-12-29", 0, tracks)?["items"][0]["id"], "target");
        db.execute("INSERT INTO motion VALUES('2026-12-28',144,86400,87000,'target',2,0)", [])?;
        let actual = frame(&db, "2026-12-29", 300)?;
        assert_eq!(actual.as_array().unwrap().len(), 1);
        assert_eq!(actual[0]["point"], json!([121.,30.]));
        assert_eq!(station_day(&db, "catalog-a", "2026-12-29", 0, tracks)?["items"], json!([]));
        Ok(())
    }

    #[test]
    fn plan_clock_includes_overnight_trains_from_previous_operating_day() -> Result<()> {
        let db = Connection::open_in_memory()?;
        db.execute_batch(
            "CREATE TABLE run(id TEXT, code TEXT);
             CREATE TABLE leg(id INT, points TEXT);
             CREATE TABLE motion(day TEXT,bucket INT,start INT,end INT,stationary INT,run TEXT,leg INT);
             INSERT INTO run VALUES('overnight','K1'),('morning','D1');
             INSERT INTO leg VALUES(1,'[[120,30,0],[121,30,600]]');
             INSERT INTO motion VALUES
                 ('2026-12-02',144,86400,87000,0,'overnight',1),
                 ('2026-12-03',0,0,600,0,'morning',1);",
        )?;
        let at_midnight = frame(&db, "2026-12-03", 300)?;
        assert_eq!(at_midnight.as_array().unwrap().len(), 2);
        assert_eq!(at_midnight[1]["id"], "overnight");
        assert_eq!(at_midnight[1]["point"], json!([120.5, 30.]));
        assert_eq!(frame(&db, "2026-12-02", 86700)?, at_midnight);
        Ok(())
    }
}
