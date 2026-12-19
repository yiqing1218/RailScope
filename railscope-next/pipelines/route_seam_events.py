"""Classify a dated stop's route seam; never infer operation from a topology witness."""
from dataclasses import dataclass
from math import isfinite

EPS = 1e-8

@dataclass(frozen=True)
class StopReversal:
    run: str
    day: str
    graph: str
    stop_seq: int
    station: str
    arrival: int
    departure: int
    edge: str
    fraction: float
    arrival_forward: bool
    evidence: str
    reference_kind: str

def seam_kind(inbound, outbound, *, arrival, departure, connected, event=None, scope=None):
    """Each clip is (stable_edge_id, forward, from_fraction, to_fraction).

    connected performs the directed graph's real switch/grade-separation test.
    Scope is (run, day, graph, stop_seq, station). Keep normal alternatives even
    when another route would reverse. Train codes are intentionally not inputs.
    """
    def normalize(clips):
        usable = []
        for e, direction, a, z in clips:
            if not e or type(direction) is not bool or not all(
                isfinite(f) and 0 <= f <= 1 for f in (a,z)
            ):
                return None
            if abs(z-a) <= EPS:
                continue
            if ((z-a)>0) != direction:
                return None
            usable.append((e,direction,a,z))
        return usable
    A,Z=normalize(inbound),normalize(outbound)
    if not A or not Z:
        return 'insufficient_nonzero_track'
    a,z=A[-1],Z[0]
    same=a[0]==z[0] and abs(a[3]-z[2])<=EPS
    if a[0]==z[0] and a[1]!=z[1] and not same:
        return 'track_seam_conflict'
    if not same or a[1]==z[1]:
        return 'directed_connection' if connected(a,z) else 'track_seam_conflict'
    if not isinstance(arrival,int) or not isinstance(departure,int) or departure<=arrival:
        return 'reversal_without_dwell'
    if event is None or not event.evidence.strip():
        return 'reversal_candidate'
    if (event.run,event.day,event.graph,event.stop_seq,event.station)!=scope:
        return 'reversal_scope_mismatch'
    if not (event.arrival==arrival and event.departure==departure
            and event.edge==a[0] and isfinite(event.fraction)
            and abs(event.fraction-a[3])<=EPS and event.arrival_forward is a[1]):
        return 'reversal_event_mismatch'
    # A legitimate reversal can retrace successive edges out of the throat,
    # but may not authorize unrelated repeated edges or loops elsewhere.
    if len({r[0] for r in A})!=len(A) or len({r[0] for r in Z})!=len(Z):
        return 'reversal_unrelated_repeat'
    shared={r[0] for r in A}&{r[0] for r in Z}
    retraced=set()
    for u,v in zip(reversed(A),Z):
        if u[0]!=v[0] or u[1]==v[1]:
            break
        retraced.add(u[0])
    if shared!=retraced:
        return 'reversal_unrelated_repeat'
    if event.reference_kind not in ('simulation_reference','sourced_reference'):
        return 'reversal_candidate'
    return 'authorized_'+event.reference_kind
