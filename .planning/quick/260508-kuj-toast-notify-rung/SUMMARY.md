---
quick_id: 260508-kuj-toast-notify-rung
slug: toast-notify-rung
type: quick
status: complete
date: 2026-05-08
---

# SUMMARY: Windows toast notification rung

## Why

After the 2026-05-08 auth pivot, Teams Notes-to-Self (rung 1) became permanently unavailable under `az` auth (no `Chat.ReadWrite`). The next surface — OneDrive `FAILURE-*.md` — is passive. A multi-day silent failure would only surface via the weekly heartbeat task (Phase 5). Adding a Windows toast as a new rung restores an active push without any extra auth or external service.

## Approach

PowerShell native via `Windows.UI.Notifications` COM (zero deps; built into Win10/11). Verified loadable on user's machine before implementing. Title and body pass via subprocess env vars — never interpolated into the script — so user-controlled error text cannot inject PowerShell.

## Changes

| File | Change |
|---|---|
| `src/work_journal/notify/toast.py` | **new** — `notify_toast(error, run_id)` shells out to `powershell.exe -NoProfile -NonInteractive -Command -` with inline script piped via stdin; uses `[Windows.UI.Notifications.ToastNotificationManager,...,ContentType=WindowsRuntime]` to render a `ToastText02`-template toast. AUMID `Microsoft.Windows.Computer` (File Explorer's well-known ID, accepted without registration). 10s subprocess timeout. Body sanitized via existing `_sanitize.sanitize_for_notification` (token redaction) and capped at 200 chars before egress. Non-zero exit raises `RuntimeError` so the ladder cascades. |
| `src/work_journal/notify/ladder.py` | Inserted toast rung between teams (rung 1) and onedrive_failure_md. Added `toast_fn` injectable kwarg (defaults to `notify_toast`). Updated docstring from "Four-rung" → "Five-rung". |
| `tests/test_notify.py` | Reworked existing cascade tests for 5-rung order: `test_rung_cascade_on_failure` (teams down → toast wins), new `test_cascade_skips_dead_teams_and_toast_to_onedrive` (1+2 down → 3 wins), `test_full_cascade_to_local_log` and `test_final_rung_never_raises` updated to inject `toast_fn`. Added 4 new toast unit tests: env-var-not-script-interpolation contract, non-zero-exit cascade, token sanitization, body truncation. |

## Verification

- `uv run pytest -q` → **97 passed** (up from 92; net +5 tests)
- Real-machine smoke: `notify_toast(RuntimeError('smoke test...'), run_id='smoke-001')` → user confirmed toast appeared in Windows notification

## Out of scope (deferred)

- Custom AUMID with project icon (cosmetic; needs Start Menu shortcut + COM registration)
- Click-to-open-FAILURE-*.md action (Adaptive Toast XML)
- Cross-platform parity (Windows-only by project charter)

## Implications for the ladder

5 rungs now: Teams → **Toast** → OneDrive `FAILURE-*.md` → Event Log → local log. Today's effective behavior under `az` auth: rung 1 always raises `ChatScopeMissing`, rung 2 (toast) is the de-facto active push to user, rung 3 is the durable record on disk. If Phase 2 picks a Graph-data auth source that includes `Chat.ReadWrite`, rung 1 starts working again with no further code changes (the cascade short-circuits at the first success).
