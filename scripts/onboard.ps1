# scripts\onboard.ps1 -- teammate onboarding orchestrator
#
# Invocation contract: from a directory containing this script + the work_journal-*.whl
# release asset (D-04 same-directory single-wheel glob). Bails on first step failure with
# a named remediation (D-05).
#
# Exit code: 0 on success; step number (1-7) on failure.

[Diagnostics.CodeAnalysis.SuppressMessageAttribute('PSAvoidUsingWriteHost', '',
    Justification = 'User-facing onboarding console output; teammates run interactively.')]
param()

$ErrorActionPreference = 'Stop'
$script:TotalSteps = 7

function Write-Step {
    param([int]$n, [string]$name)
    Write-Host ''
    Write-Host "==> Step $n/$($script:TotalSteps): $name" -ForegroundColor Cyan
}

function Write-StepOk {
    param([int]$n)
    Write-Host "✓ Step $n done" -ForegroundColor Green
}

function Write-StepFail {
    param([int]$n, [string]$msg)
    Write-Host "✗ Step $n failed: $msg" -ForegroundColor Red
    exit $n
}

# Step 1: pipx install (D-04 same-directory single-wheel glob)
Write-Step 1 'pipx install'
try {
    if (-not (Get-Command pipx -ErrorAction SilentlyContinue)) {
        Write-StepFail 1 'pipx not on PATH. Install: python -m pip install --user pipx; then python -m pipx ensurepath'
    }
    $wheels = @(Get-ChildItem -Path $PSScriptRoot -Filter 'work_journal-*.whl')
    if ($wheels.Count -eq 0) {
        Write-StepFail 1 "No work_journal-*.whl found beside onboard.ps1. Download with: gh release download --repo mihirheda/work-journal --pattern '*.whl' --pattern 'onboard.ps1'"
    }
    if ($wheels.Count -gt 1) {
        Write-StepFail 1 "Multiple wheels found in $PSScriptRoot. Keep only one and retry."
    }
    & pipx install --force $wheels[0].FullName
    if ($LASTEXITCODE -ne 0) { Write-StepFail 1 "pipx install exited $LASTEXITCODE" }

    # pipx writes shims into a per-user dir that may not be on the parent
    # shell's PATH yet. Run ensurepath (persists for future shells) AND
    # prepend the bin dir to the current session so subsequent steps can
    # resolve `work-journal`. Without this, fresh-machine teammates hit
    # CommandNotFoundException at step 4 (work-journal init). (CR-01)
    & pipx ensurepath 2>$null
    $pipxBin = (& pipx environment --value PIPX_BIN_DIR 2>$null)
    if ($pipxBin -and (Test-Path $pipxBin)) {
        if (-not ($env:Path -split ';' | Where-Object { $_ -eq $pipxBin })) {
            $env:Path = "$pipxBin;$env:Path"
        }
    }
    if (-not (Get-Command work-journal -ErrorAction SilentlyContinue)) {
        Write-StepFail 1 "work-journal shim not found after pipx install. Open a new PowerShell and re-run .\onboard.ps1, or run: pipx ensurepath; then restart PowerShell."
    }
} catch { Write-StepFail 1 $_.Exception.Message }
Write-StepOk 1

# Step 2: az login (verify with az account show)
Write-Step 2 'Azure CLI sign-in'
try {
    if (-not (Get-Command az -ErrorAction SilentlyContinue)) {
        Write-StepFail 2 'Azure CLI not installed. winget install Microsoft.AzureCLI'
    }
    & az account show *> $null
    if ($LASTEXITCODE -ne 0) {
        Write-Host '  az not signed in — launching az login...' -ForegroundColor Yellow
        & az login
        if ($LASTEXITCODE -ne 0) { Write-StepFail 2 'az login failed. Run manually: az login' }
    }
} catch { Write-StepFail 2 $_.Exception.Message }
Write-StepOk 2

# Step 3: GitHub Copilot CLI presence
# WR-02: presence check lives OUTSIDE try/catch -- Get-Command with
# -ErrorAction SilentlyContinue returns $null (does NOT throw), so the
# only way the catch arm fires is on an unrelated exception (e.g.,
# PipelineStopped), which would overwrite the named "winget install
# GitHub.cli" remediation with a generic message. Match step 1's pattern.
Write-Step 3 'GitHub Copilot CLI presence check'
if (-not (Get-Command copilot -ErrorAction SilentlyContinue)) {
    Write-StepFail 3 'copilot.exe not on PATH. Install: winget install GitHub.cli; then gh extension install github/gh-copilot'
}
Write-StepOk 3

# Step 4: work-journal init (interactive wizard)
Write-Step 4 'work-journal init'
try {
    & work-journal init
    if ($LASTEXITCODE -ne 0) { Write-StepFail 4 'init wizard reported failure (see output above)' }
} catch { Write-StepFail 4 $_.Exception.Message }
Write-StepOk 4

# Step 5: work-journal doctor
Write-Step 5 'work-journal doctor'
try {
    & work-journal doctor
    if ($LASTEXITCODE -ne 0) { Write-StepFail 5 'doctor found issues (per-check remediation already printed above)' }
} catch { Write-StepFail 5 $_.Exception.Message }
Write-StepOk 5

# Step 6: BurntToast (PSGallery — corp-blocked named remediation per D-05)
Write-Step 6 'Install-Module BurntToast'
try {
    Install-Module BurntToast -Scope CurrentUser -Force -AcceptLicense -ErrorAction Stop
} catch {
    Write-StepFail 6 'PSGallery blocked by corp policy. Install BurntToast manually from a personal machine and copy %USERPROFILE%\Documents\PowerShell\Modules\BurntToast\ to this machine, or skip — toast is optional, the rest of the notify ladder still works.'
}
Write-StepOk 6

# Step 7: work-journal install-schedule (Phase 8 subcommand)
Write-Step 7 'work-journal install-schedule'
try {
    & work-journal install-schedule
    if ($LASTEXITCODE -ne 0) { Write-StepFail 7 'install-schedule failed (see output above; doctor + reconfigure may help)' }
} catch { Write-StepFail 7 $_.Exception.Message }
Write-StepOk 7

# Final summary (D-05 preferred)
Write-Host ''
Write-Host '==> Onboarding complete.' -ForegroundColor Green
Write-Host '    Tasks registered under \WorkJournal\ in Task Scheduler.'
Write-Host "    Verify with: Get-ScheduledTask -TaskPath '\WorkJournal\'"
try {
    $daily = Get-ScheduledTask -TaskPath '\WorkJournal\' -TaskName 'Daily' -ErrorAction Stop
    $start = [datetime]$daily.Triggers[0].StartBoundary
    Write-Host "    Next daily run at $($start.ToString('HH:mm'))."
} catch {
    Write-Verbose "Could not derive next daily run time: $($_.Exception.Message)"
}
