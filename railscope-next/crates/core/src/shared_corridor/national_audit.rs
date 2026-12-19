use super::*;
use std::{fs::{self, File}, io::{BufRead, BufReader, Write}, path::PathBuf, sync::{Arc, Mutex, atomic::{AtomicUsize,Ordering}}};

fn labeled_local_count(r:&Value)->usize {
    let count=|w:&Value|w["local_preview"].as_array().map_or(0,Vec::len);
    r["gap_windows"].as_array().map_or_else(||count(r), |parts|parts.iter().map(count).sum())
}

fn inspect(b:&Connection,g:&Connection,work:&mut Connection,input:&Value,snapshot:&str,scope:&str,partial:&Path,junction:&Path)->Result<(Value,Value)> {
    let day=input["day"].as_str().context("invalid manifest day")?;
    let run=input["run"].as_str().context("invalid manifest run")?;
    let formal=input["formal"].as_bool().context("invalid manifest cohort")?;
    let local=if formal {None}else{
        Some(crate::operations::local_corridor::execute(b,work,g,snapshot,scope,
            serde_json::from_value(json!({"day":day,"run":run}))?)?)
    };
    let d=execute(b,g,day,run,scope,local.clone(),partial,Some(junction))?;
    let rows=d[if formal{"rows"}else{"projection"}].as_array().context("missing editable route")?;
    let mut failures=Vec::new();
    let mut gaps=Vec::new();
    let mut unnamed=0usize;
    let mut detail_probe=Network::new(g);
    let proof=&d["presentation_proof"];
    if proof["fallback"]!=false||proof["clips_unchanged"]!=true||proof["failures_unchanged"]!=true||proof["local_choices_unchanged"]!=true {
        failures.push(json!({"reason":"projection_conservation"}));
    }
    let mut cursor=None::<&Value>;
    let mut seen_break=false;
    let mut after_break_named=Vec::new();
    let mut hard_break_count=0usize;
    let mut window_count=0usize;
    for (i,r) in rows.iter().enumerate(){
        let has_clips=!read_clips(r).is_empty();
        let missing=r["status"]=="failed"||!has_clips||r["line_id"].is_null();
        if missing {
            gaps.push(json!({"row":i,"slot":r["local_index"],"from":r["from"]["name"],"to":r["to"]["name"],
                "status":r["status"],"reason":r["reason"],"line":r["line_name"],"tracks":r["track_count"],
                "conflict":r["blocking_evidence"].as_bool().unwrap_or(false)||r["status"]=="failed"&&has_clips}));
            if let Some(windows)=r["gap_windows"].as_array(){
                for w in windows {gaps.push(json!({"row":i,"slot":w["local_index"],"from":w["from"]["name"],"to":w["to"]["name"],
                    "status":w["status"],"reason":w["reason"],"conflict":false}));}
            }
        }
        if let Some(missing)=r["operational_identity"]["missing_member_clips"].as_array().filter(|a|!a.is_empty()){
            gaps.push(json!({"row":i,"from":r["from"]["name"],"to":r["to"]["name"],"line":r["line_name"],
                "reason":"线路关系局部成员待核","status":"identity_pending","tracks":missing.len(),"conflict":false}));
        }
        for name in ["terminal_lead","terminal_lead_arrival"]{
            if r[name]["identity_pending"]==true {gaps.push(json!({"row":i,"line":r["line_name"],"reason":"首末接续线路身份待核","status":"identity_pending","conflict":false}));}
        }
        let independent=labeled_local_count(r);
        if seen_break&&r["line_id"].is_string()&&(has_clips||independent>0){
            after_break_named.push(json!({"row":i,"id":r["line_id"],"line":r["line_name"],"closed_signed_clips":has_clips,"local_choices":independent}));
        }
        if r["status"]=="failed"&&(r["blocking_evidence"]==true||has_clips){
            seen_break=true;hard_break_count+=1;
        }
        window_count+=r["gap_windows"].as_array().map_or(0,Vec::len);
        let name=r["from"]["name"].as_str().unwrap_or("");
        let pending=|p:&Value|p["status"]=="candidate"&&read_clips(p).is_empty()
            &&p["reference_preview"].as_array().is_none_or(|v|v.is_empty());
        if pending(r)&&i>0 {
            if r["from"]["name_basis"]=="gap_stop"&&!name.is_empty() {
                failures.push(json!({"row":i,"reason":"timetable_station_leaked_into_unresolved_main_row","name":name}));
            }
            if cursor.is_some_and(|p|pending(p)&&p["line_id"]==r["line_id"]) {
                failures.push(json!({"row":i,"reason":"same_unresolved_window_split"}));
            }
        }
        if r["signed_sections_pending"]==true {
            let pieces=r["signed_sections"].as_array().into_iter().flatten()
                .flat_map(|p|serde_json::from_value::<Vec<Clip>>(p.clone()).unwrap_or_default()).collect::<Vec<_>>();
            if r["status"]!="candidate"||normalize(&pieces)!=read_clips(r) {
                failures.push(json!({"row":i,"reason":"signed_partial_geometry_partition_lost"}));
            }
        }
        let mixed=|p:&Value|pending(p)||p["signed_sections_pending"]==true;
        if cursor.is_some_and(|p|p["line_id"].is_string()&&p["line_id"]==r["line_id"]
            &&p["status"]!="failed"&&r["status"]!="failed"&&(mixed(p)||mixed(r))
            &&r["junction"].is_null()&&r["reversal"].is_null()
            &&p["explicit_track_edit"]!=true&&r["explicit_track_edit"]!=true
            &&p["reference_preview"].as_array().is_none_or(|v|v.is_empty())
            &&r["reference_preview"].as_array().is_none_or(|v|v.is_empty())) {
            failures.push(json!({"row":i,"reason":"known_line_split_across_signed_and_pending"}));
        }
        if i>0&&r["line_id"].is_string()&&mixed(r)&&name.is_empty()&&r["from"]["location_pending"]!=true {
            failures.push(json!({"row":i,"reason":"missing_explicit_pending_location_for_known_local_line"}));
        }
        if i>0&&has_clips&&r["status"]!="failed"&&cursor.is_some_and(|p|p["status"]!="failed"&&!read_clips(p).is_empty()) {
            if name.is_empty(){
                if r["line_id"].is_string()&&cursor.is_some_and(|p|p["line_id"].is_string()&&p["line_id"]!=r["line_id"]){unnamed+=1;}
            }else if !verified_owner(&r["from"])||!r["from"]["place_id"].is_string() {
                failures.push(json!({"row":i,"reason":"uncertified_main_endpoint","name":name}));
            }
            if r["line_id"].is_string()&&cursor.is_some_and(|p|p["line_id"]==r["line_id"]){
                failures.push(json!({"row":i,"reason":"same_line_split","line":r["line_name"]}));
            }
        }
        if !name.is_empty()&&!meaningful_name(name){failures.push(json!({"row":i,"reason":"invalid_endpoint_name","name":name}));}
        if missing&&r["reason"].as_str().unwrap_or("").is_empty(){failures.push(json!({"row":i,"reason":"missing_gap_reason"}));}
        if let Some(j)=r["junction"].as_object(){
            if j.get("clips").and_then(Value::as_array).is_none_or(|a|a.is_empty()){
                failures.push(json!({"row":i,"reason":"missing_junction_trace"}));
            }else{
                let clips:Vec<Clip>=serde_json::from_value(r["junction"]["clips"].clone())?;
                if !clips.windows(2).all(|p|detail_probe.contact(&p[0],&p[1]).is_ok()){
                    failures.push(json!({"row":i,"reason":"junction_trace_contact_mismatch"}));
                }
            }
        }
        for point in r["internal_points"].as_array().into_iter().flatten(){
            let clips:Vec<Clip>=serde_json::from_value(point["clips"].clone()).unwrap_or_default();
            if clips.is_empty()||!clips.windows(2).all(|p|detail_probe.contact(&p[0],&p[1]).is_ok()||point["reversal"]==true&&reversal(&p[0],&p[1])){
                failures.push(json!({"row":i,"reason":"local_detail_contact_mismatch"}));
            }
        }
        cursor=Some(r);
    }
    let route=ordered_geometry(rows);
    let tracks=read_tracks(g,&route)?;
    for (i,c) in route.iter().enumerate(){
        if !tracks.contains_key(&c.0)||!(0.0..=1.0).contains(&c.2)||!(0.0..=1.0).contains(&c.3)||c.1!=(c.3>c.2){
            failures.push(json!({"clip":i,"reason":"invalid_directed_clip","edge":c.0}));
        }
        if formal&&!direction(tracks.get(&c.0),c.1){failures.push(json!({"clip":i,"reason":"formal_track_direction_or_lifecycle","edge":c.0}));}
    }
    if formal {
        let raw:String=b.query_row("SELECT c.edges FROM run r JOIN corridor c ON c.id=r.corridor WHERE r.id=?",[run],|r|r.get(0))?;
        if normalize(&serde_json::from_str::<Vec<Clip>>(&raw)?)!=route {failures.push(json!({"reason":"formal_path_changed"}));}
        if d["group"].is_null(){failures.push(json!({"reason":"formal_reference_lost"}));}
    } else if !d["group"].is_null(){failures.push(json!({"reason":"draft_became_formal"}));}
    let mut stmt=b.prepare_cached("SELECT station,code,arrival,departure FROM stop WHERE run=? ORDER BY seq")?;
    let stops=stmt.query_map([run],|r|Ok(json!([r.get::<_,String>(0)?,r.get::<_,String>(1)?,r.get::<_,Option<i64>>(2)?,r.get::<_,Option<i64>>(3)?])))?
        .collect::<rusqlite::Result<Vec<_>>>()?;
    if json!(stops)!=input["stops"]{failures.push(json!({"reason":"timetable_mismatch"}));}
    if !formal {
        let slots=local.as_ref().and_then(|v|v["rows"].as_array()).map_or(0,Vec::len);
        let covered=rows.iter().flat_map(|r|r["diagnostics"].as_array().into_iter().flatten())
            .filter_map(|r|r["index"].as_u64()).collect::<BTreeSet<_>>();
        if (0..slots).any(|i|!covered.contains(&(i as u64))){failures.push(json!({"reason":"diagnostic_interval_lost"}));}
    }
    let cohort=if formal{"formal"}else if route.is_empty(){"no_evidence"}else{"partial"};
    let old_policy=failures.iter().filter(|f|f["reason"]=="formal_track_direction_or_lifecycle").count();
    let structure_ok=failures.len()==old_policy&&(old_policy==0||gaps.iter().any(|r|r["conflict"]==true));
    let result=json!({"pattern":input["pattern"],"day":day,"run":run,"code":input["code"],"cohort":cohort,
        "row_count":rows.len()+1,"clips":route.len(),"unnamed_transfers":unnamed,"gaps":gaps,"failures":failures,
        "structure_ok":structure_ok,"legacy_policy_clips":old_policy,"after_break_named":after_break_named,
        "hard_break_count":hard_break_count,"window_count":window_count,"local_option_count":proof["local_choices"],"projection_ok":failures.is_empty(),"fully_resolved":failures.is_empty()&&gaps.is_empty()&&unnamed==0});
    Ok((result,d))
}

