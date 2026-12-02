# Map generator optimization checks

The September 2026 pass reduces repeated scoring work while preserving candidate
order, random hashes, and tie breaking:

- Ice open-field cover selection computes eligibility once over the search
  rectangle and its four-cell halo. A summed-area table answers each 9x9 count.
  Both arrays are rebuilt for the next selection after trees have been stamped.
  The old exhaustive `FinalOpenFieldCandidateScore` helper was removed.
- The composed beach solver caches the three raw atlas edge scores for each
  directed tile pair for one solve. Terrain-dependent weights still apply at
  each candidate evaluation. Restarts share that cache; later solves do not.
- Terminal ice shore repair records actual convergence. The post-perimeter
  repair scan is skipped only if both repair counts reached zero and the sole
  intervening perimeter writer changed nothing. Reaching the iteration cap is
  not convergence. Distinct terminal tree cleanup passes remain necessary.
- Numeric ice substage return values are recorded as `changed` alongside `ms`.
  `Render.ComposedBeachEdges` now separates the beach solver's cost from the
  enclosing render or validation stage.

`Run/Scripts/Tests/MapGenOptimizationContracts.js` runs through the native
executable. It compares cover selection with the exhaustive reference after
terrain changes and at map boundaries, verifies the shore convergence guard,
and compares cached beach scores with uncached scores as neighbours change.
It also checks that equal-length optional detours preserve authored encounter
order. The full acceptance matrix includes this script. All 777 checks passed
under both native JS backends for the beach XL fixture, with identical saved
maps and sprites.

That comparison exposed an encounter sort which compared only detour length.
An explicit original-order tie-breaker now gives both backends the same enemy
destination; downstream pickup selection agrees too. The existing JIT fixture
is byte-identical after this correction.

## Measured baseline

Artifacts are under `MapDumps/OptimisationReview/` and are intentionally ignored
by Git. `Interleaved` alternates archived baseline modules and current modules
for ice/beach XL maps, seeds 3156408432 and 982341002, with two repetitions.
All eight paired maps and sprite files were byte-identical. These comparisons
precede the separately identified tree-apron shoreline correction below.

| Stage | Baseline milliseconds, four runs | Optimized milliseconds, same runs |
|---|---|---|
| Ice open-field cover | 223, 261, 332, 428 | 28, 42, 44, 66 |
| Composed beach edges | 673, 1029, 518, 542 | 488, 452, 409, 267 |

The ice stage dropped about 85%. Beach scoring improved in every comparison,
but total beach generation did not improve consistently under this machine's
load. The complete eight-case median reported by the benchmark went from
2.27 to 1.94 seconds; this small sample is not a universal latency guarantee.

The fresh sweep covers seven profiles, four sizes, and seeds 145913, 287641,
390731, and 478193: 112/112 maps passed gameplay validation, 89 on their first
attempt. Generation including rejected attempts had p50 1.03 seconds, p95
2.98 seconds, and maximum 4.89 seconds. Wrapper wall time includes startup and
artifact publication and is reported separately in `SeedSweep/benchmark.md`.

## Visual regression found by the sweep

`grammar_ice`, normal size, requested seed 390731 (selected seed 2119164303)
exposed shallow water against plain snow at (52,3)-(52,4). The charmap contained
the intended wet-ice apron, but the renderer forced pure snow on the adjoining
tree apron. Fixed snow centers now retain required shoreline transitions.
`visual_ice_tree_shore` preserves this seed in full acceptance; the saved-map
strict audit catches the defect without depending on internal JS state.

The original failure and native PNG are retained in `SeedSweep`/`SweepVisual`;
`IceCornerAfter.png` shows the correction. `IceSweepFinal` repeats all 16 ice
cases after that change. `AcceptanceComplete` holds the final acceptance run;
`XLSweepComplete` repeats the 28 fresh XL cases after the encounter tie fix.

