$d = Get-Content 'C:/Users/Rob/AppData/Local/Temp/claude/d--Projects-openfodder/800850e7-be54-4a54-b468-291f0eaa897a/tasks/wvu7aj275.output' -Raw | ConvertFrom-Json
$r = $d.result
foreach ($m in $r.misclassified) {
  Write-Host "==================================================================="
  Write-Host "FILE: $($m.file)"
  Write-Host "CLASSIFICATION: $($m.classification)"
  Write-Host "==================================================================="
  Write-Host ''
  Write-Host 'REASONING:'
  Write-Host $m.reasoning
  Write-Host ''
  Write-Host 'EVIDENCE:'
  foreach ($e in $m.evidence) { Write-Host "  - $e" }
  Write-Host ''
  Write-Host 'PHASE 1 FOLLOWUPS:'
  foreach ($f in $m.phase_1_followups) { Write-Host "  - $f" }
  Write-Host ''
}
foreach ($c in $r.concerns) {
  Write-Host "==================================================================="
  Write-Host "FILE: $($c.file)"
  Write-Host "CLASSIFICATION: Confirmed_Keep_With_Concerns"
  Write-Host "==================================================================="
  Write-Host ''
  Write-Host 'REASONING:'
  Write-Host $c.reasoning
  Write-Host ''
  Write-Host 'PHASE 1 FOLLOWUPS:'
  foreach ($f in $c.phase_1_followups) { Write-Host "  - $f" }
  Write-Host ''
}
