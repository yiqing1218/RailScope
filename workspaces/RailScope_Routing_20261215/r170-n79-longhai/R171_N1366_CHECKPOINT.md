# R171 | Formal N1366 reversal replay
- 2026-12-18 only, GTFS:20261218:47000N136600; all seven scheduled stops identical to target-day archived GTFS.
- 2026-12-18 Yanzhou YZK 07:57–08:22: same infrastructure edge and same normalized position, opposite outgoing direction. Explicit event in reference provenance, not a new run or train-number change. Actual track assignment unknown; simulation-only corridor source. No map/arrow waiver or raw data change.
- Candidates have a mapped platform face at Yanzhou. Five other scheduled stations do not have independent mapped face witnesses in this selected sim reference; no claim of actual operations.
- Native fixture and formal replay both passed 38 points (including arrival, end of dwell and departure), 2 neighboring-date exclusions. 12/18 formal run references 4951 to 4952 of 10998; 12/03 unchanged. Existing app was not restarted.
- Guarded rollback preimage and exercised savepoint inverse under formal-n1366; undo command is python -X utf8 apply-or-undo-n1366.py undo. Files are incremental; no official database copy.
- Reusable classified event remains in official reference_route_recovery, scope exact day and graph.
