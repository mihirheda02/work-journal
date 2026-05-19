# scripts\tests\Uninstall.Tests.ps1 -- Pester 5.x smoke test for the packaged
# uninstall-tasks.ps1 (Phase 8, Plan 02).
#
# Phase 8 retarget: the v1 scripts/uninstall.ps1 was deleted in Plan 04
# (D-D4); the safety contract now lives in
# src/work_journal/resources/scripts/uninstall-tasks.ps1, invoked by
# `work-journal uninstall-schedule` via subprocess. The same safety
# regression guards from v1 (D-11/D-12) still apply.
#
# Static-only assertions on the script's source text. No real Task Scheduler
# manipulation. Catches future regressions if anyone adds a destructive
# Remove-Item or other forbidden operation.
#
# Mitigates threat T-05-09 (Tampering): regression adds destructive
# Remove-Item against state.json / OneDrive / logs.
#
# Manual-only: invoke via Invoke-Pester from a Windows shell. Not run in CI.
#
# Run: Invoke-Pester scripts/tests/Uninstall.Tests.ps1 -Output Minimal

Describe 'uninstall-tasks.ps1 safety contract (D-11/D-12 carry-forward)' {

    BeforeAll {
        $script:src = Get-Content "$PSScriptRoot\..\..\src\work_journal\resources\scripts\uninstall-tasks.ps1" -Raw
    }

    Context 'required behavior (D-A4 bare task removal)' {

        It 'invokes Unregister-ScheduledTask' {
            $script:src | Should -Match 'Unregister-ScheduledTask'
        }

        It 'targets the Daily task' {
            $script:src | Should -Match 'Daily'
        }

        It 'targets the Heartbeat task' {
            $script:src | Should -Match 'Heartbeat'
        }

        It "sets `$ErrorActionPreference = 'Continue' (best-effort, NOT Stop)" {
            $script:src | Should -Match "ErrorActionPreference\s*=\s*'Continue'"
        }

        It 'references the \WorkJournal\ task path' {
            $script:src | Should -Match '\\WorkJournal\\'
        }

        It 'prints ''nothing to remove'' when both tasks are absent (SCHED-04)' {
            $script:src | Should -Match 'nothing to remove'
        }
    }

    Context 'forbidden destructive operations (D-11/D-12 must NOT touch)' {

        It 'does NOT call Uninstall-Module (BurntToast must remain installed -- D-12)' {
            $script:src | Should -Not -Match 'Uninstall-Module'
        }

        It 'does NOT remove state.json' {
            $script:src | Should -Not -Match 'Remove-Item.*state\.json'
        }

        It 'does NOT remove OneDrive content (the journal IS the value -- D-11)' {
            $script:src | Should -Not -Match 'Remove-Item.*OneDrive'
        }

        It 'does NOT remove the work-journal logs folder' {
            $script:src | Should -Not -Match 'Remove-Item.*work-journal.logs'
        }

        It 'does NOT call az logout (token cache stays -- D-11)' {
            $script:src | Should -Not -Match 'az logout'
        }
    }
}
