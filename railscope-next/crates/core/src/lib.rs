pub mod business_lines;
pub mod cartography;
pub mod catalog;
pub mod exchange;
pub mod external_data;
pub mod graph;
pub mod line_display;
pub mod line_history;
pub mod metro_atlas;
pub mod operations;
pub mod pack;
mod passenger_simulation;
pub mod precision;
pub mod research;
pub mod repair;
mod shared_corridor;
mod facility_radius;
pub mod station_layout;
mod station_board;
mod station_marks;
mod tile_cache;
pub mod workspace;

use anyhow::{Context, Result, ensure};
use pack::{Manifest, Pack};
use rusqlite::Connection;
use std::{
    fs,
    io::{Read, Write},
    path::{Path, PathBuf},
    sync::{
        Arc, Mutex, RwLock,
        atomic::{AtomicBool, Ordering},
    },
};

type ActivePack = Option<Arc<Pack>>;

pub struct Engine {
    root: PathBuf,
    bundled: Option<PathBuf>,
    active: RwLock<ActivePack>,
    previous: Mutex<ActivePack>,
    workspace: Mutex<Connection>,
    disk_tiles: Option<Arc<tile_cache::DiskTiles>>,
}

impl Engine {
    pub fn new(root: PathBuf, workspace: PathBuf) -> Result<Self> {
        Self::with_bundled_packs(root, workspace, None)
    }

    pub fn with_bundled_packs(
        root: PathBuf,
        workspace: PathBuf,
        bundled: Option<PathBuf>,
    ) -> Result<Self> {
        fs::create_dir_all(&root)?;
        let cache_path = workspace.with_file_name("precision-tiles.sqlite");
        let disk_tiles = match tile_cache::DiskTiles::open(&cache_path) {
            Ok(cache) => Some(Arc::new(cache)),
            Err(error) => {
                tracing::warn!(%error, "could not initialize disk tile cache");
                None
            }
        };
        let db = Connection::open(workspace)?;
        workspace::initialize(&db)?;
        operations::initialize(&db)?;
        business_lines::initialize(&db)?;
        let saved = workspace::active(&db)?;
        let engine = Self {
            root,
            bundled,
            active: RwLock::new(None),
            previous: Mutex::new(None),
            workspace: Mutex::new(db),
            disk_tiles,
        };
        let packs = engine.packs()?;
        let preferred = packs
            .iter()
            .find(|pack| Some(&pack.snapshot) == saved.as_ref());
        for manifest in preferred.into_iter().chain(
            packs
                .iter()
                .filter(|pack| Some(&pack.snapshot) != saved.as_ref()),
        ) {
            match engine.activate(&manifest.snapshot) {
                Ok(_) => break,
                Err(error) => {
                    tracing::warn!(snapshot = %manifest.snapshot, %error, "could not activate pack")
                }
            }
        }
        Ok(engine)
    }

    pub fn packs(&self) -> Result<Vec<Manifest>> {
        let mut packs = pack::available(&self.root)?;
        if let Some(root) = &self.bundled {
            for manifest in pack::available(root)? {
                if !packs
                    .iter()
                    .any(|installed| installed.snapshot == manifest.snapshot)
                {
                    packs.push(manifest);
                }
            }
        }
        Ok(packs)
    }

    pub fn install_pack(
        &self,
        source: &Path,
        cancel: &AtomicBool,
        report: impl Fn(u64, u64),
    ) -> Result<Manifest> {
        let manifest = Manifest::read(source)?;
        let destination = self.root.join(&manifest.snapshot);
        ensure!(!destination.exists(), "此快照已安装，版本目录不能覆盖");
        let temporary = tempfile::Builder::new()
            .prefix(".install-")
            .tempdir_in(&self.root)?;
        let stage = temporary.path().join(&manifest.snapshot);
        fs::create_dir(&stage)?;
        let names = ["manifest.json", "canonical.sqlite", "transport.pmtiles"];
        let mut total = 0_u64;
        for name in names {
            let info = fs::symlink_metadata(source.join(name))?;
            ensure!(info.file_type().is_file(), "数据包包含无效文件");
            total = total
                .checked_add(info.len())
                .context("数据包文件大小无效")?;
        }
        let mut copied = 0;
        let mut chunk = vec![0_u8; 1024 * 1024];
        for name in names {
            let mut input = fs::File::open(source.join(name))?;
            let mut file = fs::File::create_new(stage.join(name))?;
            loop {
                ensure!(!cancel.load(Ordering::Relaxed), "数据包安装已取消");
                let count = input.read(&mut chunk)?;
                if count == 0 {
                    break;
                }
                file.write_all(&chunk[..count])?;
                copied += count as u64;
                report(copied, total);
            }
            file.sync_all()?;
        }
        drop(Pack::open(&stage)?);
        ensure!(!cancel.load(Ordering::Relaxed), "数据包安装已取消");
        fs::rename(stage, destination)?;
        Ok(manifest)
    }

