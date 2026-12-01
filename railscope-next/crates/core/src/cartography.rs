//! Derive display facts from the immutable OSM source. Never use these to route a train.
use serde::Serialize;
use serde_json::Value;

#[derive(Serialize)]
pub struct Semantics {
    pub rail_system: &'static str,
    pub render_class: &'static str,
    pub lifecycle: &'static str,
    pub reason: &'static str,
    pub speed_kmh: Option<f64>,
    pub gauge_mm: Option<u32>,
    pub electrification: Option<&'static str>,
    pub business: Option<&'static str>,
    pub technical: Option<&'static str>,
    pub grade: Option<f64>,
}

/// Presentation roles. Names are used only for already indexed railway objects.
pub fn site_role(
    tags: &Value,
    kind: &str,
    class: &str,
    name: &str,
    symbol: &str,
) -> Option<(&'static str, &'static str)> {
    let railway = tags["railway"].as_str().unwrap_or("");
    let station = tags["station"].as_str().unwrap_or("");
    let named_facility =
        kind == "facility" && matches!(class, "station_area" | "station_building" | "railway_land");
    let railway_area = named_facility
        && (class != "station_area"
            || tags["landuse"] == "railway"
            || tags["train"] == "yes"
            || tags["subway"] == "yes"
            || !railway.is_empty());
    if named_facility
        || kind == "station"
        || (kind == "facility"
            && matches!(
                railway,
                "yard" | "junction" | "depot" | "workshop" | "engine_shed" | "signal_box"
            ))
    {
        let tagged = match (railway, station, tags["railway:facility"].as_str()) {
            ("junction" | "crossover" | "spur_junction" | "signal_box", _, _) => Some("junction"),
            ("depot" | "workshop" | "engine_shed", _, _)
            | (_, "depot", _)
            | (_, _, Some("depot")) => Some("depot"),
            (_, "marshalling_yard" | "marshalling", _) | (_, _, Some("marshalling_yard")) => {
                Some("marshalling")
            }
            ("yard", _, _) | (_, "yard", _) => Some("yard"),
            _ => None,
        };
        if let Some(role) = tagged {
            return Some((role, "OSM 场站标签"));
        }
        if railway_area
            || kind == "station"
                && !matches!(symbol, "bus_station" | "unclassified_transport_station")
        {
            let name = name.trim();
            let named = if name.ends_with("线路所") || name.ends_with("信号所") {
                Some("junction")
            } else if name.ends_with("编组站") || name.ends_with("编组场") {
                Some("marshalling")
            } else if [
                "车辆段",
                "停车场",
                "动车所",
                "动车段",
                "运用所",
                "机务段",
                "整备所",
                "检修基地",
            ]
            .iter()
            .any(|suffix| name.ends_with(suffix))
            {
                Some("depot")
            } else if name.ends_with("货场") || name.ends_with("车场") {
                Some("yard")
            } else {
                None
            };
            if let Some(role) = named {
                return Some((role, "场站名称参考"));
            }
        }
    }
    match symbol {
        "metro_station" | "metro_interchange" | "tram_stop" => Some(("metro", "OSM 轨道站标签")),
        "rail_station_passenger" | "rail_station_unknown" | "rail_halt" => {
            Some(("station", "OSM 铁路站标签"))
        }
        "rail_junction_site" | "rail_crossover_site" | "rail_spur_junction_site" => {
            Some(("junction", "OSM 场站标签"))
        }
        _ => None,
    }
}

fn limit(value: &str) -> Option<f64> {
    let (number, factor) = match value.split_once(' ') {
        Some((number, "mph")) => (number, 1.609344),
        Some((number, "km/h" | "kmh" | "kph")) => (number, 1.0),
        None => (value, 1.0),
        _ => return None,
    };
    let number = number.parse::<f64>().ok()? * factor;
    (number.is_finite() && number > 0.0).then_some(number)
}

