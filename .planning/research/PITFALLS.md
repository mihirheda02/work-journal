# Pitfalls Research

**Domain:** Personal Windows automation — M365/Graph + ADO data ingestion + LLM summarization to OneDrive markdown
**Researched:** 2026-05-07
**Confidence:** HIGH (most items grounded in official Microsoft docs and well-known Windows/OneDrive behaviors; LLM/UX items grounded in commonly observed patterns)

## Critical Pitfalls

### Pitfall 1: MSAL refresh-token expiry / Conditional Access revocation during long PTO

**Severity:** Critical

**What goes wrong:**
After 2–3 weeks away (vacation, sabbatical, on-call rotation off the laptop), the next scheduled run silently fails to acquire a token. MSAL's refresh token has expired or — more often at Microsoft — Conditional Access policy has revoked the session (password rotation, device compliance check, MFA re-prompt, risky-sign-in detection). The job runs, fails to authenticate, and either crashes or — worse — succeeds at running but writes an empty/short journal day.

**Why it happens:**
- MSAL public-client refresh tokens have a 90-day inactivity window, but CA can revoke far earlier
- Device-code flow requires interactive re-auth and Task Scheduler runs are non-interactive
- The script has no way to surface "I need you to re-authenticate" without a UI

**How to avoid:**
- On token-acquisition failure, do NOT proceed with empty data — explicitly classify as auth failure
- Send the failure-notification Teams "Notes to Self" message via a *different* code path that re-acquires interactively only when run from a console (detect `sys.stdin.isatty()`)
- Log the precise MSAL error class (`InteractionRequired`, `invalid_grant`, AADSTS code) so the user knows whether to re-run interactively or just unlock the laptop
- Provide a one-command "re-auth" entrypoint (e.g., `python -m work_journal auth`) the user runs after PTO

**Warning signs:**
- AADSTS50173, AADSTS50076, AADSTS70008, AADSTS700082 in logs
- Multiple consecutive Teams-notification failures
- `MsalUiRequiredException` / `InteractionRequired` errors
- Last successful run > 14 days ago

**Phase to address:**
Phase: Auth (MSAL) — must be designed in from day one; retrofitting auth-failure handling is painful

---

### Pitfall 2: Microsoft Graph throttling and pagination footguns

**Severity:** High

**What goes wrong:**
The script hits 429 Too Many Requests during a busy 7-day catch-up backfill, or it silently truncates results because it only read the first page of a paged response. Result: missing emails, missing Teams messages, missing calendar items — and a journal that *looks* complete but isn't.

**Why it happens:**
- Graph enforces per-app, per-tenant, per-resource throttling thresholds that Microsoft does not publicly publish in full
- `@odata.nextLink` is easy to forget, especially for endpoints that return ≤999 items by default
- `Retry-After` header is text seconds, not always the obvious format developers expect
- A 7-day backfill can fan out to hundreds of requests across messages/events/chats

**How to avoid:**
- Always loop on `@odata.nextLink` until absent — never trust a single response page
- Honor `Retry-After` with exponential backoff and full jitter; cap retries (e.g., 5)
- Use `$top=999` (max for messages/events) to minimize round-trips
- Use `$select` aggressively to reduce payload and ease throttling weight
- Issue requests sequentially during catch-up, not in parallel — a single user's data is small enough
- Use `ConsistencyLevel: eventual` + `$count=true` when filtering messages, per Graph guidance

**Warning signs:**
- 429 responses in logs
- Daily entry suspiciously short for a known-busy day
- `@odata.nextLink` present in last response but loop exited
- HTTP 503/504 spikes during backfill

**Phase to address:**
Phase: Graph ingestion — implement pagination + retry as a shared HTTP wrapper, not per-endpoint

---

### Pitfall 3: Graph delta tokens vs `receivedDateTime` filters — stale delta gotcha

**Severity:** High

**What goes wrong:**
Developer reaches for delta queries (`/me/messages/delta`) thinking they're cleaner than time-window filters, but a 7-day catch-up after a long absence either (a) has a stale delta token that's been invalidated or (b) returns "everything since forever" because no prior delta token existed. The window is wrong, content is duplicated or missed.

**Why it happens:**
- Delta tokens expire (typically ~30 days for mail) and become `410 Gone` / `syncStateNotFound`
- Delta semantics are "what changed" not "what happened in window X" — a `receivedDateTime` filter is a better fit for "today's window"
- Mixing delta state + window filtering double-counts messages

**How to avoid:**
- Use `receivedDateTime ge {start} and receivedDateTime lt {end}` filters keyed off the catch-up window state file — not delta queries
- Persist `last_successful_run_utc` as an ISO-8601 UTC string, partition into per-calendar-day windows for scoring/journaling
- If delta is used at all, treat `410 Gone` as "drop token, fall back to window query"

**Warning signs:**
- 410 responses on delta endpoints
- Duplicate journal lines for the same email
- Empty journal on a day you know had email activity

**Phase to address:**
Phase: Graph ingestion — choose window-filter approach explicitly in design doc; never silently mix

---

### Pitfall 4: ADO REST + Entra token — scope GUID, instance discovery, org/project scoping, continuation tokens

**Severity:** High

**What goes wrong:**
The script gets `401 Unauthorized` from ADO REST despite a valid Entra token, OR it gets results scoped to the wrong organization/project, OR it silently truncates work-item / PR lists because it didn't follow `x-ms-continuationtoken`.

