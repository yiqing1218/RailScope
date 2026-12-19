use super::*;
use chrono::{Days, NaiveDate};
use std::collections::BTreeMap;
use std::sync::{LazyLock, Mutex};
const DAY: i64 = 86400;
type FileStamp = (u64, std::time::SystemTime);
type Stamp = (String, FileStamp, Option<FileStamp>);
static MAX_ARRIVAL: LazyLock<Mutex<Option<(Stamp, i64)>>> = LazyLock::new(|| Mutex::new(None));

pub(super) fn window(db: &Connection, day: &str, seconds: i64) -> Result<(String, String, i64)> {
    let parsed = NaiveDate::parse_from_str(day, "%Y-%m-%d")?;
    let shifted = parsed
        .checked_add_signed(
            chrono::Duration::try_days(seconds.div_euclid(DAY)).context("clock date overflow")?,
        )
        .context("clock date overflow")?;
    let second = seconds.rem_euclid(DAY);
    let stamp = db.path().and_then(|p| {
        fn stamp(path: &str) -> Option<FileStamp> {
            let f = std::fs::metadata(path).ok()?;
            Some((f.len(), f.modified().ok()?))
        }
        Some((p.to_owned(), stamp(p)?, stamp(&format!("{p}-wal"))))
    });
    let mut guard = MAX_ARRIVAL.lock().unwrap_or_else(|e| e.into_inner());
    let maximum = match (&stamp, &*guard) {
        (Some(key), Some((old, n))) if key == old => *n,
        _ => {
            let n=db.query_row("SELECT coalesce(max(arrival),0) FROM run WHERE record='dated_plan' AND departure>=0 AND arrival>departure",[],|r|r.get::<_,i64>(0))?;
            if let Some(key) = stamp {
                *guard = Some((key, n));
            }
            n
        }
    };
    let back = (maximum.saturating_sub(1).saturating_sub(second))
        .div_euclid(DAY)
        .max(0) as u64;
    let first = shifted
        .checked_sub_days(Days::new(back))
        .context("invalid timetable horizon")?;
    Ok((
        first.format("%Y-%m-%d").to_string(),
        shifted.format("%Y-%m-%d").to_string(),
        second,
    ))
}

