use crate::catalog::{self, Summary};
use anyhow::Result;
use geozero::{ToJson, wkb::Wkb};
use rusqlite::{Connection, OptionalExtension, params};
use serde::Serialize;
use serde_json::Value;
use std::collections::{BTreeSet, HashMap};

#[derive(Serialize)]
pub struct LineReference {
    pub line: Summary,
    pub source: String,
    pub snapshot: String,
    pub source_version: i64,
    pub verification_status: &'static str,
    pub confidence: &'static str,
}

fn tag<'a>(tags: &'a Value, key: &str) -> &'a str {
    tags[key].as_str().unwrap_or_default().trim()
}

fn names(name: &str, tags: &Value) -> BTreeSet<String> {
    [
        name,
        tag(tags, "name"),
        tag(tags, "name:zh"),
        tag(tags, "alt_name"),
    ]
    .into_iter()
    .flat_map(|value| value.split(';'))
    .map(str::trim)
    .filter(|value| !value.is_empty())
    .map(str::to_owned)
    .collect()
}

fn normalized(name: &str) -> &str {
    name.strip_suffix("鐵路")
        .or_else(|| name.strip_suffix("铁路"))
        .or_else(|| name.strip_suffix('线'))
        .or_else(|| name.strip_suffix('線'))
        .unwrap_or(name)
}

struct Candidate {
    id: String,
    name: String,
    source: String,
    version: i64,
    tags: Value,
}

fn candidates(db: &Connection) -> Result<HashMap<String, Vec<Candidate>>> {
    let mut query = db.prepare_cached(
        "SELECT l.id,l.name,s.ref,s.source_version,s.tags FROM entity l
         JOIN source_object s ON s.ref=l.source_ref WHERE l.kind='line' AND l.class='railway'
         AND l.status IN ('operating','unknown') AND json_extract(s.tags,'$.ref')<>''",
    )?;
    let mut by_code: HashMap<String, Vec<Candidate>> = HashMap::new();
    let mut rows = query.query([])?;
    while let Some(row) = rows.next()? {
        let tags: Value = serde_json::from_str(&row.get::<_, String>(4)?)?;
        by_code
            .entry(tag(&tags, "ref").to_owned())
            .or_default()
            .push(Candidate {
                id: row.get(0)?,
                name: row.get(1)?,
                source: row.get(2)?,
                version: row.get(3)?,
                tags,
            });
    }
    Ok(by_code)
}

fn matching<'a>(choices: &'a [Candidate], name: &str, tags: &Value) -> Option<&'a Candidate> {
    // Secondary aliases on ways may refer to a larger network (e.g. 新石铁路).
    let primary: BTreeSet<_> = [name, tag(tags, "name"), tag(tags, "name:zh")]
        .into_iter()
        .filter(|name| !name.is_empty())
        .map(normalized)
        .collect();
    let mut hits = choices.iter().filter(|candidate| {
        names(&candidate.name, &candidate.tags)
            .iter()
            .any(|name| primary.contains(normalized(name)))
    });
    let first = hits.next()?;
    hits.next().is_none().then_some(first)
}

pub fn reference(
    db: &Connection,
    edge: &Summary,
    tags: &Value,
    snapshot: &str,
) -> Result<Option<LineReference>> {
    let code = tag(tags, "ref");
    if code.is_empty() || edge.status != "operating" || !tag(tags, "service").is_empty() {
        return Ok(None);
    }
    let choices = candidates(db)?;
    let Some(candidate) = choices
        .get(code)
        .and_then(|choices| matching(choices, &edge.name, tags))
    else {
        return Ok(None);
    };
    Ok(
        catalog::by_id(db, &candidate.id)?.map(|line| LineReference {
            line,
            source: format!("{} + OSM way name/ref", candidate.source),
            snapshot: snapshot.into(),
            source_version: candidate.version,
            verification_status: "automatic_reference",
            confidence: "medium",
        }),
    )
}

