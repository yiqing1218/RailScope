//! Indexed, read-only imports of the dated plan and published development records.
use anyhow::{Result, ensure};
use rusqlite::{Connection, OpenFlags, OptionalExtension, Row, params};
use serde::Deserialize;
use serde_json::{Value, json};
use std::path::Path;
mod national;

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
    NationalFrame { day:String, seconds:i64 },
    NationalRuns { day:String, seconds:i64, scope:String, query:String, category:String, offset:u32 },
    ScheduleStations {
        query: String,
    },
    NationalSectionRuns {day:String,from:String,to:String},
    SectionRuns {
        day: String,
        from: String,
        to: String,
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

fn schedule_stations(db: &Connection, query: &str) -> Result<Value> {
    let query = query.trim();
    if query.is_empty() {
        return Ok(json!([]));
    }
    let mut stmt = db.prepare(
        "SELECT id,name,x,y FROM station
         WHERE instr(name,?1)>0 OR id=?1
         ORDER BY CASE WHEN name=?1 OR id=?1 THEN 0 WHEN instr(name,?1)=1 THEN 1 ELSE 2 END,
                  length(name),name,id LIMIT 20",
    )?;
    let items = stmt.query_map([query], |row| {
        Ok(json!({"id":column(row,0)?,"name":column(row,1)?,
            "x":row.get::<_,Option<f64>>(2)?,"y":row.get::<_,Option<f64>>(3)?}))
    })?.collect::<rusqlite::Result<Vec<_>>>()?;
    Ok(json!(items))
}

fn section_runs(db: &Connection, day: &str, from: &str, to: &str) -> Result<Value> {
    ensure!(!from.is_empty() && !to.is_empty() && from != to, "请选择两个不同的车站");
    // Consecutive visits among these two endpoints keep loop/reversal visits separate.
    // Materialize the day's calls so SQLite uses the date index before ordering the windows.
    let mut stmt = db.prepare(
        "WITH calls AS MATERIALIZED (
            SELECT r.id,r.code,s.seq,s.station,s.departure,s.arrival
            FROM run r JOIN stop s ON s.run=r.id
            WHERE r.day=?1 AND r.record='dated_plan' AND r.reason<>'source_time_conflict'
              AND s.station IN (?2,?3)
         ), pairs AS (
            SELECT id,code,seq,station,departure,
                   lead(station) OVER visit AS next_station,lead(arrival) OVER visit AS next_arrival
            FROM calls WINDOW visit AS (PARTITION BY id ORDER BY seq)
         )
         SELECT id,code,seq,station=?2,departure,next_arrival FROM pairs
         WHERE station<>next_station AND departure>=0 AND next_arrival>=departure
         ORDER BY departure,next_arrival,code,id,seq",
    )?;
    let items = stmt.query_map(params![day, from, to], |row| {
        Ok(json!({"id":column(row,0)?,"code":column(row,1)?,"seq":row.get::<_,u32>(2)?,
            "forward":row.get::<_,bool>(3)?,"departure":row.get::<_,i64>(4)?,
            "arrival":row.get::<_,i64>(5)?}))
    })?.collect::<rusqlite::Result<Vec<_>>>()?;
    Ok(json!(items))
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

pub(crate) fn reference_leg_ids(
    db:&Connection, run:&str, day:&str, corridor:&str, fallback:&str,
    calls:&[(String,Option<i64>,Option<i64>)],
)->Result<Vec<i64>> {
    let default_ids=|| -> Result<Vec<i64>> {Ok(serde_json::from_str(fallback)?)};
    if calls.len()<2||!db.query_row("SELECT EXISTS(SELECT 1 FROM sqlite_schema WHERE name='motion')",[],|r|r.get::<_,bool>(0))? {
        return default_ids();
    }
    let mut source=None;
    if has_motion_reuse(db)? {
        source=db.query_row("SELECT x.source_run,x.source_day FROM train_motion_reuse x
            JOIN run previous ON previous.id=x.source_run AND previous.day=x.source_day
            WHERE x.target_run=?1 AND x.target_day=?2 AND previous.corridor=?3
              AND NOT EXISTS(SELECT 1 FROM motion m WHERE m.run=?1 AND m.day=?2)",
            params![run,day,corridor],|r|Ok((r.get::<_,String>(0)?,r.get::<_,String>(1)?))).optional()?;
    }
    let (motion_run,motion_day)=source.as_ref().map(|(id,day)|(id.as_str(),day.as_str())).unwrap_or((run,day));
    let mut stmt=db.prepare("SELECT DISTINCT m.start,m.end,l.id,l.origin,l.destination
        FROM motion m JOIN leg l ON l.id=m.leg WHERE m.run=? AND m.day=? AND m.stationary=0
        ORDER BY m.start,m.end")?;
    let rows=stmt.query_map(params![motion_run,motion_day],|r|Ok((
        r.get::<_,i64>(0)?,r.get::<_,i64>(1)?,r.get::<_,i64>(2)?,r.get::<_,String>(3)?,r.get::<_,String>(4)?
    )))?.collect::<rusqlite::Result<Vec<_>>>()?;
    if rows.len()+1==calls.len()&&rows.iter().zip(calls.windows(2)).all(|((start,end,_,a,b),pair)|
        Some(*start)==pair[0].2&&Some(*end)==pair[1].1&&a==&pair[0].0&&b==&pair[1].0) {
        return Ok(rows.into_iter().map(|row|row.2).collect());
    }
    default_ids()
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
    let calls=result["stops"].as_array().into_iter().flatten().filter_map(|s|
        Some((s["station_id"].as_str()?.to_owned(),s["arrival"].as_i64(),s["departure"].as_i64())))
        .collect::<Vec<_>>();
    let day=result["day"].as_str().unwrap_or_default();
    let parts=serde_json::to_string(&reference_leg_ids(db,id,day,corridor,&parts,&calls)?)?;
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
    let scoped_profile=if db.query_row("SELECT EXISTS(SELECT 1 FROM pragma_table_info('leg') WHERE name='profile')",[],|r|r.get::<_,bool>(0))?{
        "CASE WHEN l.profile LIKE 'scoped-passenger-simulation:%' THEN l.profile ELSE NULL END"
    }else{"NULL"};
    // Reuse only source motion; identity, date and label belong to the target run.
    let reuse = if has_motion_reuse(db)? {
        format!("UNION ALL
         SELECT r.id,{code},m.start,m.end,m.stationary,l.points,c.t,{scoped_profile}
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
         SELECT r.id,{code},m.start,m.end,m.stationary,l.points,c.t,{scoped_profile}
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
            r.get::<_, Option<String>>(7)?,
        ))
    })?;
    let mut result = vec![];
    for row in rows {
        let (id, label, start, end, stationary, shape, clock, profile) = row?;
        let shape: Vec<[f64; 3]> = serde_json::from_str(&shape)?;
        let fraction = match stationary {
            1 => 0.,
            2 => 1.,
            _ => (clock - start) as f64 / (end - start) as f64,
        };
        if let Some(point) = point_at(&shape, fraction) {
            let mut marker=json!({"id":id,"label":label,"point":point});
            if let Some(p)=profile{marker["__scoped_motion_profile"]=json!(p);}
            result.push(marker);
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
    read_with_policy(path,request,line_tracks,None,"")
}

fn read_with_policy(path:&Path,request:Request,line_tracks:Option<&str>,canonical:Option<&Connection>,scope:&str)->Result<Value> {
    if !path.is_file() {
        return Ok(match request {
            Request::History { .. } | Request::StationEvidence { .. }
            | Request::ScheduleStations { .. } | Request::SectionRuns { .. } => json!([]),
            _ => Value::Null,
        });
    }
    let db = Connection::open_with_flags(path, OpenFlags::SQLITE_OPEN_READ_ONLY)?;
    let version: String = db.query_row("SELECT value FROM meta WHERE key='schema'", [], |r| {
        r.get(0)
    })?;
    ensure!(version == "1", "资料编译版本不兼容");
    let details=matches!(&request,Request::Run{..});
    let national=matches!(&request,Request::NationalFrame{..});
    let positions=matches!(&request,Request::Frame{..})||national||details;
    // Keep baseline geometry and permit decisions in the same SQLite snapshot.
    if positions{db.execute_batch("BEGIN DEFERRED")?;}
    let mut value=match request {
        Request::Status => dates(&db),
        Request::Runs {
            day,
            query,
            category,
            offset,
        } => runs(&db, &day, &query, &category, offset),
        Request::Run { id } => run(&db, &id),
        Request::Frame { day, seconds } => frame(&db, &day, seconds),
        Request::NationalFrame {day,seconds} => national::frame(&db,&day,seconds),
        Request::NationalRuns {day,seconds,scope,query,category,offset}=>national::runs(&db,&day,seconds,&scope,&query,&category,offset),
        Request::ScheduleStations { query } => schedule_stations(&db, &query),
        Request::NationalSectionRuns {day,from,to}=>national::section(&db,&day,&from,&to),
        Request::SectionRuns { day, from, to } => section_runs(&db, &day, &from, &to),
        Request::History { city } => history(&db, city),
        Request::Line { id } => line(&db, &id),
        Request::StationEvidence { name, line_ids } => station_evidence(&db, &name, &line_ids),
        Request::StationDay { id, day, offset, .. } => station_day(&db, &id, &day, offset, line_tracks),
    }?;
    if positions&&!value.is_null(){
       crate::passenger_simulation::filter_projected(&db,canonical,scope,&mut value,national,details)?;
    }
    Ok(value)
}

#[cfg(test)]
mod tests {
    #[test]
    fn section_chart_keeps_directions_service_days_and_repeated_visits() -> Result<()> {
        let db = Connection::open_in_memory()?;
        db.execute_batch(
            "CREATE TABLE run(id TEXT, day TEXT, code TEXT, record TEXT, reason TEXT);
             CREATE TABLE stop(run TEXT, seq INT, station TEXT, departure INT, arrival INT);
             CREATE TABLE station(id TEXT, name TEXT, x REAL, y REAL);
             INSERT INTO station VALUES ('a','南站',121,31),('b','北站',122,32),('c','北站',120,30);
             INSERT INTO run VALUES ('round','2026-12-15','G1','dated_plan',''),
               ('reverse','2026-12-15','D2','dated_plan','incomplete_topology'),
               ('bad','2026-12-15','K3','dated_plan','source_time_conflict'),
               ('other','2026-12-16','G4','dated_plan','');
             INSERT INTO stop VALUES ('round',0,'a',84000,NULL),('round',1,'b',87000,86700),
               ('round',2,'a',NULL,89500),('reverse',0,'b',28000,NULL),
               ('reverse',1,'a',NULL,29000),('bad',0,'a',100,NULL),('bad',1,'b',NULL,200),
               ('other',0,'a',100,NULL),('other',1,'b',NULL,200);",
        )?;
        let rows = section_runs(&db, "2026-12-15", "a", "b")?;
        assert_eq!(rows.as_array().unwrap().len(), 3);
        assert_eq!(rows[0]["forward"], false);
        assert_eq!(rows[1]["arrival"], 86_700);
        assert_eq!(rows[2]["departure"], 87_000);
        assert_eq!(rows[2]["forward"], false);
        assert!(section_runs(&db, "2026-12-15", "a", "a").is_err());
        assert_eq!(schedule_stations(&db, "北")?.as_array().unwrap().len(), 2);
        assert_eq!(schedule_stations(&db, "b")?[0]["id"], "b");
        Ok(())
    }

    use super::*;

    #[test]
    #[ignore = "requires the independent routing audit SQLite and an exact operating instance ID"]
    fn audit_shadow_uses_plan_detail_and_playback_commands() -> Result<()> {
        use std::path::PathBuf;
        let path = PathBuf::from(std::env::var_os("RAILSCOPE_AUDIT_SHADOW").unwrap());
        let id = std::env::var("RAILSCOPE_AUDIT_RUN").unwrap();
        let run = read(&path, Request::Run { id: id.clone() })?;
        assert_eq!(run["id"],id);
        assert_eq!(run["day"],"2026-12-03");
        assert!(run["corridor"].is_string());
        assert!(run["geometry"].is_object());
        assert!(run["stops"].as_array().unwrap().len()>1);
        assert!(run["source"].is_object());
        let seconds = run["departure"].as_i64().unwrap()+30;
        let frame=read(&path, Request::Frame {day:"2026-12-03".to_owned(),seconds})?;
        let point=frame.as_array().unwrap().iter().find(|point|point["id"]==id).unwrap();
        assert_eq!(point["point"].as_array().unwrap().len(),2);
        eprintln!("audit shadow replay {} at {} seconds", id,seconds);
        Ok(())
    }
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

use anyhow::Context;


#[derive(Deserialize)]
pub struct OverrideTarget {id:String,day:String}
#[derive(Deserialize)]
#[serde(tag="action",rename_all="snake_case")]
pub enum OverrideRequest {
    Apply{corridor_id:String,version:u32,targets:Vec<OverrideTarget>},
    Clear{targets:Vec<OverrideTarget>},
    Check{corridor_id:String,version:u32,targets:Vec<OverrideTarget>},
    Commit{corridor_id:String,version:u32,targets:Vec<OverrideTarget>,expected:std::collections::BTreeMap<String,u32>,source:String},
    Undo{targets:Vec<OverrideTarget>,expected:std::collections::BTreeMap<String,u32>},
}
#[derive(serde::Serialize,Deserialize)]
struct PathOverride {
    name:String, corridor_id:String,version:u32,stops:Vec<Value>,
    #[serde(default,skip_serializing_if="Option::is_none")]
    path_ref:Option<String>,
    #[serde(default,skip_serializing_if="Vec::is_empty")]
    legs:Vec<Vec<[f64;3]>>,
    #[serde(default,skip_serializing_if="Vec::is_empty")]
    leg_edges:Vec<Vec<(String,bool)>>,
}
fn table(db:&Connection)->Result<()>{
    db.execute_batch("CREATE TABLE IF NOT EXISTS national_corridor_override (
      snapshot TEXT NOT NULL,id TEXT NOT NULL,day TEXT NOT NULL,payload TEXT NOT NULL,
      PRIMARY KEY(snapshot,id,day));
      CREATE TABLE IF NOT EXISTS national_corridor_path (
        scope TEXT NOT NULL,id TEXT NOT NULL,legs TEXT NOT NULL,
        PRIMARY KEY(scope,id));
      CREATE TABLE IF NOT EXISTS national_corridor_geometry (
        scope TEXT NOT NULL,id TEXT NOT NULL,points TEXT NOT NULL,
        PRIMARY KEY(scope,id))")?;
    Ok(())
}

fn store_override(work:&Connection,scope:&str,mut value:PathOverride)->Result<String>{
    use sha2::{Digest,Sha256};
    let anchors=value.stops.iter().map(|s|&s["rail_id"]).collect::<Vec<_>>();
    ensure!(!value.legs.is_empty()&&value.legs.len()+1==value.stops.len(),"共享径路的停站及运动区间不一致");
    let mut references=Vec::new();
    for (i,points) in value.legs.iter().enumerate(){
        let identity=if value.leg_edges.len()==value.legs.len(){
            json!([&value.leg_edges[i],anchors[i],anchors[i+1],points])
        }else{
            // A legacy payload has no exact edge slice. Its own version and
            // ordinal are required to avoid aliasing coincident tracks.
            json!([value.corridor_id,value.version,i,anchors[i],anchors[i+1],points])
        };
        let id=format!("{:x}",Sha256::digest(serde_json::to_vec(&identity)?));
        let points=serde_json::to_string(points)?;
        work.execute("INSERT OR IGNORE INTO national_corridor_geometry(scope,id,points) VALUES(?1,?2,?3)",params![scope,id,points])?;
        ensure!(work.query_row("SELECT points=?3 FROM national_corridor_geometry WHERE scope=?1 AND id=?2",params![scope,id,points],|r|r.get::<_,bool>(0))?,
            "共享区间指纹冲突");
        references.push(id);
    }
    let id=format!("{:x}",Sha256::digest(serde_json::to_vec(&(&value.corridor_id,value.version,&anchors,&references))?));
    let legs=serde_json::to_string(&references)?;
    work.execute("INSERT OR IGNORE INTO national_corridor_path(scope,id,legs) VALUES(?1,?2,?3)",params![scope,id,legs])?;
    ensure!(work.query_row("SELECT legs=?3 FROM national_corridor_path WHERE scope=?1 AND id=?2",params![scope,id,legs],|r|r.get::<_,bool>(0))?,
        "共享径路指纹冲突");
    value.path_ref=Some(id);
    value.legs.clear();
    value.leg_edges.clear();
    Ok(serde_json::to_string(&value)?)
}

fn read_override(work:&Connection,scope:&str,data:&str)->Result<PathOverride>{
    let mut value:PathOverride=serde_json::from_str(data)?;
    if let Some(id)=&value.path_ref {
        let legs:String=work.query_row("SELECT legs FROM national_corridor_path WHERE scope=?1 AND id=?2",params![scope,id],|r|r.get(0))
            .context("运行实例引用的共享径路已缺失")?;
        value.legs=if let Ok(references)=serde_json::from_str::<Vec<String>>(&legs){
            let mut result=Vec::new();
            let mut stmt=work.prepare_cached("SELECT points FROM national_corridor_geometry WHERE scope=?1 AND id=?2")?;
            for id in references {
                let data:String=stmt.query_row(params![scope,id],|r|r.get(0)).context("共享通道引用的运动区间已缺失")?;
                result.push(serde_json::from_str(&data)?);
            }
            result
        }else{serde_json::from_str(&legs)?};
    }
    ensure!(value.legs.len()+1==value.stops.len(),"运行实例的时刻和共享径路不兼容");
    Ok(value)
}

fn compact_override(work:&Connection,scope:&str,raw:&str)->Result<String>{
    let value:PathOverride=serde_json::from_str(raw)?;
    if value.path_ref.is_some(){Ok(raw.to_owned())}else{store_override(work,scope,value)}
}
fn load_targets(db:&Connection, targets:&[OverrideTarget])->Result<Vec<Vec<Value>>>{
    ensure!((1..=100).contains(&targets.len()),"Select 1 to 100 explicit train runs");
    let mut seen=std::collections::BTreeSet::new();
    targets.iter().map(|t|{
        ensure!(seen.insert((&t.id,&t.day)),"Duplicate train run");
        ensure!(db.query_row("SELECT EXISTS(SELECT 1 FROM run WHERE id=?1 AND day=?2 AND record='dated_plan')",params![t.id,t.day],|r|r.get::<_,bool>(0))?, "Train run/date not found");
        stops(db,&t.id)
    }).collect()
}
fn validated_path(db:&Connection,work:&Connection,canonical:&Connection,snapshot:&str,
    corridor:&str,version:u32,target:&OverrideTarget,scope:&str)->Result<PathOverride>{
    let stops=load_targets(db,std::slice::from_ref(target))?.pop().context("缺少停站")?;
    let anchors=stops.iter().map(|s|s["rail_id"].as_str().map(str::to_owned)
        .with_context(||format!("{} 缺少轨道绑定",s["name"]))).collect::<Result<Vec<_>>>()?;
    ensure!(stops.len()>=2,"缺少逐站时刻");
    let conflicted:bool=db.query_row("SELECT reason='source_time_conflict' FROM run WHERE id=? AND day=?",
        params![target.id,target.day],|r|r.get(0))?;
    ensure!(!conflicted,"来源时刻冲突");
    for s in &stops{
        let a=s["arrival"].as_i64().with_context(||format!("{} 缺到时",s["name"]))?;
        let d=s["departure"].as_i64().with_context(||format!("{} 缺发时",s["name"]))?;
        ensure!((0..=259200).contains(&a)&&(a..=259200).contains(&d),"{} 到发时序不成立",s["name"]);
    }
    let durations=stops.windows(2).map(|p|p[1]["arrival"].as_i64().unwrap()-p[0]["departure"].as_i64().unwrap()).collect::<Vec<_>>();
    let (name,legs,contacts,leg_edges)=crate::operations::national_override_path(work,canonical,snapshot,corridor,version,&anchors,&durations)?;
    // Seam publications are pinned to the examined dated instance and revision.
    crate::operations::seam::publication_table(work)?;
    let seam_publication:Option<(String,String,u32)>=work.query_row(
        "SELECT day,run,replay_revision FROM ops_seam_publication WHERE scope=? AND corridor=? AND version=?",
        params![scope,corridor,version],|r|Ok((r.get(0)?,r.get(1)?,r.get(2)?))).optional()?;
    let seam_source:bool=work.query_row("SELECT coalesce(json_extract(payload,'$.source_id'),'')='national-seam-repair'
        FROM ops_corridor WHERE snapshot=? AND id=? AND version=?",params![snapshot,corridor,version],|r|r.get(0))?;
    ensure!(!seam_source||seam_publication.is_some(),"局部接缝修复缺少当前快照与运营实例验证记录");
    if let Some((day,run,revision))=seam_publication {
        ensure!(day==target.day&&run==target.id,"局部接缝修复仅适用于原运行实例和运营日");
        ensure!(revision==history_revision(work,scope,target)?,"运行实例修订已更新，请重新验证接缝");
        let calls=anchors.iter().zip(&stops).map(|(station,s)|(station.clone(),s["arrival"].as_i64().unwrap(),s["departure"].as_i64().unwrap())).collect::<Vec<_>>();
        crate::operations::seam::verify_passengers(work,canonical,scope,&day,&run,&calls,&contacts)?;
    }
    ensure!(legs.len()==durations.len()&&legs.iter().all(|l|point_at(l,0.5).is_some()),"整趟回放插值失败");
    Ok(PathOverride{name,corridor_id:corridor.into(),version,stops,path_ref:None,legs,leg_edges})
}

fn history_revision(work:&Connection,scope:&str,t:&OverrideTarget)->Result<u32>{
    Ok(work.query_row("SELECT coalesce(max(revision),0) FROM national_repair_history WHERE scope=? AND id=? AND day=?",
        params![scope,t.id,t.day],|r|r.get(0))?)
}

fn write_revision(work:&Connection,scope:&str,t:&OverrideTarget,revision:u32,action:&str,source:&str,next:Option<&str>)->Result<()>{
    let previous:Option<String>=work.query_row("SELECT payload FROM national_corridor_override WHERE snapshot=? AND id=? AND day=?",
        params![scope,t.id,t.day],|r|r.get(0)).optional()?;
    let previous=previous.as_deref().map(|raw|compact_override(work,scope,raw)).transpose()?;
    let next=next.map(|raw|compact_override(work,scope,raw)).transpose()?;
    if let Some(value)=next.as_deref() {
        work.execute("INSERT INTO national_corridor_override VALUES(?1,?2,?3,?4)
          ON CONFLICT(snapshot,id,day) DO UPDATE SET payload=excluded.payload",params![scope,t.id,t.day,value])?;
    }else{
        work.execute("DELETE FROM national_corridor_override WHERE snapshot=? AND id=? AND day=?",params![scope,t.id,t.day])?;
    }
    work.execute("INSERT INTO national_repair_history(scope,id,day,revision,action,source,original,proposed)
        VALUES(?,?,?,?,?,?,?,?)",params![scope,t.id,t.day,revision+1,action,source,previous,next])?;
    Ok(())
}

pub fn change(path:&Path,work:&mut Connection, canonical:&Connection,snapshot:&str, scope:&str, req:OverrideRequest)->Result<Value>{
    let db=Connection::open_with_flags(path,OpenFlags::SQLITE_OPEN_READ_ONLY)?;
    let pinned:String=db.query_row("SELECT value FROM meta WHERE key='snapshot'",[],|r|r.get(0))?;
    ensure!(pinned==snapshot,"Research timetable and active rail snapshot differ");
    table(work)?;
    work.execute_batch("CREATE TABLE IF NOT EXISTS national_repair_history(
      scope TEXT NOT NULL,id TEXT NOT NULL,day TEXT NOT NULL,revision INTEGER NOT NULL,
      action TEXT NOT NULL,source TEXT NOT NULL,original TEXT,proposed TEXT,created TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
      PRIMARY KEY(scope,id,day,revision))")?;
    let tx=work.transaction_with_behavior(rusqlite::TransactionBehavior::Immediate)?;
    let count=match req {
        OverrideRequest::Check{corridor_id,version,targets}=>{
            load_targets(&db,&targets)?;
            let reports=targets.iter().map(|t|->Result<Value>{
                let revision=history_revision(&tx,scope,t)?;
                Ok(match validated_path(&db,&tx,canonical,snapshot,&corridor_id,version,t,scope) {
                    Ok(v)=>json!({"id":t.id,"day":t.day,"revision":revision,"ok":true,"name":v.name,
                        "checks":["目标运营日","真实节点与有向股道","允许的拓扑接续","停站顺序及原始时刻","整趟回放插值"]}),
                    Err(e)=>json!({"id":t.id,"day":t.day,"revision":revision,"ok":false,"error":format!("{e:#}")}),
                })
            }).collect::<Result<Vec<_>>>()?;
            return Ok(json!({"reports":reports}))
        }
        OverrideRequest::Commit{corridor_id,version,targets,expected,source}=>{
            ensure!(!source.trim().is_empty()&&source.len()<=2000,"请填写修复证据");
            load_targets(&db,&targets)?;
            for t in &targets{
                let revision=history_revision(&tx,scope,t)?;
                ensure!(expected.get(&t.id)==Some(&revision),"{} 的版本已变化，请重新预检",t.id);
                let payload=validated_path(&db,&tx,canonical,snapshot,&corridor_id,version,t,scope)
                    .with_context(||format!("{} 整趟验证失败",t.id))?;
                let payload=store_override(&tx,scope,payload)?;
                write_revision(&tx,scope,t,revision,"applied",&source,Some(&payload))?;
            }
            targets.len()
        }
        OverrideRequest::Undo{targets,expected}=>{
            load_targets(&db,&targets)?;
            for t in &targets{
                let revision=history_revision(&tx,scope,t)?;
                ensure!(revision>0&&expected.get(&t.id)==Some(&revision),"{} 的版本已变化，请刷新",t.id);
                let (action,prior):(String,Option<String>)=tx.query_row(
                  "SELECT action,original FROM national_repair_history WHERE scope=? AND id=? AND day=? AND revision=?",
                  params![scope,t.id,t.day,revision],|r|Ok((r.get(0)?,r.get(1)?)))?;
                ensure!(action=="applied","当前版本已经撤销");
                write_revision(&tx,scope,t,revision,"undone","用户撤销",prior.as_deref())?;
            }
            targets.len()
        }
        OverrideRequest::Apply{corridor_id,version,targets}=>{
            load_targets(&db,&targets)?;
            for t in &targets{
                let revision=history_revision(&tx,scope,t)?;
                let payload=validated_path(&db,&tx,canonical,snapshot,&corridor_id,version,t,scope)?;
                let payload=store_override(&tx,scope,payload)?;
                write_revision(&tx,scope,t,revision,"applied","通道工作区",Some(&payload))?;
            }
            targets.len()
        }
        OverrideRequest::Clear{targets}=>{
            load_targets(&db,&targets)?;
            for t in &targets {
                let revision=history_revision(&tx,scope,t)?;
                write_revision(&tx,scope,t,revision,"cleared","恢复原参考径路",None)?;
            }
            targets.len()
        }
    };
    tx.commit()?;
    Ok(json!({"count":count}))
}
pub fn project(path:&Path,work:&Connection,snapshot:&str,request:Request)->Result<Value>{
    project_with_canonical(path,work,snapshot,request,None)
}
pub(crate) fn project_with_canonical(path:&Path,work:&Connection,snapshot:&str,request:Request,canonical:Option<&Connection>)->Result<Value>{
    let national_frame=matches!(&request,Request::NationalFrame{..});
    let (id,frame)=match &request {
        Request::Run{id}=>(Some(id.clone()),None),
        Request::Frame{day,seconds}|Request::NationalFrame{day,seconds}=>(None,Some((day.clone(),*seconds))),
        _=>return read(path,request),
    };
    let mut result=read_with_policy(path,request,None,canonical,snapshot)?;
    if result.is_null() || result["scope_simulation_withheld"]==true{return Ok(result)}
    if !work.query_row("SELECT EXISTS(SELECT 1 FROM sqlite_schema WHERE name='national_corridor_override')",[],|r|r.get::<_,bool>(0))?{return Ok(result)}
    if let Some(id)=id {
        let Some(day)=result["day"].as_str() else{return Ok(result)};
        let data:Option<String>=work.query_row("SELECT payload FROM national_corridor_override WHERE snapshot=?1 AND id=?2 AND day=?3",params![snapshot,id,day],|r|r.get(0)).optional()?;
        if let Some(data)=data {
            let o=read_override(work,snapshot,&data)?;
            if result["stops"]!=json!(o.stops){return Ok(result)}
            result["geometry"]=json!({"type":"MultiLineString","coordinates":o.legs.iter().map(|leg|leg.iter().map(|p|[p[0],p[1]]).collect::<Vec<_>>()).collect::<Vec<_>>()});
            result["meters"]=json!(o.legs.iter().filter_map(|leg|leg.last()).map(|p|p[2]).sum::<f64>());
            let history=work.query_row("SELECT revision,action FROM national_repair_history WHERE scope=? AND id=? AND day=? ORDER BY revision DESC LIMIT 1",
                  params![snapshot,id,result["day"].as_str().unwrap_or("")],|r|Ok((r.get::<_,u32>(0)?,r.get::<_,String>(1)?))).optional().ok().flatten();
            result["manual_corridor"]=json!({"id":o.corridor_id,"version":o.version,"name":o.name,
                "review_revision":history.and_then(|(revision,action)|(action=="applied").then_some(revision))});
            result["missing_intervals"]=Value::Null;
        }
    } else if let Some((day,time))=frame {
        let source=Connection::open_with_flags(path,OpenFlags::SQLITE_OPEN_READ_ONLY)?;
        let (sql, first, normalized_day, time)=if national_frame {
            let (first,day,time)=national::window(&source,&day,time)?;
            ("SELECT id,day,payload,?3-86400*CAST(julianday(day)-julianday(?2) AS INTEGER)
              FROM national_corridor_override WHERE snapshot=?1 AND day BETWEEN ?4 AND ?2",first,day,time)
        } else {
            ("SELECT id,day,payload,?3-86400*CAST(julianday(day)-julianday(?2) AS INTEGER)
              FROM national_corridor_override WHERE snapshot=?1 AND ?4 IS NOT NULL AND day BETWEEN date(?2,'-2 days') AND date(?2,'+3 days')",String::new(),day,time)
        };
        let mut q=work.prepare(sql)?;
        let mut restored_unbound=0u64;
        for row in q.query_map(params![snapshot,normalized_day,time,first],|r|Ok((r.get::<_,String>(0)?,r.get::<_,String>(1)?,r.get::<_,String>(2)?,r.get::<_,i64>(3)?)))? {
            let (id,origin,payload,t)=row?;
            let reserved=source.query_row("SELECT coalesce(corridor,'') FROM run WHERE id=?",[&id],
              |r|r.get::<_,String>(0)).optional()?.is_some_and(|r|r.starts_with(crate::passenger_simulation::PREFIX));
            if reserved{continue}
            let (category,has_reference)=if national_frame {
                let row=source.query_row("SELECT category,corridor IS NOT NULL FROM run WHERE id=?1 AND day=?2 AND record='dated_plan' AND departure<=?3 AND ?3<arrival",params![id,origin,t],|r|Ok((r.get::<_,Option<String>>(0)?,r.get::<_,bool>(1)?))).optional()?;
                let Some(row)=row else {continue};
                row
            } else {(None,false)};
            let o=read_override(work,snapshot,&payload)?;
            let first=o.stops.first().and_then(|s|s["departure"].as_i64()).unwrap_or(0);
            let last=o.stops.last().and_then(|s|s["arrival"].as_i64()).unwrap_or(0);
            if t<first || t>=last {continue}
            if stops(&source,&id)?!=o.stops {continue}
            let markers=if national_frame {result["markers"].as_array_mut()} else {result.as_array_mut()}.context("Invalid frame")?;
            let old_label=markers.iter().find(|m|m["id"].as_str()==Some(&id)).and_then(|m|m["label"].as_str()).map(str::to_owned);
            let was_located=markers.iter().any(|m|m["id"].as_str()==Some(&id));
            markers.retain(|m|m["id"].as_str()!=Some(&id));
            for (i,legs) in o.legs.iter().enumerate(){
                let a=&o.stops[i];
                let b=&o.stops[i+1];
                let dep=a["departure"].as_i64().unwrap_or(0);
                let arr=b["arrival"].as_i64().unwrap_or(0);
                if (a["arrival"].as_i64().unwrap_or(dep)..arr).contains(&t) {
                    let fraction=(t-dep) as f64/(arr-dep).max(1) as f64;
                    if let Some(point)=point_at(legs,fraction){
                        let code_key=if t<dep {"arrival_code"} else {"departure_code"};
                        let label=a[code_key].as_str().or(old_label.as_deref()).or(a["code"].as_str()).unwrap_or("");
                        if national_frame {
                            if !was_located&&!has_reference {restored_unbound+=1;}
                            markers.push(json!({"id":id,"label":label,"point":point,"day":origin,"origin_operating_date":origin,"category":category,"has_reference":has_reference}));
                        }
                        else {markers.push(json!({"id":id,"label":label,"point":point}));}
                    }
                    break;
                }
            }
        }
        if national_frame {result["stats"]["missing_reference"]=json!(result["stats"]["missing_reference"].as_u64().unwrap_or_default().saturating_sub(restored_unbound));}
    }
    if national_frame {
        let active=result["stats"]["active"].as_u64().unwrap_or_default();
        let located=result["markers"].as_array().map(|v|v.len() as u64).unwrap_or_default();
        result["stats"]["located"]=json!(located);
        result["stats"]["unlocated"]=json!(active.saturating_sub(located));
        result["stats"]["missing_motion"]=json!(active.saturating_sub(located).saturating_sub(result["stats"]["missing_reference"].as_u64().unwrap_or_default()));
    }
    Ok(result)
}

#[cfg(test)]
mod override_tests {
    use super::*;
    #[test]
    fn same_compatible_corridor_geometry_is_stored_once_and_old_payload_reads() -> Result<()> {
        let db=Connection::open_in_memory()?;
        table(&db)?;
        let make=|time|PathOverride{name:"A → B".into(),corridor_id:"route".into(),version:1,
            stops:vec![json!({"rail_id":"a","departure":time}),json!({"rail_id":"b","arrival":time+100})],
            path_ref:None,legs:vec![vec![[120.,30.,0.],[120.01,30.,1000.]]],leg_edges:vec![vec![("edge".into(),true)]]};
        let old=serde_json::to_string(&make(100))?;
        assert_eq!(read_override(&db,"scope",&old)?.legs,make(100).legs);
        let a=store_override(&db,"scope",make(100))?;
        let b=store_override(&db,"scope",make(200))?;
        assert!(serde_json::from_str::<Value>(&a)?["legs"].is_null());
        assert_eq!(read_override(&db,"scope",&a)?.path_ref,read_override(&db,"scope",&b)?.path_ref);
        assert_eq!(db.query_row("SELECT count(*) FROM national_corridor_path",[],|r|r.get::<_,i64>(0))?,1);
        assert_ne!(read_override(&db,"scope",&a)?.stops,read_override(&db,"scope",&b)?.stops);
        let mut newer=make(300);newer.version=2;
        store_override(&db,"scope",newer)?;
        assert_eq!(db.query_row("SELECT count(*) FROM national_corridor_path",[],|r|r.get::<_,i64>(0))?,2);
        assert_eq!(db.query_row("SELECT count(*) FROM national_corridor_geometry",[],|r|r.get::<_,i64>(0))?,1);
        Ok(())
    }
    #[test]
    fn manual_batch_targets_are_exact_dated_instances() -> Result<()> {
        let db=Connection::open_in_memory()?;
        db.execute_batch("CREATE TABLE run(id TEXT,day TEXT,record TEXT); CREATE TABLE stop(run TEXT,seq INT,station TEXT,code TEXT,arrival INT,departure INT,evidence TEXT); CREATE TABLE station(id TEXT,name TEXT,rail_id TEXT,x REAL,y REAL); INSERT INTO run VALUES('a','2026-12-03','dated_plan'),('b','2026-12-04','archive');")?;
        let target=|id:&str,day:&str|OverrideTarget{id:id.into(),day:day.into()};
        assert!(load_targets(&db,&[target("a","2026-12-04")]).is_err());
        assert!(load_targets(&db,&[target("b","2026-12-04")]).is_err());
        assert!(load_targets(&db,&[target("a","2026-12-03"),target("a","2026-12-03")]).is_err());
        assert!(load_targets(&db,&[]).is_err());
        Ok(())
    }
    #[test]
    fn workspace_apply_batch_rollback_replay_restore() -> Result<()> {
        let folder=tempfile::tempdir()?;
        let file=folder.path().join("research.sqlite");
        let db=Connection::open(&file)?;
        db.execute_batch("CREATE TABLE meta(key,value); INSERT INTO meta VALUES('snapshot','test'),('schema','1');
           CREATE TABLE run(id TEXT,day TEXT,code TEXT,aliases TEXT,category TEXT,record TEXT,origin TEXT,destination TEXT,departure INT,arrival INT,corridor TEXT,reason TEXT,stop_count INT,source TEXT);
           INSERT INTO run VALUES('r1','2026-12-03','N80',NULL,'N','dated_plan','A','B',100,200,NULL,'',2,NULL),
             ('r2','2026-12-03','N81',NULL,'N','dated_plan','B','A',100,200,NULL,'',2,NULL),
             ('r3','2026-12-04','N80',NULL,'N','dated_plan','A','B',100,200,NULL,'',2,NULL);
           CREATE TABLE stop(run TEXT,seq INT,station TEXT,code TEXT,arrival INT,departure INT,evidence TEXT);
           INSERT INTO stop VALUES('r1',0,'a','N80',100,100,'plan'),('r1',1,'b','N80',200,200,'plan'),
            ('r2',0,'b','N81',100,100,'plan'),('r2',1,'a','N81',200,200,'plan'),
            ('r3',0,'a','N80',100,100,'plan'),('r3',1,'b','N80',200,200,'plan');
           CREATE TABLE station(id TEXT,name TEXT,rail_id TEXT,x REAL,y REAL);
           CREATE TABLE source(id TEXT,label TEXT,url TEXT,version TEXT);
           CREATE TABLE leg(id INT,points TEXT);
           CREATE TABLE motion(day TEXT,bucket INT,start INT,end INT,stationary INT,run TEXT,leg INT);")?;
        let a="11111111-0000-0000-0000-000000000001";
        let b="11111111-0000-0000-0000-000000000002";
        let e="11111111-0000-0000-0000-000000000003";
        db.execute("INSERT INTO station VALUES('a','A',?1,120,30),('b','B',?2,120.01,30)",params![a,b])?;
        drop(db);
        let canonical=Connection::open_in_memory()?;
        canonical.execute_batch("CREATE TABLE source_object(ref TEXT,tags TEXT); INSERT INTO source_object VALUES('a','{}'),('b','{}'),('e','{}');
          CREATE TABLE node(id TEXT,source_ref TEXT,network TEXT,longitude REAL,latitude REAL);
          CREATE TABLE entity(id TEXT,kind TEXT,status TEXT,class TEXT,source_ref TEXT);
          CREATE TABLE edge(id TEXT,from_node TEXT,to_node TEXT,forward INT,reverse INT,meters REAL);
          CREATE TABLE geometry(entity_id TEXT,wgs84_wkb BLOB);")?;
        canonical.execute("INSERT INTO node VALUES(?1,'a','rail',120,30),(?2,'b','rail',120.01,30)",params![a,b])?;
        canonical.execute("INSERT INTO entity VALUES(?1,'rail','operating','conventional','e')",[e])?;
        canonical.execute("INSERT INTO edge VALUES(?1,?2,?3,1,0,1000)",params![e,a,b])?;
        let mut wkb=vec![1,2,0,0,0,2,0,0,0];
        for v in [120.0_f64,30.,120.01,30.] {wkb.extend(v.to_le_bytes());}
        canonical.execute("INSERT INTO geometry VALUES(?1,?2)",params![e,wkb])?;
        let mut work=Connection::open_in_memory()?;
        work.execute_batch("CREATE TABLE ops_corridor(id,version,snapshot,payload); CREATE TABLE ops_corridor_archive(id);")?;
        let chain=json!({"id":"saved","name":"A to B","version":1,"snapshot_id":"test",
          "edge_refs":[{"edge_id":e,"sequence":0,"forward":true}],"verification_status":"automatic_reference",
          "resolution_mode":"reference","provenance":{"source_kind":"user_defined","source_url_or_reference":"fixture"}});
        work.execute("INSERT INTO ops_corridor VALUES('saved',1,'test',?1)",[chain.to_string()])?;
        let command=|targets|OverrideRequest::Commit{corridor_id:"saved".into(),version:1,targets,
            expected:[("r1".into(),0),("r2".into(),0)].into_iter().collect(),source:"fixture evidence".into()};
        let target=|id:&str|OverrideTarget{id:id.into(),day:"2026-12-03".into()};
        let info=|work:&Connection,id:&str,scope:&str| project(&file,work,scope,Request::Run{id:id.into()});
        let frame=|work:&Connection|project(&file,work,"test:sha",Request::Frame{day:"2026-12-03".into(),seconds:150});
        let national=|work:&Connection|project(&file,work,"test:sha",Request::NationalFrame{day:"2026-12-03".into(),seconds:150});
        let baseline=national(&work)?;
        assert_eq!(baseline["stats"]["active"],2);
        assert_eq!(baseline["stats"]["located"],0);
        assert_eq!(baseline["stats"]["missing_reference"],2);
        let checked=change(&file,&mut work,&canonical,"test","test:sha",OverrideRequest::Check{
            corridor_id:"saved".into(),version:1,targets:vec![target("r1"),target("r2")]})?;
        assert_eq!(checked["reports"][0]["ok"],true);
        assert_eq!(checked["reports"][1]["ok"],false);
        assert!(change(&file,&mut work,&canonical,"test","test:sha",command(vec![target("r1"),target("r2")])).is_err());
        assert!(info(&work,"r1","test:sha")?["manual_corridor"].is_null());
        assert_eq!(change(&file,&mut work,&canonical,"test","test:sha",command(vec![target("r1")]))?["count"],1);
        assert!(change(&file,&mut work,&canonical,"test","test:sha",command(vec![target("r1")])).is_err());
        let applied=info(&work,"r1","test:sha")?;
        assert_eq!(applied["manual_corridor"]["id"],"saved");
        assert_eq!(applied["geometry"]["coordinates"][0][1],json!([120.01,30.]));
        assert!(info(&work,"r3","test:sha")?["manual_corridor"].is_null());
        assert!(info(&work,"r1","test:new_sha")?["manual_corridor"].is_null());
        let markers=frame(&work)?;
        assert_eq!(markers[0]["id"],"r1");
        assert!((markers[0]["point"][0].as_f64().unwrap()-120.005).abs()<1e-9);
        let patched=national(&work)?;
        assert_eq!(patched["markers"][0]["id"],"r1");
        assert_eq!(patched["markers"][0]["origin_operating_date"],"2026-12-03");
        assert_eq!(patched["markers"][0]["point"],markers[0]["point"]);
        assert_eq!(patched["stats"]["active"],2);
        assert_eq!(patched["stats"]["located"],1);
        assert_eq!(patched["stats"]["unlocated"],1);
        assert_eq!(patched["stats"]["missing_reference"],1);
        change(&file,&mut work,&canonical,"test","test:sha",OverrideRequest::Undo{targets:vec![target("r1")],expected:[("r1".into(),1)].into_iter().collect()})?;
        assert_eq!(national(&work)?,baseline);
        assert_eq!(frame(&work)?,json!([]));
        assert!(info(&work,"r1","test:sha")?["manual_corridor"].is_null());
        Ok(())
    }
}
