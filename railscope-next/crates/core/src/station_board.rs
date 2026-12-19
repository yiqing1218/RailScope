//! Read-only passenger-information evidence. Not topology or live dispatch.
use anyhow::{Context, Result, ensure};
use serde_json::Value;
use std::{fs::File, io::Read, path::Path};

pub(crate) fn for_run(directory: &Path, day: &str, id: &str) -> Result<Vec<Value>> {
    let b=day.as_bytes();
    ensure!(b.len()==10 && b.iter().enumerate().all(|(i,c)| if i==4||i==7{*c==b'-'}else{c.is_ascii_digit()}), "无效运营日");
    ensure!(!id.is_empty() && id.len()<=256, "无效车次记录");
    let path=directory.join("by-run").join(format!("{day}.json"));
    let file=match File::open(path) {
        Ok(file)=>file,
        Err(e) if e.kind()==std::io::ErrorKind::NotFound=>return Ok(Vec::new()),
        Err(e)=>return Err(e.into()),
    };
    const LIMIT:u64=8*1024*1024;
    let mut bytes=Vec::new();
    file.take(LIMIT+1).read_to_end(&mut bytes)?;
    ensure!(bytes.len() as u64<=LIMIT, "候车旁证索引过大");
    let parsed:Value=serde_json::from_slice(&bytes).context("候车旁证索引无效")?;
    let values=parsed.get(id).and_then(Value::as_array).into_iter().flatten();
    Ok(values.filter(|r|r["match"]=="exact" && r["run_id"]==id).cloned().collect())
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn invalid_day_cannot_escape_board_directory() {
        assert!(for_run(Path::new("unused"),"../../oops","r").is_err());
    }
    #[test]
    fn missing_day_is_empty_not_stale() {
        assert!(for_run(Path::new("missing-station-board-fixture"),"2026-12-03","r").unwrap().is_empty());
    }
}
