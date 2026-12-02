Random-map acceptance and replay

Campaign and multiplayer generation accept an attempt only after its final
terrain, sprites, and mission requirements have been validated. The shared
completion step lives in `MapGen/Integration/Index.js`; the campaign placement
ladder lives in `Integration/Materialization.js`. `Scenario.Start` verifies that
completion already happened. `OpenFodder.createPhase` syncs phase objectives and
owns the scenario save. Native generation returns failure to the CLI and does
not start gameplay when generation fails.

An attempt runs planning, map creation, placement, terrain finalization, live
validation, legacy mission validation, final committed drift validation, and
final metrics. Legacy mission validation consumes the live explosive-support
report and may add transport; any such addition is validated again. Retries
reset session arrays, escort destinations, the engine map/sprites, and the
engine RNG to the derived attempt seed. Deferred render state belongs to the
attempt context. No rejected attempt writes a playable map.

Use the canonical wrapper for both modes:

```powershell
Tools/Pipeline/RegenerateRandomMap.ps1 -Seed 0 -Profile grammar_jungle -MapSize normal -MapPath MapDumps/example.map
Tools/Pipeline/RegenerateRandomMap.ps1 -Seed 101 -Profile grammar_ice -MultiplayerMode rescue-prisoner -MapSize normal -MapPath MapDumps/multiplayer.map
```

The wrapper runs one process at a time using a Run-directory lock, preserves
existing debug flags, applies a process timeout, and generates to a unique
staging filename. It requires current metadata matching the requested seed,
profile, and dimensions, successful completion, and map/sprite artifacts.
Only then does it replace the destination files. Publication prepares all files,
rolls back ordinary I/O failures, and replaces metadata last. A filesystem cannot
atomically replace multiple separate files: readers should check the hashes in
the manifest if reading concurrently. A failed run leaves the prior accepted
output untouched and writes a separate `.failure.json`.

`-FastTileIteration` deliberately skips gameplay validation and remains labeled
as skipped. Its output is diagnostic and is excluded from accepted-map quality
reports. `-UseV1` requests the ice rollback path while restoring the prior flag
afterward. `-Script` supports explicit executable-based test scenarios.

Replay metadata includes the generator version, executable hash, every runtime
JS input hash (including generated target packs), terrain/collision asset hashes,
active generation flags, effective runtime settings, requested/selected seeds,
and final map/sprite hashes. Replay requires matching inputs:

```powershell
Tools/Pipeline/ReplayRandomMap.ps1 -MetadataPath MapDumps/example.mapgen.json -MapPath MapDumps/replayed.map
```

The committed drift report is recomputed after live structure rendering. Budget
keys are validated when concepts register. Fractions use their affected intent
areas: route, spawn, objective, traversable land, or forest. Zero is an explicit
threshold. The contract consumes `landIntentSolidMaxFraction`,
`routeSolidMaxFraction`, `spawnSolidMaxFraction`, `objectiveSolidMaxFraction`, and
`forestPruneRatioMax`. Drift failure rejects the attempt, rather than appending a
warning after retry selection. Mission checks also verify individual escorted
actors, player access, rescue destinations, and civilian-home destinations on
the final engine map.

Run normal acceptance and separate routing smoke:

```powershell
Tools/Verify/MapGenAcceptance.ps1
Tools/Verify/MapGenAcceptance.ps1 -Extended
Tools/Verify/MapGenAcceptance.ps1 -Full
Tools/Verify/IceBatchAcceptance.ps1 -Quick
Tools/Verify/Phase2SmokeTest.ps1
Tools/Verify/MapGenPublication.ps1
Tools/Pipeline/SmokeRandomMaps.ps1 -Mode multiplayer -MultiplayerMode deathmatch,rescue-prisoner -MultiplayerTerrain jungle,ice -SeedCount 3 -TimeoutSeconds 300
```

The normal acceptance suite covers the reported XL live-validation regression,
zero and maximum uint32 seeds, ice/jungle/beach, matching artifact hashes,
completion inside retry summaries, timing-independent deterministic output, and
preservation of accepted output after failure. Its first generation executes
helper contract tests inside the engine before the normal scenario. Explicit
`Tests/MapGenRescue.js` and `Tests/MapGenCivilian.js` scenarios select escort
objectives while retaining the real generation pipeline. Routing smoke uses normal live validation and verifies concept routing,
including the rollback path, rather than inferring it from file existence.
The publication test injects a failure between replacements and checks that all
previous artifacts are restored. `-TimeoutSeconds` on the acceptance runner is
also exposed as `-WatchdogSeconds` by the ice batch wrapper.

`Tools/Analysis/AcceptedMapQuality.py <output-directory>` reads normally accepted,
hash-verified artifacts and writes JSON/Markdown reports of concept/fingerprint
variety, final route quietness, side routes, rewarded detours, encounter travel
distances, and retry cost. It reports exclusions rather than including failed
or fast-mode output in acceptance statistics. Tile travel distances are not
combat duration; use actual gameplay to calibrate pacing targets.

