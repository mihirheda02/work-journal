# scripts\uninstall.ps1 -- bare task removal per D-11.
#
# Removes the two scheduled tasks under \WorkJournal\ (Daily + Heartbeat).
# Idempotent: re-running when tasks are already gone is a no-op and exits 0.
#
# DOES NOT touch:
#   - state.json (%LOCALAPPDATA%\work-journal\state.json)
#   - DPAPI token cache
#   - %LOCALAPPDATA%\work-journal\logs\
#   - <OneDrive>\work-journal\ (the journal IS the value of the system)
#   - BurntToast PowerShell module (D-12 — leave installed)
#
# The journal must survive uninstall so reinstall preserves continuity.
# Manual cleanup steps for state/logs/journal are documented in README.

$ErrorActionPreference = 'Continue'  # uninstall is no-op-on-already-gone (D-11)

foreach ($name in @('Daily', 'Heartbeat')) {
    $existing = Get-ScheduledTask -TaskPath '\WorkJournal\' -TaskName $name -ErrorAction SilentlyContinue
    if ($existing) {
        Unregister-ScheduledTask -TaskPath '\WorkJournal\' -TaskName $name -Confirm:$false
        Write-Host "Removed: \WorkJournal\$name"
    } else {
        Write-Host "Already gone: \WorkJournal\$name"
    }
}

# Folder cleanup: per RESEARCH Pitfall 9, leave the empty \WorkJournal\ folder behind
# (removal via PowerShell is fragile; harmless to leave). README documents.

Write-Host ""
Write-Host "Uninstall complete. State, token cache, logs, OneDrive journal, and BurntToast UNTOUCHED (D-11/D-12)."
Write-Host "Manual cleanup steps documented in README -- this is your journal, back up first."