The grouped visual report retains individual warnings and distinguishes strict
defects from advisory atlas joins. The 24 most frequent unexpected groups in
`GroupedReview` account for 745 of 1295 unexpected warnings in the earlier
acceptance corpus. Representative native crops showed no additional definite
defect; this does not certify every occurrence of those tile pairs.

## Corridor updates and river budgets

The follow-up pass is recorded in `MapDumps/NextOptimisation/`.
`Connectivity.BuildWalkCost` accepts an existing grid and a completed corridor
specification to update only the affected column spans. Those spans include
the stamp radius and diagonal bridge points. Changed costs are written to the
native pathfinder as well as the JS grid. Carve failures and other terrain
writers retain full rebuilds; placement routing reapplies node access overrides.
Only pass a previous grid immediately after the corridor stamp that produced
the specification. This is not a general cache for arbitrary terrain edits.

The new `walkCostCells` and `walkCostPartialBuilds` counters distinguish visited
cells and partial updates from the existing total build count. In 18 paired
cases, maps and sprites were byte-identical. Forest-corridor XL visited-cell
work dropped 70%, with median grid time falling from 258 to 119 milliseconds.
Other timing results varied with machine load; see the interleaved comparison.

The authored sub1 river builder uses a separate channel-height schedule from
generic rivers. Its channel depth now fits the existing maximum water coverage
for the map's height, reserving one row for depth variation. The atlas minimum
of five rows and all validation thresholds remain. The four small river seeds
145913, 287641, 390731, and 478193 improved from 21 attempts to four, all accepted
on their first attempt. Normal and large channels are budgeted the same way;
XL channels retain their original depth range.

`Tests/MapGenConnectivityContracts.js` compares partial/full grids and native
A* results around crossings, maze walls, cliffs, reservations, and map borders.
It also checks channel-depth budgeting and enemy anchors on branches of one,
two, and nine points. Full acceptance includes these native contracts, the
former ten-attempt small-river seed 478193, and small-river seed 1003. The last
seed exposed an out-of-range enemy anchor on a one-point branch; sampling now
uses the valid fractional index without forcing a minimum of one. Indices for
longer branches are unchanged.

The benchmark reader also retains early native failures whose metadata has a
null context, reporting unavailable timings instead of crashing or counting
them as zero. `TestMapGenBenchmark.py` covers that failure artifact.

The follow-up 112-map sweep accepted every map, with 94 first-attempt results
and 135 total attempts (previously 89 and 153). Generation measured median
1.02 seconds, p95 2.62 seconds, and maximum 4.79 seconds. The targeted 16-run
interleaved comparison improved median generation from 1.57 to 0.61 seconds;
much of that saving is avoided small-river retries. These targeted results
are not a guarantee for all profiles. Eight additional small-river seeds,
1001 through 1008, all passed after the anchor fix, with median generation
0.66 seconds and maximum 0.76 seconds.

Final verification: 49 full acceptance checks, five retry cases, and 15 new
contracts on both native script backends passed. Both backends saved identical
map/sprite files for the connectivity fixture. The final 125-map audit reported
zero strict visual errors; eight representative advisory crops were inspected.
All 11 benchmark reporter tests passed. Details, PNGs, output comparisons, and
machine-readable results are linked from `MapDumps/NextOptimisation/README.md`.

## Earlier layout rejection and sub1 solver work

The next pass rebuilds its baseline in `MapDumps/LatencyReview/`, covering seven
profiles at small/XL sizes and four seeds (56 cases). It changes no acceptance
thresholds:

- Route preflight shares `Validate.CampaignRoutePlan` with final route-site
  validation. Missing plans, unplanned sites, missing anchors, and excessive
  offsets are detected after Connectivity, before Terrain. Materialization
  checks remain in the later validator. Multiplayer and last-attempt behavior
  are preserved.
- `Layout.ValidatePlannedStructures` shares spacing and map-use validation
  between completed building plans and the later layout preflight. A completed
  plan that cannot meet the existing spread requirements stops before terrain
  cover. Final live validation still checks actual building positions.