    pub fn active(&self) -> ActivePack {
        self.active.read().unwrap().clone()
    }

    pub fn thematic_asset(&self, name: &str) -> Result<(&'static str, Vec<u8>)> {
        use std::io::Read;
        let mime = match name {
            "basins.geojson" | "rivers.geojson" | "dialects.geojson" | "ethnicity.geojson" => "application/geo+json",
            "population-2020.png" | "urban-1990.png" | "urban-2000.png" | "urban-2010.png" | "urban-2020.png" => "image/png",
            _ => anyhow::bail!("专题资源不存在"),
        };
        let folder = self.root.parent().unwrap_or(&self.root).join("themes");
        let file = fs::File::open(folder.join(name))?;
        const MAX_BYTES: u64 = 16 * 1024 * 1024;
        let mut bytes = Vec::new();
        file.take(MAX_BYTES + 1).read_to_end(&mut bytes)?;
        ensure!((bytes.len() as u64) <= MAX_BYTES, "专题资源超过大小限制");
        Ok((mime, bytes))
    }

    pub fn research(&self, request: research::Request) -> Result<serde_json::Value> {
        let path=self.research_path();
        if let research::Request::StationDay { snapshot: Some(snapshot), line_id: Some(line_id), .. } = &request {
            let pack = self.for_snapshot(snapshot)?;
            let tracks = line_display::timetable_tracks(&pack.connection()?, line_id)?;
            return research::read_with_tracks(&path, request, Some(&tracks));
        }
        if matches!(&request,research::Request::Run{..}|research::Request::Frame{..}) {
            if let Some(active)=self.active() {
                return self.with_workspace(&active.manifest.snapshot,|db,pack| {
                    let Some(digest)=pack.manifest.files.get("canonical.sqlite") else {return research::read(&path,request)};
                    research::project_with_canonical(&path,db,&format!("{}:{}",active.manifest.snapshot,digest),request,Some(&pack.connection()?))
                });
            }
        }
        research::read(&path, request)
    }

    pub fn station_board_evidence(&self, day:&str, id:&str) -> Result<Vec<serde_json::Value>> {
        let research=self.research_path();
        station_board::for_run(&research.with_file_name("station-board"),day,id)
    }

    fn research_path(&self) -> std::path::PathBuf {
        std::env::var_os("RAILSCOPE_NEXT_RESEARCH")
            .map(std::path::PathBuf::from)
            .unwrap_or_else(||self.root.parent().unwrap_or(&self.root).join("research/research.sqlite"))
    }

