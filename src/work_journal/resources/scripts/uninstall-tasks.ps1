# uninstall-tasks.ps1 -- Idempotent removal of the two \WorkJournal\ tasks.
#
# Phase 8 D-A4: per-task Get-ScheduledTask -ErrorAction SilentlyContinue,
# then conditional Unregister-ScheduledTask. Safe-when-absent: prints
# "nothing to remove" and exits 0 when both tasks are gone (SCHED-04).
#
# DOES NOT touch (D-D4 + Pitfall — uninstall is minimalist, never threatens
# the journal):
#   - state.json (%LOCALAPPDATA%\work-journal\state.json)
#   - DPAPI token cache
#   - %LOCALAPPDATA%\work-journal\logs\
#   - %LOCALAPPDATA%\work-journal\scripts\run-*.ps1 (rendered wrappers)
#   - <OneDrive>\work-journal\ (the journal IS the value of the system)
#   - BurntToast PowerShell module
#
# ErrorActionPreference = 'Continue' (NOT Stop): the per-task
# SilentlyContinue branches must not escalate to terminating errors.

$ErrorActionPreference = 'Continue'
$removed = 0
foreach ($name in @('Daily', 'Heartbeat')) {
    $existing = Get-ScheduledTask -TaskPath '\WorkJournal\' -TaskName $name -ErrorAction SilentlyContinue
    if ($existing) {
        Unregister-ScheduledTask -TaskPath '\WorkJournal\' -TaskName $name -Confirm:$false
        Write-Output "  removed \WorkJournal\$name"
        $removed++
    }
}
if ($removed -eq 0) {
    Write-Output "nothing to remove"
    exit 0
}

# Best-effort folder cleanup via Schedule.Service COM API. The ScheduledTasks
# PowerShell module has no Remove-ScheduledTaskFolder cmdlet, so we drop down
# to COM. Failure here is non-fatal — the tasks are gone, which is what
# matters; an empty \WorkJournal\ folder is harmless if left behind.
try {
    $remaining = Get-ScheduledTask -TaskPath '\WorkJournal\' -ErrorAction SilentlyContinue
    if ($null -eq $remaining -or $remaining.Count -eq 0) {
        $svc = New-Object -ComObject 'Schedule.Service'
        $svc.Connect()
        $root = $svc.GetFolder('\')
        $root.DeleteFolder('WorkJournal', 0)
    }
} catch {
    # folder cleanup is best-effort; tasks are gone
}
