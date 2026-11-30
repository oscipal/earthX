# Probe für `scripts/local-check.ps1`

Zweck: ein harmloser Block, an dem Otto den Ablauf von `scripts/local-check.ps1` einmal sieht (Regeln: `docs/lokale-pruefung.md`). Er liest nur: den Stand des Branches und die Dienstnamen aus `docker-compose.yml`. Er startet nichts, ruft keine Quelle ab und schreibt nur nach `$out`.

Dieser Commit gehört nur zur Probe und wird nach Ottos Lauf zurückgenommen (`git revert`), ebenso die Datei.

Aufruf (im Wurzelverzeichnis des Repos, sauberer Arbeitsstand, PR-Nummer des Draft-PR einsetzen):

```text
powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\local-check.ps1 -Pr <n>
```

<!-- local-check:probe -->
```powershell
$ErrorActionPreference = 'Stop'
$stand = git rev-parse --short HEAD
if ($LASTEXITCODE -ne 0) { throw 'git rev-parse scheitert' }
$dienste = @(docker compose config --services)
if ($LASTEXITCODE -ne 0) { throw 'docker compose config scheitert' }
$text = "Stand $stand`n" + ($dienste -join "`n") + "`n"
[System.IO.File]::WriteAllText((Join-Path $out 'probe.txt'), $text, (New-Object System.Text.UTF8Encoding $false))
Write-Host "Probe ok: $($dienste.Count) Dienste, Stand $stand"
```
<!-- /local-check -->