**Why it happens:**
- ADO's Entra token requires the specific resource scope GUID `499b84ac-1321-427f-aa17-267ca6975798/.default` — not Graph's, not a generic `User.Read`
- Without instance discovery (`https://login.microsoftonline.com/<tenant>`), MSAL won't issue a token for the right authority
- ADO REST URLs need `https://dev.azure.com/{org}/{project}/_apis/...` — wrong project scope returns empty results, not an error
- ADO uses `x-ms-continuationtoken` (header), not `nextLink` — easy to miss for developers used to Graph

**How to avoke:**
- Hardcode and document `ADO_RESOURCE_ID = "499b84ac-1321-427f-aa17-267ca6975798"` as a named constant with a comment citing the docs
- Acquire token with scope `f"{ADO_RESOURCE_ID}/.default"`
- Validate org and project IDs at startup with a "whoami" probe (`/_apis/connectionData`)
- Always loop on `x-ms-continuationtoken` until absent for `_apis/wit/wiql` and PR listings
- For "PRs I reviewed" + "work items I touched", filter server-side by user descriptor; do NOT filter client-side after a broad fetch

**Warning signs:**
- 401 with `Bearer error="invalid_token"` after MSAL claims success
- Empty PR/work-item lists on days with known activity
- Last 100 work items but you know there are 200
- `x-ms-continuationtoken` header present in last response but no follow-up call

**Phase to address:**
Phase: ADO ingestion — implement once in shared HTTP wrapper; validate at startup

---

### Pitfall 5: Windows Task Scheduler — sleep, missed triggers, %LOCALAPPDATA%, working directory, "no user logged in"

**Severity:** Critical

**What goes wrong:**
The 5:30pm trigger never fires because the laptop is asleep/lid-closed; OR it fires but in a system context where `%LOCALAPPDATA%`, `~/.claude/`, `~/.copilot/`, and the OneDrive folder don't resolve to Mihir's profile; OR it runs from `C:\Windows\System32` as CWD and relative paths break; OR it's set to "Run whether user is logged on or not" with stored credentials, which silently breaks on every password change.

**Why it happens:**
- Default task settings do NOT wake the computer; missed triggers are NOT automatically run unless `StartWhenAvailable` is true
- "Run whether user is logged on or not" runs in an isolated session — `%USERPROFILE%` resolves but no interactive desktop, OneDrive client may not be running so files are placeholders
- Task Scheduler defaults working directory to `C:\Windows\System32`
- Stored credentials for the task break on AAD/AD password rotation

**How to avoid:**
- Configure: `Run only when user is logged on` (interactive session), `Start when available` (run after missed window), `Wake the computer to run this task` if practical, conditions: do NOT require AC power if the user expects it on battery
- Set the task's `Start In` working directory explicitly to the project folder
- Use absolute paths for everything (Python interpreter, script, log file, state file)
- Resolve user paths via `os.path.expanduser("~")` and `os.environ["LOCALAPPDATA"]` rather than hardcoded `C:\Users\...`
- Document the exact `schtasks /Create` or `Register-ScheduledTask` command in the repo so it's reproducible
- Prefer `pythonw.exe` to avoid console flicker, OR direct stdout/stderr to a log file

**Warning signs:**
- Task "Last Run Result" = `0x41301` (running) stuck for hours, or `0x1` generic failure
- No journal entries for days you know the laptop was on
- Logs reference `C:\Windows\System32\...` in CWD-relative messages
- Empty state-file reads despite known prior runs

**Phase to address:**
Phase: Scheduling/Bootstrap — task creation script is part of v1 install path

---

### Pitfall 6: OneDrive Files-On-Demand — placeholder vs hydrated, sync conflicts, two-device collisions, ~$tmp rename

**Severity:** Critical

**What goes wrong:**
The journal file `YYYY/MM.md` exists as a Files-On-Demand *placeholder* (cloud-only). Opening it for append blocks or fails. OR the script writes to it on Laptop A while Laptop B (or phone OneDrive app) is also touching the namespace, creating "MM-Mihir's Laptop.md" conflict copies. OR Word/Office locks the file via `~$MM.md` shadow file. OR a non-atomic write is interrupted mid-flush and the file is corrupted.

**Why it happens:**
- Files-On-Demand makes files appear present but actually be cloud-only stubs
- OneDrive sync is eventually consistent — concurrent writes from two devices create conflict copies
- Writing append-mode `'a'` is NOT crash-safe; a partial flush during sync leaves a half-line
- OneDrive treats "renamed-into-place" files much more reliably than "opened-and-appended" files
- The OneDrive client may not be running at all in non-interactive Task Scheduler contexts

**How to avoid:**
- **Atomic-write pattern:** read full file → append in memory → write to `MM.md.tmp` in same directory → `os.replace()` to `MM.md` (atomic on Windows when same volume)
- Mark target file as `Always Keep on This Device` (pinned) — prevents placeholder issue
- Detect Files-On-Demand state via `FILE_ATTRIBUTE_RECALL_ON_DATA_ACCESS` (0x00400000) and force hydration before write
- Lock-file pattern: write `.lock` sibling with PID+timestamp; abort if a fresh lock exists (<10 min old)
- Never run the journal job on more than one device — single-laptop invariant must be enforced
- Use forward-slash-free filenames, no colons, no Unicode tricks
- Skip writes if OneDrive client is not running (detect `OneDrive.exe` in process list); queue and retry next run