/// Display classification only. The graph keeps its existing mode and stable IDs.
pub fn rail_system(tags: &Value, kind: &str, category: &str) -> &'static str {
    let tag = |key: &str| tags[key].as_str().unwrap_or_default();
    let urban = |value: &str| {
        matches!(
            value,
            "subway" | "light_rail" | "tram" | "monorail" | "maglev" | "funicular"
        )
    };
    if !matches!(kind, "rail" | "metro" | "line" | "station" | "facility")
        || kind == "line" && category == "road"
    {
        return "not_rail";
    }
    if kind == "metro"
        || matches!(category, "metro_station" | "tram_stop" | "subway_entrance")
        || [
            "railway",
            "station",
            "route",
            "construction",
            "proposed",
            "construction:railway",
            "proposed:railway",
        ]
        .into_iter()
        .any(|key| urban(tag(key)))
        || ["subway", "light_rail", "tram", "monorail", "maglev"]
            .into_iter()
            .any(|key| tag(key) == "yes")
    {
        return "urban";
    }
    let network = tag("network");
    let operator = tag("operator");
    let identity = [network, operator, tag("owner")];
    if identity.iter().any(|value| {
        matches!(
            *value,
            "中国铁路"
                | "中国国家铁路集团"
                | "中国国家铁路集团有限公司"
                | "中国铁路总公司"
                | "China Railway"
        ) || value.starts_with("中国铁路") && value.contains("局")
    }) {
        return "national";
    }
    if identity
        .iter()
        .any(|value| value.contains("地方铁路") || value.contains("地方铁道"))
        || matches!(tag("usage"), "industrial" | "military" | "tourism")
        || matches!(tag("railway"), "narrow_gauge" | "preserved")
        || matches!(category, "narrow_gauge" | "preserved")
    {
        return "local";
    }
    "unclassified"
}

/// Resolve untagged facilities through explicit map relation membership.
pub(crate) fn facility_system(
    db: &rusqlite::Connection,
    id: &str,
    has_relations: bool,
) -> anyhow::Result<&'static str> {
    let stop_area = if has_relations {
        "UNION SELECT line.id FROM entity own CROSS JOIN source_relation_member m ON m.member_ref=own.source_ref
         CROSS JOIN entity line ON line.source_ref=m.relation_ref AND line.kind='line' WHERE own.id=?1
         UNION SELECT line.id FROM entity own CROSS JOIN source_relation_member m ON m.member_ref=own.source_ref
         CROSS JOIN source_object area ON area.ref=m.relation_ref AND json_extract(area.tags,'$.public_transport')='stop_area'
         CROSS JOIN source_relation_member stop ON stop.relation_ref=area.ref
         CROSS JOIN source_relation_member service ON service.member_ref=stop.member_ref
           AND service.role IN ('stop','stop_entry_only','stop_exit_only','platform','platform_entry_only','platform_exit_only')
         CROSS JOIN entity line ON line.source_ref=service.relation_ref AND line.kind='line' WHERE own.id=?1"
    } else {
        ""
    };
    let sql = format!(
        "WITH linked(id) AS (SELECT line_id FROM line_member WHERE member_id=?1 {stop_area})
         SELECT e.class,s.tags FROM linked CROSS JOIN entity e ON e.id=linked.id
         CROSS JOIN source_object s ON s.ref=e.source_ref
         WHERE e.kind='line' ORDER BY e.name,e.id LIMIT 64"
    );
    let mut statement = db.prepare_cached(&sql)?;
    let mut rows = statement.query([id])?;
    let mut result = "unclassified";
    while let Some(row) = rows.next()? {
        let category: String = row.get(0)?;
        let tags: Value = serde_json::from_str(&row.get::<_, String>(1)?)?;
        let system = rail_system(&tags, "line", &category);
        if matches!(system, "unclassified" | "not_rail") {
            continue;
        }
        if result != "unclassified" && result != system {
            return Ok("unclassified");
        }
        result = system;
    }
    Ok(result)
}