pub fn track_services(db: &Connection, edge: &str) -> Result<Vec<Summary>> {
    let mut query = db.prepare_cached(
        "SELECT DISTINCT service_id FROM metro_service_track WHERE edge_id=?1 ORDER BY service_id LIMIT 50"
    )?;
    let ids = query
        .query_map([edge], |row| row.get::<_, String>(0))?
        .collect::<rusqlite::Result<Vec<_>>>()?;
    let mut lines = Vec::new();
    for id in ids {
        if let Some(line) = catalog::by_id(db, &id)? {
            lines.push(line);
        }
    }
    Ok(lines)
}

pub fn service_group(db: &Connection, id: &str) -> Result<Vec<Summary>> {
    let mut query = db.prepare_cached(
        "SELECT other.id FROM entity own JOIN source_object a ON a.ref=own.source_ref
         JOIN entity other ON other.kind='line' AND other.class=own.class
         JOIN source_object b ON b.ref=other.source_ref
         WHERE own.id=?1 AND own.kind='line' AND own.class IN ('subway','light_rail','tram','monorail')
         AND json_extract(a.tags,'$.network')<>'' AND json_extract(a.tags,'$.ref')<>''
         AND json_extract(a.tags,'$.network')=json_extract(b.tags,'$.network')
         AND json_extract(a.tags,'$.ref')=json_extract(b.tags,'$.ref')
         ORDER BY other.id LIMIT 64"
    )?;
    let ids = query
        .query_map([id], |row| row.get::<_, String>(0))?
        .collect::<rusqlite::Result<Vec<_>>>()?;
    let mut group = Vec::new();
    for id in ids {
        if let Some(line) = catalog::by_id(db, &id)? {
            group.push(line);
        }
    }
    Ok(group)
}

pub(crate) fn timetable_tracks(db: &Connection, id: &str) -> Result<String> {
    let mut ids = vec![id.to_owned()];
    ids.extend(service_group(db, id)?.into_iter().map(|line| line.id));
    let has_services: bool = db.query_row(
        "SELECT EXISTS(SELECT 1 FROM sqlite_schema WHERE name='metro_service_track')",
        [], |row| row.get(0),
    )?;
    let services = if has_services {
        "UNION SELECT edge_id FROM metro_service_track WHERE service_id IN (SELECT value FROM json_each(?1))"
    } else { "" };
    Ok(db.query_row(&format!(
        "SELECT json_group_array(track.id) FROM (
           SELECT member_id AS id FROM line_member WHERE line_id IN (SELECT value FROM json_each(?1)) {services}
         ) track JOIN edge e ON e.id=track.id"
    ), [serde_json::to_string(&ids)?], |row| row.get(0))?)
}

fn metro_geometry(db: &Connection, id: &str) -> Result<Option<Value>> {
    let v3: bool = db.query_row(
        "SELECT EXISTS(SELECT 1 FROM sqlite_schema WHERE name='metro_service_track')",
        [],
        |row| row.get(0),
    )?;
    let mut ids = service_group(db, id)?
        .into_iter()
        .map(|line| line.id)
        .collect::<Vec<_>>();
    if ids.is_empty() {
        ids.push(id.into());
    }
    let extra = if v3 {
        "UNION SELECT edge_id FROM metro_service_track WHERE service_id IN (SELECT value FROM json_each(?1))"
    } else {
        ""
    };
    let mut query = db.prepare(&format!(
        "WITH tracks(id) AS (SELECT member_id FROM line_member WHERE line_id IN (SELECT value FROM json_each(?1))
         {extra}) SELECT g.wgs84_wkb FROM tracks t JOIN entity e ON e.id=t.id AND e.kind='metro'
         JOIN geometry g ON g.entity_id=e.id WHERE g.wgs84_wkb IS NOT NULL ORDER BY e.id"
    ))?;
    let mut rows = query.query([serde_json::to_string(&ids)?])?;
    let mut parts = Vec::new();
    while let Some(row) = rows.next()? {
        parts.push(serde_json::from_str::<Value>(
            &Wkb(row.get::<_, Vec<u8>>(0)?).to_json()?,
        )?);
    }
    Ok((!parts.is_empty())
        .then(|| serde_json::json!({"type":"GeometryCollection","geometries":parts})))
}

