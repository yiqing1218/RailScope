use anyhow::{Context,Result};
use serde::Deserialize;
#[derive(Deserialize)]
struct Input{run:String,day:String,legs:Vec<Leg>}
#[derive(Deserialize)]
struct Leg{clips:Vec<(String,bool,f64,f64)>}
fn main()->Result<()>{
 // This process is still single-threaded. The main application never enables this workbench policy.
 unsafe {std::env::set_var("RAILSCOPE_SIX_STEP_OPERATING_YARD_NOTE","1");}
 let args=std::env::args_os().skip(1).collect::<Vec<_>>();
 anyhow::ensure!((3..=4).contains(&args.len()),"canonical timetable proposal.json [approved-direction.sqlite]");
 let proposed:Input=serde_json::from_slice(&std::fs::read(&args[2]).context("proposal")?)?;
 let value=railscape(&args,&proposed)?;
 println!("{}",serde_json::to_string(&value)?);
 Ok(())
}
fn railscape(args:&[std::ffi::OsString],x:&Input)->Result<serde_json::Value>{
 railscope_next_core::verify_single_case_candidate(std::path::Path::new(&args[0]),std::path::Path::new(&args[1]),&x.day,&x.run,x.legs.iter().map(|l|l.clips.clone()).collect(),args.get(3).map(std::path::Path::new))
}
