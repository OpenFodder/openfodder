# Durable benchmark history

The JSON reports here survive removal of `MapDumps/`. Generate one with:

```powershell
& Tools/Verify/MapGenBenchmark.ps1 -OutputDir MapDumps/MyBenchmark -SummaryPath Tools/Verify/Baselines/MyBenchmark.json
```

The summary contains inputs, acceptance, retry counts, generation timings and
regression/budget outcomes. Detailed maps, screenshots, stage timings and logs
stay in the benchmark output directory. Generation timing includes rejected
attempts but excludes process startup and artifact publication.

`CoverPlanning-2026-09-16.json` and its `-control.json` companion record the
final 48-case alternating before/after native runs. All 48 control maps and
sprites reproduce the initial paired baseline; 45 current map/sprite pairs
are identical to control.
Controls had 45 first-attempt accepts and 52 total attempts; current had 47
first-attempt accepts and 49 total attempts. Both p95 timings were 1884 ms and
passed the explicit 2000 ms budget.
The separate `-fresh216.json` summary records 216/216 acceptance, 196
first-attempt accepts, p50 1026 ms, p95 2315 ms, and maximum 4514 ms. The fresh
matrix therefore still misses the two-second p95 goal. The original jungle-XL
804109 row failure is fixed, while its separate route-exposure check (79/48)
still causes a retry. See `../MapGenOptimization.md` and
`../../../MapDumps/CoverPlanningReview/paired-comparison.json` for details.

The `-source.json` and `-checks.json` companions record source hashes and
verification counts. Earlier `Planning-2026-09-16*.json` results retain the
preceding planning-recovery comparison.

`NeckRepair-2026-09-16*.json` records the normal jungle-neck repair fix,
32 fresh seeds, native runtime comparisons and the known wider-matrix limits.
See `../MapGenNeckRegression.md` for the reproducible focused check.

`Diversity-2026-09-16.json` records the standard-jungle composition comparison,
the 48-map size matrix, native runtime parity and source hashes. Generation
times include retries and exclude executable startup/artifact publication.
See `../MapGenDiversityRegression.md` for the focused reproduction command.

`SpatialVariety-2026-09-16.json` records the subsequent independent layout,
forest, anchor and building-site variation, using the same 48 jungle cases.
It includes spatial-distance proxy results, other-family checks, runtime parity
and timing controls. Machine speed varied across the batches; the recorded
3.15-second p95 for the full matrix still exceeds the two-second goal.

`LandscapeVariety-2026-09-16.json` records the subsequent change to whole-map
geography: basin/island masks, denser forest passages, larger coastal/river
budgets, shaped forests and variable building counts. The 48-map matrix passes
with a 1.91-second p95 and 3.00-second maximum; six landscapes replay identically
on both runtimes. The PNG gallery is in `MapDumps/LandscapeVarietyReview`.
