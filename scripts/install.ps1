# scripts\install.ps1 -- One-command installer (DEPLOY-02 / DEPLOY-03).
#
# Implements the 11-step idempotent sequence from 05-RESEARCH.md Section 8:
#   1. venv check
#   2. work-journal CLI entrypoint check
#   3. PSGallery trust + NuGet provider bootstrap (RESEARCH Pitfall 2/3)
#   4. Install-Module BurntToast (D-10 hard dep)
#   5. doctor --json pre-check + corrected D-02 routing (RESEARCH Section 6)
#   6. dry-run smoke test (D-01)
#   7. resolve copilot.exe directory (D-03)
#   8. render run-daily.ps1 + run-heartbeat.ps1 from .template files
#   9. Register \WorkJournal\Daily scheduled task (DEPLOY-03)
#  10. Register \WorkJournal\Heartbeat scheduled task (D-09)
#  11. Post-install assertion -- exactly 2 tasks, correct UserId/LogonType
#
# D-02 corrected routing: `bootstrap` runs ONLY when token_cache fails because
# `notes_to_self_chat_id` is missing from state. If `az` is not logged in,
# install aborts with `az login` remediation -- bootstrap can't help there.
#
# Re-run safe: `Register-ScheduledTask -Force` and `Install-Module -Force` overwrite.

$ErrorActionPreference = 'Stop'

$repoRoot = (Resolve-Path "$PSScriptRoot\..").Path
$python = "$repoRoot\.venv\Scripts\python.exe"

Write-Host "Installing work-journal scheduled tasks under \WorkJournal\..."
Write-Host "Repo root: $repoRoot"
Write-Host ""

# ---------------------------------------------------------------------------
# STEP 1 -- venv check
# ---------------------------------------------------------------------------
if (-not (Test-Path "$repoRoot\.venv\Scripts\python.exe")) {
    throw "venv missing at $repoRoot\.venv. Run: python -m venv .venv; .\.venv\Scripts\Activate.ps1; pip install -e ."
}

# ---------------------------------------------------------------------------
# STEP 2 -- work-journal CLI entrypoint check
# ---------------------------------------------------------------------------
& $python -m work_journal --version | Out-Null
if ($LASTEXITCODE -ne 0) {
    throw "work-journal CLI not installed (run: pip install -e .)"
}

# ---------------------------------------------------------------------------
# STEP 3 -- PSGallery trust + NuGet provider (RESEARCH Pitfall 2/3)
# ---------------------------------------------------------------------------
Write-Host "Trusting PSGallery and ensuring NuGet provider..."
Set-PSRepository -Name PSGallery -InstallationPolicy Trusted

# Install-PackageProvider -Name NuGet only when missing. PowerShell 7+ often ships
# the provider pre-installed; corp networks may block the bootstrap source
# (oneget.azureedge.net). Re-installing when present errors with "No match was
# found for the specified search criteria" because PackageManagement reports
# nothing left to install. Skip when present and let Install-Module surface a
# clearer error if the provider is genuinely missing AND install fails.
if (-not (Get-PackageProvider -Name NuGet -ListAvailable -ErrorAction SilentlyContinue |
          Where-Object { $_.Version -ge [version]'2.8.5.201' })) {
    Install-PackageProvider -Name NuGet -MinimumVersion 2.8.5.201 -Force -Scope CurrentUser | Out-Null
} else {
    Write-Host "NuGet provider already present (skipping Install-PackageProvider)."
}

# ---------------------------------------------------------------------------
# STEP 4 -- BurntToast (D-10 hard dep for stale-heartbeat toast)
# ---------------------------------------------------------------------------
Write-Host "Installing BurntToast (CurrentUser scope)..."
Install-Module -Name BurntToast -Scope CurrentUser -Force -AcceptLicense

