//! Read-only, bounded directed alternatives for partial corridor constraints.
use super::{identifier, oriented, seam::Network, track, usable};
use anyhow::{Result, ensure};
use rusqlite::{Connection, params};
use serde::{Deserialize, Serialize};
use std::{
    cmp::Ordering,
    collections::{BinaryHeap, HashMap, HashSet},
    sync::atomic::{AtomicBool, Ordering as AtomicOrdering},
};

type Clip = (String, bool, f64, f64);
const EPS: f64 = 1e-7;
const MAX_ANCHORS: usize = 128;

#[derive(Clone, Debug, Deserialize, Serialize)]
pub struct Port {
    pub edge: String,
    pub forward: bool,
    pub fraction: f64,
}

#[derive(Clone, Debug, Deserialize)]
#[serde(tag = "kind", rename_all = "snake_case")]
pub enum Anchor {
    Nodes {
        ids: Vec<String>,
    },
    Ports {
        ports: Vec<Port>,
    },
    Line {
        line_id: String,
        nearby_ports: Vec<Port>,
    },
}

#[derive(Clone, Copy, Debug, Deserialize)]
pub struct Limits {
    pub max_meters: f64,
    pub max_states: usize,
    pub max_depth: usize,
    pub max_candidates: usize,
}

impl Default for Limits {
    fn default() -> Self {
        Self {
            max_meters: 15_000.,
            max_states: 3_000,
            max_depth: 96,
            max_candidates: 12,
        }
    }
}

#[derive(Debug, Serialize)]
pub struct Candidate {
    pub clips: Vec<Clip>,
    pub meters: f64,
}

#[derive(Debug, Default, Serialize)]
pub struct SearchResult {
    pub candidates: Vec<Candidate>,
    pub expanded: usize,
    pub state_limit: bool,
    pub length_limit: bool,
    pub depth_limit: bool,
    pub candidate_limit: bool,
}

#[derive(Clone)]
struct State {
    node: String,
    seen: Vec<String>,
    clips: Vec<Clip>,
    meters: f64,
    terminal: bool,
    serial: usize,
}

impl Ord for State {
    fn cmp(&self, other: &Self) -> Ordering {
        other
            .meters
            .total_cmp(&self.meters)
            .then_with(|| other.serial.cmp(&self.serial))
    }
}
impl PartialOrd for State {
    fn partial_cmp(&self, other: &Self) -> Option<Ordering> {
        Some(self.cmp(other))
    }
}
impl PartialEq for State {
    fn eq(&self, other: &Self) -> bool {
        self.cmp(other) == Ordering::Equal
    }
}
impl Eq for State {}

fn member(db: &Connection, line: &str, edge: &str) -> Result<bool> {
    Ok(db
        .prepare_cached(
            "SELECT EXISTS(SELECT 1 FROM line_member WHERE line_id=?1 AND member_id=?2)",
        )?
        .query_row(params![line, edge], |r| r.get(0))?)
}

fn anchors(db: &Connection, a: &Anchor, starting: bool) -> Result<()> {
    match a {
        Anchor::Nodes { ids } => {
            ensure!(
                !ids.is_empty() && ids.len() <= MAX_ANCHORS,
                "invalid number of anchored nodes"
            );
            for id in ids {
                identifier(id)?;
                ensure!(
                    db.prepare_cached(
                        "SELECT EXISTS(SELECT 1 FROM node WHERE id=? AND network='rail')"
                    )?
                    .query_row([id], |r| r.get::<_, bool>(0))?,
                    "unknown rail anchor"
                );
            }
        }
        Anchor::Ports { ports }
        | Anchor::Line {
            nearby_ports: ports,
            ..
        } => {
            if let Anchor::Line { line_id, .. } = a {
                identifier(line_id)?;
                ensure!(
                    db.query_row(
                        "SELECT EXISTS(SELECT 1 FROM entity WHERE id=? AND kind='line')",
                        [line_id],
                        |r| r.get::<_, bool>(0)
                    )?,
                    "unknown line anchor"
                );
            }
            ensure!(
                ports.len() <= MAX_ANCHORS
                    && (!ports.is_empty() || (!starting && matches!(a, Anchor::Line { .. }))),
                "an origin line must supply local directed terminals; unanchored nationwide line search is forbidden"
            );
            for port in ports {
                ensure!(
                    port.fraction.is_finite() && (0.0..=1.0).contains(&port.fraction),
                    "invalid port fraction"
                );
                let t = track(db, &port.edge)?;
                ensure!(
                    eligible(&t, port.forward),
                    "port is not a direction-valid passenger candidate"
                );
                if let Anchor::Line { line_id, .. } = a {
                    ensure!(
                        member(db, line_id, &port.edge)?,
                        "port is not on the selected line"
                    );
                }
            }
        }
    }
    Ok(())
}

