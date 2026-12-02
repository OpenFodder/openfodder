# Saved-map visual audit

`MapVisualAudit.py` reads CF1 `.map` files and literal generated tile-edge data.
It never evaluates generator JavaScript or changes terrain. Jungle sub0/sub1
use their separate atlases; ice uses its visual edge strips. Tile flags are masked.

```powershell
python Tools/Analysis/MapVisualAudit.py MapDumps/example.map --output-dir MapDumps/audit
python Tools/Verify/TestMapVisualAudit.py
```

`MapGenVisualCheck.ps1` accepts `-ReviewGroups N` to crop the first N
unexpected review groups from `audit-groups.json`; review findings remain
advisory and do not affect strict exit status.

Output is `audit.json`, `audit-groups.json`, and `audit.html`. Place a rendered
PNG beside its map with the same basename to get a marked preview. Click a red
tile for its table entry. Coordinates are zero-based tile positions, not pixels.

`audit-groups.json` is a compact cross-map index. It groups identical findings
by atlas, rule, severity, classification, direction, and ordered tile IDs
(masked to the CF1 tile range). Each group contains its frequency, affected map
paths and display names, bounded deduplicated corpus evidence, and at most
three deterministic representative occurrences. Samples retain both the
absolute source map path and display basename. Reverse directions,
sub-atlases, and errors versus review findings stay separate. The HTML report
shows the same groups and links representatives to their per-map finding
anchors and any existing crops.

Rules:

- `shoreline_edge_mismatch`: at least 8 of 16 opposing edge material samples
  differ. Light/dark jungle grass are equivalent; unknown samples are ignored.
- `dry_patch_in_water`: up to 32 pure-grass tiles with at least 75% of their
  boundary touching water and at least one unblended join. Map-edge components
  are excluded. Blended transitions and unknown tiles are not assumed to be grass.
- `sand_band_gap`: a grass tile interrupts two sand neighbors beside water.
- `missing_beach_sand`: an explicitly recorded `grammar_beach` map has no
  sand-center tiles. Profile identity comes from its neighboring `.mapgen.json`.
- `ice_missing_shore_apron`: broad direct snow/water edge contact lacks its ice transition.
- `ice_unsupported_canopy_strip`: a long horizontal canopy strip lacks vertical
  support and has known terrain above and below.

The first three rules are **review warnings**, not automatic map rejection.
Authored shore joins, small islands and deliberate indentations can trigger them.
The audit does not certify other canopy shapes, cliffs, building art, unknown tiles,
collision correctness or continuous coastline coverage. It reports measured
tile/pair coverage so skipped regions are visible. Ice visual highlights can
differ from HIT/BHT movement boundaries.

Exit status: zero after a completed advisory audit; 2 on invalid input, missing
catalogs or report errors. `--strict` also returns 1 for definite error findings
(missing beach sand and the two ice defects). Warnings remain advisory under `--strict`.
The preview gallery uses strict mode and surfaces warning counts for inspection.

Edge mismatches now include `classification` and up to three source coordinates.
`observed_in_corpus` means the exact directed E/S tile pair occurs in shipped
`Run/Data/Amiga/mapm*.map` files with the same atlas. These markers are blue;
`unexpected` joins are red. Reversed pairs and other sub-atlases do not qualify.
Missing/unreadable corpus maps leave joins unexpected. Both categories remain
in all finding counts, and definite errors are unaffected. An observed pair can
still be wrong in a different surrounding context; it is not an exemption.

For large reports, HTML shows the first 200 findings per map; JSON keeps them all.
Compare the same seeds and atlas version when judging changes. Counts alone are
not a visual quality score: moving or removing a coastline also changes counts.
