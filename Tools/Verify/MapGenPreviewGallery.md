# Random map preview gallery

MapGenPreviewGallery.ps1 creates a deterministic visual gallery through the
real Run/openfodder.exe. It calls RegenerateRandomMap.ps1 and then
RenderMapWithTileIds.ps1 sequentially, so the output includes the same
materialized map and sprite layer used by the game.

The default gallery renders seven profiles at small, large, and XL sizes using
seed 260908106 (21 cases). This includes the beach large/XL and river channel
cases that have exposed shoreline regressions. Add -FullMatrix to include
normal size and a second fixed seed (260908103), for 56 cases.

    powershell -NoProfile -ExecutionPolicy Bypass -File Tools/Verify/MapGenPreviewGallery.ps1
    powershell -NoProfile -ExecutionPolicy Bypass -File Tools/Verify/MapGenPreviewGallery.ps1 -FullMatrix -OutputDir MapDumps/MapGenGallery/full

Open index.html in the output directory. Each case also has its PNG,
generation metadata, and log; the report includes retry count and summed
generation milliseconds. Tools/Analysis/MapVisualAudit.py is run over all
successful maps and linked as audit/audit.html. The command writes its report
before failing if any case or the audit fails. The output directory must be
fresh, which prevents stale maps or metadata from being mistaken for results.

The review-count links open the corresponding marked map in the audit. Its
shoreline, grass-in-water and sand-gap warnings are advisory: successful generation
does not imply visually perfect terrain. Strict audit mode rejects definite errors
such as a recorded beach profile with no sand. See
[the audit rules and limitations](../Analysis/MapVisualAudit.md).
