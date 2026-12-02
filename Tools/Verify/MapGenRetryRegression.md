# Retry regressions

Run `./Tools/Verify/MapGenRetryRegression.ps1 -OutputDir MapDumps/RetryCheck` from the repository root. The output directory must be empty.

The real executable runs the native `MapGenRetryContracts.js` checks and generates 21 formerly slow cases:

- Beach XL: 390731 (spawn access and objective route).
- Jungle XL: 223019 (building access), 478193 (bridge access after river preservation), and maze XL: 992233 (side routes).
- Ice XL: 992233, 390731, 223019, 4294967295, 276022679 and 2112027141 (cliff landings, cover, lake necks and route planning).
- Jungle small and XL: 260908103.
- Jungle XL: 145913 (building rows) and 510211 (route sites).
- Beach XL: 804109 (building spread).
- River XL: 510211, 804109, 390731 and 992233 (building spread), and 223019 (planned activity).
- Ice XL: 510211 (planned activity).

Every case must pass final live validation. The default attempt limit is one, except jungle XL 260908103, which permits two. The command writes maps, logs, metadata and `summary.json`, and fails if a case exceeds its limit or fails validation.

`-ScriptRuntime Interpreter` checks the interpreter path. `-MaxTotalElapsedMs 4000` optionally adds a timing budget on a controlled machine. The recorded generation time sums all retry attempts; wall time additionally includes executable startup and artifact publication. The default enforces deterministic attempt counts rather than a machine-dependent timing threshold. `-MaxAttempts` overrides every case limit for diagnosis; its default of zero uses the limits above. Contracts also cover lake placement and shoreline restoration after smoothing clears derived bank layers.

For broader coverage, use `Tools/Verify/MapGenBenchmark.ps1` with the desired profiles, sizes and seeds; this focused check does not certify every seed.

The ice contracts preserve walkable shoreline aprons under route clearance and
remove unsupported canopy shelves after clearance, including normalized tree
edge/base roles. Supported canopy bodies and building-floor clearance must survive.
