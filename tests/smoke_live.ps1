param([string]$Cmd, [string]$CmdArgs)
$ErrorActionPreference = "Continue"
$p = Start-Process -FilePath $Cmd -ArgumentList $CmdArgs -PassThru -RedirectStandardOutput out.log -RedirectStandardError err.log
$ok = $false
try {
  for ($i = 0; $i -lt 30; $i++) { Start-Sleep -Seconds 1; try { $r = Invoke-WebRequest -UseBasicParsing http://localhost:8080/; break } catch {} }
  if (-not $r) { throw "page missing (alive: $(-not $p.HasExited))" }
  $fw = [IO.File]::ReadAllBytes("tests\fw\pager-main.bin")
  $u = Invoke-RestMethod -Method Post -Uri "http://localhost:8080/firmware?name=test.bin" -Body $fw -ContentType "application/octet-stream"
  Write-Host "upload: $($u | ConvertTo-Json -Compress)"
  Start-Sleep -Seconds 15
  Write-Host "process alive: $(-not $p.HasExited)"
  $s = Invoke-RestMethod http://localhost:8080/state
  Write-Host "cycles=$($s.cycles) speed=$($s.speed) on=$($s.on) error=$($s.error)"
  $ok = ($s.cycles -gt 0) -and (-not $s.error)
} catch { Write-Host "FAILED: $_" }
Write-Host "process exited: $($p.HasExited) code: $(if ($p.HasExited) { $p.ExitCode })"
Write-Host "--- stdout"; Get-Content out.log -ErrorAction SilentlyContinue
Write-Host "--- stderr"; Get-Content err.log -ErrorAction SilentlyContinue
Write-Host "--- crash log"; Get-Content uv-k5-emulator-crash.log -ErrorAction SilentlyContinue
if (-not $p.HasExited) { taskkill /PID $p.Id /T /F | Out-Null }
if (-not $ok) { throw "emulator did not run" }
