# MapGen diversity regression

Run `Tools/Verify/MapGenDiversityRegression.ps1 -OutputDir <empty-dir>` to
exercise fixed landscape cases through both native script runtimes. Existing
materialization, live-validation, map/sprite parity, retry-sequence,
navigation, objective-door, and rendered-tile checks remain required. Planner
labels and fingerprints are review metadata, not proof of visual uniqueness.

The generic `grammar_jungle` contract explicitly covers eight families:
`inland_trails`, `lake_basin`, `river_valley`, `river_fork_cliffs`,
`river_island_chain`, `coastal_woods`, `island_chain`, and
`forest_labyrinth`. It checks deterministic resolution, reachability, multiple
layouts per family, all four forest modes, caller override precedence, and
bounded resolved river/crossing counts. Named authored profiles remain
unchanged and do not inherit generic composition settings.

Jungle landforms choose water and forest arrangements before gameplay sites.
Mixed river/island layouts reserve more land initially so the river fits the
water budget. Regional tributaries start on dry land and join the parent;
their final segment is contiguous and their length is bounded. Water-rich
targets use the existing atlas ceiling, up to 0.32. Optional tributaries,
cliffs and additional crossings still depend on available terrain; a family
name does not guarantee all of those features in every accepted map.

Generic `grammar_ice` regional composition supports regional lake, inlet,
river-loop, and woodland families. Specialized maze, neck, and cliff profiles
remain excluded from that dispatch. Ice regional choices are deterministic and
caller overrides retain precedence. The ice contract checks regional opt-in,
named-profile and multiplayer isolation, replay, dimensions, and live
acceptance without requiring every specialized style to use the planner.
Generic ice terraces vary the number and spacing of slope clusters within
the existing atlas landing rules. Named terrace geometry retains its recipe.

Generic `grammar_beach` uses the regional plan with deterministic campaign
proportions, coast depth and shelf span variation, and an inland-lagoon option
after connectivity is established. The separate `Grammar/BeachInteriorWater.js`
module protects paths and building aprons, rejects clipped proposals, and
removes unsupported three-sided water tips and grass notches before stamping.
Enclosed lagoons do not require a crossing. River bank fitting is restricted
to each body's separate bounds. Actual beach tiles, building
clearances, navigation, objective doors, and live validation remain required.
The existing sandy atlas still limits the coast to compatible directional
contours; this change does not introduce freely rotating beach artwork.

Run the cross-biome fixtures with:

```powershell
Tools/Verify/MapGenBiomeRegression.ps1 -OutputDir MapDumps/BiomeRegression
Tools/Pipeline/RegenerateRandomMap.ps1 -Seed 6 -Profile grammar_jungle -MapSize normal `
  -Script Tests/MapGenRegionalContracts.js -MapPath MapDumps/regional-contract.map
