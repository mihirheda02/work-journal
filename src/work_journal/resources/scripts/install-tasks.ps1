# install-tasks.ps1 -- Parameterized PS installer for one \WorkJournal\ task.
#
# Phase 8 D-A1/D-A2/D-A3: invoked once per task (Daily, Heartbeat) by
# work_journal.cli.install_schedule via subprocess.run(powershell.exe -File ...).
# Carries forward the v1 scripts/install.ps1 cmdlet incantation verbatim
# (lines 158-216), parameterized for Daily vs Heartbeat reuse.
#
# Idempotency: Register-ScheduledTask -Force does an in-place replace; same
# task path + same task name = guaranteed atomic update (SCHED-05).
#
# Post-install assertion (count==2, UserId, LogonType) is intentionally NOT
# here — it cannot succeed mid-pipeline when only one task is registered.
# It lives in assert-tasks.ps1, invoked once by Python after both tasks land.

param(
    [Parameter(Mandatory)][string]$TaskName,
    [Parameter(Mandatory)][ValidateSet('Daily','Weekly')][string]$TriggerType,
    [string]$DayOfWeek = 'Thursday',
    [Parameter(Mandatory)][string]$At,
    [Parameter(Mandatory)][string]$WrapperPath,
    [Parameter(Mandatory)][string]$WorkingDirectory,
    [Parameter(Mandatory)][string]$Description
)
$ErrorActionPreference = 'Stop'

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

$action = New-ScheduledTaskAction `
            -Execute "powershell.exe" `
            -Argument "-NoProfile -ExecutionPolicy Bypass -File `"$WrapperPath`"" `
            -WorkingDirectory $WorkingDirectory

if ($TriggerType -eq 'Daily') {
    $trigger = New-ScheduledTaskTrigger -Daily -At $At
} else {
    $trigger = New-ScheduledTaskTrigger -Weekly -DaysOfWeek $DayOfWeek -At $At
}

Register-ScheduledTask `
    -TaskPath '\WorkJournal\' `
    -TaskName $TaskName `
    -Action $action `
    -Trigger $trigger `
    -Settings $settings `
    -Principal $principal `
    -Description $Description `
    -Force | Out-Null