**Warning signs:**
- Files in OneDrive named like `MM-LAPTOPNAME.md` (conflict copies)
- File-not-found errors on a path you can `ls`
- Journal file reverts to older content after a few minutes (sync overwrote local)
- `~$MM.md` shadow files lingering
- Mid-line truncation visible in markdown

**Phase to address:**
Phase: Storage/Output — atomic write + pinning must be in v1; do not ship append-mode

---

### Pitfall 7: JSONL session file traps — UTF-8 BOM, partial last lines, file locks, large lines

**Severity:** High

**What goes wrong:**
Parsing `~/.claude/projects/<encoded-cwd>/*.jsonl` blows up on a UTF-8 BOM at file start; OR the active session's last line is a partial write (no trailing `\n`) and `json.loads` raises; OR the Claude Code process holds a write lock and `open()` fails on Windows; OR a single line is 50MB (a giant pasted file or tool result) and the parser OOMs or times out.

**Why it happens:**
- Claude Code writes JSONL *during* a live session — last line may be incomplete at any moment
- Windows file locks are mandatory (vs. advisory on Unix) — concurrent open while writer holds exclusive lock fails
- BOMs sneak in from text editors or platform-specific writers
- Tool outputs can be massive (entire file dumps, screenshots base64'd)

**How to avoid:**
- Open with `encoding='utf-8-sig'` to silently strip BOM
- Read with `errors='replace'` as a last-resort fallback
- Skip the last line if it doesn't end with `\n` (or wrap each `json.loads` in try/except and log+skip)
- Open files with `share=READ` semantics — on Python, this means avoiding exclusive open: use `open(path, 'rb')` and explicitly do not write
- Cap per-line length (e.g., 1MB) — truncate-and-continue rather than fail
- Stream line-by-line; never `json.load(file.read())` for JSONL
- For files modified in the last 60 seconds, copy to a temp location first (snapshot) to avoid mid-write reads

**Warning signs:**
- `json.JSONDecodeError: Expecting value` at high byte offset
- `PermissionError: [WinError 32] The process cannot access the file because it is being used by another process`
- Memory blowups during session-mining phase
- Missing data for the most recent active session

**Phase to address:**
Phase: Local session mining — robust JSONL reader is foundational to deterministic pre-filter

---

### Pitfall 8: Copilot CLI subprocess — banners, ANSI, license interjections, buffer overruns

**Severity:** High

**What goes wrong:**
Calling `copilot -p "..."` as a subprocess returns output polluted with status banners ("Welcome to Copilot CLI v0.x..."), spinner dots/progress indicators, ANSI color escape codes, OR a one-time license/ToS prompt that the script never sees because stdin is not a TTY — the subprocess hangs forever. OR output exceeds OS pipe buffer (~64KB on Windows) and writes block.

**Why it happens:**
- CLI tools detect TTY and conditionally render banners/colors
- License acceptance flows are interactive by default — non-interactive subprocess gets stuck
- Update prompts ("New version available") inject into stdout
- Progress dots can be on stderr, but some on stdout
- Pipe buffer deadlock is classic: parent reads stdout serially while stderr fills its buffer

**How to avoid:**
- Run with `--no-color` / `NO_COLOR=1` env var; pass `TERM=dumb`
- Strip ANSI sequences from output as a safety net (regex `\x1b\[[0-9;]*[a-zA-Z]`)
- Use `subprocess.run(..., capture_output=True, timeout=N)` with timeout (e.g., 180s)
- Read stdout AND stderr concurrently (don't sequential-block) — `subprocess.run` does this; manual `Popen` users must drain both
- Verify license acceptance once interactively at install time; document this in setup
- Probe the CLI version and config (`copilot --version`) at startup; abort with a clear error if Copilot is not configured
- Strip a leading "banner" prefix by looking for a known marker (e.g., a delimiter you instruct in the prompt: `===BEGIN===`)
- Set `stdin=subprocess.DEVNULL` to fail fast on prompts instead of hanging

**Warning signs:**
- Subprocess hangs past timeout
- Garbled markdown in journal entries with `\x1b[` sequences
- "Please run `copilot auth login`" text appearing in journal
- Truncated output at suspiciously round byte counts (16384, 65536)

**Phase to address:**
Phase: LLM summarization — wrap Copilot CLI in a hardened subprocess helper; do not call directly from main flow

---

### Pitfall 9: LLM-induced inflation / hallucination — fabricated outcomes

**Severity:** Critical

**What goes wrong:**
The LLM, given a slim digest, produces a confident-sounding journal entry that includes work the user didn't do — invented PR titles, hallucinated meeting decisions, fabricated "decided to migrate to X" lines — because the model fills gaps with plausible-sounding fluff. This destroys the journal's credibility and is *the* anti-goal stated in PROJECT.md.

**Why it happens:**
- LLMs default to coherent, complete-feeling output
- Vague prompts ("summarize my day") invite filler
- Tool-result noise in the input creates confusion the model paves over
- No grounding constraint forces the model back to source

**How to avoid:**
- **Strict prompt contract:** "Only output items that map directly to the input. Cite the source field (email subject, PR ID, work item ID) for every bullet. If a section has no qualifying input, output nothing for it. Do NOT infer, summarize broadly, or add framing prose."
- **Output schema:** require structured output (JSON or fenced sections) so a downstream validator can check each item against the input
- **Post-validation pass:** for each emitted bullet, verify a referenced ID/subject substring exists in the input digest; drop unverifiable lines
- **Token-count floor:** if the input is <N tokens of substance, emit a "light day — see source list" entry rather than asking the LLM to write paragraphs
- **No-content-day detection:** if the deterministic pre-filter produces zero qualifying items, skip the LLM call entirely; write "[no substantive activity detected]"

**Warning signs:**
- Journal mentions a project name not in the input
- Prose is suspiciously polished/coherent for a low-activity day
- Same templated phrases appearing across many days ("collaborated cross-functionally to drive alignment")
- Bullets without traceable PR/work-item/email IDs

**Phase to address:**
Phase: LLM summarization — prompt + post-validation in v1; this is the project's core integrity gate

---

### Pitfall 10: Activity-trap silent drift — weeks of motion with no outcomes

**Severity:** Critical

**What goes wrong:**
Over months, the journal degrades from "real outcomes" to a list of meetings attended and emails sent — the LLM and pre-filter both relax their bar over time (or were too lax from the start). Connect-review value drops to zero because every entry reads "attended X meetings, sent Y emails."

**Why it happens:**
- "Outcomes" is fuzzy — without a hard rubric, the filter drifts toward "any activity"
- LLM prompts often optimize for "include enough" not "exclude enough"
- No feedback loop: user reads journal weeks/months later and can't tell which days drifted

**How to avoid:**
- **Inclusion rubric, written down:** a bullet must be (a) something Mihir authored/decided/changed (PR merged, work item state change, reply that contained substance ≥40 words, decision recorded in meeting), OR (b) a multi-turn thread where Mihir contributed context across ≥2 messages that reached a decision
- **Exclusion list, written down:** "thanks", "got it", "ack", "sounds good", calendar accepts, FYI-forwards, one-line replies
- **Periodic self-audit:** monthly job emits a "drift report" — % of bullets per day, distribution shape; alert if median day is >5 bullets or every day is non-empty
- **Empty-day acceptance:** the system MUST be willing to write nothing; if the design can't produce empty days, it will inflate

**Warning signs:**
- Every weekday has 8+ bullets
- Same meeting recurring weekly appears every week with no outcome variation
- Bullets reference activity verbs ("attended", "received", "joined") more than outcome verbs ("merged", "decided", "shipped")
- User skims their own journal and can't recall what mattered

**Phase to address:**
Phase: Filter design (deterministic pre-filter) AND Phase: Validation/Drift-audit (later milestone)

---

### Pitfall 11: Time zones — Graph UTC, ADO UTC, OneDrive timestamps, local TZ

**Severity:** High

**What goes wrong:**
The 5:30pm "today" window is computed in local Pacific Time, but Graph returns UTC `receivedDateTime`, ADO returns UTC, and a 6am email shows up in *yesterday's* journal because someone forgot to convert. Or worse, DST transitions create a 23h or 25h day where the catch-up window math under/overflows.

**Why it happens:**
- All Microsoft APIs return UTC by default
- Python's `datetime.utcnow()` and `datetime.now()` both return naive datetimes — easy to mix
- Catch-up partitioning by "calendar day" requires a timezone choice that isn't UTC for a human-facing journal

**How to avoid:**
- **Single rule:** all internal state and API filters in UTC (timezone-aware), all journal-day partitioning in user's local TZ (`zoneinfo.ZoneInfo("America/Los_Angeles")` or whatever Mihir's TZ is — read from `time.tzname` or hardcode)
- Always use timezone-aware datetimes; ban naive `datetime.now()` / `datetime.utcnow()` (lint rule)
- Store `last_successful_run_utc` with explicit `Z` suffix or `+00:00`
- For "today's window in local time": compute `local_today_start = local_now.replace(hour=0,minute=0,second=0,microsecond=0)`, convert to UTC, send to Graph
- Test DST boundaries explicitly (March/November in US)

**Warning signs:**
- Emails received in the morning showing up in the previous day's journal
- Catch-up runs that "skip" a day around a DST transition
- `TypeError: can't compare offset-naive and offset-aware datetimes`
- Journal day headings off by one from what the user remembers

**Phase to address:**
Phase: State management / catch-up logic — TZ discipline must be designed in from the first commit

---

### Pitfall 12: Privacy / regret — confidential codenames, sensitive 1:1s in a future-readable file

**Severity:** Critical

**What goes wrong:**
The journal captures a 1:1 with a manager about layoffs, an unannounced product codename, a comp discussion, OR a sensitive customer name — and that text now lives in a markdown file that will be read in 6 months for Connect, possibly forwarded, possibly screen-shared, possibly subpoenaed.

**Why it happens:**
- "Trust the work-OneDrive boundary" is a *storage* boundary, not a *content* boundary — the user is the one who has to own what gets written
- Calendar event titles, Teams chat names, and email subjects routinely contain codenames
- LLM summarization can paraphrase a sensitive item into something *more* identifiable

**How to avoid:**
- **Default-redact list:** maintain a small user-editable list of regex patterns (codenames, sensitive distros, internal-only project names) — apply BEFORE the LLM ever sees the digest
- **1:1 detection:** Calendar events with exactly one other attendee + "1:1" / "1on1" / "/" in the title → omit subject, just record "1:1 with <name>"
- **Title-only mode for sensitive sources:** never include email *body* snippets in the journal — only subject + counterparty + outcome (if user-authored substance ≥X words)
- **Per-source review on first run:** show the user what would be captured for one day; let them edit redactions before going autonomous
- **Manual `[redact]` marker:** if the journal entry contains `[redact]`, the user can mark it and a future run scrubs the line on next regen

**Warning signs:**
- Journal contains codenames the user has been told not to write down
- HR-flagged terms in any entry
- User shows journal to peer and immediately regrets it

**Phase to address:**
Phase: Content filter (pre-LLM redaction) — must be in v1; retrofitting privacy is too late

---

### Pitfall 13: Failure feedback loop — silent failures where the notifier itself fails

**Severity:** Critical

**What goes wrong:**
The script breaks (Graph 401, OneDrive offline, Copilot CLI uninstalled) and tries to send a "Notes to Self" Teams message — but the Teams send *also* fails (same auth issue), and now there's no signal anywhere. The user finds out 3 weeks later that the journal has been empty since some date.

**Why it happens:**
- Graph auth failure breaks both the data fetch AND the failure notifier — they share an auth token
- Network outages affect both
- The script may catch broadly, log to a file no one reads, and exit 0

**How to avoid:**
- **Multi-tier failure ladder:**
  1. Try: Teams "Notes to Self" via Graph (same token)
  2. Fallback: write a `FAILURE-YYYY-MM-DD.md` file to OneDrive root (uses local FS, not Graph)
  3. Fallback: write to Windows Event Log (Application source) — `win32evtlogutil`
  4. Fallback: write to a known local logfile under `%LOCALAPPDATA%\work-journal\errors\`
  5. Fallback: toast notification via `winrt.Windows.UI.Notifications` (if interactive session)
- **Circuit breaker:** if the same error class fires 3 days running, escalate the notification (e.g., create a calendar item titled "WORK JOURNAL BROKEN — fix me")
- **Heartbeat file:** every successful run touches `last_success.txt`; a separate scheduled task (weekly) checks staleness and alerts if >7 days
- **Exit code discipline:** non-zero exit on real failure; Task Scheduler "Last Run Result" then surfaces it

**Warning signs:**
- Last Teams "Notes to Self" message older than expected
- No journal entries for many days but no error notifications either
- Task Scheduler "Last Run Result" = 0x0 but journal not updated

**Phase to address:**
Phase: Observability/failure handling — design the ladder before writing any feature code

---

### Pitfall 14: Connect-review anti-patterns — LLM fluff that sounds plausible but is content-free

**Severity:** High

**What goes wrong:**
The journal reads beautifully — paragraphs of "drove alignment", "facilitated cross-team collaboration", "unblocked partner team" — but when Mihir sits down to write Connect, none of it is *citable*. There's no PR ID, no decision, no shipped feature behind the prose. The journal feels productive but is useless for its actual purpose.

**Why it happens:**
- LLM training data is full of corporate review fluff; it defaults there
- "Summarize" prompts produce summaries; "list outcomes" prompts produce outcomes — wording matters
- Without strict format constraints, the model favors prose

**How to avoid:**
- **Forbidden-phrase list** in the prompt: explicitly list "drove alignment", "facilitated", "collaborated cross-functionally", "stakeholder", "leveraged", etc. — instruct the model to avoid them
- **Citation requirement:** every bullet must carry an inline reference: `[PR 12345]`, `[WI 67890]`, `[email: <subject>]`, `[meeting: <title>]`
- **Output format = bulleted list, not prose paragraphs**
- **Verb whitelist (soft):** prefer concrete verbs — "merged", "shipped", "decided", "fixed", "wrote", "reviewed", "rejected", "designed"
- **Length cap per bullet:** 25 words; forces specificity over framing

**Warning signs:**
- Bullets with no `[ID]` reference
- Words from the forbidden list appearing in any bullet
- Multiple consecutive days where bullets are >30 words each
- User reads the journal aloud and it sounds like a perf review template

**Phase to address:**
Phase: LLM summarization — prompt design and forbidden-phrase enforcement

---

### Pitfall 15: Windows path / encoding — "OneDrive - Microsoft" (space + dash), UNC paths post domain-join, MAX_PATH 260

**Severity:** High

**What goes wrong:**
The hardcoded path `C:\Users\mihirheda\OneDrive - Microsoft\work-journal\YYYY\MM.md` breaks because (a) the literal space-dash-space confuses a shell pipeline somewhere, (b) post domain-join the path becomes a UNC `\\msft.net\users\...`, (c) deeply nested temp paths exceed MAX_PATH 260 chars, (d) Mihir's username changes (alias rotation) and the hardcoded path stops resolving, (e) non-ASCII chars in a project codename in a Claude session folder fail with `cp1252` encoding errors.

**Why it happens:**
- Microsoft's work OneDrive path includes the tenant suffix: `OneDrive - Microsoft` (or sometimes localized variations)
- Windows long-path support requires opt-in (`\\?\` prefix or registry/manifest)
- Default Windows console encoding is cp1252, not UTF-8
- Domain join can change profile path semantics

**How to avoid:**
- **Discover OneDrive root, don't hardcode:** read `HKCU\Software\Microsoft\OneDrive\Accounts\Business1\UserFolder` from the registry; or env vars `%OneDriveCommercial%` / `%OneDrive%`
- Quote paths everywhere; prefer `pathlib.Path` over string concatenation
- Force UTF-8 everywhere: `PYTHONIOENCODING=utf-8`, `sys.stdout.reconfigure(encoding='utf-8')`, all file I/O explicit `encoding='utf-8'`
- For long paths, use `\\?\` prefix in raw string operations; or enable LongPathsEnabled in Windows 10+ manifest
- Validate paths exist at startup with a clear error message ("Could not find OneDrive Business folder; set WORK_JOURNAL_ROOT env var")
- Allow `WORK_JOURNAL_ROOT` env var override for portability

**Warning signs:**
- `FileNotFoundError` with backslash-mangled or escape-sequence paths
- `UnicodeDecodeError: 'charmap' codec can't decode byte` in logs
- Paths printed as `C:\Users\mihirheda\OneDrive - MicrosoftZ\workâ¦` (mojibake)
- Suddenly-failing runs after a corp policy change or username rotation

**Phase to address:**
Phase: Bootstrap/Configuration — path discovery + UTF-8 hygiene must be in v1

---

## Technical Debt Patterns

| Shortcut | Immediate Benefit | Long-term Cost | When Acceptable |
|----------|-------------------|----------------|-----------------|
| Hardcode OneDrive path | Faster v1 wiring | Breaks on alias change, domain re-join, second machine | Only if env-var override is also wired in |
| Skip pagination ("first page is enough") | Less code in ingestion | Silent data loss on busy days, undetectable from output | Never |
| Append-mode file write (no atomic rename) | One-line write call | Corruption on OneDrive sync race, conflict copies | Never for OneDrive-stored files |
| Catch-all `except Exception: pass` | "Just don't crash" | Hides auth failures, silent empty journals | Never — always log + classify + decide |
| Inline LLM prompt in code | Easy to iterate | Prompt drift, no version history, no A/B | Acceptable in v0 PoC; promote to versioned prompt file by v1 |
| Skip TZ awareness ("everything is UTC") | Less mental load | Off-by-one days for human-facing journal | Never for output; OK for internal state if documented |
| No post-LLM validation | Faster summarization path | Hallucinations land in permanent journal | Never — credibility is the product |
| Run on multiple devices | Convenience | OneDrive conflict copies, double-counting | Never — single-laptop invariant |
| Skip Files-On-Demand pinning | Slightly less setup | Random `ENOENT` on placeholder files | Never for the journal target file |

## Integration Gotchas

| Integration | Common Mistake | Correct Approach |
|-------------|----------------|------------------|
| Microsoft Graph | Treating `value` array as full result; ignoring `@odata.nextLink` | Always loop until `@odata.nextLink` is absent |
| Microsoft Graph | Using delta tokens for time-window queries | Use `receivedDateTime` filters keyed off catch-up window |
| Microsoft Graph | Ignoring `Retry-After` on 429 | Honor header; exponential backoff with full jitter |
| Microsoft Graph (chats) | Filtering by chat name | Use chat ID; "Notes to Self" requires `/me/chats` lookup with `chatType eq 'oneOnOne'` and `members/all/x:user@...` shape |
| Azure DevOps REST | Wrong scope GUID | `499b84ac-1321-427f-aa17-267ca6975798/.default` |
| Azure DevOps REST | Missing `api-version` query param | Always pin `api-version=7.1` (or current) |
| Azure DevOps REST | Ignoring `x-ms-continuationtoken` | Loop until header absent |
| Azure DevOps REST | Confusing org URL forms | Use `https://dev.azure.com/{org}` (the `*.visualstudio.com` legacy form is deprecated) |
| MSAL | Storing token cache in plaintext | Use `msal_extensions` for OS-keyring-backed cache (DPAPI on Windows) |
| MSAL | Using `acquire_token_silent` without account argument | Always pass the cached account to disambiguate |
| OneDrive | Writing files via append mode | Read-modify-write with `os.replace` atomic rename |
| OneDrive | Assuming sync is instant | Treat sync as eventual; don't read-after-write expecting freshness |
| Windows Task Scheduler | Default settings (no wake, no missed-run) | Set `StartWhenAvailable`, `WakeToRun`, explicit `StartIn` |
| Copilot CLI | Calling without TTY-suppression | `NO_COLOR=1`, `TERM=dumb`, `stdin=DEVNULL`, timeout |
| Claude Code JSONL | Reading active session file directly | Snapshot to temp file first if mtime < 60s ago |

## Performance Traps

| Trap | Symptoms | Prevention | When It Breaks |
|------|----------|------------|----------------|
| Loading entire JSONL into memory | RAM spike, slow startup, OOM on long sessions | Stream line-by-line; cap per-line size | Sessions >100MB (multi-hour Claude Code sessions) |
| Unbounded catch-up window | Run takes >30 min, may exceed Graph throttle quota | Hard 7-day cap (already in PROJECT.md); skip older silently | First run after long PTO |
| Sequential Graph requests across days × sources | 5–10 minute run for normal days | Acceptable at this scale; do not parallelize (throttling risk) | Never breaks for one user |
| Re-summarizing already-summarized days | LLM cost (Copilot quota), wasted time | Idempotency: state file records which days are done | When backfilling |
| Reading every JSONL on every run | Disk I/O grows monotonically | Only scan files with `mtime` in window | After 6+ months of accumulated sessions |
| Sending full digest to LLM | Token blowup, slow response, hallucination risk | Hard cap on digest size (e.g., 8K tokens); truncate noisiest sources first | Heavy days |

## Security Mistakes

| Mistake | Risk | Prevention |
|---------|------|------------|
| Plaintext refresh-token cache on disk | Token theft from other local processes | DPAPI-encrypted MSAL cache via `msal_extensions` |
| Logging tokens or auth headers | Tokens in logs that get shared/screenshared | Redaction filter on logger; never `print(headers)` |
| Including raw email bodies / chat content in journal | Confidential data persisted to OneDrive | Subject-only mode; redaction list; 1:1 detection |
| Sending raw transcripts to LLM | Privacy + cost; copilot may log | Deterministic pre-filter; only slim digest sent |
| Hardcoding tenant ID in repo (if open-sourced) | Discloses internal tenancy | Read tenant from env or MSAL discovery |
| Trusting LLM output verbatim | Hallucinated content stored permanently | Post-validation pass against source IDs |
| World-readable state files in OneDrive | Sync-shared with collaborators if folder is ever shared | Store state in `%LOCALAPPDATA%\work-journal\` not OneDrive |
| Running task as SYSTEM with stored creds | Credential rotation breaks silently; SYSTEM has too much power | "Run only when user is logged on" — interactive context |
| No TLS validation override checks | If a corp proxy MITMs, accepting silently is bad | Default `requests` TLS validation on; require explicit env var to disable |

## UX Pitfalls

| Pitfall | User Impact | Better Approach |
|---------|-------------|-----------------|
| Empty days hidden | User can't tell if system ran or there was no activity | Write `## YYYY-MM-DD\n_(no substantive activity)_\n` for empty days |
| Verbose AI prose | Useless for Connect, hard to scan | Bulleted list; 25-word cap per bullet; required IDs |
| No way to correct an entry | Bad bullet lives forever | Allow user to edit `MM.md` directly; next run never overwrites past days |
| No quick "what did I do this month" view | User has to scroll/search | Monthly file already provides this; consider top-of-file rolling summary |
| Ambiguous source attribution | User can't trace a claim back | Required `[source: ID]` tag per bullet |
| Notification spam on transient failures | User trains themselves to ignore | Suppress notifications for first N transient failures; alert only on persistent |
| First-run friction | User abandons before value | One-command bootstrap: `python -m work_journal init` does device-code auth + task creation + first dry-run preview |

## "Looks Done But Isn't" Checklist

- [ ] **Auth:** Token refresh works after 30+ days idle? Verify with simulated long PTO (manual cache invalidation)
- [ ] **Auth:** CA-revocation path produces a clear "re-auth needed" signal? Verify by deliberately revoking session in Entra portal
- [ ] **Graph ingestion:** Pagination loop tested with `$top=2` to force multi-page on a small dataset?
- [ ] **Graph ingestion:** Throttle handling tested by ramping requests until 429? At minimum, unit-test the `Retry-After` parser
- [ ] **ADO ingestion:** Continuation token loop verified with a known >100-item query?
- [ ] **ADO ingestion:** Wrong-org/wrong-project early-fail probe at startup?
- [ ] **Task Scheduler:** Run-after-missed-trigger verified by manually disabling network during scheduled time and re-enabling next day?
- [ ] **Task Scheduler:** Working-directory verified — script runs from `Start In`, not System32?
- [ ] **OneDrive write:** Atomic rename verified — kill process mid-write, file is either old or new, never partial?
- [ ] **OneDrive write:** Files-On-Demand placeholder forced-hydrated before write?
- [ ] **JSONL parser:** Active-session file (mtime <60s) handled without errors?
- [ ] **JSONL parser:** Truncated last line handled?
- [ ] **JSONL parser:** UTF-8 BOM handled?
- [ ] **Copilot CLI:** Timeout fires cleanly — no zombie subprocess?
- [ ] **Copilot CLI:** Output free of ANSI escapes, banners, and license prompts?
- [ ] **LLM output:** Every bullet has a source ID? Post-validator catches missing IDs?
- [ ] **LLM output:** Forbidden-phrase list enforced? Manually confirm with a test prompt that tries to use them
- [ ] **LLM output:** Empty-input → empty-output path works (no LLM call)?
- [ ] **TZ:** A 6:30am email on May 1 lands in May 1's section, not April 30's?
- [ ] **TZ:** DST boundary day produces a correct day partition?
- [ ] **Privacy:** Redaction list applied BEFORE LLM, not after?
- [ ] **Privacy:** 1:1 calendar event leaks no body content?
- [ ] **Failure ladder:** Each rung tested independently (Graph offline, OneDrive offline, all offline)?
- [ ] **Failure ladder:** Heartbeat staleness alert fires at 7 days?
- [ ] **State file:** Survives a Windows crash mid-write (atomic state write too)?
- [ ] **Path discovery:** OneDrive root resolved from registry, not hardcoded?
- [ ] **Path discovery:** UTF-8 forced; emoji/non-ASCII project name in session folder doesn't crash?
- [ ] **Idempotency:** Running twice in one day doesn't duplicate today's entry?
- [ ] **Single-machine invariant:** Detection and warning if run from a second machine?
- [ ] **Drift audit:** A "this week looks suspiciously activity-heavy" check exists?

## Recovery Strategies

| Pitfall | Recovery Cost | Recovery Steps |
|---------|---------------|----------------|
| Refresh token expired / CA revoked | LOW | Run `python -m work_journal auth` interactively; re-runs catch up automatically |
| Graph throttling hit | LOW | Backoff handles automatically; if persistent, wait an hour, re-run with smaller window |
| ADO 401 (wrong scope) | LOW | Fix scope GUID; re-run |
| OneDrive conflict copy created | MEDIUM | Manually merge `MM-Laptop.md` into `MM.md`; delete conflict copy; investigate which device wrote |
| Corrupted journal file (partial write) | MEDIUM | Restore from OneDrive version history (right-click → Version history); investigate atomic-write failure |
| Hallucinated journal entry | HIGH | User manually edits the markdown; ideally caught same-day by reading; cannot un-publish if user has already shared |
| Privacy leak (codename in journal) | HIGH | Edit file; check OneDrive version history retention (sensitive content may persist in versions) — purge versions if needed; add codename to redaction list for future |
| Missed days due to laptop off / PTO | LOW | Catch-up logic handles up to 7 days; older gaps are accepted as silently lost (per PROJECT.md) |
| Task Scheduler failed to fire | LOW | Run script manually; investigate task settings (StartWhenAvailable, WakeToRun) |
| Copilot CLI uninstalled / unauthenticated | LOW | Re-install / `copilot auth login`; re-run |
| State file corrupted | MEDIUM | Reset to "yesterday-ish" timestamp; accept that today might double or skip; longer-term: atomic state writes |
| LLM produced fluff for a week | MEDIUM | Tighten prompt; manually edit affected days; consider re-running with new prompt against archived digests (if digests are archived) |

## Pitfall-to-Phase Mapping

| Pitfall | Prevention Phase | Verification |
|---------|------------------|--------------|
| 1. MSAL refresh / CA revocation | Phase: Auth (MSAL) | Simulate stale cache; confirm clear re-auth signal |
| 2. Graph throttling / pagination | Phase: Graph ingestion | Force pagination via `$top=2`; force 429 via burst |
| 3. Delta token gotcha | Phase: Graph ingestion | Code review: confirm `receivedDateTime` filters used, not delta |
| 4. ADO scope / continuation | Phase: ADO ingestion | Startup probe; multi-page query test |
| 5. Task Scheduler context | Phase: Bootstrap / Scheduling | Run from cold-boot; confirm CWD, env, paths |
| 6. OneDrive Files-On-Demand / atomic write | Phase: Storage / Output | Kill mid-write test; pin verification |
| 7. JSONL traps | Phase: Local session mining | Test with active session, BOM file, partial last line |
| 8. Copilot CLI subprocess | Phase: LLM summarization | Test with no TTY; assert no ANSI in output |
| 9. LLM hallucination | Phase: LLM summarization (prompt + post-validation) | Post-validator drops bullets without source IDs |
| 10. Activity-trap drift | Phase: Filter design AND later Validation/Drift-audit milestone | Monthly drift report; manual rubric review |
| 11. Time zones | Phase: State management / catch-up | DST-boundary unit test; cross-day email test |
| 12. Privacy / regret | Phase: Content filter (pre-LLM redaction) | First-run preview; redaction-list dry run |
| 13. Failure feedback loop | Phase: Observability / failure handling | Test each ladder rung independently |
| 14. Connect anti-patterns | Phase: LLM summarization (prompt) | Forbidden-phrase grep on output; ID-citation check |
| 15. Windows path / encoding | Phase: Bootstrap / Configuration | Registry-based discovery; UTF-8 enforcement test |

## Sources

- Microsoft Graph throttling guidance: https://learn.microsoft.com/en-us/graph/throttling
- Microsoft Graph paging: https://learn.microsoft.com/en-us/graph/paging
- Microsoft Graph delta query overview: https://learn.microsoft.com/en-us/graph/delta-query-overview
- Azure DevOps Entra authentication: https://learn.microsoft.com/en-us/azure/devops/integrate/get-started/authentication/entra
- Azure DevOps REST API continuation tokens: https://learn.microsoft.com/en-us/rest/api/azure/devops/
- MSAL Python token cache (msal_extensions / DPAPI): https://github.com/AzureAD/microsoft-authentication-extensions-for-python
- Windows Task Scheduler triggers and conditions: https://learn.microsoft.com/en-us/windows/win32/taskschd/task-scheduler-start-page
- OneDrive Files On-Demand attribute flags: https://learn.microsoft.com/en-us/windows/win32/fileio/file-attribute-constants
- GitHub Copilot CLI automation: https://docs.github.com/en/copilot/how-tos/copilot-cli/automate-copilot-cli/automate-with-actions
- Windows long path support: https://learn.microsoft.com/en-us/windows/win32/fileio/maximum-file-path-limitation
- PROJECT.md (this repo) — anti-inflation core value, 7-day cap, atomic-write reasoning
- Personal experience / known issues: OneDrive sync conflict copies on dual-device usage; Task Scheduler running from System32 CWD; ANSI escapes in CLI subprocess output

---
*Pitfalls research for: personal Windows automation — M365/Graph + ADO + LLM summarization to OneDrive*
*Researched: 2026-05-07*
