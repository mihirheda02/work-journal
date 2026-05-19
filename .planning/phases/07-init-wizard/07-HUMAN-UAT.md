---
status: partial
phase: 07-init-wizard
source: [07-VERIFICATION.md]
started: 2026-05-19T12:00:00Z
updated: 2026-05-19T12:00:00Z
---

## Current Test

[awaiting human testing]

## Tests

### 1. Manual init -> doctor smoke on real laptop
expected: `work-journal init` from scratch walks wizard, writes config; `work-journal doctor` exits 0 with all checks green against real ADO + real OneDrive + real Copilot CLI
result: [pending]

### 2. Manual --reconfigure hit-enter byte-diff
expected: `work-journal init --reconfigure`, hit Enter on every prompt; resulting config.toml is byte-identical to the previous file (modulo whitespace normalization)
result: [pending]

### 3. Manual --reconfigure flip claude y->n inert preservation
expected: After flipping claude.enabled from true to false via real prompts, the written config contains `[claude] enabled = false` AND `sessions_path = '<prior path>'` (D-10 inert path preserved)
result: [pending]

## Summary

total: 3
passed: 0
issues: 0
pending: 3
skipped: 0
blocked: 0

## Gaps
