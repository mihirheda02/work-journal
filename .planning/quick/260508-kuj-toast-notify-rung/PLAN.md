---
type: quick
slug: toast-notify-rung
date: 2026-05-08
status: in-progress
---

# Quick Task: Add Windows toast notification rung

## Why

Phase 1's failure-notify ladder has Teams Notes-to-Self as rung 1 (active push to user). After the 2026-05-08 auth pivot to `az`, Teams is permanently unavailable (az's Graph token lacks `Chat.ReadWrite`). The next active surface — OneDrive `FAILURE-*.md` — is passive: the user only sees it if they go look at the folder. A multi-day silent failure would only surface via the weekly heartbeat task (Phase 5).

Add a Windows toast notification as a new rung between dead-Teams (rung 1) and OneDrive (rung 2) so a failed daily run produces an immediate, visible push notification on the user's machine — no extra auth, no external service.

## Approach decision

| Option | Pros | Cons | Verdict |
|---|---|---|---|
| PowerShell `New-BurntToastNotification` | One-line API | Requires `Install-Module BurntToast` (third-party PS Gallery dep, may need policy bypass) | **Reject** — extra runtime dep |
| Python `winsdk` / `windows-toasts` PyPI | Stays in-process | Adds a Python dep (~MB) just for failure rung; native COM bindings are heavy | **Reject** — disproportionate weight |
| **PowerShell native via `Windows.UI.Notifications` COM** | Zero deps; built into Win10/11; ~15 lines of inline PS | Slightly more code than BurntToast | **Choose** — verified loadable on the user's machine |

## Implementation

- **New module** `src/work_journal/notify/toast.py` — `notify_toast(error, run_id)` shells out to `powershell.exe -NoProfile -Command -` with the toast script piped via stdin. Title and body passed via environment variables (set on `subprocess.run(env=...)`) — never interpolated into the script string, no injection risk.
- AUMID (`AppUserModelID`) hardcoded to `Microsoft.Windows.Computer` — File Explorer's well-known AUMID. The toast appears in Action Center with the Computer icon. Acceptable cosmetic; avoids needing to register a project AUMID at install time.
- Body sanitized via existing `sanitize_for_notification` (token redaction, length cap).
- Subprocess timeout 10s (toast should be sub-second; 10s margin handles cold-start). Non-zero exit raises so the ladder cascades to the next rung (OneDrive `FAILURE-*.md`).
- **Ladder wiring** `src/work_journal/notify/ladder.py` — insert `("toast", lambda: toast(error, run_id))` between `teams` and `onedrive_failure_md`. Updates the rung count from 4 to 5 (toast becomes rung 2; OneDrive shifts to 3; Event Log to 4; local log to 5).
- **Tests** `tests/test_notify.py` — toast happy path (subprocess.run mocked, asserts the env vars were set with title/body), non-zero exit cascades, sanitization happens before egress. Update existing ladder cascade tests to expect the new 5-rung order.

## Verification

- `uv run pytest -q` — all green
- Real-machine smoke: invoke `notify_toast` directly via a one-liner and confirm a toast pops up in Action Center
- Optionally: deliberately break `bootstrap` (e.g., wrong ADO_ORG) and confirm the toast fires before the OneDrive FAILURE-*.md gets written

## Out of scope

- Custom AUMID with project icon (cosmetic; needs Start Menu shortcut + COM registration; defer)
- Click-to-open-failure-file action (Adaptive Toast XML; defer)
- Cross-platform parity (this is Windows-only by project charter)