- The composed beach solver skips a cell when none of its four neighbours has
  changed since its previous evaluation. Every restart starts fresh; traversal,
  tie order, restart/pass limits, and score calculations remain unchanged.
  Its audit records cell visits, unchanged cells, and candidate score calls.
- Initial sub1 transitions cache immutable edge, palette, and shape scores for
  one render. Strict and fallback candidate scoring now share one loop, with
  the original filters, penalties, and hash salts. This removes the duplicated
  fallback scoring block and corrects an obsolete beach-only module comment.

Route exposure remains checked against the actual tactical route, with the
existing bounded cover repair available. A planned path's exposure is not a
safe basis for rejecting a map whose final route or cover can still change.

`Tests/MapGenLatencyContracts.js` compares the optimized solver with the
exhaustive reference over propagating grids, fixed-neighbour mutations, and
real atlas domains. `Tests/MapGenPlanPreflightContracts.js` covers plan-only
checks, completed/incomplete building plans, and campaign/multiplayer gates.
Both are included in full acceptance.

Final verification for this pass: 51/51 full acceptance checks, 5/5 retry cases,
and 149 new contracts under each native script backend passed. The 56 paired
maps and sprites plus 12 interleaved pairs were byte-identical. The composed
beach stage improved in all four interleaved measurements, but total timing
was mixed and the interleaved p95 slowdown check fired. Raw results are retained.

The larger 224-case sweep accepted every map, 169 on the first attempt, using
306 attempts total. Generation measured median 1.054 seconds, p95 2.979 seconds,
and maximum 4.599 seconds. The two-second p95 budget did not pass: 190/224 maps
were within two seconds. The existing gate returned exit 1, recorded separately
from correctness checks. `MapDumps/LatencyReview/budget-outliers.md` splits
remaining slow seeds into rejected-attempt and accepted-attempt time.

The final 229-map saved-map audit reported zero strict visual errors. Seven
representative advisory crops and two new full PNGs were inspected. Reports,
previews, and machine-readable verification are linked from
`MapDumps/LatencyReview/README.md`.

## River continuity, beach spawn planning and tactical cover

Water-budget trimming now prioritizes the two-cell core around recorded jungle
rivers and streams. It retains the existing coverage cap and map-boundary
priority. Previously, thin channels were trimmed before wider water, leaving
isolated pools beside protected bridges. A local check now removes a water
bridge whose channel ends inside its protected flank pocket, while retaining
the traversable dry route and removing the crossing record so a later refresh
cannot recreate ford art. Cliff bridges and sub1 terrain are unaffected by
this pruning.

The composed beach coast fits its depth schedule around planned anchors before
painting water. Prefix caps and one-cell depth steps preserve the atlas's legal
shoreline direction. Beach XL seed 390731 now plans all nine route sites and
passes on its first attempt. Objective-route selection also accepts the best
valid path when every candidate has a negative score. Ground accents preserve
crossing cells and tree/cliff ownership even after navigation clears blocking.

Bridge overlays restore walkable deck characters and semantic layers alongside
their tiles, because water smoothing can close over a narrow deck. Partial
placement repairs may use their remaining budget for one final search after
smoothing, using the rendered ground for that follow-up. The first search keeps
its existing semantics and the cumulative limit stays at 12 cleared cells.
This retains first-attempt access to both barracks on jungle XL seed 478193
with the continuous river preserved; the small-map retry regression 260908103
also retains its first-attempt result.

Tactical cover checks already-blocked cells before expensive eligibility and
nearby-protection checks. In three alternating native maze XL comparisons,
the route-edge cover stage fell from 483/426/307 ms to 16/18/9 ms. All three
maps and sprite files were byte-identical. This is a stage-specific saving;
it does not describe the entire generator.

