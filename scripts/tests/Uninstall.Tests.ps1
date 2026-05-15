# scripts\tests\Uninstall.Tests.ps1 -- Pester 5.x smoke test for uninstall.ps1.
#
# Static-only assertions on the script's source text. No real Task Scheduler
# manipulation. Catches future regressions if anyone adds a destructive
# Remove-Item or other forbidden operation to uninstall.ps1.
#
# Mitigates threat T-05-09 (Tampering): regression adds destructive
# Remove-Item against state.json / OneDrive / logs.
#
# Run: Invoke-Pester scripts/tests/Uninstall.Tests.ps1 -Output Minimal

Describe 'uninstall.ps1 safety contract (D-11/D-12)' {

    BeforeAll {
        $script:src = Get-Content "$PSScriptRoot\..\uninstall.ps1" -Raw
    }

    Context 'required behavior (D-11 bare task removal)' {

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
