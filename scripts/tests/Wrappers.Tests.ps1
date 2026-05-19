# scripts\tests\Wrappers.Tests.ps1 -- Pester 5.x smoke test for wrapper template structure.
#
# Smoke-only by design (per 05-VALIDATION.md / 08-VALIDATION.md): single-user tool,
# asserts the structural contract from 05-RESEARCH.md Section 9 + 05-PATTERNS.md +
# Phase 8 D-B3 (token rewrite). No real subprocess execution. Manual-only;
# not run in CI.
#
# Phase 8 D-B3 rewrite: invocation form is now
#   & '{{WORK_JOURNAL_EXE}}' run|heartbeat
# (no `python -m work_journal`, no `$repoRoot`). Templates live in the packaged
# `src/work_journal/resources/scripts/` folder; the in-repo `scripts/` rendered
# outputs were deleted (Phase 8 renders to %LOCALAPPDATA%, not the repo).
#
# Run: Invoke-Pester scripts/tests/Wrappers.Tests.ps1 -Output Minimal

BeforeAll {
    $script:templateRoot = "$PSScriptRoot\..\..\src\work_journal\resources\scripts"
    $script:daily = Get-Content "$script:templateRoot\run-daily.ps1.template" -Raw
    $script:hb    = Get-Content "$script:templateRoot\run-heartbeat.ps1.template" -Raw
}

Describe 'run-daily.ps1.template' {
    It 'contains the {{WORK_JOURNAL_EXE}} placeholder (D-B3 token)' {
        $script:daily | Should -Match '\{\{WORK_JOURNAL_EXE\}\}'
    }

    It 'contains the {{COPILOT_DIR}} placeholder' {
        $script:daily | Should -Match '\{\{COPILOT_DIR\}\}'
    }

    It 'does NOT contain the legacy {{REPO_ROOT}} placeholder (D-B3 regression guard)' {
        $script:daily | Should -Not -Match '\{\{REPO_ROOT\}\}'
    }

    It 'invokes & ''{{WORK_JOURNAL_EXE}}'' run (NOT python -m work_journal)' {
        $script:daily | Should -Match "&\s*'\{\{WORK_JOURNAL_EXE\}\}'\s+run"
        $script:daily | Should -Not -Match '-m\s+work_journal'
    }

    It 'sets ErrorActionPreference = Stop (fail loud on broken invocation)' {
        $script:daily | Should -Match "\`$ErrorActionPreference = 'Stop'"
    }

    It 'prepends the Copilot dir to $env:PATH (D-03 stripped-PATH mitigation)' {
        $script:daily | Should -Match "\`$env:PATH = '\{\{COPILOT_DIR\}\};'\s*\+\s*\`$env:PATH"
    }

    It 'exits with the captured exit code (NOT exit 0)' {
        $script:daily | Should -Match 'exit \$LASTEXITCODE'
        $script:daily | Should -Not -Match '(?m)^\s*exit 0\s*$'
    }

    It 'does NOT enable Start-Transcript on a non-comment line' {
        $lines = $script:daily -split "`r?`n"
        $enabled = $lines | Where-Object { $_ -match '^\s*Start-Transcript\b' }
        $enabled | Should -BeNullOrEmpty
    }
}

Describe 'run-heartbeat.ps1.template' {
    It 'contains the {{WORK_JOURNAL_EXE}} placeholder (D-B3 token)' {
        $script:hb | Should -Match '\{\{WORK_JOURNAL_EXE\}\}'
    }

    It 'contains the {{COPILOT_DIR}} placeholder' {
        $script:hb | Should -Match '\{\{COPILOT_DIR\}\}'
    }

    It 'does NOT contain the legacy {{REPO_ROOT}} placeholder (D-B3 regression guard)' {
        $script:hb | Should -Not -Match '\{\{REPO_ROOT\}\}'
    }

    It 'invokes & ''{{WORK_JOURNAL_EXE}}'' heartbeat (NOT python -m work_journal)' {
        $script:hb | Should -Match "&\s*'\{\{WORK_JOURNAL_EXE\}\}'\s+heartbeat"
        $script:hb | Should -Not -Match '-m\s+work_journal'
    }

    It 'sets ErrorActionPreference = Stop' {
        $script:hb | Should -Match "\`$ErrorActionPreference = 'Stop'"
    }

    It 'prepends the Copilot dir to $env:PATH (D-03)' {
        $script:hb | Should -Match "\`$env:PATH = '\{\{COPILOT_DIR\}\};'\s*\+\s*\`$env:PATH"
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