fn eligible(t: &super::Track, forward: bool) -> bool {
    usable(t, "rail", forward).is_ok() && !matches!(t.class.as_str(), "yard" | "spur" | "freight")
}

fn ends(a: &Anchor) -> &[Port] {
    match a {
        Anchor::Ports { ports } => ports,
        Anchor::Line { nearby_ports, .. } => nearby_ports,
        Anchor::Nodes { .. } => &[],
    }
}

fn bound_push(
    heap: &mut BinaryHeap<State>,
    mut st: State,
    serial: &mut usize,
    limits: Limits,
    result: &mut SearchResult,
) {
    if st.meters > limits.max_meters {
        result.length_limit = true;
    } else if st.clips.len() > limits.max_depth {
        result.depth_limit = true;
    } else if *serial >= limits.max_states {
        result.state_limit = true;
    } else {
        *serial += 1;
        st.serial = *serial;
        heap.push(st);
    }
}

fn signed_end(forward: bool) -> f64 {
    if forward { 1. } else { 0. }
}
fn signed_start(forward: bool) -> f64 {
    1. - signed_end(forward)
}

fn inside(sign: bool, start: f64, end: f64, f: f64) -> bool {
    if sign {
        f + EPS >= start && f <= end + EPS
    } else {
        f <= start + EPS && f + EPS >= end
    }
}

