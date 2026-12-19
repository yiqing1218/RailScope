# Scoped passenger-yard simulation permits

An ordinary railway graph still rejects source tracks classed as yard, freight,
spur or unknown. A scoped passenger simulation is a dated reference for map and
clock replay, **not** proof that a train used that platform in service.

## Admission (fail closed)

- New route IDs are reserved under scoped-passenger-simulation:. A missing
  certificate, stale map scope, changed timetable or changed geometry suppresses
  details/motion of the reserved reference. Previously admitted ordinary routes
  do not inherit any exception. The itinerary remains scheduled, not located.
- The research DB may store a passenger_simulation_permit row keyed by exact
  instance with its operating day, canonical graph digest, exact corridor,
  authorized signed leg clips, stored position geometry, exact stops and motion
  facts. This is an administrative evidence contract, not an importer for
  arbitrary external text or routes eligible for automatic date reuse.
- Mapped passenger platform evidence must be the original Polygon or
  MultiPolygon of a current source facility. The platform and track position are
  rechecked in the active graph; a design-width proxy, inaccessible side,
  intervening rail, ambiguous contact or inside-platform path fails.
- Per-leg exact yard authorizations may cover only contiguous first/last
  approaches (16 rail IDs / 1,800 m max), never through the interior of a leg.
  Edges still require legal direction, shared nodes and allowed alignment.
  Both sides of a scheduled intermediate stop must meet at the same signed
  cut. Canonical rail classes, geometry, names and direction flags are unchanged.
- The route drawer, regular rolling frames and national Beijing-time frames
  consult the same guard. Archived/raw replay points alone are not admission.
  A stale scoped reference can show its strict editable section evidence, but
  cannot show as a whole bound corridor or return a train position.
- No automatic cycle reuse; validation does not generalize to a different run,
  date, clipping, permissioned edge, or timetable. Do not publish a row without
  exact negative/positive tests and a row-level rollback.

## Exact acceptance check

Set RS_SCOPED_PERMIT_FIXTURES to a local folder with small direct SQL fixtures
g4256.sqlite and d7877.sqlite. Each must contain exact dated legs and the
independently verified source-platform evidence. Set
RS_SCOPED_PERMIT_CANONICAL to the corresponding read-only canonical SQLite
map. Then run cargo test --release -p railscope-next-core --lib
scoped_permit_exact_real_run_acceptance -- --ignored --nocapture.

The test checks positive shared/details/regular and national frames for G4256
2026-12-04 and D7877 2026-11-30. It exercises a missing permit, wrong map or
date, changed timetable/points/cut/motion/platform/source type, and omitted or
foreign yard IDs. D2111's design-width-inferred contacts are not eligible.

