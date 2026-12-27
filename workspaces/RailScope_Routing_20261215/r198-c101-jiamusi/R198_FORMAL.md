# R198 C101 official simulation reference and follow-up

- Approved scope: only the 2026-12-18 C101 dated run. The formal database stores it as a simulation reference, not a dispatch or platform record. The six published timetable rows and the active map are unchanged.
- The release executable tested the formal database through Tauri research_data: 48 frames, two adjacent-date negatives, five motion legs and one Jiamusi direction_change event (08:51–09:15), formal count 4,954 -> 4,955 out of 10,998.
- publish-c101.py rehearses undo within a savepoint before committing, and undoes the single run if the post-commit native readback fails. To roll back this publication explicitly, use python publish-c101.py undo and keep formal-c101/rollback-preimage.json. The first attempt self-held a read transaction and was rolled back; the publisher now releases the read snapshot before starting its write transaction.
- The follow-up checks compatible station sequence, dated full timetable, physically identical stopping position, opposite running direction, legal directional clips, and travel time per leg. It does not treat a repeated track, a change of train number, or a long dwell as proof of a turnback.
- C110/C948 (Jiamusi) and C260 (Tanghai South), Dec 3 and Dec 18: six isolated whole-run candidates; all 96 native samples and six off-date negatives passed. Real turnback/assigned passenger berth remains unconfirmed. The six records were not published. Reusable evidence: turnback-followup.json and turnback-fixture/native-verified.json, generated locally and not committed.
- The existing national inventory has 1,175 candidate locations on 1,050 dated runs across the two dates. It is a triage inventory, not a count of confirmed reversals. Keep explicit evidence distinct from a replayable candidate.

## Follow-up: six simulations now published
Explicitly approved C110, C948 and C260 on 2026-12-03 and 2026-12-18.
Added exactly six date-specific simulations. The 12/03 identity records were preserved as-is, with an additional simulation-linked direction event. 96 formal replay frames and six wrong-date negatives passed. The published simulation routes do not qualify as cross-date donors. Sparse rollback: python publish-turnback-six.py undo; keep formal-turnback-six/rollback-preimage.json.