Across 18 alternating XL comparisons, both versions accepted every case.
Median generation improved from 1.779 to 1.585 seconds and total attempts from
23 to 22. Paired p95 was slower, 2.663 to 2.914 seconds, on an unchanged map and
sprite result with the same retry sequence. This run does not establish a
tail-latency improvement. Fifteen of the 18 map/sprite pairs were byte-identical;
all 18 control pairs reproduce the initial baseline. Generation includes rejected
attempts; executable startup and artifact publication are additional wall time.
The separate 48-map large/XL sweep accepted every case, with 37 first-attempt
results and 60 total attempts: median 1.263 seconds, p95 2.449 seconds, maximum
3.545 seconds. 43/48 met two seconds. The broad two-second budget remains
unmet; route-site planning, building spread, activity distribution and accepted
terrain/render work remain follow-ups. No validation threshold was lowered.

Full acceptance passed 60/60 checks and the focused retry suite passed 12/12.
Five native fixtures passed on both backends with identical maps and sprites.
The 58 acceptance maps and 66 final sweep/paired maps had zero strict visual
errors; six advisory crops and five bridge/barracks crops were inspected.
Native continuity, cover-skip and bridge-shore contracts cover the changes.
Detailed reports, paired timings and refreshed previews are retained under
`MapDumps/ContinuityReview/`.

## Local planning recovery and durable benchmark history

Building plans that miss their required geographic spread can replace one
building locally, testing at most 128 candidates per replacement slot. The
shared structure validator still decides whether the plan is acceptable.
Reservation and approach-path snapshots prevent abandoned candidates from
leaving clearance behind. If sites remain unavailable, the existing water
budget can be settled once before replanning; successful plans retain their
established terrain order.

Route-site recovery shares 4096 candidate checks and 32 connectivity probes
across missing sites and eligible routes. A coarse spatial search reaches legal
positions missed by perpendicular route offsets. Each candidate retains an
actual route anchor and passes the existing footprint, spacing, distance and
connectivity checks. This resolves the original route-site failures on jungle
large 510211 and XL 510211/804109; some layouts still encounter later building
constraints.

Pre-materialization map-use metrics now include planned enemies and pickups.
As soon as live output exists, those proxies are ignored; final validation
continues to count actual placements. Cover repair computes the union of legal
candidate cells before changing terrain, avoiding futile placement and rollback
when even that optimistic capacity cannot satisfy the route requirements.

`Tools/Verify/MapGenBenchmark.ps1 -SummaryPath <file.json>` writes compact,
portable history outside disposable PNG directories. The Python reporter also
accepts `--summary-path`. This records case inputs, acceptance, attempt counts,
generation timing, rejection kinds and gate results, including failed gates.

The September 16 comparison alternated 48 controls and 48 current native runs.
Both accepted every case; first-attempt successes increased from 37 to 45 and
total attempts fell from 60 to 52. Generation p95 fell from 2.105 to 1.848
seconds, passing the two-second p95 gate on this sample. Median increased from
1.314 to 1.411 seconds and aggregate generation time was effectively unchanged
(66.943 versus 67.230 seconds). This demonstrates fewer retries and a better
measured tail, not a general speedup for every map. 46/48 finished within two
seconds; maximum was 2.286 seconds. Process startup/publication are additional.
All 48 controls reproduced the initial saved map and sprite bytes; 37 current
map/sprite pairs were unchanged. Portable summaries and source hashes are in
`Tools/Verify/Baselines/Planning-2026-09-16*.json`.

Three sampled layouts still retry: jungle large 510211 (cover, then missing
route planning on the next attempt), jungle XL 804109 (building rows), and
jungle river XL 510211 (insufficient safe cover beside the measured route).
These remain explicit constraints; no gameplay acceptance threshold was lowered.

Verification passed 64/64 acceptance checks, 21/21 retry regressions and five
native fixtures on both JIT and interpreter, with identical maps and sprites.
The saved-map audit covered 142 maps with zero strict errors. Six full PNGs
and four advisory shoreline crops were inspected. Benchmark/visual-audit Python
tests passed 13/13 and 25/25. Temporary probes and rejected experiments were
removed from runtime sources.

Final review tightened the empty-live-output boundary using the existing
`InAttempt` phase flag: final validation cannot count any planned structures,
actors, topology sites or clearings even before `Materialized` is set. This
guard landed after the timed comparison. The activity fixture was rerun on
both backends, along with rescue and three multiplayer cases; all six retained
identical map/sprite output. Source history records both measured and final
hashes. Durable check counts accompany the benchmark JSON; PNGs and detailed
artifacts are under `MapDumps/PlanningReview/`.