/// Returns legal *physical candidates*, never approved dispatch routes. An empty result with any
/// limit flag is incomplete. A target line without explicit ports is discovered only from indexed
/// adjacency of the supplied exact origin, not by scanning the network or by distance snapping.
pub fn search(
    db: &Connection,
    start: &Anchor,
    goal: &Anchor,
    limits: Limits,
    cancel: &AtomicBool,
) -> Result<SearchResult> {
    ensure!(
        limits.max_meters.is_finite()
            && (0.0..=100_000.).contains(&limits.max_meters)
            && (1..=50_000).contains(&limits.max_states)
            && (1..=512).contains(&limits.max_depth)
            && (1..=64).contains(&limits.max_candidates),
        "invalid branch search bounds"
    );
    ensure!(
        !cancel.load(AtomicOrdering::Relaxed),
        "branch search cancelled"
    );
    anchors(db, start, true)?;
    anchors(db, goal, false)?;
    let mut result = SearchResult::default();
    let mut heap = BinaryHeap::new();
    let mut serial = 0;
    let mut network = Network::new(db);
    let mut memberships = HashMap::new();
    let mut adjacencies = HashMap::new();
    let mut seen_paths = HashSet::new();
    let mut target_ports: HashMap<(&str, bool), Vec<f64>> = HashMap::new();
    for p in ends(goal) {
        target_ports
            .entry((&p.edge, p.forward))
            .or_default()
            .push(p.fraction);
    }
    let goal_nodes: HashSet<&str> = match goal {
        Anchor::Nodes { ids } => ids.iter().map(String::as_str).collect(),
        _ => HashSet::new(),
    };
    let line = match goal {
        Anchor::Line {
            line_id,
            nearby_ports,
        } if nearby_ports.is_empty() => Some(line_id.as_str()),
        _ => None,
    };
    let mut terminal_for = |previous: Option<&State>,
                            e: &str,
                            d: bool,
                            u: f64,
                            v: f64,
                            meters: f64|
     -> Result<Vec<f64>> {
        let mut out: Vec<_> = target_ports
            .get(&(e, d))
            .into_iter()
            .flatten()
            .copied()
            .filter(|f| inside(d, u, v, *f))
            .collect();
        if let Some(l) = line {
            let on_line = match memberships.get(e) {
                Some(x) => *x,
                None => {
                    let m = member(db, l, e)?;
                    memberships.insert(e.to_owned(), m);
                    m
                }
            };
            if on_line && (u - v).abs() > EPS && meters > 0. {
                // The signed goal edge is included, preserving what made the line match.
                out.push(v);
            }
        }
        // Empty candidates do not constitute a traversed corridor.
        out.retain(|f| (u - *f).abs() > EPS || previous.is_some_and(|p| p.meters > EPS));
        out.sort_by(f64::total_cmp);
        out.dedup_by(|a, b| (*a - *b).abs() <= EPS);
        Ok(out)
    };
    if let Anchor::Nodes { ids } = start {
        for n in ids.iter().collect::<std::collections::BTreeSet<_>>() {
            bound_push(
                &mut heap,
                State {
                    node: n.clone(),
                    seen: vec![n.clone()],
                    clips: vec![],
                    meters: 0.,
                    terminal: false,
                    serial: 0,
                },
                &mut serial,
                limits,
                &mut result,
            );
        }
    } else {
        for p in ends(start) {
            let t = track(db, &p.edge)?;
            let (a, z) = oriented(&t, p.forward);
            let u = p.fraction;
            let v = signed_end(p.forward);
            for f in terminal_for(None, &p.edge, p.forward, u, v, t.meters)? {
                bound_push(
                    &mut heap,
                    State {
                        node: z.into(),
                        seen: vec![],
                        clips: vec![(p.edge.clone(), p.forward, u, f)],
                        meters: t.meters * (u - f).abs(),
                        terminal: true,
                        serial: 0,
                    },
                    &mut serial,
                    limits,
                    &mut result,
                );
            }
            bound_push(
                &mut heap,
                State {
                    node: z.into(),
                    seen: vec![a.into(), z.into()],
                    clips: vec![(p.edge.clone(), p.forward, u, v)],
                    meters: t.meters * (u - v).abs(),
                    terminal: false,
                    serial: 0,
                },
                &mut serial,
                limits,
                &mut result,
            );
        }
    }
    while let Some(state) = heap.pop() {
        ensure!(
            !cancel.load(AtomicOrdering::Relaxed),
            "branch search cancelled"
        );
        if state.terminal || (state.meters > EPS && goal_nodes.contains(state.node.as_str())) {
            let clips: Vec<_> = state
                .clips
                .into_iter()
                .filter(|c| (c.2 - c.3).abs() > EPS)
                .collect();
            let key: Vec<_> = clips
                .iter()
                .map(|c| (c.0.clone(), c.1, c.2.to_bits(), c.3.to_bits()))
                .collect();
            if !clips.is_empty() && seen_paths.insert(key) {
                if result.candidates.len() == limits.max_candidates {
                    result.candidate_limit = true;
                    break;
                }
                result.candidates.push(Candidate {
                    clips,
                    meters: state.meters,
                });
            }
            continue;
        }
        result.expanded += 1;
        let entries = if let Some(entries) = adjacencies.get(&state.node) {
            entries
        } else {
            // Both arms are indexed on production snapshots. No geometry-radius matching.
            let mut stmt = db.prepare_cached(
                "SELECT e.id,1 FROM edge e JOIN entity q ON q.id=e.id
                WHERE e.from_node=?1 AND e.forward=1 AND q.kind='rail' AND q.status='operating'
                  AND q.class NOT IN ('unknown','yard','spur','freight')
                UNION ALL SELECT e.id,0 FROM edge e JOIN entity q ON q.id=e.id
                WHERE e.to_node=?1 AND e.reverse=1 AND q.kind='rail' AND q.status='operating'
                  AND q.class NOT IN ('unknown','yard','spur','freight') LIMIT ?2",
            )?;
            let mut found = stmt
                .query_map(params![state.node, (limits.max_states + 1) as i64], |r| {
                    Ok((r.get::<_, String>(0)?, r.get::<_, bool>(1)?))
                })?
                .collect::<rusqlite::Result<Vec<_>>>()?;
            if found.len() > limits.max_states {
                result.state_limit = true;
                found.truncate(limits.max_states);
            }
            found.sort();
            adjacencies.insert(state.node.clone(), found);
            &adjacencies[&state.node]
        };
        for (edge, d) in entries {
            if let Some(last) = state.clips.last() {
                if last.0 == *edge {
                    continue;
                } // no implicit turnback, including zero-length anchor
            }
            let t = track(db, edge)?;
            if !eligible(&t, *d) || !t.meters.is_finite() || t.meters <= EPS {
                continue;
            }
            let (_, next) = oriented(&t, *d);
            let clip = (edge.clone(), *d, signed_start(*d), signed_end(*d));
            if let Some(last) = state.clips.last() {
                if network.contact(last, &clip).is_err() {
                    continue;
                }
            }
            if state.seen.iter().any(|n| n == next) {
                continue;
            }
            let mut nxt = state.clone();
            nxt.node = next.into();
            nxt.seen.push(next.into());
            for f in terminal_for(Some(&state), edge, *d, clip.2, clip.3, t.meters)? {
                let mut taken = nxt.clone();
                taken.clips.push((edge.clone(), *d, clip.2, f));
                taken.meters += t.meters * (clip.2 - f).abs();
                taken.terminal = true;
                bound_push(&mut heap, taken, &mut serial, limits, &mut result);
            }
            nxt.clips.push(clip);
            nxt.meters += t.meters;
            bound_push(&mut heap, nxt, &mut serial, limits, &mut result);
        }
    }
    Ok(result)
}

