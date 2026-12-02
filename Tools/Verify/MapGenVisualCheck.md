# Saved-map visual checks

`MapGenVisualCheck.ps1` audits maps that the native executable has already
saved. It reads CF1 `.map` files through `MapVisualAudit.py`; it does not run
the generator or infer a result from JavaScript state. The audit uses the
literal ice and jungle edge tables, and writes `audit.json`, a grouped
`audit-groups.json`, and linked `audit.html` into the requested output directory.

Run it directly with one or more native saved maps and a fresh output directory:

```powershell
& ./Tools/Verify/MapGenVisualCheck.ps1 `
    -MapPaths @('MapDumps/example.map', 'MapDumps/another.map') `
    -OutputDir 'MapDumps/VisualAudit'
```

The wrapper runs the Python audit in strict mode. Definite errors fail the
command; generic shoreline joins and other review findings remain nonfatal.
For each failing map it rerenders the saved map once, then makes bounded
close-ups. The crop set starts with one representative coordinate for each
error rule and adds further unique findings up to the wrapper's fixed crop
budget. The report links each finding to its close-up when available, and links
marked findings from the HTML back to the map preview.

Add `-ReviewGroups 24` to render one representative crop for each of the first
24 unexpected review groups. Groups distinguish atlas, rule, severity,
classification, direction, and ordered tile pair. The overview reports their
frequency and affected maps, and links to samples and available crops. All
individual findings remain in `audit.json`; grouping does not suppress errors
or make advisory findings fail acceptance. The default crops errors only.

`MapGenAcceptance.ps1` invokes this check automatically for successful native
acceptance maps. `MapGenPreviewGallery.ps1` also audits its successful saved
maps and links each case's review count to the corresponding section of
`audit/audit.html`. Those integrations use fresh output directories and the
saved maps produced by their native runs.

The audit is evidence for visual review, not a complete renderer or gameplay
validator. The ice audit has two strict checks: a missing snow-to-water ice
shore apron, and a long isolated horizontal ice canopy strip whose known
above/below terrain cannot support it. Other canopy arrangements remain
outside coverage. A generic edge mismatch may be an authored atlas join, a
small island, or an intentional indentation; corpus evidence only shows that
the directed tile pair exists in shipped maps. Unknown tiles, cliffs,
buildings, other canopy geometry, collision boundaries, and continuous
coastline correctness are outside its certification. Coordinates in findings
are zero-based map cells, not pixels. Review the marked preview and close-up
together with the native map when deciding whether a finding is a defect.

`Tools/Verify/TestMapGenVisualCheck.ps1` generates a valid control and a native
fault fixture. It verifies strict rejection of both old ice defects and checks
that their representative PNG crops are linked from the report.