pub fn classify(
    tags: &Value,
    kind: &str,
    legacy_class: &str,
    status: &str,
    verified: bool,
) -> Semantics {
    let tag = |key: &str| tags.get(key).and_then(Value::as_str).unwrap_or("");
    let raw = tag("railway");
    let states = ["construction", "proposed", "disused", "abandoned", "razed"];
    let mut markings = states
        .into_iter()
        .filter(|state| raw == *state || !tag(&format!("{state}:railway")).is_empty());
    let marking = markings.next();
    let conflict = markings.next().is_some();
    let lifecycle = if conflict {
        "unknown"
    } else if let Some(value) = marking {
        value
    } else {
        match status {
            "operating" => "active",
            "construction" => "construction",
            "planned" => "proposed",
            "disused" => "disused",
            _ => "unknown",
        }
    };
    let mode = if let Some(key) = marking {
        let prefixed = tag(&format!("{key}:railway"));
        if !prefixed.is_empty() {
            prefixed
        } else if raw == key {
            tag(key)
        } else {
            raw
        }
    } else {
        raw
    };
    let (render_class, reason) = match kind {
        "rail" | "metro" => match (conflict, tag("service"), mode) {
            (true, _, _) => ("unknown_track", "多个生命周期标记冲突"),
            (_, "siding", _) => ("track_siding", "OSM service=siding"),
            (_, "yard", _) => ("track_yard", "OSM service=yard"),
            (_, "crossover", _) => ("track_crossover", "OSM service=crossover"),
            (_, "spur", _) => ("track_spur", "OSM service=spur"),
            (_, "", "rail" | "narrow_gauge") => match (tag("highspeed"), tag("usage")) {
                ("yes", "" | "main") => ("rail_highspeed", "OSM highspeed=yes，需独立核验"),
                ("yes", _) => ("unknown_track", "highspeed 与线路用途需核查"),
                (_, "main") => ("rail_main", "OSM usage=main"),
                (_, "branch") => ("rail_branch", "OSM usage=branch"),
                _ => ("rail_unspecified", "缺少线路等级证据"),
            },
            (_, "", "subway") => ("metro_track", "OSM railway=subway"),
            (_, "", "light_rail") => ("light_rail_track", "OSM railway=light_rail"),
            (_, "", "tram") => ("tram_track", "OSM railway=tram"),
            (_, "", "monorail" | "maglev") => ("monorail_track", "OSM 轨道制式"),
            _ => ("unknown_track", "制式或轨道用途未分类"),
        },
        "station" | "facility" => match (raw, legacy_class) {
            ("yard", _) => ("rail_yard_site", "OSM railway=yard"),
            ("junction", _) => ("rail_junction_site", "OSM railway=junction"),
            ("crossover", _) => ("rail_crossover_site", "OSM railway=crossover"),
            ("spur_junction", _) => ("rail_spur_junction_site", "OSM railway=spur_junction"),
            ("halt", _) => ("rail_halt", "OSM railway=halt"),
            ("tram_stop", _) => ("tram_stop", "OSM railway=tram_stop"),
            ("switch", _) => ("switch_detail", "OSM railway=switch"),
            ("level_crossing", _) | (_, "level_crossing") => {
                ("level_crossing_detail", "OSM railway=level_crossing")
            }
            ("railway_crossing", _) => ("railway_crossing_detail", "OSM railway=railway_crossing"),
            ("signal", _) => ("signal_detail", "OSM railway=signal"),
            ("subway_entrance", _) => ("subway_entrance", "OSM railway=subway_entrance"),
            ("platform", _) | (_, "platform") => ("platform", "保留源几何类型"),
            (_, "station_building") => ("station_building", "来源标注为站房建筑"),
            (_, "railway_land") | (_, "station_area") if tag("landuse") == "railway" => {
                ("railway_land", "普通铁路用地")
            }
            (_, "station_area") => ("station_area", "来源标注为站区"),
            (_, "metro_station") if verified && tag("transfer_verified") == "yes" => {
                ("metro_interchange", "已核验实际换乘关系")
            }
            (_, "metro_station") => ("metro_station", "OSM 城市轨道站"),
            (_, "rail_station") if raw != "station" && tag("train") != "yes" => {
                if tag("bus") == "yes"
                    || tag("highway") == "bus_stop"
                    || tag("amenity") == "bus_station"
                {
                    ("bus_station", "OSM 公交场站或站点")
                } else {
                    ("unclassified_transport_station", "缺少铁路车站来源证据")
                }
            }
            (_, "rail_station") if tag("passenger") == "yes" => {
                ("rail_station_passenger", "OSM passenger=yes")
            }
            (_, "rail_station") => ("rail_station_unknown", "客运业务未确认"),
            _ => ("rail_site_unknown", "未分类铁路设施"),
        },
        _ => ("", "沿用源分类"),
    };
    let business = match (tag("passenger"), tag("freight")) {
        ("yes", "yes") => Some("mixed"),
        ("yes", _) => Some("passenger"),
        ("no" | "", "yes" | "only") => Some("freight"),
        _ => None,
    };
    let technical = if verified {
        match tag("technical_class") {
            "marshalling" => Some("marshalling"),
            "district" => Some("district"),
            "intermediate" => Some("intermediate"),
            _ => None,
        }
    } else {
        None
    };
    let grade = if verified {
        match tag("verified_grade") {
            "0" => Some(1.30),
            "1" => Some(1.20),
            "2" => Some(1.10),
            "3" => Some(1.00),
            "4" => Some(0.90),
            "5" => Some(0.85),
            _ => None,
        }
    } else {
        None
    };
    Semantics {
        rail_system: rail_system(tags, kind, legacy_class),
        render_class,
        lifecycle,
        reason,
        speed_kmh: limit(tag("maxspeed")),
        gauge_mm: tag("gauge").parse::<u32>().ok().filter(|v| *v > 0),
        electrification: match tag("electrified") {
            "contact_line" => Some("overhead"),
            "rail" => Some("third_rail"),
            "no" => Some("none"),
            _ => None,
        },
        business,
        technical,
        grade,
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use serde_json::json;

    #[test]
    fn network_evidence_is_independent_of_facility_type_and_status() {
        for (tags, kind, class, expected) in [
            (
                json!({"railway":"platform","subway":"yes"}),
                "facility",
                "platform",
                "urban",
            ),
            (
                json!({"railway":"switch","operator":"中国铁路上海局集团有限公司"}),
                "facility",
                "switch",
                "national",
            ),
            (
                json!({"railway":"rail","usage":"industrial"}),
                "rail",
                "freight",
                "local",
            ),
            (
                json!({"railway":"signal","ref":"0041"}),
                "facility",
                "signal",
                "unclassified",
            ),
            (
                json!({"railway":"proposed","proposed":"subway"}),
                "metro",
                "subway",
                "urban",
            ),
        ] {
            assert_eq!(rail_system(&tags, kind, class), expected);
        }
    }

    #[test]
    fn derives_track_types_and_lifecycle_independently() {
        for (tags, expected) in [
            (json!({"railway":"rail", "usage":"main"}), "rail_main"),
            (
                json!({"railway":"rail", "maxspeed":"350", "name":"某高铁"}),
                "rail_unspecified",
            ),
            (
                json!({"railway":"rail", "highspeed":"yes"}),
                "rail_highspeed",
            ),
            (
                json!({"railway":"rail", "highspeed":"yes", "service":"siding"}),
                "track_siding",
            ),
            (
                json!({"railway":"rail", "service":"crossover"}),
                "track_crossover",
            ),
            (
                json!({"railway":"rail", "usage":"main", "service":"unknown"}),
                "unknown_track",
            ),
        ] {
            assert_eq!(
                classify(&tags, "rail", "", "operating", false).render_class,
                expected
            );
        }
        let x = classify(
            &json!({"abandoned:railway":"rail"}),
            "rail",
            "",
            "disused",
            false,
        );
        assert_eq!(x.lifecycle, "abandoned");
        assert!(x.speed_kmh.is_none());
        assert!((limit("55 mph").unwrap() - 88.51392).abs() < 1e-9);
        assert!(limit("80;100").is_none());
    }

    #[test]
    fn station_evidence_does_not_follow_track_purpose() {
        for (tags, kind, class, output) in [
            (
                json!({"railway":"station", "railway:station_category":"CN:0"}),
                "station",
                "rail_station",
                "rail_station_unknown",
            ),
            (
                json!({"railway":"station", "passenger":"yes"}),
                "station",
                "rail_station",
                "rail_station_passenger",
            ),
            (
                json!({"railway":"halt"}),
                "station",
                "rail_station",
                "rail_halt",
            ),
            (
                json!({"public_transport":"station","bus":"yes","name":"龙江小区"}),
                "station",
                "rail_station",
                "bus_station",
            ),
            (
                json!({"public_transport":"station"}),
                "station",
                "rail_station",
                "unclassified_transport_station",
            ),
            (
                json!({"public_transport":"station","bus":"yes","train":"yes"}),
                "station",
                "rail_station",
                "rail_station_unknown",
            ),
            (
                json!({"railway":"crossover"}),
                "facility",
                "crossover",
                "rail_crossover_site",
            ),
            (
                json!({"railway":"yard"}),
                "facility",
                "yard",
                "rail_yard_site",
            ),
            (
                json!({"railway":"platform"}),
                "facility",
                "platform",
                "platform",
            ),
            (
                json!({"railway":"level_crossing"}),
                "facility",
                "level_crossing",
                "level_crossing_detail",
            ),
            (
                json!({"building":"train_station"}),
                "facility",
                "station_building",
                "station_building",
            ),
            (
                json!({"landuse":"railway"}),
                "facility",
                "station_area",
                "railway_land",
            ),
        ] {
            let result = classify(&tags, kind, class, "unknown", false);
            assert_eq!(result.render_class, output);
            assert!(result.grade.is_none());
        }
        let tags = json!({"station":"subway","transfer_verified":"yes"});
        assert_eq!(
            classify(&tags, "station", "metro_station", "unknown", true).render_class,
            "metro_interchange"
        );
    }
}