#[cfg(test)]
mod tests {
    use super::*;

    fn id(n: usize) -> String {
        format!("00000000-0000-0000-0000-{n:012}")
    }
    fn nodes(n: usize) -> Anchor {
        Anchor::Nodes { ids: vec![id(n)] }
    }
    fn line(n: usize, nearby_ports: Vec<Port>) -> Anchor {
        Anchor::Line {
            line_id: id(n),
            nearby_ports,
        }
    }
    fn port(n: usize, fraction: f64) -> Port {
        Port {
            edge: id(n),
            forward: true,
            fraction,
        }
    }
    fn geometry(a: [f64; 2], b: [f64; 2]) -> Vec<u8> {
        let mut x = vec![1, 2, 0, 0, 0, 2, 0, 0, 0];
        for f in a.into_iter().chain(b) {
            x.extend_from_slice(&f.to_le_bytes());
        }
        x
    }
    fn fixture() -> Result<Connection> {
        let d = Connection::open_in_memory()?;
        d.execute_batch(
            "CREATE TABLE node(id,longitude,latitude,network,source_ref);
          CREATE TABLE edge(id,from_node,to_node,forward,reverse,meters);
          CREATE TABLE entity(id,name,source_ref,kind,status,class);
          CREATE TABLE geometry(entity_id,wgs84_wkb);
          CREATE TABLE source_object(ref,tags);
          CREATE TABLE line_member(line_id,member_id)",
        )?;
        // Two live parallel branches reconverge; node 7 shares node 3 coordinates but is disconnected.
        let pts = [
            [121., 31.],
            [121.001, 31.],
            [121.002, 31.0001],
            [121.003, 31.],
            [121.002, 30.9999],
            [121.004, 31.],
            [121.0025, 31.001],
            [121.003, 31.],
        ];
        for (i, [x, y]) in pts.iter().copied().enumerate() {
            let src = format!("n{i}");
            d.execute("INSERT INTO source_object VALUES(?, '{}')", [&src])?;
            d.execute(
                "INSERT INTO node VALUES(?1,?2,?3,'rail',?4)",
                params![id(i), x, y, src],
            )?;
        }
        for (j, a, b, dir, m) in [
            (10, 0, 1, true, 100),
            (11, 1, 2, true, 101),
            (12, 2, 3, true, 101),
            (13, 1, 4, true, 103),
            (14, 4, 3, true, 103),
            (15, 3, 5, true, 100),
            (16, 3, 6, false, 100),
        ] {
            let src = format!("w{j}");
            d.execute("INSERT INTO source_object VALUES(?, '{}')", [&src])?;
            d.execute(
                "INSERT INTO edge VALUES(?1,?2,?3,?4,?5,?6)",
                params![id(j), id(a), id(b), dir, !dir, m],
            )?;
            d.execute(
                "INSERT INTO entity VALUES(?1,'',?2,'rail','operating','ordinary')",
                params![id(j), src],
            )?;
            d.execute(
                "INSERT INTO geometry VALUES(?,?)",
                params![id(j), geometry(pts[a], pts[b])],
            )?;
        }
        for (l, e) in [(60, 10), (61, 15), (62, 16)] {
            d.execute(
                "INSERT OR IGNORE INTO entity VALUES(?1,'','', 'line','operating','railway')",
                [id(l)],
            )?;
            d.execute("INSERT INTO line_member VALUES(?,?)", params![id(l), id(e)])?;
        }
        Ok(d)
    }

    #[test]
    fn preserves_reconverging_branches_and_does_not_snap_coordinates() -> Result<()> {
        let db = fixture()?;
        let c = AtomicBool::new(false);
        let r = search(&db, &nodes(0), &nodes(5), Limits::default(), &c)?;
        assert_eq!(r.candidates.len(), 2);
        assert_eq!(
            (r.candidates[0].meters, r.candidates[1].meters),
            (402., 406.)
        );
        assert_eq!(
            (
                r.candidates[0].clips[1].0.clone(),
                r.candidates[1].clips[1].0.clone()
            ),
            (id(11), id(13))
        );
        assert!(
            search(&db, &nodes(0), &nodes(7), Limits::default(), &c)?
                .candidates
                .is_empty()
        );
        Ok(())
    }

