# G8406 remaining boarding gates after the R249 shared splice

R249-zengcheng-boluo-13-splice.json shows full signed graph and clock passes for G8406, dating 2026-12-03, and an exact 2026-12-18 timetable counterpart. This does not prove the train's platform. Physical read-only checks of the current canonical snapshot:

| Handoff | Exact finding | Next step |
|---|---|---|
| Luofushan (LVA) | Positive mapped platform face 1235965871 ↔ siding Way 1235965867 and 1235965870 ↔ 1235965866. | Reuse exact stop faces; independently splice either side to the archived upper/lower track. |
| Shanwei (OGQ) | Four unambiguous multi-cut face candidates. Ways 1478717204 and 1478717203 bound face 1478717193; Ways 1478717196 and 1478717201 bound 1478717191. All four are marked yard. | Admit only the precise role and original leads after line, freight exclusions, and turnout validation. |
| Huilai (HGA) | Exact area has six rails across the berth: the two identified main lines plus four raw yard-class sidings 1478717248/49/50/51. Canonical mapped face scan found none. Bounded live OSM scan at 16:35 UTC also returned zero platform/stop-position objects. | Obtain a georeferenced boarding edge or independent exact stopping-position evidence; station installation by itself does not assign any of the six tracks. |
| Shantou (OTQ) | Candidate mapped platform lines do not supply a qualified face; closest rejected line distances about 4.85 to 5.94 m. Published station has several fields, so proximity to its single timetable centroid must not decide. | Separate mapped platform axis from a legal boarding face; pin the east high-speed field independently. |

Primary data: [Operator information reposted by Shanwei Transport](https://www.shanwei.gov.cn/swjtysj/jtdt/swjtdt/content/post_992307.html), [Guangdong transport approval for the separate Jiehui service](https://td.gd.gov.cn/attachment/0/458/458013/3552119.pdf#page=2), [Shantou government on the high-speed/conventional/intercity fields](https://www.shantou.gov.cn/cnst/zwgk/jcxxgk/zdxm/content/post_2159387.html). Sources confirm lines/fields, not particular December 2026 parking cuts. Keep all alternatives intermediate and do not change formal map/DB under this inspection.

## R254: closed the routing gap in isolation
Original G8406 cuts at Luofushan, Shanwei, Huilai and Shantou were all on raw high-speed through tracks, not positive boarding witnesses. At Luofushan the original yaw class on the true 182 m Way 1235965868 denied departure from a verified siding. A second bug was visible in the isolated tool: clearing only the derived edge memo left a stale cached yard denial from its parent guard. Invalidate both caches after a scoped role change, and validate both raw shared-node seams and directions. This changes no production classification.

After that change, actual G8406 leg choice counts are [1,1,1,2,4,14] and seven full signed chains stay within the original clocks in isolation. The diagnostic Luofushan + Shanwei alternative can meet 2,280 seconds (2,207.185 seconds for the reported connection). Huilai's two inferred island-track pairs and Shantou's open platform axes still do not certify an actual boarding face or historical assignment. R254-g8406-four-stop-splice.json keeps the options and raw evidence, so no need to recalculate the rest of the corridor; formal writes remain zero.