// Some route relations have no railway ref, but their physical ways carry
// the exact route name as an alias. Add only existing operating edges with
// the same primary name and ref as a relation member.
fn unlisted_alias_edges(db:&Connection,id:&str,line_name:&str)->Result<Vec<String>>{
    let mut names=db.prepare_cached("SELECT DISTINCT e.name,json_extract(s.tags,'$.ref')
      FROM line_member m JOIN entity e ON e.id=m.member_id
      JOIN source_object s ON s.ref=e.source_ref
      WHERE m.line_id=?1 AND e.kind='rail' AND e.status='operating'
        AND json_extract(s.tags,'$.alt_name')=?2 AND e.name<>''")?;
    let pairs=names.query_map(params![id,line_name],|r|Ok((r.get::<_,String>(0)?,r.get::<_,Option<String>>(1)?)))?
        .collect::<rusqlite::Result<Vec<_>>>()?;
    let mut edges=BTreeSet::new();
    let mut query=db.prepare_cached("SELECT e.id FROM entity e
      JOIN source_object s ON s.ref=e.source_ref JOIN geometry g ON g.entity_id=e.id
      WHERE e.kind='rail' AND e.name=?1 AND e.status='operating'
        AND json_extract(s.tags,'$.alt_name')=?2
        AND coalesce(json_extract(s.tags,'$.ref'),'')=?3
        AND g.wgs84_wkb IS NOT NULL
        AND NOT EXISTS(SELECT 1 FROM line_member m WHERE m.line_id=?4 AND m.member_id=e.id)")?;
    for (name,reference) in pairs{
        edges.extend(query.query_map(params![name,line_name,reference.unwrap_or_default(),id],|r|r.get::<_,String>(0))?
            .collect::<rusqlite::Result<Vec<_>>>()?);
    }
    Ok(edges.into_iter().take(6000).collect())
}

pub fn geometry(db: &Connection, id: &str) -> Result<Option<Value>> {
    let line = db
        .query_row(
            "SELECT e.name,s.tags,e.class FROM entity e JOIN source_object s ON s.ref=e.source_ref
         WHERE e.id=? AND e.kind='line'",
            [id],
            |row| {
                Ok((
                    row.get::<_, String>(0)?,
                    row.get::<_, String>(1)?,
                    row.get::<_, String>(2)?,
                ))
            },
        )
        .optional()?;
    if line.as_ref().is_some_and(|(_, _, class)| {
        matches!(
            class.as_str(),
            "subway" | "light_rail" | "tram" | "monorail"
        )
    }) {
        if let Some(geometry) = metro_geometry(db, id)? {
            return Ok(Some(geometry));
        }
    }
    let mut display = catalog::geometry(db, id)?;
    let Some((name, tags, class)) = line else {
        return Ok(display);
    };
    if class != "railway" {
        return Ok(display);
    }
    let tags: Value = serde_json::from_str(&tags)?;
    if tag(&tags, "ref").is_empty() {
        let mut extra=Vec::new();
        let mut shape=db.prepare_cached("SELECT wgs84_wkb FROM geometry WHERE entity_id=?")?;
        for edge in unlisted_alias_edges(db,id,&name)? {
            let wkb:Vec<u8>=shape.query_row([edge],|r|r.get(0))?;
            extra.push(serde_json::from_str::<Value>(&Wkb(wkb).to_json()?)?);
        }
        if !extra.is_empty(){
            if let Some(mut value)=display.take(){
                if let Some(parts)=value["geometries"].as_array_mut(){
                    parts.extend(extra);
                    return Ok(Some(value))
                }
                extra.insert(0,value);
            }
            return Ok(Some(serde_json::json!({"type":"GeometryCollection","geometries":extra})))
        }
        return Ok(display);
    }
    let index = candidates(db)?;
    let Some(choices) = index.get(tag(&tags, "ref")) else {
        return Ok(display);
    };
    let mut search_names = BTreeSet::new();
    for name in names(&name, &tags) {
        let root = normalized(&name);
        for suffix in ["", "线", "线路", "铁路", "線", "鐵路"] {
            search_names.insert(format!("{root}{suffix}"));
        }
        search_names.insert(name);
    }
    let mut query = db.prepare_cached(
        "SELECT e.name,s.tags,g.wgs84_wkb FROM entity e JOIN geometry g ON g.entity_id=e.id
         JOIN source_object s ON s.ref=e.source_ref WHERE e.kind='rail' AND e.name=?1 AND e.status='operating'
         AND json_extract(s.tags,'$.ref')=?2 AND COALESCE(json_extract(s.tags,'$.service'),'')=''
         AND NOT EXISTS (SELECT 1 FROM line_member m JOIN entity l ON l.id=m.line_id
          WHERE m.member_id=e.id AND l.class='railway') AND g.wgs84_wkb IS NOT NULL",
    )?;
    let mut extra = Vec::new();
    for name in search_names {
        let mut rows = query.query(params![name, tag(&tags, "ref")])?;
        while let Some(row) = rows.next()? {
            let tags: Value = serde_json::from_str(&row.get::<_, String>(1)?)?;
            if matching(choices, &name, &tags).is_some_and(|line| line.id == id) {
                let shape = Wkb(row.get::<_, Vec<u8>>(2)?).to_json()?;
                extra.push(serde_json::from_str::<Value>(&shape)?);
            }
        }
    }
    if !extra.is_empty() {
        if let Some(mut display) = display.take() {
            if let Some(parts) = display["geometries"].as_array_mut() {
                parts.append(&mut extra);
                return Ok(Some(display));
            }
            extra.insert(0, display);
        }
        return Ok(Some(
            serde_json::json!({"type":"GeometryCollection","geometries":extra}),
        ));
    }
    Ok(display)
}

#[cfg(test)]
mod tests {
    use super::*;
    use serde_json::json;

    #[test]
    fn exact_way_alias_adds_only_missing_physical_edges(){
        let db=Connection::open_in_memory().unwrap();
        db.execute_batch("CREATE TABLE entity(id TEXT,kind TEXT,name TEXT,status TEXT,source_ref TEXT);
          CREATE TABLE source_object(ref TEXT,tags TEXT);
          CREATE TABLE line_member(line_id TEXT,member_id TEXT);
          CREATE TABLE geometry(entity_id TEXT,wgs84_wkb BLOB);
          INSERT INTO entity VALUES('a','rail','长珲城际线','operating','way-a');
          INSERT INTO entity VALUES('b','rail','长珲城际线','operating','way-b');
          INSERT INTO entity VALUES('c','rail','长珲城际线','operating','way-c');
          INSERT INTO source_object VALUES('way-a','{\"alt_name\":\"吉珲客运专线\",\"ref\":\"3020\"}');
          INSERT INTO source_object VALUES('way-b','{\"alt_name\":\"吉珲客运专线\",\"ref\":\"3020\"}');
          INSERT INTO source_object VALUES('way-c','{\"alt_name\":\"其他线路\",\"ref\":\"3020\"}');
          INSERT INTO line_member VALUES('line','a');
          INSERT INTO geometry VALUES('a',x'00');
          INSERT INTO geometry VALUES('b',x'00');
          INSERT INTO geometry VALUES('c',x'00');").unwrap();
        assert_eq!(unlisted_alias_edges(&db,"line","吉珲客运专线").unwrap(),vec!["b"]);
    }

    #[test]
    fn matches_main_identity_without_accepting_way_alias_or_ambiguity() {
        let candidate = |id: &str, name: &str, alias: &str| Candidate {
            id: id.into(),
            name: name.into(),
            source: id.into(),
            version: 1,
            tags: json!({"alt_name":alias}),
        };
        let mut lines = vec![
            candidate("xinyan", "新兖铁路", "新兖线"),
            candidate("xinshi", "新石铁路", ""),
        ];
        let way = json!({"name":"新兖线","alt_name":"新石铁路"});
        assert_eq!(matching(&lines, "新兖线", &way).unwrap().id, "xinyan");
        assert!(matching(&lines, "新荷段", &json!({"alt_name":"新兖线"})).is_none());
        lines.push(candidate("another", "新兖线路", "新兖线"));
        assert!(matching(&lines, "新兖线", &way).is_none());
    }
}