const CLOCKS: &str = "WITH RECURSIVE clocks(day,t) AS (SELECT ?2,?3 UNION ALL SELECT date(day,'-1 day'),t+86400 FROM clocks WHERE day>?1)";
const ACTIVE: &str = "r.record='dated_plan' AND r.departure<=c.t AND c.t<r.arrival";
pub(super) fn frame(db: &Connection, day: &str, s: i64) -> Result<Value> {
    let (first, day, sec) = window(db, day, s)?;
    let args = params![first, day, sec];
    let mut days=db.prepare(&format!("{CLOCKS} SELECT c.day,count(r.id),sum(r.corridor IS NOT NULL),coalesce(sum(r.departure<=c.t AND c.t<r.arrival),0),coalesce(max(instr(lower(coalesce(r.source,'')),'partial')>0),0),coalesce(sum(r.departure<=c.t AND c.t<r.arrival AND r.corridor IS NULL),0),sum(r.id IS NOT NULL AND (r.departure IS NULL OR r.arrival IS NULL OR r.departure<0 OR r.arrival<=r.departure)) FROM clocks c LEFT JOIN run r ON r.day=c.day AND r.record='dated_plan' GROUP BY c.day ORDER BY c.day"))?;
    let values = days
        .query_map(args, |r| {
            Ok((
                r.get::<_, String>(0)?,
                r.get::<_, u32>(1)?,
                r.get::<_, u32>(2)?,
                r.get::<_, u32>(3)?,
                r.get::<_, bool>(4)?,
                r.get::<_, u32>(5)?,
                r.get::<_, u32>(6)?,
            ))
        })?
        .collect::<rusqlite::Result<Vec<_>>>()?;
    let mut missing = Vec::new();
    let mut partial = Vec::new();
    let (mut active, mut planned, mut reference, mut through) = (0, 0, 0, 0);
    let (mut unbound_active, mut timing_unknown) = (0u32, 0u32);
    for (d, n, b, a, p, u, timing) in &values {
        unbound_active += u;
        active += a;
        if &day == d {
            planned = *n;
            timing_unknown = *timing;
            reference = *b;
        } else {
            through += a;
        }
        if *n == 0 {
            missing.push(d);
        } else if *p {
            partial.push(d);
        }
    }
    let status = if values.iter().all(|(_d, n, ..)| *n == 0) {
        "unavailable"
    } else if !missing.is_empty() || !partial.is_empty() {
        "incomplete"
    } else {
        "complete_for_imported_window"
    };
    let code = if has_train_identity(db)? {
        "coalesce((SELECT n.code FROM train_operating_instance i JOIN train_number_section n USING(instance_id)
  JOIN stop s ON s.run=i.representative_run AND s.seq=n.from_seq
  WHERE i.representative_run=r.id AND n.evidence_id IS NOT NULL AND s.departure<=c.t
  ORDER BY n.from_seq DESC LIMIT 1),r.code)"
    } else {
        "r.code"
    };
    let scoped_profile=if db.query_row("SELECT EXISTS(SELECT 1 FROM pragma_table_info('leg') WHERE name='profile')",[],|r|r.get::<_,bool>(0))?{
        "CASE WHEN l.profile LIKE 'scoped-passenger-simulation:%' THEN l.profile ELSE NULL END"
    }else{"NULL"};
    let cols = format!(
        "r.id,{code},r.day,r.category,m.start,m.end,m.stationary,l.points,c.t,r.corridor IS NOT NULL,m.leg,{scoped_profile}"
    );
    let valid = format!("m.bucket=c.t/600 AND m.start<=c.t AND c.t<m.end AND {ACTIVE}");
    let reuse = if has_motion_reuse(db)? {
        format!("UNION ALL SELECT {cols} FROM clocks c
  CROSS JOIN train_motion_reuse x ON x.target_day=c.day CROSS JOIN run r ON r.id=x.target_run AND r.day=x.target_day
  CROSS JOIN motion m ON m.run=x.source_run AND m.day=x.source_day CROSS JOIN leg l ON l.id=m.leg
  WHERE {valid} AND NOT EXISTS(SELECT 1 FROM motion a WHERE a.run=r.id AND a.day=r.day)")
    } else {
        String::new()
    };
    let mut query = db.prepare(&format!(
        "{CLOCKS} SELECT {cols} FROM clocks c CROSS JOIN motion m ON m.day=c.day
  CROSS JOIN run r ON r.id=m.run AND r.day=c.day CROSS JOIN leg l ON l.id=m.leg WHERE {valid}
  {reuse} ORDER BY 1,5,6,7,8"
    ))?;
    type Signature = (i64, i64, i64, i64);
    let mut witnesses: BTreeMap<String, Option<(Signature, Value)>> = BTreeMap::new();
    for row in query.query_map(args, |r| {
        Ok((
            r.get::<_, String>(0)?,
            r.get::<_, String>(1)?,
            r.get::<_, String>(2)?,
            r.get::<_, Option<String>>(3)?,
            r.get::<_, i64>(4)?,
            r.get::<_, i64>(5)?,
            r.get::<_, i64>(6)?,
            r.get::<_, String>(7)?,
            r.get::<_, i64>(8)?,
            r.get::<_, bool>(9)?,
            r.get::<_, i64>(10)?,
            r.get::<_, Option<String>>(11)?,
        ))
    })? {
        use std::collections::btree_map::Entry;
        let (id, label, origin, category, start, end, stationary, shape, t, has_reference, leg, profile) =
            row?;
        let signature = (start, end, stationary, leg);
        match witnesses.entry(id.clone()) {
            Entry::Occupied(mut existing) => {
                if existing
                    .get()
                    .as_ref()
                    .is_some_and(|(known, _)| *known != signature)
                {
                    existing.insert(None);
                }
            }
            Entry::Vacant(place) => {
                let f = match stationary {
                    1 => 0.,
                    2 => 1.,
                    _ => (t - start) as f64 / (end - start) as f64,
                };
                let marker=serde_json::from_str::<Vec<[f64;3]>>(&shape).ok().and_then(|s|point_at(&s,f))
                    .filter(|p|p.iter().all(|v|v.is_finite())).map(|point|json!({"id":id,"label":label,"point":point,"day":origin,
                      "origin_operating_date":origin,"category":category,"has_reference":has_reference})).unwrap_or(Value::Null);
                let mut marker=marker;
                if let Some(p)=profile.as_ref(){if marker.is_object(){marker["__scoped_motion_profile"]=json!(p);}}
                place.insert(Some((signature, marker)));
            }
        }
    }
    let conflicts = witnesses.values().filter(|v| v.is_none()).count();
    let markers: Vec<Value> = witnesses
        .into_values()
        .filter_map(|v| v.map(|(_, m)| m))
        .filter(|m| !m.is_null())
        .collect();
    let located_unbound = markers
        .iter()
        .filter(|m| m["has_reference"] == false)
        .count() as u32;
    let missing_reference = unbound_active.saturating_sub(located_unbound);
    let located = markers.len() as u32;
    Ok(
        json!({"day":day,"seconds":sec,"markers":markers,"stats":{"planned_today":planned,"reference_today":reference,
  "through_today":null,"active_previous_days":through,"active":active,"located":located,"unlocated":active.saturating_sub(located),
  "missing_reference":missing_reference,"missing_motion":active.saturating_sub(located).saturating_sub(missing_reference),
  "motion_conflicts":conflicts,"timing_unknown_today":timing_unknown},
  "coverage":{"status":status,"missing_days":missing,"partial_days":partial}}),
    )
}