## Cover spacing and reachable building rows

Campaign layout now separates overlapping anchor clearings before route and
terrain construction. The start stays fixed; a deterministic dry-land search
shares a 4096-candidate limit across support and objective. Ice, composed beach
and multiplayer layouts retain their existing anchor policies.

On large campaign maps with enough required structures, a full-width jungle
cliff can move toward the map edge to leave reachable space in all three
building rows. It retains the original band when no full-width alternative
fits, preserving the later cliff roll. Building search discards candidates
whose doorway perimeter cannot reach the route field and targets missing rows
within the existing 128-candidate replacement limit. Sector classification uses
the exact rectangle center, matching validation on custom map heights.

Route cover repair can use decorative clearing space while retaining forest
intent masks, water setbacks, hard reservations, route cells and actor gaps.
The existing tile/patch budgets, optimistic capacity check and rollback remain.
Tree thinning reuses an already computed blocked count; open-area breakup
reuses its freshly collected bitmap until a stamp changes it. Superseded early
cover planning and diagnostic overrides were removed; no production module was
added and no acceptance threshold was lowered.

The final 48-case paired run accepted every control and current case. First
attempt successes rose from 45 to 47 and total attempts fell from 52 to 49.
Generation p50 was 1.170 seconds for control and 1.134 for current; both had
p95 1.884 seconds. Maximums were 2.871 and 2.711 seconds. All 48 controls
reproduced the initial control maps and sprites; 45/48 current pairs were
unchanged. These results establish fewer retries on this sample, with similar
tail latency. Generation timing includes rejected attempts and excludes process
startup and artifact publication.

The fresh matrix covered six profiles, normal/large/XL sizes and twelve new
seeds: 216/216 accepted, 196 first attempt, 244 total attempts. Median was
1.026 seconds, p95 2.315 seconds, maximum 4.514 seconds. The explicit two-second
p95 gate failed. Jungle large 510211 and jungle river XL 510211 now pass first
attempt. Jungle XL 804109 fits its required building rows on the original seed,
but a separate route-exposure failure (79/48) still triggers a retry.

Verification passed 66 acceptance checks, 21 retry regressions, five native
fixtures on JIT and interpreter with identical map/sprite bytes and retry seeds,
13 benchmark tests and 25 visual-audit tests. The 281-map saved-output audit had
zero strict errors. Six final full PNGs and four advisory shoreline crops were
inspected; those six previews also passed strict checks. The final cover
exclusion guard preserved all 16 affected fresh maps, sprites and retry seeds.

Durable timings, source identities and check counts are in
`Tools/Verify/Baselines/CoverPlanning-2026-09-16*.json`. Fresh-sweep and paired
source hashes are distinguished from the final source: the extra cover guard
landed after the fresh sweep, and exact-center row classification landed after
the paired run. Native parity covers the final source. Detailed artifacts and
PNG previews are linked from `MapDumps/CoverPlanningReview/README.md`.

## Normal jungle-neck exhaustion

Gate-only repairs now retain their narrowed route instead of passing through a
general terrain refresh that smooths it away and restores the old wide route
reservations. Repairs that change water or connectivity still refresh those
layers. If a gate still fails after the first pass, cosmetic decoration can
yield its clearance while actors, occupied objects, clearings and the actual
route remain protected. Rendered-neck failures now enter the existing bounded
repair path. Acceptance thresholds and retry budgets remain unchanged.

The reported Random/normal failure had no recorded seed. Native reproduction
found a fully exhausted seed, 260908106, which now accepts on its first attempt.
The twelve-case comparison improved from 11 accepted to 12, and from 32 total
attempts to 18. All 32 fresh normal-neck seeds accepted, with generation p50
724 ms, p95 1766 ms and maximum 2019 ms. Six cases passed on both backends with
identical maps, sprites and retry seeds; the new neck fixture passed 16 checks
per backend. The 76-map visual audit had zero strict errors; two final PNGs
were inspected.

