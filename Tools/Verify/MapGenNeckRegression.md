# Neck repair regression

Run through the real executable on JIT and interpreter:

```powershell
& Tools/Verify/MapGenNeckRegression.ps1 -OutputDir MapDumps/NeckRegression
```

The directory must be empty. The suite verifies six normal jungle-neck seeds,
including the formerly exhausted seed 260908106, and a failure-record fixture.
Every map must pass live validation; both runtimes must produce identical maps,
sprites and retry seeds. The geometry fixture also checks actor/solid-object
protection, decorative clearance recovery, rendered-neck repair dispatch and
the distinction between cover-only and water-changing repairs.

The spatial-variety update makes 260908106 accept without gate repair. It remains
in the matrix; seed 145913 now drives the instrumented fixture so a successful
real gate repair is still required. No repair assertions were removed.

The failure fixture verifies that normal gameplay records the requested seed
(including zero), selected seed, profile, dimensions and attempt reasons without
enabling successful-map debug dumps. It also checks the exhaustion error text.

September 16 results: 12/12 established normal-neck cases and 32/32 fresh cases
accepted. The fresh matrix measured p50 724 ms, p95 1766 ms and maximum 2019 ms,
including retries and excluding executable startup/publication. Six cases
passed on both backends; the neck fixture passed 16 checks per backend. The
saved-map visual audit covered 76 outputs with zero strict errors.

Limits retained in the review: large neck seed 260908106 now uses four attempts
instead of one (2576 ms total generation). Ice/skidoo normal seed 731946001
fails identically with the original code and the fix, for tree coverage and
building placement. Neither acceptance thresholds nor retry budgets were relaxed.
Detailed evidence and two inspected PNGs are under `MapDumps/NeckFailureReview/`.