fn utc_at(day: &str, rel: i64) -> Option<i64> {
    let midnight = NaiveDate::parse_from_str(day, "%Y-%m-%d")
        .ok()?
        .and_hms_opt(0, 0, 0)?
        .and_utc()
        .timestamp();
    midnight.checked_add(rel)?.checked_sub(8 * 3600)
}

pub(super) fn runs(
    db: &Connection,
    day: &str,
    s: i64,
    scope: &str,
    query: &str,
    category: &str,
    offset: u32,
) -> Result<Value> {
    ensure!(scope == "day" || scope == "running", "Invalid scope");
    ensure!(
        query.chars().count() <= 100 && category.chars().count() <= 80,
        "Invalid filters"
    );
    let (first, day, sec) = window(db, day, s)?;
    let identity = has_train_identity(db)?;
    let number_filter = if identity {
        "OR EXISTS (SELECT 1 FROM train_operating_instance i JOIN train_number_section n USING(instance_id)
     WHERE i.representative_run=r.id AND n.code=upper(?5) AND n.evidence_id IS NOT NULL)
   OR (instr(?5,'/')>0 AND upper(replace(?5,' ',''))=(SELECT group_concat(ordered.code,'/') FROM
      (SELECT n.code FROM train_operating_instance i JOIN train_number_section n USING(instance_id)
       WHERE i.representative_run=r.id AND n.evidence_id IS NOT NULL GROUP BY n.code ORDER BY min(n.from_seq),n.code) ordered))"
    } else {
        ""
    };
    let where_clause=format!("FROM clocks c CROSS JOIN run r ON r.day=c.day WHERE r.record='dated_plan'
  AND (CASE WHEN ?4='day' THEN c.day=?2 ELSE {ACTIVE} END) AND (?6='' OR r.category=?6) AND
  (?5='' OR instr(upper(r.code),upper(?5)) OR instr(coalesce(upper(r.aliases),''),upper(?5))
  {number_filter} OR instr(r.origin,?5) OR instr(r.destination,?5)
  OR EXISTS (SELECT 1 FROM stop p JOIN station st ON st.id=p.station WHERE p.run=r.id AND instr(st.name,?5)))");
    let total: u32 = db.query_row(
        &format!("{CLOCKS} SELECT count(*) {where_clause}"),
        params![first, day, sec, scope, query, category],
        |r| r.get(0),
    )?;
    let cols = RUN_COLUMNS
        .split(',')
        .map(|x| format!("r.{x}"))
        .collect::<Vec<_>>()
        .join(",");
    let version = "coalesce((SELECT coalesce(src.version,src.id) FROM source src WHERE src.id=r.source),r.source)";
    let mut q = db.prepare(&format!(
        "{CLOCKS} SELECT {cols},coalesce({ACTIVE},0),{version}
  {where_clause} ORDER BY r.code,r.day,r.departure,r.id LIMIT 80 OFFSET ?7"
    ))?;
    let mut items = q
        .query_map(
            params![first, day, sec, scope, query, category, offset],
            |r| {
                let mut item = run_row(r)?;
                item["origin_operating_date"] = item["day"].clone();
                item["active"] = json!(r.get::<_, bool>(13)?);
                item["schedule_version"] = json!(r.get::<_, Option<String>>(14)?);
                let origin = item["day"].as_str().unwrap_or("");
                let departure = item["departure"].as_i64().and_then(|x| utc_at(origin, x));
                let arrival = item["arrival"].as_i64().and_then(|x| utc_at(origin, x));
                item["departure_at_utc"] = json!(departure);
                item["arrival_at_utc"] = json!(arrival);
                Ok(item)
            },
        )?
        .collect::<rusqlite::Result<Vec<_>>>()?;
    if identity {
        for item in &mut items {
            set_display_code(db, item)?;
        }
    }
    Ok(
        json!({"total":total,"items":items,"next":(offset.saturating_add(80)<total).then(||offset+80)}),
    )
}

