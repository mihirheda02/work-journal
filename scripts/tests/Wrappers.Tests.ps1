# scripts\tests\Wrappers.Tests.ps1 -- Pester 5.x smoke test for wrapper template structure.
#
# Smoke-only by design (per 05-VALIDATION.md): single-user tool, asserts the structural
# contract from 05-RESEARCH.md Section 9 + 05-PATTERNS.md. No real subprocess execution.
#
# Run: Invoke-Pester scripts/tests/Wrappers.Tests.ps1 -Output Minimal

BeforeAll {
    $script:daily = Get-Content "$PSScriptRoot\..\run-daily.ps1.template" -Raw
    $script:hb    = Get-Content "$PSScriptRoot\..\run-heartbeat.ps1.template" -Raw
}

Describe 'run-daily.ps1.template' {
    It 'contains the {{REPO_ROOT}} placeholder' {
        $script:daily | Should -Match '\{\{REPO_ROOT\}\}'
    }

    It 'contains the {{COPILOT_DIR}} placeholder' {
        $script:daily | Should -Match '\{\{COPILOT_DIR\}\}'
    }

    It 'invokes python -m work_journal run (NOT work-journal.exe)' {
        $script:daily | Should -Match '-m work_journal run'
        $script:daily | Should -Not -Match 'work-journal\.exe'
    }

    It 'sets ErrorActionPreference = Stop (fail loud on broken venv)' {
        $script:daily | Should -Match "\`$ErrorActionPreference = 'Stop'"
    }

    It 'prepends $copilotDir to $env:PATH (D-03 stripped-PATH mitigation)' {
        $script:daily | Should -Match '\$env:PATH = "\$copilotDir;\$env:PATH"'
    }

    It 'exits with the captured $rc (NOT exit 0)' {
        $script:daily | Should -Match 'exit \$rc'
        $script:daily | Should -Not -Match '(?m)^\s*exit 0\s*$'
    }

    It 'does NOT enable Start-Transcript on a non-comment line' {
        $lines = $script:daily -split "`r?`n"
        $enabled = $lines | Where-Object { $_ -match '^\s*Start-Transcript\b' }
        $enabled | Should -BeNullOrEmpty
    }
}

Describe 'run-heartbeat.ps1.template' {
    It 'contains the {{REPO_ROOT}} placeholder' {
        $script:hb | Should -Match '\{\{REPO_ROOT\}\}'
    }

    It 'contains the {{COPILOT_DIR}} placeholder' {
        $script:hb | Should -Match '\{\{COPILOT_DIR\}\}'
    }

    It 'invokes python -m work_journal heartbeat' {
        $script:hb | Should -Match '-m work_journal heartbeat'
    }

    It 'sets ErrorActionPreference = Stop' {
        $script:hb | Should -Match "\`$ErrorActionPreference = 'Stop'"
    }

    It 'prepends $copilotDir to $env:PATH (D-03)' {
        $script:hb | Should -Match '\$env:PATH = "\$copilotDir;\$env:PATH"'
    }

    It 'branches on $rc -eq 3 (EXIT_HEARTBEAT_STALE contract)' {
        $script:hb | Should -Match '\$rc -eq 3'
    }

    It 'imports BurntToast inside try/catch (additive, not load-bearing)' {
        $script:hb | Should -Match 'Import-Module BurntToast'
    }

    It 'fires New-BurntToastNotification on stale (D-08)' {
        $script:hb | Should -Match 'New-BurntToastNotification'
    }

    It 'reads last_successful_run_utc from state.json for toast text' {
        $script:hb | Should -Match 'last_successful_run_utc'
        $script:hb | Should -Match 'state\.json'
    }

    It 're-exits the captured $rc so Task Scheduler surfaces 0x3' {
        $script:hb | Should -Match 'exit \$rc'
        $script:hb | Should -Not -Match '(?m)^\s*exit 0\s*$'
    }

    It 'does NOT enable Start-Transcript on a non-comment line' {
        $lines = $script:hb -split "`r?`n"
        $enabled = $lines | Where-Object { $_ -match '^\s*Start-Transcript\b' }
        $enabled | Should -BeNullOrEmpty
    }
}