With `-ProfileTimings`, each retry retains stage timings and separate planning
and materialization durations, including failures. Full attempt elapsed time is
the wall-time measure; do not sum inclusive nested timers. `Context.Time` also
records root timers and self time. Structure render telemetry records local/full
render counts, affected area, and elapsed time. Existing deferred structure
rendering is retained. A local region covering the entire map takes the full
render path directly, avoiding useless previous-grid copies and restoration.
Smaller local regions retain their smoothing halo and existing full-projection
fallbacks. Structure rendering and cover helpers are maintained separately from
placement search in `StructureTerrainRender.js` and `StructureCover.js`.

Generation optimization

Topology candidate searches reuse a breadth-first search when the source and
direction quadrant match. Searches retain their original neighbour order, and
stamping a route invalidates the cache. Endpoints requiring special permission
use a separate search. The cache belongs to the current topology operation.

Campaign placement checks structure spacing and map distribution before the
deferred terrain flush. These checks read the completed placement rectangles;
they can reject a layout that cannot pass final validation without rendering it
again. All surviving maps still run the complete final live checks. Fast tile
iteration keeps its diagnostic behaviour.

Tree cleanup skips non-tree cells before evaluating tree-only rules and rejects
an impossible diagonal shape before constructing its neighbour string. Small
component cleanup uses a dense visited mask, avoids unused column inventories,
and only sorts row runs for the small components whose rules consume them.
The pruning thresholds, protected-cell rules, RNG ordering, and tile choices
are unchanged.

Focused checks and output/performance comparison:

```powershell
Tools/Pipeline/RegenerateRandomMap.ps1 -Seed 982341001 -Profile grammar_ice -MapSize normal -Script Tests/MapGenOptimization.js -MapPath MapDumps/optimization-contracts.map
python Tools/Analysis/CompareMapGenPerformance.py <baseline-directory> <candidate-directory>
```

The comparison checks actual artifact hashes, selected seeds, and every retry
seed. It reports generation time separately from process startup/publication.
The September 2026 regression run reduced XL seed 982341002 from 157.52 to
128.18 seconds of generation work (about 19%; wrapper wall time 160 to 131
seconds). All 12 baseline map/sprite pairs matched. These are single-run
measurements; smaller maps showed no established general speedup in that pass.

Windows JIT execution

Windows now runs scripts with the system Chakra JIT when it is available. The
existing Duktape/dukglue bindings still perform native calls and argument checks.
Other platforms, Windows installations without Chakra, and debugger sessions
retain Duktape. The runtime loads only the system DLL; no separate process or
JavaScript installation is needed. Rebuild the executable for this change.

The pipeline selects the backend explicitly when requested:

```powershell
Tools/Pipeline/RegenerateRandomMap.ps1 -Seed 982341001 -Profile grammar_ice -ScriptRuntime Auto
Tools/Pipeline/RegenerateRandomMap.ps1 -Seed 982341001 -Profile grammar_ice -ScriptRuntime Jit
Tools/Pipeline/RegenerateRandomMap.ps1 -Seed 982341001 -Profile grammar_ice -ScriptRuntime Interpreter
Tools/Pipeline/RegenerateRandomMap.ps1 -Seed 982341001 -Profile grammar_ice -ScriptRuntime Jit -Script Tests/MapGenRuntime.js
Tools/Verify/MapGenRuntime.ps1
```

`Jit` fails explicitly if unavailable. For direct executable/game use,
`Run/mapgen_interpreter.flag` forces Duktape; `Run/mapgen_jit.flag` requires JIT.
The wrapper manages and restores these flags. Accepted metadata records the
actual backend and loaded DLL path/hash. Replay selects the recorded backend
and verifies the JIT DLL as well as the executable, scripts, data, and outputs.

Native method calls avoid temporary argument arrays and the generic JS dispatch
function. Proxy references preserve registered object identity and are released
when collected; Duktape retains ownership of native binding lifetimes. Nested
script calls restore the previous context. Script-loading errors prevent a
partially initialized runtime from generating maps.

The native ice edge matcher interns identical visual/semantic edge strips and
precomputes compatibility, context hints, and structural bias once per atlas.
The scores remain exact binary fractions and preserve candidate tie breaking.
Structure proximity grids use numeric footprint masks instead of per-cell
coordinate strings.

The JIT regression run reduced normal ice seed 982341001 from 4.02 to 0.94
seconds of generation (2.60 seconds including process startup/publication).
XL seed 982341002 went from 128.18 to 11.14 seconds (13.01 end to end). All 12
reference map/sprite pairs, selected seeds, and retry seed sequences matched.
These are single-run measurements on this Windows machine. The XL accepted
attempt took 1.74 seconds; seven rejected attempts account for most remaining
work. This change preserves acceptance rules and does not guarantee a two-second
result for seeds requiring retries. Detailed results are in
`MapDumps/MapGenJit/acceptance/performance-comparison.md`.

The broader size sweep still exhausts retries for seed 3156408432 on ice XL,
beach large, and beach XL. The pre-JIT executable reproduces all three failures
with identical retry seeds and rejection reasons. These remain generation-rule
issues; the runtime optimization does not make those seeds acceptable.