    #[test]
    fn two_lines_and_anchored_line_search_use_only_signed_member_edges() -> Result<()> {
        let db = fixture()?;
        let c = AtomicBool::new(false);
        let r = search(
            &db,
            &line(60, vec![port(10, 0.25)]),
            &line(61, vec![port(15, 0.6)]),
            Limits::default(),
            &c,
        )?;
        assert_eq!(r.candidates.len(), 2);
        assert_eq!(r.candidates[0].clips[0], (id(10), true, 0.25, 1.));
        assert_eq!(r.candidates[0].clips[3], (id(15), true, 0., 0.6));
        assert_eq!(
            search(&db, &nodes(0), &line(61, vec![]), Limits::default(), &c)?
                .candidates
                .len(),
            2
        );
        assert!(
            search(&db, &nodes(0), &line(62, vec![]), Limits::default(), &c)?
                .candidates
                .is_empty()
        );
        assert!(
            search(
                &db,
                &line(60, vec![]),
                &line(61, vec![]),
                Limits::default(),
                &c
            )
            .is_err()
        );
        assert!(
            search(
                &db,
                &line(60, vec![port(15, 0.6)]),
                &nodes(5),
                Limits::default(),
                &c
            )
            .is_err()
        );
        Ok(())
    }

    #[test]
    fn same_signed_clip_and_budget_statuses_are_truthful() -> Result<()> {
        let db = fixture()?;
        let c = AtomicBool::new(false);
        let r = search(
            &db,
            &Anchor::Ports {
                ports: vec![port(10, 0.1)],
            },
            &Anchor::Ports {
                ports: vec![port(10, 0.4)],
            },
            Limits::default(),
            &c,
        )?;
        assert_eq!(r.candidates[0].clips, vec![(id(10), true, 0.1, 0.4)]);
        let r = search(
            &db,
            &nodes(0),
            &nodes(5),
            Limits {
                max_states: 2,
                ..Limits::default()
            },
            &c,
        )?;
        assert!(r.candidates.is_empty() && r.state_limit);
        let r = search(
            &db,
            &nodes(0),
            &nodes(5),
            Limits {
                max_meters: 401.,
                ..Limits::default()
            },
            &c,
        )?;
        assert!(r.candidates.is_empty() && r.length_limit);
        let r = search(
            &db,
            &nodes(0),
            &nodes(5),
            Limits {
                max_depth: 2,
                ..Limits::default()
            },
            &c,
        )?;
        assert!(r.candidates.is_empty() && r.depth_limit);
        let r = search(
            &db,
            &nodes(0),
            &nodes(5),
            Limits {
                max_candidates: 1,
                ..Limits::default()
            },
            &c,
        )?;
        assert_eq!(r.candidates.len(), 1);
        assert!(r.candidate_limit);
        c.store(true, AtomicOrdering::Relaxed);
        assert!(search(&db, &nodes(0), &nodes(5), Limits::default(), &c).is_err());
        Ok(())
    }

    #[test]
    fn mapped_diamond_is_not_a_turnout() -> Result<()> {
        let db = fixture()?;
        db.execute(
            "UPDATE source_object SET tags=? WHERE ref='n1'",
            [r#"{"railway":"railway_crossing"}"#],
        )?;
        assert!(
            search(
                &db,
                &nodes(0),
                &nodes(5),
                Limits::default(),
                &AtomicBool::new(false)
            )?
            .candidates
            .is_empty()
        );
        Ok(())
    }

    #[test]
    #[ignore = "requires the read-only national map"]
    fn beijing_origin_can_reach_the_direct_line_through_shared_nodes() -> Result<()> {
        let db = Connection::open_with_flags(
            std::env::var("RS_PORT_TEST_CANONICAL")?,
            rusqlite::OpenFlags::SQLITE_OPEN_READ_ONLY,
        )?;
        let l: String = db.query_row(
            "SELECT id FROM entity WHERE kind='line' AND name='北京直通线'",
            [],
            |r| r.get(0),
        )?;
        let p = Port {
            edge: "340da6b9-6a66-58a6-bb1c-32a17ead0a6f".into(),
            forward: false,
            fraction: 0.5,
        };
        let mut out = Vec::new();
        for f in [true, false] {
            let mut p = p.clone();
            p.forward = f;
            if !eligible(&track(&db, &p.edge)?, f) {
                continue;
            }
            let r = search(
                &db,
                &Anchor::Ports { ports: vec![p] },
                &Anchor::Line {
                    line_id: l.clone(),
                    nearby_ports: vec![],
                },
                Limits {
                    max_meters: 12_000.,
                    ..Limits::default()
                },
                &AtomicBool::new(false),
            )?;
            out.extend(r.candidates);
        }
        assert!(!out.is_empty());
        Ok(())
    }
}
