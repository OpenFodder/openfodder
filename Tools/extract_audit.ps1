$d = Get-Content 'C:/Users/Rob/AppData/Local/Temp/claude/d--Projects-openfodder/800850e7-be54-4a54-b468-291f0eaa897a/tasks/wvu7aj275.output' -Raw | ConvertFrom-Json
$r = $d.result
Write-Host '=== W1.5 Audit Results ==='
Write-Host ''
Write-Host "Total audited: $($r.total_audited)"
Write-Host "Misclassified: $($r.misclassified.Count)"
Write-Host "With concerns: $($r.concerns.Count)"
Write-Host "Confirmed keep: $($r.confirmed_keep.Count)"
Write-Host ''
Write-Host '--- Per-file classification ---'
foreach ($d in $r.detailed_results) {
  $risk = if ($d.grammar_shaped_risk) { '!!!' } else { '   ' }
  Write-Host ("{0} {1,-32} | write={2,-20} | {3}" -f $risk, $d.classification, $d.write_kind, $d.file_path)
}
Write-Host ''
Write-Host '--- Misclassified files (reasoning summary) ---'
foreach ($m in $r.misclassified) {
  Write-Host ''
  Write-Host "=== $($m.file) ==="
  Write-Host "Classification: $($m.classification)"
  Write-Host '---'
  if ($m.reasoning.Length -gt 800) {
    Write-Host ($m.reasoning.Substring(0, 800) + '...')
  } else {
    Write-Host $m.reasoning
  }
}
Write-Host ''
Write-Host '--- Concerns (with phase 1 followups) ---'
foreach ($c in $r.concerns) {
  Write-Host "  $($c.file)"
  Write-Host "    $($c.reasoning.Substring(0, [Math]::Min(200, $c.reasoning.Length)))"
}