#[test]
#[ignore="read-only national data and frozen pattern manifest required"]
fn frozen_national_projection() -> Result<()> {
    let dir=PathBuf::from(std::env::var_os("RS_NATIONAL_AUDIT").context("RS_NATIONAL_AUDIT required")?);
    let root=PathBuf::from(std::env::var_os("RS_NATIONAL_DATA").context("RS_NATIONAL_DATA required")?);
    let snapshot="china-osm-202609-v3";
    let pack=root.join("packs").join(snapshot);
    let manifest=crate::pack::Manifest::read(&pack)?;
    let scope=format!("{snapshot}:{}",manifest.files["canonical.sqlite"]);
    let manifest_rows=BufReader::new(File::open(dir.join("manifest.jsonl"))?).lines()
        .map(|r|Ok(serde_json::from_str::<Value>(&r?)?)).collect::<Result<Vec<_>>>()?;
    ensure!(manifest_rows.len()==12_804,"expected 12,804 exact patterns, got {}",manifest_rows.len());
    let result_path=dir.join("cases.jsonl");
    let mut done=BTreeSet::new();
    if result_path.exists(){for line in BufReader::new(File::open(&result_path)?).lines(){
        let value:Value=serde_json::from_str(&line?)?;
        done.insert(value["pattern"].as_str().context("invalid receipt")?.to_owned());
    }}
    let mut rows=manifest_rows.into_iter().filter(|r|!done.contains(r["pattern"].as_str().unwrap_or(""))).collect::<Vec<_>>();
    // Required regressions first, without excluding any remaining pattern.
    let examples=["G1016","C6124","C101","D2292","G1329","C903","V3756"];
    rows.sort_by_key(|r|!examples.contains(&r["code"].as_str().unwrap_or("")));
    let output=Arc::new(Mutex::new(fs::OpenOptions::new().create(true).append(true).open(result_path)?));
    let cursor=AtomicUsize::new(0);
    let count=AtomicUsize::new(done.len());
    let workers=std::env::var("RS_NATIONAL_WORKERS").ok().and_then(|v|v.parse::<usize>().ok()).unwrap_or(4).clamp(1,12);
    std::thread::scope(|threads|->Result<()> {
        let mut tasks=Vec::new();
        for _ in 0..workers {
            tasks.push(threads.spawn(||->Result<()> {
                let research=root.join("research");
                let flags=rusqlite::OpenFlags::SQLITE_OPEN_READ_ONLY;
                let b=Connection::open_with_flags(research.join("research.sqlite"),flags)?;
                let g=Connection::open_with_flags(pack.join("canonical.sqlite"),flags)?;
                b.execute_batch("PRAGMA cache_size=-32768; PRAGMA mmap_size=1073741824; BEGIN; PRAGMA query_only=ON;")?;
                g.execute_batch("PRAGMA cache_size=-65536; PRAGMA mmap_size=2147483648; BEGIN; PRAGMA query_only=ON;")?;
                let mut work=Connection::open_in_memory()?;
                crate::operations::initialize(&work)?;
                while let Some(row)=rows.get(cursor.fetch_add(1,Ordering::Relaxed)) {
                    let audit=inspect(&b,&g,&mut work,row,snapshot,&scope,&research.join("partial-corridor-v1.sqlite"),&research.join("junction-names-v1.sqlite"));
                    let result=match audit {
                        Ok((result,d))=>{
                            if examples.contains(&row["code"].as_str().unwrap_or("")){
                                let path=dir.join(format!("{}-{}.json",row["code"].as_str().unwrap(),&row["pattern"].as_str().unwrap()[..12]));
                                fs::write(path,serde_json::to_vec_pretty(&d)?)?;
                            } result
                        },
                        Err(e)=>json!({"pattern":row["pattern"],"run":row["run"],"day":row["day"],"code":row["code"],
                            "cohort":if row["formal"]==true{"formal"}else{"unknown"},"projection_ok":false,"fully_resolved":false,"error":format!("{e:#}")}),
                    };
                    let mut out=output.lock().unwrap();
                    writeln!(&mut *out,"{}",serde_json::to_string(&result)?)?;
                    out.flush()?;
                    let n=count.fetch_add(1,Ordering::Relaxed)+1;
                    if n%100==0||n==12_804{eprintln!("national cases {n}/12804");}
                }
                Ok(())
            }));
        }
        for task in tasks{task.join().map_err(|_|anyhow::anyhow!("audit worker panicked"))??;}
        Ok(())
    })?;
    ensure!(count.load(Ordering::Relaxed)==12_804,"incomplete audit");
    Ok(())
}
