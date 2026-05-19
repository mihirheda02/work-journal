# assert-tasks.ps1 -- Post-install assertion for the two \WorkJournal\ tasks.
#
# Phase 8 D-D3: invoked once by work_journal.cli.install_schedule after both
# install-tasks.ps1 invocations have completed. Mirrors v1 scripts/install.ps1
# lines 220-246 verbatim.
#
# Accepts BOTH "$env:USERDOMAIN\$env:USERNAME" AND $env:USERNAME as valid
# Principal.UserId — Task Scheduler sometimes returns the SAM short name
# after a SID round-trip (Pitfall 3 from 08-RESEARCH).

$ErrorActionPreference = 'Stop'
$registered = @(Get-ScheduledTask -TaskPath '\WorkJournal\')
if ($registered.Count -ne 2) {
    throw "Expected 2 tasks under \WorkJournal\, found $($registered.Count)"
}
foreach ($t in $registered) {
    $expectedDomainQualified = "$env:USERDOMAIN\$env:USERNAME"
    $expectedShort = $env:USERNAME
    $actualUser = $t.Principal.UserId
    if ($actualUser -ne $expectedDomainQualified -and $actualUser -ne $expectedShort) {
        throw "Task \WorkJournal\$($t.TaskName) UserId mismatch: expected '$expectedDomainQualified' or '$expectedShort', got '$actualUser'"
    }
    if ($t.Principal.LogonType -ne 'Interactive') {
        throw "Task \WorkJournal\$($t.TaskName) LogonType mismatch: expected 'Interactive', got '$($t.Principal.LogonType)'"
    }
}

Write-Output "Tasks registered:"
foreach ($name in @('Daily', 'Heartbeat')) {
    $info = Get-ScheduledTaskInfo -TaskPath '\WorkJournal\' -TaskName $name
    Write-Output ("  \WorkJournal\{0,-10} NextRunTime: {1}" -f $name, $info.NextRunTime)
}