pub(super) fn section(db: &Connection, day: &str, from: &str, to: &str) -> Result<Value> {
    ensure!(
        !from.is_empty() && !to.is_empty() && from != to,
        "Select two distinct stations"
    );
    let (first, day, _) = window(db, day, 0)?;
    let mut stmt=db.prepare(&format!("{CLOCKS}, calls AS MATERIALIZED (
     SELECT r.id,r.day,r.code,s.seq,s.station,s.departure,s.arrival,c.t,
        coalesce((SELECT coalesce(src.version,src.id) FROM source src WHERE src.id=r.source),r.source) AS version
     FROM clocks c CROSS JOIN run r ON r.day=c.day CROSS JOIN stop s ON s.run=r.id
     WHERE r.record='dated_plan' AND r.reason<>'source_time_conflict' AND r.arrival>c.t
       AND coalesce(r.departure,0)<c.t+86400 AND s.station IN (?4,?5)
   ), pairs AS (
     SELECT id,day,code,seq,station,departure,t,version,
           lead(station) OVER visit AS next_station,lead(arrival) OVER visit AS next_arrival
     FROM calls WINDOW visit AS (PARTITION BY id ORDER BY seq)
   ) SELECT id,day,code,seq,station=?4,departure-t,next_arrival-t,version FROM pairs
   WHERE station<>next_station AND departure>=0 AND next_arrival>=departure
     AND departure<t+86400 AND next_arrival>t
   ORDER BY departure-t,next_arrival-t,code,day,id,seq"))?;
    let items=stmt.query_map(params![first,day,0,from,to],|r|Ok(json!({
   "id":column(r,0)?,"day":column(r,1)?,"origin_operating_date":column(r,1)?,"code":column(r,2)?,
   "seq":r.get::<_,u32>(3)?,"forward":r.get::<_,bool>(4)?,"departure":r.get::<_,i64>(5)?,
   "arrival":r.get::<_,i64>(6)?,"schedule_version":column(r,7)?
 })))?.collect::<rusqlite::Result<Vec<_>>>()?;
    Ok(json!(items))
}

#[cfg(test)]
mod tests {
    use super::*;
    fn fixture() -> Result<Connection> {
        let db = Connection::open_in_memory()?;
        db.execute_batch("
  CREATE TABLE run(id TEXT,day TEXT,code TEXT,aliases TEXT,category TEXT,record TEXT,origin TEXT,destination TEXT,departure INT,arrival INT,corridor TEXT,reason TEXT,stop_count INT,source TEXT);
  CREATE TABLE motion(day TEXT,bucket INT,start INT,end INT,stationary INT,run TEXT,leg INT);
  CREATE TABLE leg(id INT,points TEXT);
  CREATE TABLE stop(run TEXT,station TEXT,seq INT, departure INT,arrival INT); CREATE TABLE station(id TEXT,name TEXT); CREATE TABLE source(id TEXT,version TEXT);
  CREATE TABLE train_motion_reuse(target_run TEXT,target_day TEXT,source_run TEXT,source_day TEXT);
  INSERT INTO source VALUES('before','v1'),('post-partial','v2');
  INSERT INTO run VALUES
   ('old','2026-12-24','Z328',NULL,'Z','dated_plan','A','B',100,345700,'bound','',2,'before'),
   ('today1','2026-12-28','Z328',NULL,'Z','dated_plan','A','B',50,100,NULL,'',2,'post-partial'),
   ('today2','2026-12-28','Z328','G888','Z','dated_plan','A','B',100,200,NULL,'',2,'post-partial'),
   ('donor','2026-12-23','Z328',NULL,'Z','archive','A','B',100,345700,'bound','',2,'before');
  INSERT INTO leg VALUES(1,'[[0,0,0],[1,0,1]]');
  INSERT INTO train_motion_reuse VALUES('old','2026-12-24','donor','2026-12-23');
  INSERT INTO motion VALUES('2026-12-23',576,345600,345700,0,'donor',1);
  INSERT INTO stop VALUES('old','a',0,345550,345550),('old','b',1,345625,345615),('old','a',2,345645,345640),('old','b',3,345700,345700),
   ('today1','a',0,50,50),('today1','b',1,100,100);

  ")?;
        Ok(db)
    }
    #[test]
    fn dynamic_origin_survives_96_hours_without_misattribution() -> Result<()> {
        let d = fixture()?;
        let v = frame(&d, "2026-12-28", 50)?;
        assert_eq!(v["stats"]["active"], 2);
        assert_eq!(v["stats"]["located"], 1);
        assert_eq!(v["stats"]["unlocated"], 1);
        assert_eq!(v["stats"]["active_previous_days"], 1);
        assert_eq!(v["markers"][0]["id"], "old");
        assert_eq!(v["markers"][0]["origin_operating_date"], "2026-12-24");
        assert_eq!(v["coverage"]["status"], "incomplete");
        assert_eq!(v["coverage"]["partial_days"], json!(["2026-12-28"]));
        assert_eq!(
            v["coverage"]["missing_days"],
            json!(["2026-12-25", "2026-12-26", "2026-12-27"])
        );
        assert_eq!(frame(&d, "2026-12-28", 100)?["stats"]["active"], 1);
        assert_eq!(frame(&d, "2026-12-27", DAY + 50)?, v);
        assert_eq!(
            frame(&d, "2026-12-29", 0)?["coverage"]["status"],
            "incomplete"
        );
        assert_eq!(
            frame(&d, "2027-01-09", 0)?["coverage"]["status"],
            "unavailable"
        );
        Ok(())
    }
    #[test]
    fn same_number_day_list_preserves_runs_and_versions() -> Result<()> {
        let d = fixture()?;
        let day = runs(&d, "2026-12-28", 50, "day", "Z328", "Z", 0)?;
        assert_eq!(day["total"], 2);
        assert_eq!(day["items"][0]["id"], "today1");
        assert_eq!(day["items"][1]["id"], "today2");
        assert_eq!(day["items"][0]["active"], true);
        assert_eq!(day["items"][1]["active"], false);
        let all = runs(&d, "2026-12-28", 50, "running", "Z328", "", 0)?;
        assert_eq!(all["total"], 2);
        assert_eq!(all["items"][0]["schedule_version"], "v1");
        assert_eq!(
            all["items"][0]["departure_at_utc"],
            json!(utc_at("2026-12-24", 100))
        );
        assert_eq!(all["items"][0]["arrival_at_utc"], json!(utc_at("2026-12-28", 100)));
        assert_eq!(all["items"][1]["schedule_version"], "v2");
        assert_eq!(
            runs(&d, "2026-12-28", 50, "day", "G888", "", 0)?["items"][0]["id"],
            "today2"
        );
        Ok(())
    }
    #[test]
    fn section_includes_previous_origin_midnight_and_repeated_turns() -> Result<()> {
        let d = fixture()?;
        let rows = section(&d, "2026-12-28", "a", "b")?;
        assert_eq!(rows.as_array().unwrap().len(), 4);
        assert_eq!(rows[0]["id"], "old");
        assert_eq!(rows[0]["departure"], -50);
        assert_eq!(rows[0]["arrival"], 15);
        assert_eq!(rows[0]["origin_operating_date"], "2026-12-24");
        assert_eq!(rows[1]["forward"], false);
        assert_eq!(rows[2]["seq"], 2);
        assert_eq!(rows[3]["id"], "today1");
        Ok(())
    }
    #[test]
    fn overlapping_distinct_motion_is_not_arbitrarily_located() -> Result<()> {
        let d = fixture()?;
        d.execute(
            "INSERT INTO motion VALUES('2026-12-23',576,345601,345700,0,'donor',1)",
            [],
        )?;
        let v = frame(&d, "2026-12-28", 50)?;
        assert_eq!(v["stats"]["active"], 2);
        assert_eq!(v["stats"]["located"], 0);
        assert_eq!(v["stats"]["missing_reference"], 1);
        assert_eq!(v["stats"]["missing_motion"], 1);
        assert_eq!(v["stats"]["motion_conflicts"], 1);
        Ok(())
    }
    #[test]
    fn real_snapshot_selected_witnesses_when_supplied() -> Result<()> {
        let Some(p) = std::env::var_os("RAILSCOPE_NATIONAL_TEST_DB") else {
            return Ok(());
        };
        let d = Connection::open_with_flags(p, OpenFlags::SQLITE_OPEN_READ_ONLY)?;
        let v = frame(&d, "2026-12-20", 36000)?;
        assert_eq!(v["stats"]["active"], 3242);
        assert_eq!(v["stats"]["active_previous_days"], 659);
        let markers = v["markers"].as_array().unwrap();
        for day in [18, 19, 20] {
            assert!(
                markers
                    .iter()
                    .any(|m| m["id"] == format!("GTFS:202612{day}:110000Z3280A"))
            );
        }
        assert_eq!(
            runs(&d, "2026-12-20", 36000, "running", "Z328", "", 0)?["total"],
            3
        );
        let v = frame(&d, "2026-12-28", 3600)?;
        assert_eq!(v["stats"]["active"], 1088);
        assert_eq!(v["stats"]["active_previous_days"], 1087);
        assert_eq!(v["coverage"]["partial_days"], json!(["2026-12-28"]));
        assert_eq!(
            frame(&d, "2026-11-30", 3600)?["coverage"]["missing_days"],
            json!(["2026-11-28", "2026-11-29"])
        );
        Ok(())
    }
}