    pub fn national_repair(&self, snapshot: &str, request: repair::Request) -> Result<serde_json::Value> {
        ensure!(self.active().as_ref().is_some_and(|p|p.manifest.snapshot==snapshot),"当前快照已切换");
        // A name or port lookup only reads the active immutable map. Do not
        // queue behind an unrelated diagnostic running under the workspace lock.
        let request=match request{
            repair::Request::Ports{query}=>{
                let pack=self.for_snapshot(snapshot)?;
                let digest=pack.manifest.files.get("canonical.sqlite").context("缺少拓扑版本")?;
                let scope=format!("{snapshot}:{digest}");
                let canonical=pack.connection()?;
                let mut result=operations::port_editor::execute(&canonical,&scope,query)?;
                let research=self.research_path();
                let names=std::env::var_os("RAILSCOPE_NEXT_JUNCTION_NAMES")
                    .map(std::path::PathBuf::from).unwrap_or_else(||research.with_file_name("junction-names-v1.sqlite"));
                shared_corridor::label_port_choices(&canonical,&scope,&names,&mut result);
                facility_radius::options(&scope,&mut result);
                return Ok(result);
            },
            request=>request,
        };
        let path=self.research_path();
        let canonical_path=self.root.join(snapshot).join("canonical.sqlite");
        self.with_workspace(snapshot,|db,pack|{
            let digest=pack.manifest.files.get("canonical.sqlite").context("缺少拓扑版本")?;
            let canonical=pack.connection()?;
            let scope=format!("{snapshot}:{digest}");
            match request {
                repair::Request::Shared{day,run}=>{
                    let timetable=rusqlite::Connection::open_with_flags(&path,rusqlite::OpenFlags::SQLITE_OPEN_READ_ONLY)?;
                    let junction_names=std::env::var_os("RAILSCOPE_NEXT_JUNCTION_NAMES")
                        .map(std::path::PathBuf::from).unwrap_or_else(||path.with_file_name("junction-names-v1.sqlite"));
                    if db.query_row("SELECT EXISTS(SELECT 1 FROM sqlite_schema WHERE name='national_corridor_override')",[],|r|r.get::<_,bool>(0))?
                        &&db.query_row("SELECT EXISTS(SELECT 1 FROM national_corridor_override WHERE snapshot=?1 AND id=?2 AND day=?3)",
                          [&scope,&run,&day],|r|r.get::<_,bool>(0))? {
                        let detail=research::project(&path,db,&scope,research::Request::Run{id:run.clone()})?;
                        if detail["manual_corridor"].is_object() {
                            let mut result=shared_corridor::effective_override(&timetable,&canonical,db,&detail,snapshot,&scope,&day,&run,&junction_names)?;
                            facility_radius::route(&scope,&mut result);
                            return Ok(result);
                        }
                    }
                    let bound:Option<String>=timetable.query_row("SELECT corridor FROM run WHERE id=? AND day=?",[&run,&day],|r|r.get(0))?;
                    let local=if bound.is_none(){
                        let q=serde_json::from_value(serde_json::json!({"day":day,"run":run}))?;
                        Some(operations::local_corridor::execute(&timetable,db,&canonical,snapshot,&scope,q)?)
                    }else{None};
                    let partial=std::env::var_os("RAILSCOPE_NEXT_PARTIAL")
                        .map(std::path::PathBuf::from).unwrap_or_else(||path.with_file_name("partial-corridor-v1.sqlite"));
                    let mut result=shared_corridor::execute(&timetable,&canonical,&day,&run,&scope,local,&partial,Some(&junction_names))?;
                    facility_radius::route(&scope,&mut result);
                    Ok(result)
                },
                repair::Request::Local{query}=>{
                    let timetable=rusqlite::Connection::open_with_flags(&path,rusqlite::OpenFlags::SQLITE_OPEN_READ_ONLY)?;
                    operations::local_corridor::execute(&timetable,db,&canonical,snapshot,&scope,query)
                }
                request=>repair::execute(&path,&canonical_path,&canonical,db,&scope,snapshot,request),
            }
        })
    }

    pub fn national_corridor_override(&self, snapshot:&str, request:research::OverrideRequest)->Result<serde_json::Value>{
        let path=self.research_path();
        ensure!(self.active().as_ref().is_some_and(|p|p.manifest.snapshot==snapshot),"Active snapshot changed");
        self.with_workspace(snapshot,|db,pack|{
            let digest=pack.manifest.files.get("canonical.sqlite").context("Canonical pack digest not available")?;
            research::change(&path,db,&pack.connection()?,snapshot,&format!("{snapshot}:{digest}"),request)
        })
    }

    pub fn activate(&self, snapshot: &str) -> Result<Manifest> {
        ensure!(pack::valid_id(snapshot), "数据包标识无效");
        if let Some(active) = self
            .active()
            .filter(|pack| pack.manifest.snapshot == snapshot)
        {
            return Ok(active.manifest.clone());
        }
        let mut path = self.root.join(snapshot);
        if !path.exists()
            && let Some(root) = &self.bundled
        {
            path = root.join(snapshot);
        }
        ensure!(
            fs::symlink_metadata(&path)?.file_type().is_dir(),
            "数据包文件夹无效"
        );
        let pack = Arc::new(Pack::open_cached(&path, self.disk_tiles.clone())?);
        let mut workspace = self.workspace.lock().unwrap();
        let mut active = self.active.write().unwrap();
        if let Some(active) = active
            .as_ref()
            .filter(|pack| pack.manifest.snapshot == snapshot)
        {
            return Ok(active.manifest.clone());
        }
        workspace::activate(&mut workspace, active.as_deref(), &pack)?;
        let mut previous = self.previous.lock().unwrap();
        *previous = active.replace(pack.clone());
        Ok(pack.manifest.clone())
    }

    pub fn for_snapshot(&self, snapshot: &str) -> Result<Arc<Pack>> {
        self.active()
            .filter(|pack| pack.manifest.snapshot == snapshot)
            .context("活动数据包已切换，请刷新对象")
    }

    pub fn for_tile(&self, snapshot: &str) -> Option<Arc<Pack>> {
        self.for_snapshot(snapshot).ok().or_else(|| {
            self.previous
                .lock()
                .unwrap()
                .clone()
                .filter(|pack| pack.manifest.snapshot == snapshot)
        })
    }

    pub fn with_workspace<T>(
        &self,
        snapshot: &str,
        callback: impl FnOnce(&mut Connection, &Pack) -> Result<T>,
    ) -> Result<T> {
        let mut workspace = self.workspace.lock().unwrap();
        let active = self.for_snapshot(snapshot)?;
        callback(&mut workspace, &active)
    }
}
