# scripts\tests\install-tasks.Tests.ps1 -- Pester 5.x smoke test for the
# packaged install-tasks.ps1 contract (Phase 8, Plan 02).
#
# Static-only assertions on the script's source text -- no real Task
# Scheduler manipulation. Catches regressions on the SCHED-01/02/05 contract
# (TaskPath, WakeToRun, -Force idempotency) and on the D-A2 named-param shape.
#
# Manual: invoke via Invoke-Pester from a Windows shell. Not run in CI
# (08-VALIDATION.md "Manual-Only Verifications").
#
# Run: Invoke-Pester scripts/tests/install-tasks.Tests.ps1 -Output Minimal

BeforeAll {
    $script:src = Get-Content "$PSScriptRoot\..\..\src\work_journal\resources\scripts\install-tasks.ps1" -Raw
}

Describe 'install-tasks.ps1 contract' {

    It 'declares the required named parameters (D-A2 named param shape)' {
        $script:src | Should -Match 'param\s*\('
        foreach ($p in @('TaskName','TriggerType','At','WrapperPath','WorkingDirectory','Description')) {
            $script:src | Should -Match "\`$$p"
        }
    }

    It 'uses Register-ScheduledTask -Force (SCHED-05 idempotency)' {
        $script:src | Should -Match 'Register-ScheduledTask'
        $script:src | Should -Match '-Force'
    }

    It 'sets -WakeToRun and -StartWhenAvailable (SCHED-02 wake-from-sleep)' {
        $script:src | Should -Match '-WakeToRun'
        $script:src | Should -Match '-StartWhenAvailable'
    }

    It 'uses -LogonType Interactive (SCHED-02 user-context contract)' {
        $script:src | Should -Match '-LogonType\s+Interactive'
    }

    It 'targets the \WorkJournal\ task path (SCHED-01 task-path contract)' {
        $script:src | Should -Match "\\WorkJournal\\"
    }
}