```

The biome runner covers four ice landscapes, a generic terrace, six beach
fixtures (including the three broken lagoon corner regressions and multiple
inland water bodies), a regional river tributary, and named ice maze/skidoo
isolation. It runs `MapGenBiomeContracts.js` in both native
runtimes and compares saved map/sprite hashes and retry sequences.
`-CaseName` can select a subset. The eight jungle fixture seeds were refreshed
for the expanded composition lottery; the 128-seed profile contract still
checks every family explicitly.

The proportion contract separately checks generic campaign aspect choices,
area bounds, orientation reachability, retry stability, and explicit caller
dimensions. The 48-seed size matrix remains part of regression coverage with
its established seed set. Keep native runs sequential and use an empty output
directory.

The September 17 mixed-biome review uses 60 fixed requests: twenty per biome,
five per size. All 60 accepted, 50 on the first attempt. All twenty beach
requests were repeated after the final contour fix; `Review60/provenance.json`
records the source batches. Timings include all generation retries and exclude
process startup and PNG rendering:

| Biome | Median | p95 | Maximum |
|---|---:|---:|---:|
| Ice | 1854 ms | 3786 ms | 5492 ms |
| Beach | 907.5 ms | 2101 ms | 2764 ms |
| Jungle | 1130 ms | 2392 ms | 3934 ms |

These are measurements of this sample, not a two-second upper bound or a
controlled performance comparison with earlier batches. The saved-map strict
audit reports zero definite errors and 2948 review candidates, predominantly
ice material-edge mismatches. The beach lagoon bounds have no remaining
16-pixel grass/water discontinuities in this batch. The audit does not certify
every visual join or prove visible variety.

PNGs, the filterable gallery, raw logs, and replay metadata are under
`MapDumps/BiomeVarietyReview`. Durable measurements and frozen case seeds are in
`Tools/Verify/Baselines/BiomeVariety-2026-09-17.json`. Historical baseline JSONs
remain under `Tools/Verify/Baselines`; ignored render directories may be cleared.


The follow-up variety pass replaces the fixed small beach capsule with seeded
pond, lagoon, and winding-channel recipes. Dimensions and orientation vary
within each recipe; larger maps attempt up to three separated bodies. The
search has a fixed attempt limit and shrinks proposals in crowded maps. Local
eligibility is cached per body and invalidated after each successful stamp.
Only `FillBeachInteriorWater` is exported from the module. Metadata now uses
`interiorWaterBodies` (shape, cells, bounds) instead of a single shared box.

Regional river branches now survive route-reservation cleanup along with their
parent. Before stamping, a branch must avoid the full reserved crossing
corridor, its own maximum width, and a bank apron. Up to eight distributed
junctions are tried. Regional branches no longer reserve a crossing directly
at their junction, where bridge fitting could extend down the tributary.
Named legacy branch behavior is unchanged. Optional branches can still be
omitted when no safe site fits; the 60-map sample has no accepted tributaries,
so the separate seed-1 regression explicitly requires one.

The follow-up 60-request sample accepted all requests, 48 on the first attempt.
Its generation median is 777.5 ms and maximum 2398 ms, including retries but
excluding process startup and rendering. The 20 beach maps contain 20 inland
water bodies on 16 maps: ten ponds, five lagoons and five channels, spanning
20–111 water cells per body. Four maps contain two bodies. Full-tile shoreline
breaks inside those bounds: zero. The strict whole-map audit reports zero
definite errors and 3001 advisory edge mismatches, which still need visual
judgment. These timing results are a sample, not a universal upper bound or a
controlled comparison to the earlier 60 maps.

Final PNGs and the gallery are under `MapDumps/VarietyFollowup`. The final
manifest records 20 ice outputs from `Review60` and 40 beach/jungle outputs
from `Final40`, after the last geometry changes. Replay checks cover all eight
jungle families and fourteen biome/tributary fixtures in both native runtimes.
Frozen results are in `Baselines/VarietyFollowup-2026-09-17.json`.

## Directional coasts, forest fields, and tributaries

The next pass retains the existing east/south coastal tile families. Regional
beaches vary their span, sand width, and shelf cadence while keeping the
monotone contour required by the atlas. There are no mirrored shores or closed
sandy bays requiring an opposite-facing cap. Inland water uses the existing
bank tiles. Coast parameters are recorded in `regionalPlan.coast`.

Generic ice necks and terraces now use a spatial forest-density field from a
separate regional cover plan. This changes forest distribution without replacing
their gameplay anchors, route masks, or cliff clearances. Named profiles and
multiplayer remain outside this change. Eight of the twenty ice fixtures use
the additional cover field; the eight existing regional landscapes and four
maze fixtures retain their respective authors.

Regional rivers budget for tributaries before drawing the parent, then place
crossings away from branch junctions. Branches use a narrower width. When all
eight flow candidates fail, bounded curved candidates can avoid local height
minima; their dry spine cells must pass the reserved-land checks. The native
contract checks branch continuity, and seed 1 still requires a tributary.
Optional branches may be omitted when no safe candidate fits.

The final fixed matrix is `MapDumps/NextVariety/Verified60`: 60/60 accepted,
49 on the first attempt. Generation including retries measured median 891 ms,
p95 1883 ms, and maximum 2993 ms; startup and rendering are excluded. These are
sample measurements, not a controlled speed comparison or a universal limit.
Six branch records survive on five accepted jungle maps, versus none in the
previous sixty-map sample. The twenty beach maps contain 23 inland water
bodies on 17 maps, with zero full-tile edge breaks inside their bounds.

All sixteen biome fixtures and eight jungle-family fixtures pass JIT/interpreter
map, sprite, and retry-sequence parity. The biome runner now includes a generic
ice neck and the XL route-site rescue seed. The strict saved-map audit reports
zero definite errors and 2994 advisory joins. Three earlier ice join types were
visually reviewed as coherent; the remaining backlog is not cleared or hidden.

The comparison uses actual saved terrain, normalized to 8x8 occupancy bins,
and matches shipped references by tileset/subvariant. Median nearest-neighbour
distance changed from 0.075880 to 0.076312 for ice, 0.138970 to 0.139209 for
jungle, and 0.097839 to 0.105122 for beach. This is modest silhouette variation,
not proof of more varied gameplay. Broad family patterns remain: the shipped
ice sample combines much more water and cliff terrain, while current generic
ice layouts are more open. Original-map contact sheets and the comparison are
linked from the gallery; route and structure quality are outside this metric.

The gallery is `MapDumps/NextVariety/gallery.html`. Seeds, output hashes, source
hashes, timings, parity results, and comparison summaries are retained in
`Baselines/NextVariety-2026-09-17.json`.

## Terrain and settlement structure pass

Regional ice now reserves cliffs and settlement regions before shaping water,
then fits transit around that terrain with native pathfinding. Short crossings
remain a fallback; the route avoids cutting broad strips through lakes. Two
XL fixtures combine water and a full cliff with a stair crossing. Small generic
ice maps select a style that fits their dimensions before tuning. Named styles
retain their explicit selection. Beach settlement scoring stays in the regional
planner and uses only the supported east/south coast families.

Circuit missions choose separated endpoints around the same loop. Regional
structure markers reserve their approaches before trees, and a bounded off-axis
search recovers placement pockets missed by the eight-direction fast search.
Structural repairs refresh and revalidate before a later cover pass, preventing
the refresh from erasing newly added route cover. Ice ford overlays retain fitted
shoreline transitions. Author rejection diagnostics now survive retry history.

The same sixty requests in `MapDumps/StructureVariety/Verified60` all pass live
validation and biome contracts, with 53 first-attempt successes versus 49 in the
preceding baseline. Median generation including retries is 885 ms, p95 2234 ms,
and maximum 3387 ms. Startup and PNG rendering are excluded; this single run is
not a controlled speed comparison. Five requests exceed two seconds.

The strict saved-tile audit finds zero definite errors and 3248 advisory joins.
Twenty beach maps contain 22 inland water bodies; the bounded lagoon audit finds
zero full-tile shoreline mismatches. These checks and the reviewed contact sheets
do not certify every advisory join. The gallery includes full PNGs, all 29 matched
shipped reference maps, committed building-coordinate comparisons, and the two
closest-looking pairs per biome.

Ice's mean saved water/cliff coverage rises from 4.96%/0.65% to 5.75%/1.02%,
still well below the shipped reference sample's 27.86%/9.38%. Nearest-map median
distance changes from 0.076312 to 0.077650 for ice, 0.139209 to 0.129710 for jungle,
and 0.105122 to 0.103044 for beach. Lower means more similar on this metric; only
ice improves. Repetition remains in corner-cliff ice, west-lake jungle, and
east-coast beach families. These are terrain silhouettes, not gameplay scores.
Historical aggregates come from the retained baseline because its raw map folder
is unavailable; current maps and reference art were reread and rendered.

Seed 9 remains a normal jungle retry fixture, limited to two attempts. Its first
island layout now fails route exposure after structure approaches are reserved;
validation correctly reseeds it. Seed 2867219987 covers accepted island-chain
geometry in the family suite. The other seven family seeds remain unchanged.
All 22 biome/retry fixtures and eight family fixtures pass in JIT and interpreter
with identical map, sprite, and retry-sequence outputs. The ice crossing fixture
also runs the strict saved-tile audit in both runtimes.
The complete results and source/output hashes are retained in
`Baselines/StructureVariety-2026-09-17.json`.

## Macro forest and beach route pass

Heartwood and rim now describe one map-scale forest/clearing instead of repeating
a grove around every region. Belts range from one to three bands. Regional open
space survives generic perimeter and open-field filler; tactical route and
encounter cover still applies. Regional ice uses its authored forest allocation
directly, avoiding a second patch allocation that discarded coherent bodies.

Generic beaches now mix partial corner contours and full-edge shores, retaining
only supported east/south joins. Their forest target is allocated against total
map area and their sand band leaves room for fitted transitions. The old beach
hook no longer replaces regional endpoints with a fixed six-layout matrix.

The fresh before/after comparison uses the same 60 requests: 20 per biome and
five per size. All final maps pass, 56 on the first attempt (baseline: 53).
Generation including rejected attempts takes 824.5 ms median, 1713 ms p95, and
2023 ms maximum; one request exceeds two seconds. Startup/rendering are excluded.
These are individual observations with other read-only tools active, not a
controlled performance experiment. All 20 final beaches complete under 1.8 s.

`Tools/Analysis/TerrainVarietyVectors.py` measures Euclidean distance between
8x8 grids of saved tile-class fractions, taking each map's nearest peer within
its biome. Higher mean distance indicates less repetition on this coarse proxy:

| Biome | Before | After | Change |
| --- | ---: | ---: | ---: |
| Jungle | 4.543715 | 5.294864 | +16.5% |
| Ice | 3.640595 | 3.782649 | +3.9% |
| Beach | 4.054237 | 4.118111 | +1.6% |

This differs from the earlier normalized median metric; compare the new numbers
only within this fresh cohort. Beach remains the weakest gain, and repeated
silhouettes remain. The metric does not assess gameplay variety or prove that
every layout is distinct. Some requests select a different accepted retry seed.

The final saved-tile audit reports zero definite errors and 3240 advisory joins.
The 22 biome/retry and eight landscape fixtures pass in both native runtimes with
identical map, sprite and retry outputs; the six beach fixtures were rerun after
removing the endpoint override. Regional contracts pass 370 checks in each runtime
and replay matching map/sprite files. New checks cover global forest independence,
preserved open space, supported coast steps and idempotent regional beach anchors.

Review all PNGs in `MapDumps/MacroVariety/Review/after.html`; the same directory
contains 20-map sheets and six before/after pairs. Seeds, timings, source/output
hashes, audit counts and parity results are retained in
`Baselines/MacroVariety-2026-09-17.json`.

## Geography and regional arrangement pass

Regional layouts now mix complete partitions and irregular districts. Maze and
cliff reservations keep their partitions, while full-edge beaches reserve their
local coastal depth before settlement placement. A shared `WaterGeography`
module supplies inland/edge-reaching lakes, long basins, chains and crescents.
Jungle varies basin quantity and the separation between island districts. Ice
water budgets depend on landscape, with explicit runtime limits applied last.

Full-edge beach depth follows a seeded curve over the whole edge, retaining the
atlas's east/south direction and monotone one-cell steps. Regional beach forest
amount varies independently of the mission recipe; named profiles retain their
source-family cover floors. All route-cover and live placement gates remain.

Broader water exposed two placement limitations. Topology recovery now searches
dry sectors from anchors in the missing progression phase when perpendicular
probes fail. Building-distribution recovery filters for unused encounter regions
before its bounded shortlist. Small-map margins and ice forest headroom preserve
complete canopies around the new routes and shores.

The final comparison uses the same sixty requests as the macro pass. Its coarse
8x8 nearest-neighbour score does **not** establish an overall variety gain:

| Biome | Before | After | Change |
| --- | ---: | ---: | ---: |
| Jungle | 5.294864 | 5.228129 | -1.3% |
| Ice | 3.782649 | 3.843558 | +1.6% |
| Beach | 4.118111 | 4.052747 | -1.6% |

The new geometry expands the available forms, but repetition remains and the
small score changes should not be presented as a broad improvement. In particular,
the specialised ice templates and fixed geographic gameplay-distribution floors
still constrain the usable layout space. The saved-tile audit reports zero
definite errors and 3159 advisory joins; the latter are not certified clean.

All sixty requests are accepted, 56 on their first attempt. A second serialized
JIT run without concurrent agent PNG rendering reproduced every map, sprite file
and retry sequence. Generation including retries takes 830.5 ms median, 1480 ms
p95 and 2680 ms maximum; 59/60 requests finish under two seconds. The remaining
outlier is ice-xl-05, whose first seed still fails topology row distribution.
Startup, wrapper work and rendering are excluded. These are one-run observations,
not a controlled timing comparison against the previous pass.

The compact beach seed 2357226459 remains a coastal-identity fixture. Its new
coast/district reservations leave no legal inland-lagoon apron, so its former
mandatory-lagoon assertion was removed. Five other beach fixtures still require
inland water, including an XL case with separate channel and pond bodies.

The 22 biome/retry fixtures and eight landscape fixtures pass in both native
runtimes with matching map, sprite and retry sequences. Regional contracts pass
482 checks per runtime with matching map/sprite outputs. See
`MapDumps/GeographyVariety/Review/after.html` for the sixty full PNGs and three
20-map contact sheets; `Baselines/GeographyVariety-2026-09-17.json` retains cases,
source/output hashes, timing observations, audit counts and parity evidence.

## Mission layout pass — 2026-09-20

Generic campaigns now select compound assaults, linked camps, exploration or
crossing missions before building placement. `Layout/MissionLayout.js` owns the
targets, spacing and distribution checks used by candidate ranking, planned
validation and live validation. Its bounded fitting pass reuses the normal dry
footprint and doorway approach search. Required building counts, overlaps, dry
aprons, reachability, encounter connectivity and tactical cover remain checked.
The fixed map-wide sector/row requirements remain on named profiles; generic
campaigns instead validate their selected mission's geography.

Regional routes now use branches, chains, hubs or circuits according to the
mission. Specialised ice detours follow mission progression. Generic ice maze
and neck layouts can transpose their semantic terrain, movement, claims and
gate coordinates before tile selection; six of the forty final ice maps use
this orientation. Small maps retain the axis needed for complete forest gates.
Beach still uses the atlas's supported east/south coast joins. No strict
checkpoint variation was retained: that diagnostic style is excluded from the
ordinary random style lottery.

The comparison contains 120 fixed requests: the previous sixty plus sixty fresh
seeds, five per size and biome in each cohort. Fresh seeds were fixed before
implementation, but their failures were used while developing the change; the
archived `heldout` key does not mean an untouched statistical holdout. Some
requests accept different retry seeds. The sample contains 32 compounds, 36
linked camps, 42 exploration layouts and ten crossing missions.

Mission similarity uses six descriptors of actual building positions and route
geometry, independently of mission names: building occupancy on a 4x4 grid,
building count, mean normalised building separation, primary route cell count,
path count and route occupancy on a 4x4 grid. Terrain keeps the existing 8x8
tile-class metric. Higher mean nearest-peer distance indicates fewer similar
pairs under that particular proxy; it does not measure gameplay quality.

| Cohort | Biome | Mission before | Mission after | Change | Terrain change |
| --- | --- | ---: | ---: | ---: | ---: |
| Established | Beach | 0.212474 | 0.220517 | +3.79% | +2.77% |
| Established | Ice | 0.234186 | 0.230826 | -1.43% | +1.50% |
| Established | Jungle | 0.201652 | 0.220060 | +9.13% | -2.03% |
| Fresh | Beach | 0.192193 | 0.205139 | +6.74% | +1.14% |
| Fresh | Ice | 0.174799 | 0.228794 | +30.89% | +5.01% |
| Fresh | Jungle | 0.217075 | 0.221447 | +2.01% | +0.71% |

The mission metric improves in five of six groups, with the largest change in
fresh ice. Terrain changes are smaller and mixed. Inspection of all six contact
sheets, full vertical ice examples and the three closest mission pairs confirms
that repeated coastlines, forest arrangements and open areas remain. These
results support more mission variation, not a claim that repetition is solved.

All 120 requests pass in two serialized JIT runs, with 109 first-attempt maps in
each. Every map, sprite file and retry sequence is identical across the runs.
Timing includes rejected attempts and materialization, excluding executable
startup, wrappers and PNG rendering. Both observations are retained because
elapsed times varied; they are not an interleaved performance experiment.

| Run | Median | p95 | Maximum | Under 2 seconds |
| --- | ---: | ---: | ---: | ---: |
| Initial final run | 982 ms | 2736 ms | 5274 ms | 105/120 |
| Complete replay | 748 ms | 1612 ms | 2336 ms | 118/120 |

The 23 biome/retry fixtures and eight landscape fixtures pass in JIT and
interpreter with matching map, sprite and retry outputs. Mission contracts pass
26 checks per runtime; regional contracts pass 472, covering 32 distinct seed
plans. The two new vertical ice fixtures also replay identically in both native
runtimes. Named ice maze/skidoo outputs match the previous baseline byte for
byte. Mission and regional contracts are included in extended/full acceptance.

Lake seed 3 now selects a compact compound whose narrow objective shore cannot
fit the required group. It is retained as a two-attempt regression case with
the exact `mission_structure_targets_too_low:1/2` first rejection. Seed
2136336644 covers first-attempt lake-basin geometry and its water fraction in the
landscape suite. The placement and water assertions were retained.

All 120 saved maps pass the strict tile audit with zero definite errors and
8088 advisory joins. The latter remain review candidates; the audit does not
certify all canopy, cliff, building or shoreline contexts.

Artifacts:

- `MapDumps/MissionVariety/final120/index.html`: all 120 full PNGs and six sheets,
  grouped into five seeds per size.
- `MapDumps/MissionVariety/ClosestPairs/index.html`: before/after views of the
  closest final mission pair in each biome.
- `MapDumps/MissionVariety/Audit/audit.html`: saved-tile review findings.
- `Baselines/MissionVariety-2026-09-20.json`: source/output hashes, both timing
  runs, requests, retries, metric results and native parity evidence.

Reproduce the sample with a fresh output directory:

```powershell
Tools/Verify/MapGenMissionBatch.ps1 -OutputDir MapDumps/MissionReplay
python Tools/Verify/CompareMissionLayouts.py MapDumps/MissionVariety/before MapDumps/MissionReplay --output-dir MapDumps/MissionComparison
```

The batch uses the real executable. The comparison tool only reads saved
artifacts and keeps mission and terrain scores separate.

## Forest geography and cover repair (2026-09-20)

`Layout/ForestGeography.js` now supplies independent woodland bodies and
clearings. Groves can cluster, scatter or spread apart; belts bend, and broad
woodlands/clearings can sit off-centre. Grove dimensions use tile units rather
than stretching with each map axis. Shapes share a normalized score range and
retain influence beside soft route-edge penalties. Hard reservations still
protect routes, water and building footprints. Fields are cached, body count
is bounded at seven, and trigonometry is computed per row/column. The previous
per-district grove parameters and duplicate regional formulas were removed.

Testing exposed an existing repair-counting bug: dried water/beach cells could
retain stronger owner claims, and outcrops could be counted as new trees even
though `Metrics.IsTreeBlocked` excludes them. `CanGrowTreeAt` now excludes both
cases, so growth capacity and repair agree with the measured tree count. In
seed 3's retry seed 282689217, repair formerly stopped at 552 measured trees
despite targeting 846; it now reaches 846. The original two-attempt regression
limit remains in place. A synthetic native contract checks capacity, measured
growth, and preservation of coast, water, rock, route and placement exclusions.

The sample reuses the previous 120 requests, balanced across three biomes and
four sizes. These are development fixtures, not untouched holdout seeds. Three
requests accept different retry seeds. Terrain comparison uses the saved tiles
and remains separate from the mission-position metric.

| Biome | Previous terrain nearest-peer mean | Current | Change |
| --- | ---: | ---: | ---: |
| Beach | 4.011624 | 3.992329 | -0.48% |
| Ice | 3.940944 | 3.874498 | -1.69% |
| Jungle | 4.971295 | 4.968958 | -0.05% |

These results do not demonstrate an overall terrain-diversity gain. The change
adds control over woodland geometry and fixes inaccurate cover repair; broad
composition still needs work. The report retains the mixed mission/cohort
results as well, rather than using planner labels as a uniqueness score.

All 120 requests pass, 110 on their first attempt. One serialized JIT observation
has a 765.5 ms median, 1682 ms p95 and 2633 ms maximum, with 117/120 under two
seconds. These include rejected attempts and materialization, and exclude
executable startup, wrappers and PNG rendering. They are not evidence of a
causal speedup over a separately timed previous run.

The strict saved-tile audit reports zero definite errors and 7208 advisory joins;
those advisory contexts still need visual judgment.

The 24 biome/retry cases and eight landscape cases pass in both native runtimes,
with identical map, sprite and retry outputs. Regional contracts pass 490 checks
per runtime; mission contracts pass 26. Named ice maze/skidoo outputs match the
previous baseline. Inland seed 10 retains its bounded route-exposure rejection
in the biome suite; seed 2346069788 covers accepted inland geometry separately.
Navigation, coverage, rendering and placement acceptance limits were retained.

Visual review covered all six contact sheets, full beach/ice/jungle examples and
the closest terrain pair in each biome. Forest boundaries change, but the
repeated coast silhouettes, large open interiors and familiar ice layouts remain.

Artifacts:

- `MapDumps/ForestVariety/verified120/index.html`: 120 full PNGs and six sheets.
- `MapDumps/ForestVariety/ClosestPairs/index.html`: before/after views of the
  closest final terrain pairs, selected separately from mission similarity.
- `MapDumps/ForestVariety/Audit/audit.html`: saved-tile review findings.
- `Baselines/ForestVariety-2026-09-20.json`: source/output hashes, requests,
  retries, timings, both similarity metrics and native parity evidence.

## Lake and coast appearance pass, 2026-09-21

Lake districts previously overlapped a few ellipses around one shared centre,
usually resolving into a single broad basin. They now choose one, two, four or
six independently placed bodies, with compact maps limited to one or two.
Each body has its own rotation and a bend at the scale of the lake. Jungle
water budgets distinguish a dominant lake from a district of smaller waters;
ice retains its landscape budgets and shoreline protections.

Regional beaches now share piecewise monotone profiles between site planning
and painting, covering steady slopes, shelves, concentrated bends and stepped
stretches. The depth range retains shallow strips as well as broader bays.
This replaces the old regional run-length shaping; named profiles retain their
existing cadence. East/south-facing atlas restrictions, anchor protection and
the one-tile contour-step limit remain in place. A first trial that simply
deepened every coast was rejected because the beach sample became more alike.

The final batch reuses the same 120 development requests as the forest pass.
All pass, 110 on the first attempt. A single serialized JIT observation records
871 ms median, 1798 ms p95 and 2467 ms maximum, with 117/120 under two seconds.
These times include rejected attempts and materialization, excluding startup,
wrappers and rendering; this is not a controlled speed comparison.

| Biome | Previous terrain nearest-peer mean | Current | Change |
| --- | ---: | ---: | ---: |
| Beach | 3.992329 | 3.979826 | -0.31% |
| Ice | 3.874498 | 3.869748 | -0.12% |
| Jungle | 4.968958 | 5.013843 | +0.90% |

Overall appearance diversity remains effectively flat by this diagnostic.
Forty beach maps, four ice maps and two jungle maps change saved terrain.
Individual lake silhouettes are more varied, but repeated forest framing,
open interiors and common material treatment remain prominent. This pass does
not establish that the user's broader similarity concern has been solved.
Saved water-component checks illustrate the narrower change: ice-xl-01 goes
from two substantial connected waters to four, ice-xl-02 from two to five,
and jungle-large-03 from two to one dominant basin. Components below 18 saved
water-class cells are excluded; these counts are not a quality score.

The 24 biome/retry and eight landscape cases pass in JIT and Interpreter with
identical map, sprite and retry outputs. Regional contracts pass 491 checks
per runtime and mission contracts pass 26. New contracts check water-body
count variation in sampled geometry and monotone coast endpoints. The strict
120-map saved-tile audit reports zero definite errors and 7866 advisory joins.

Artifacts:

- `MapDumps/AppearanceVariety/verified120/index.html`: full PNG gallery.
- `MapDumps/AppearanceVariety/ClosestPairs/index.html`: closest final terrain
  pairs with before/after PNGs.
- `MapDumps/AppearanceVariety/Audit/audit.html`: saved-tile findings.
- `MapDumps/AppearanceVariety/water-regions.json`: saved water-component counts.
- `Baselines/AppearanceVariety-2026-09-21.json`: requests, source/output hashes,
  timings, similarity diagnostics and native parity evidence.

## Visual composition and surface treatment, 2026-09-21

Generic jungle, beach and ice now select terrain proportions independently of
their mission. Compositions include forest clearings, sparse groves, forested
banks, broken woods, broad coasts and cliffs; ice also retains forest mazes.
The settings survive late mission tuning. Named profiles, multiplayer and
explicitly forced ice styles retain their existing selection, and caller
overrides remain authoritative. Small or narrow maps can lack room for a cliff.

Jungle/beach ground treatments add seeded patches of complete meadow, shrub and
brush stamps. The whitelist uses original shared-base tiles whose HIT/BHT
subtiles are all dry and walkable. It excludes routes, reservations, water,
shorelines, buildings and existing feature art. The pass runs once after final
terrain/structure flushes, before live validation, and does not add blocked cells.
Forest fields now support asymmetric banks and clearings around mission sites.

Several existing constraints were suppressing variation. Regional beaches used
the inland swamp water cap, and cliff placement scored candidates with weaker
footprint checks than the stamper. Ice counted blocked water as forest and
overlaid sparse styles with generic late forest screens. Its late profile
tuning also retained an absolute tree minimum derived from the old outpost
style, rejecting sparse maps and retrying into dense ones. These cases now use
the selected composition's settings and actual terrain. The new contracts
check the derived ice floor without removing minimum-cover validation.

The final sample uses the same 120 development requests as AppearanceVariety:
three biomes, four sizes, and two sets of five seeds per size. Both sets have
been used during development; the historical `heldout` filenames do not imply
an untouched evaluation set.

| Biome | Previous terrain nearest-peer mean | Current | Change |
| --- | ---: | ---: | ---: |
| Beach | 3.979826 | 4.079440 | +2.50% |
| Ice | 3.869748 | 4.246230 | +9.73% |
| Jungle | 5.013843 | 5.235160 | +4.41% |

These distances use actual saved terrain classes, independently of composition
labels and mission descriptors. Higher distance indicates less similarity by
this structural proxy; it does not measure gameplay quality. All six contact
sheets and the closest final terrain pairs were inspected. Ice now has a wider
range of open water, sparse shores and woodland; jungle/beach ground texture
is less uniform. Repeated narrow beaches and related lake/cliff arrangements
remain visible. This does not establish parity with the original maps' full
range of vehicle routes, water-dominated layouts or cliff structures.

Saved decor-class coverage moves from a mean 0.36% to 6.12% on beach and from
1.18% to 7.12% on jungle. The corresponding canonical originals average 7.31%
and 14.64%. The comparison uses only shipped Amiga `mapm*.map` files: three
beaches, eleven jungle maps and fifteen ice maps. It does not include custom
or demo maps. These class fractions describe appearance, not a target every
generated map must meet.

Ice's mean saved water coverage rises from 8.66% to 20.92%, compared with 27.86%
in the originals. Mean tree coverage falls from 20.83% to 11.33%, compared with
12.62% in the originals. The generated sample still lacks their most extreme
water and cliff coverage, and some dense forest examples exceed the original
sample's tree maximum.

All 120 requests pass live validation, 102 on their first attempt. One serialized
JIT run records a 736 ms median, 1696 ms p95 and 2560 ms maximum; 118/120 finish
under two seconds. Timing includes rejected attempts and materialization,
excluding executable startup, wrappers and PNG rendering. This is not a
controlled speed comparison with earlier runs.

All 17 forced composition cases pass JIT and Interpreter with identical saved
map/sprite outputs. Visual-composition contracts pass 34 checks per runtime;
they are included in extended/full acceptance. Regional and mission contracts
pass 491 and 26. The 24 biome/retry and eight
landscape fixtures retain their assertions and explicitly opt out of the new
default compositions to preserve legacy coverage. Three read-only surface
whitelist tests pass against authored stamps and original HIT/BHT data. Saved
cliff-country fixtures contain actual cliff tiles in both jungle and ice.

The strict 120-map tile audit reports zero definite errors and 15059 advisory
shoreline joins. Those remain review candidates; the audit and sampled visual
inspection do not certify every shoreline, canopy or building context.

Artifacts:

- `MapDumps/VisualCompositions/verified120/index.html`: all 120 full PNGs, six
  contact sheets and composition/ground-treatment metadata.
- `MapDumps/VisualCompositions/ClosestPairs/index.html`: before/after views of
  the closest final terrain pairs in each biome.
- `MapDumps/VisualCompositions/Audit/audit.html`: saved-tile findings.
- `Baselines/VisualCompositions-2026-09-21.json`: source/output hashes, requests,
  retries, timings, saved-class coverage, both similarity metrics and parity.

Reproduce the default sample with `Tools/Verify/MapGenMissionBatch.ps1` and a
fresh output directory. `Tools/Verify/MapGenVisualCompositionRegression.ps1`
exercises each supported composition explicitly in both native runtimes.

## Dry jungle and stepped regional ice cliffs, 2026-09-21

Default jungle previously gave seven wet landscapes and one inland landscape
equal weight. Dry inland and forest labyrinths now receive half the selection
weight between them, and forest labyrinths use a dry mainland. Inland choices
also select cliff country more often. Explicit landscape lists, legacy opt-outs,
named profiles and multiplayer retain their existing selection behavior.

Regional ice cliffs now support flat, rising, falling, ridge and valley courses.
Each remains continuous from one map edge to the other and keeps a complete
three-column stair with flat landings. Buildings and water are planned around
the complete elevation range. Short maps fall back to a fitting flat course.
The existing corner-terrace slope function was moved without changing its body
into `Intent/CliffCourse.js`; regional cliffs reuse its atlas-compatible steps
and pauses. This adds shared geometry rather than another cliff tile renderer.

The final sample repeats the 120 development requests from VisualCompositions.
Jungle now contains 24/40 maps below 2% saved water coverage and 7/40 with cliff
tiles. Its mean saved water fraction falls from 19.81% to 8.37%, closer to the
canonical jungle mean of 5.82%. Mean cliff fraction rises from 0.37% to 1.63%,
versus 3.32% in the originals. Dry forests, open woods, cliffs and wet landscapes
are all visible in the final sheets; repeated woodland arrangements remain.

| Biome | Previous terrain nearest-peer mean | Current | Change |
| --- | ---: | ---: | ---: |
| Beach | 4.079442 | 4.079442 | 0.00% |
| Ice | 4.246226 | 4.377286 | +3.09% |
| Jungle | 5.235156 | 4.727499 | -9.70% |

The jungle terrain mixture is closer to the originals, but its nearest-peer
distance decreases as more maps occupy the dry regime. This pass therefore
does not demonstrate an overall jungle similarity improvement. The diagnostic
uses saved terrain classes, not composition labels, and is not a gameplay score.
Ice silhouettes gain visibly stepped elevation. All six contact sheets and
full-size ice/jungle examples were inspected, including stair and cliff joins.

All 120 requests pass, 100 on their first attempt. One serialized JIT run has
a 798 ms median, 1772 ms p95 and 2874 ms maximum; 118/120 finish under two seconds.
These times include retries and materialization, excluding startup, wrappers
and rendering. They are not a controlled speed comparison with the prior run.

Visual contracts pass 43 checks in each native runtime, including synthesis of
200 cliff courses against the actual strip adjacency table, complete stairs
and clear settlement reservations. All 21 forced composition/course fixtures
match JIT/Interpreter map and sprite bytes. Regional and mission contracts also
pass. Six affected legacy fixtures pass both runtimes and match their previous
map/sprite hashes, including the original corner terrace, named maze/skidoo,
flat inlet cliff and two bounded jungle retries.

The strict saved-tile audit finds zero definite errors and 14746 advisory joins.
Advisories remain review candidates rather than a guarantee of defect-free art.
The previous PNG folder was unavailable at the start of this pass; the complete
prior comparison uses its durable baseline. Sixteen matched requests were also
regenerated before edits, producing nine changed and seven unchanged final
map/sprite pairs. The original comparison still uses the eleven jungle, fifteen
ice and three beach maps; unsupported Moors files are excluded by the reader.

Artifacts and reproduction:

- `MapDumps/TerrainRange/Gallery/index.html`: all 120 PNGs and six contact sheets.
- `MapDumps/TerrainRange/CliffGallery/index.html`: five forced ice cliff courses.
- `MapDumps/TerrainRange/Audit/audit.html`: saved-tile findings.
- `Baselines/TerrainRange-2026-09-21.json`: requests, retries, timings, source and
  output hashes, coverage, similarity and native parity evidence.
- `MapGenAppearanceGallery.py`: rebuild a gallery from native-saved maps and
  existing PNGs with `--input-directory` and `--output-directory`.
- `MapGenTerrainRangeSummary.py`: reproduce the report from the completed batch;
  optional `--before16-directory` and `--verification-directory` include matched
  before/after artifacts and the replay/audit evidence.