Normal gameplay now retains compact failure details, including requested seed
(zero is valid), selected seed, profile, dimensions and attempt reasons. The
error itself includes reproduction inputs. Successful-map diagnostic dumps
remain opt-in.

The broader profile check passed 29/30; ice/skidoo normal seed 731946001 fails
identically on the original code. The three other-size neck cases accepted,
but large seed 260908106 regressed from one attempt/973 ms to four attempts/
2576 ms. This is retained as a performance follow-up. Reports and source hashes
are in `Tools/Verify/Baselines/NeckRepair-2026-09-16*.json`, with detailed evidence
in `MapDumps/NeckFailureReview/` and a reproducible native check in
`Tools/Verify/MapGenNeckRegression.ps1`.


## Building approach field follow-up

`Layout/BuildingSites.js` rasterizes the already chosen building rectangles
once per approach-field search. Every BFS cell then reads a byte mask instead
of rescanning the entries. Integer footprint bounds, candidate order, RNG use,
and BFS order are unchanged.

Six fixed native JIT requests spanning ice, beach, and jungle produced
identical saved maps, sprites, and retry seed sequences before and after this
optimization. Total generation time across those requests was 11432 ms before
and 10724 ms after (about 6.2% lower). This is one paired run per request, so
machine load and timing noise limit the conclusion. The comparison precedes
the separate lagoon and tributary geometry changes. Seeds, hashes, and timings
are recorded in `Baselines/RouteFieldMask-2026-09-17.json`.

## Route-site rescue on later attempts

Critical-site planning now considers regional side routes alongside primary
and secondary routes. A failed later layout can use a shared rescue budget of
1024 checks and eight probes; the first-attempt budget remains 4096 checks and
32 probes. Validation thresholds and the overall attempt limit are unchanged.

Jungle XL request 554436973 now accepts on attempt three (seed 3808310403),
down from five attempts in the preceding fixed matrix. The first layout still
cannot fit all required sites, and the second exceeds the route-exposure limit.
The regression runner requires at most three attempts and verifies identical
maps, sprites, and retry seeds on JIT and interpreter.

The final 60-request matrix accepts all requests, with 49 first-attempt successes,
median generation time 891 ms, p95 1883 ms, and maximum 2993 ms. The slowest
request is beach XL 4151782429, which needs three attempts after water-coverage
and exposed-route rejections. Startup and PNG rendering are excluded, and this
single sample is not a controlled timing comparison. Frozen results are in
`Baselines/NextVariety-2026-09-17.json`.

## Terrain-aware routes and ordered local repairs

The regional ice planner builds a water-clearance mask before native pathfinding,
instead of scanning every nearby water cell for every cost lookup. Settlement
space and cliffs are reserved before water, reducing conflicting late repairs.
Topology recovery is bounded and runs only after ordinary site candidates fail.
Author failures retain their actual reason and diagnostics in retry summaries.

Combined structural/cover failures now refresh and revalidate the structural
change first, then add cover within the existing repair-pass limit. Jungle seed
963766813 previously lost its successful cover patch to global smoothing; it now
passes on the first attempt. Reserved regional approaches and separated circuit
endpoints also recover seeds 2388137588 and 2346069788 on their first attempts.
Successful fast structure searches are unchanged; only failed routed-site searches
check the remaining off-axis cells within six tiles.

The final fixed sixty-request matrix accepts all requests, with 53 first-attempt
successes. Native generation plus retries has median 885 ms, p95 2234 ms, maximum
3387 ms. By biome, medians are ice 887.5 ms, beach 1080.5 ms, and jungle 778.5 ms.
Five requests exceed two seconds. Beach large seed 3614141510 remains the slowest
request at three attempts. These timings exclude startup and rendering, and the
changed layouts and single measurements do not support a controlled speedup claim.
Results are frozen in `Baselines/StructureVariety-2026-09-17.json`.