# ---------------------------------------------------------------------------
# STEP 5 -- doctor pre-check + corrected D-02 routing (RESEARCH Section 6)
# ---------------------------------------------------------------------------
function Invoke-DoctorJson {
    # Phase 1's structured logger writes 'cli.invoked' to stdout before the JSON
    # body. Strip any leading non-JSON lines and parse from the first '{' onward.
    $lines = & $python -m work_journal doctor --json 2>&1
    if ($LASTEXITCODE -ne 0 -and -not $lines) {
        throw "doctor invocation failed; cannot continue"
    }
    $startIdx = -1
    for ($i = 0; $i -lt $lines.Count; $i++) {
        if ($lines[$i] -match '^\s*\{') { $startIdx = $i; break }
    }
    if ($startIdx -lt 0) {
        throw "doctor produced no JSON output. Raw output:`n$($lines -join "`n")"
    }
    return ($lines[$startIdx..($lines.Count - 1)] -join "`n") | ConvertFrom-Json
}

Write-Host "Running doctor pre-check..."
$doctorJson = Invoke-DoctorJson

if (-not $doctorJson.healthy) {
    $failed = @($doctorJson.checks | Where-Object { $_.status -eq 'fail' })
    $tokenFail = $failed | Where-Object { $_.check -eq 'token_cache' } | Select-Object -First 1
    $nonTokenFails = @($failed | Where-Object { $_.check -ne 'token_cache' -and $_.check -ne 'last_run_age' })

    if ($nonTokenFails.Count -gt 0) {
        $detail = ($nonTokenFails | ConvertTo-Json -Compress)
        throw "doctor unhealthy: $detail"
    }

    if ($tokenFail) {
        if ($tokenFail.detail -match '(?i)az login required|AADSTS|not logged in') {
            throw "az is not logged in. Run: az login, then re-run install."
        }
        Write-Host "Token cache incomplete -- running bootstrap to cache Notes-to-Self chatId..."
        & $python -m work_journal bootstrap
        if ($LASTEXITCODE -ne 0) {
            throw "bootstrap failed; aborting install."
        }
        Write-Host "Re-running doctor after bootstrap..."
        $doctorJson = Invoke-DoctorJson
        if (-not $doctorJson.healthy) {
            $stillFailed = @($doctorJson.checks | Where-Object { $_.status -eq 'fail' -and $_.check -ne 'last_run_age' })
            $detail = ($stillFailed | ConvertTo-Json -Compress)
            throw "doctor still unhealthy after bootstrap: $detail"
        }
    }
}
Write-Host "Doctor: healthy"

# ---------------------------------------------------------------------------
# STEP 6 -- dry-run smoke test (D-01)
# ---------------------------------------------------------------------------
$today = Get-Date -Format 'yyyy-MM-dd'
Write-Host "Running dry-run smoke test for $today..."
& $python -m work_journal dry-run --date $today
if ($LASTEXITCODE -ne 0) {
    throw "dry-run smoke test failed for $today"
}

# ---------------------------------------------------------------------------
# STEP 7 -- resolve copilot.exe directory (D-03)
# ---------------------------------------------------------------------------
$copilotPath = (Get-Command copilot -ErrorAction Stop).Source
$copilotDir = Split-Path -Parent $copilotPath
Write-Host "Resolved copilot.exe directory: $copilotDir"

# ---------------------------------------------------------------------------
# STEP 8 -- render wrapper templates (literal substitution -- avoids regex pitfalls)
# ---------------------------------------------------------------------------
foreach ($name in @('run-daily', 'run-heartbeat')) {
    $tpl = "$repoRoot\scripts\$name.ps1.template"
    $out = "$repoRoot\scripts\$name.ps1"
    if (-not (Test-Path $tpl)) {
        throw "wrapper template missing: $tpl"
    }
    $body = (Get-Content $tpl -Raw).Replace('{{REPO_ROOT}}', $repoRoot).Replace('{{COPILOT_DIR}}', $copilotDir)
    $body | Set-Content -Path $out -Encoding UTF8
    Write-Host "Rendered: $out"
}

# ---------------------------------------------------------------------------
# STEP 9 + 10 -- register scheduled tasks (DEPLOY-03 settings; D-09 Thu trigger)
# ---------------------------------------------------------------------------
$settings = New-ScheduledTaskSettingsSet `
              -StartWhenAvailable `
              -WakeToRun `
              -AllowStartIfOnBatteries `
              -DontStopIfGoingOnBatteries `
              -ExecutionTimeLimit (New-TimeSpan -Minutes 30) `
              -MultipleInstances IgnoreNew `
              -Compatibility Win8

$principal = New-ScheduledTaskPrincipal `
               -UserId "$env:USERDOMAIN\$env:USERNAME" `
               -LogonType Interactive `
               -RunLevel Limited

# --- Daily task (DEPLOY-02) ---
$dailyWrapper = "$repoRoot\scripts\run-daily.ps1"
$dailyAction = New-ScheduledTaskAction `
                 -Execute "powershell.exe" `
                 -Argument "-NoProfile -ExecutionPolicy Bypass -File `"$dailyWrapper`"" `
                 -WorkingDirectory $repoRoot
$dailyTrigger = New-ScheduledTaskTrigger -Daily -At 5:30PM

if (Get-ScheduledTask -TaskPath '\WorkJournal\' -TaskName 'Daily' -ErrorAction SilentlyContinue) {
    Write-Host "Replacing existing task: \WorkJournal\Daily"
} else {
    Write-Host "Registering new task: \WorkJournal\Daily"
}
Register-ScheduledTask `
    -TaskPath '\WorkJournal\' `
    -TaskName 'Daily' `
    -Action $dailyAction `
    -Trigger $dailyTrigger `
    -Settings $settings `
    -Principal $principal `
    -Description 'work-journal daily run (5:30pm local) -- DEPLOY-02' `
    -Force | Out-Null

# --- Heartbeat task (D-09 Thursday) ---
$heartbeatWrapper = "$repoRoot\scripts\run-heartbeat.ps1"
$heartbeatAction = New-ScheduledTaskAction `
                     -Execute "powershell.exe" `
                     -Argument "-NoProfile -ExecutionPolicy Bypass -File `"$heartbeatWrapper`"" `
                     -WorkingDirectory $repoRoot
$heartbeatTrigger = New-ScheduledTaskTrigger -Weekly -DaysOfWeek Thursday -At 5:30PM

if (Get-ScheduledTask -TaskPath '\WorkJournal\' -TaskName 'Heartbeat' -ErrorAction SilentlyContinue) {
    Write-Host "Replacing existing task: \WorkJournal\Heartbeat"
} else {
    Write-Host "Registering new task: \WorkJournal\Heartbeat"
}
Register-ScheduledTask `
    -TaskPath '\WorkJournal\' `
    -TaskName 'Heartbeat' `
    -Action $heartbeatAction `
    -Trigger $heartbeatTrigger `
    -Settings $settings `
    -Principal $principal `
    -Description 'work-journal weekly heartbeat (Thursday 5:30pm) -- DEPLOY-02/NOTIF-03' `
    -Force | Out-Null

# ---------------------------------------------------------------------------
# STEP 11 -- post-install assertion
# ---------------------------------------------------------------------------
$registered = @(Get-ScheduledTask -TaskPath '\WorkJournal\')
if ($registered.Count -ne 2) {
    throw "Expected 2 tasks under \WorkJournal\, found $($registered.Count)"
}

foreach ($t in $registered) {
    $expectedDomainQualified = "$env:USERDOMAIN\$env:USERNAME"
    $expectedShort = $env:USERNAME
    $actualUser = $t.Principal.UserId
    # Task Scheduler stores DOMAIN\user but the .Principal.UserId getter
    # commonly returns just the SAM name (no domain prefix) after the SID
    # round-trip. Accept either form.
    if ($actualUser -ne $expectedDomainQualified -and $actualUser -ne $expectedShort) {
        throw "Task \WorkJournal\$($t.TaskName) UserId mismatch: expected '$expectedDomainQualified' or '$expectedShort', got '$actualUser'"
    }
    if ($t.Principal.LogonType -ne 'Interactive') {
        throw "Task \WorkJournal\$($t.TaskName) LogonType mismatch: expected 'Interactive', got '$($t.Principal.LogonType)'"
    }
}

Write-Host ""
Write-Host "Install complete. Tasks registered:"
foreach ($name in @('Daily', 'Heartbeat')) {
    $info = Get-ScheduledTaskInfo -TaskPath '\WorkJournal\' -TaskName $name
    Write-Host ("  \WorkJournal\{0,-10} NextRunTime: {1}" -f $name, $info.NextRunTime)
}
