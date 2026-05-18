# Phase 3: Filter + Summarize - Context

**Gathered:** 2026-05-10
**Status:** Ready for planning

<domain>
## Phase Boundary

Calibrate the **outcomes-first inclusion bar** against real data flowing from Phase 2's three v1 sources (ADO, Claude Code, Copilot CLI). Two layers + one validation pass + a preview surface:

1. **Layer-1 (deterministic filter, `filter/inclusion.py`)** — applies cross-cutting drops the sources can't make alone (substantive thresholds, abandoned-session floors). Source-local drops already ran in Phase 2 (drive-by approvals, zero-prompt abandoned sessions, etc. per Phase 2 D-12, D-13).
2. **Layer-2 (LLM via Copilot CLI subprocess)** — hardened subprocess wrapper (`summarize/copilot.py`) that enforces UTF-8, `NO_COLOR=1`, `DEVNULL` stdin, timeout, ANSI strip (Pitfall #8). Prompt contract bans vague-collaboration verbs and requires per-bullet citation (FILT-02, FILT-03, Pitfall #14).
3. **Post-validation** — parses structured JSON output and drops bullets without a verifiable citation against the input digest (FILT-04, Pitfall #9).
4. **`work-journal dry-run --date YYYY-MM-DD`** (CLI-04) — runs the full pipeline for a specific past day and prints the rendered markdown to stdout without writing to the journal. Calibration surface.

**Scope, narrowed by Phase 2 pivot:** v1 `ActivityKind` enum is `pr_authored | pr_review | work_item | coding_session`. No `email_sent | email_reply | meeting | teams_message` — those are deferred to v2 with the M365 sources. Phase 2 D-19's email-reply / meeting / 1:1-redaction thresholds carry over only on paper; nothing in v1 exercises them. The v1 substantive thresholds in play are: PR-review (`total_words_by_user ≥ 20`, from D-19), work-item comment (`comment_word_count ≥ 15`, from D-19), and **coding_session** (new this phase — see D-01).

**Out of this phase:** the per-day orchestration loop, catch-up windowing, watermark advance, idempotent re-runs (all Phase 4). Task Scheduler registration and `work-journal show` (Phase 5). Any Graph / M365 source work (deferred to v2).

</domain>

<decisions>
## Implementation Decisions

### Substantive Bar for `coding_session` (Layer-1 floor)
- **D-01:** **Activity floor.** A session is dropped at Layer-1 when `prompt_count < 3 AND files_modified is empty AND commands_run is empty`. Single-shot "wrote a script in one go" sessions survive; "asked one question and walked away" sessions are filtered. Phase 2's source-local drop already handles zero-prompt abandoned sessions (D-13) — this is the *substantive* bar layered on top.
- **D-02:** **One bullet per session, project_path as citation anchor.** Each surviving `coding_session` becomes one bullet in the LLM digest. The citation token is `[session: <project_path>]` (relative path when under user home; see D-09). No roll-up across sessions for the same project — per-session intent variance is real signal and Mihir cares about it.
- **D-03:** **Intent is passed verbatim** to the LLM, already truncated to 500 chars per Phase 2 D-14. The prompt instructs the model to preserve the user's wording — paraphrasing in the bullet text is forbidden because the intent line *is* the citation context for Connect-writing later.
- **D-04:** **Sessions with files_modified but no same-day PR are KEPT.** A session that produced un-pushed work, exploration, or a draft that didn't reach a PR is still a substantive contribution worth surfacing. This explicitly accepts that some bullets describe pre-PR work; Mihir wants exploration visible in the journal, not only shipped outcomes. (Anti-inflation guard stays at the LLM contract: no fluffy verbs, citation required.)

### Prompt Contract & Output Format
- **D-05:** **Structured JSON output in a fenced block** is the wire format. The LLM is instructed to emit exactly:
  ```json
  {
    "prompt_version": "<semver from prompt file>",
    "bullets": [
      {"text": "<25-word-ish bullet>", "citation": "[PR 12345]", "source_kind": "pr_authored"}
    ]
  }
  ```
  The post-validator finds the fenced JSON block (resilient to banner / ANSI / license-prompt pollution from Pitfall #8), parses it, and drops bullets that fail validation. Free-form prose outside the fence is ignored.
- **D-06:** **Single combined prompt per day.** One Copilot CLI subprocess call receives the full day's digest (all surviving ActivityItems across all sources). LLM sees cross-source context — e.g., it can write one bullet that pairs "merged PR X" with "session on the same repo" rather than emitting two redundant bullets. One call = one timeout window, one parse, one failure mode.
- **D-07:** **Versioned prompt file at `src/work_journal/filter/prompts/daily_v1.txt`** (planner picks final extension). Loaded at runtime; the version string is embedded in the prompt and echoed back in the JSON output's `prompt_version` field so the post-validator can refuse mismatched versions. Easy to A/B in dry-run mode. Decouples prompt iteration from code releases — but the file is still in-repo and version-controlled.
- **D-08:** **Zero-shot.** The prompt contains: role framing, output JSON schema, the forbidden-phrase list (D-13), the citation requirement, the 25-word soft cap, the source-kind enum. No example digest, no example output. Lower token cost; lower risk of overfitting to example phrasing. If zero-shot proves insufficient during dry-run calibration, planner may revisit with one anti-example.

### Daily Entry Layout & Citation Format
- **D-09:** **Flat bullet list under the `## YYYY-MM-DD` header**, with a single italicized one-line status header immediately under the date. Example:
  ```markdown
  ## 2026-05-10
  _ADO: 2 authored, 4 reviewed → 3 substantive | Sessions: 5 → 2 substantive_

  - Merged refactor of auth/az_token error paths [PR 12345]
  - Reviewed Bob's cache TTL change; pushed back on the eviction policy [PR 12340]
  - 8 files in work-journal: implementing Phase 2 source registry [session: work-journal]
  ```
  Sources are NOT grouped — the LLM orders bullets by importance. The status header carries SUMM-03's per-source `raw → kept` counts in a single line so it reads at-a-glance.
- **D-10:** **Short citation tags** as the inline format: `[PR <id>]`, `[WI <id>]`, `[session: <project_path>]`. Tokens are scannable and regex-validatable. ADO PR/WI URLs are *not* embedded per-bullet; if the user wants a clickable URL, they can hover or use the org/project from config to construct it. Saves journal-file bytes (months of dailies pile up).
- **D-11:** **Citation validation = substring match against the digest.** For each bullet, the post-validator confirms `bullet["citation"]` appears as a literal substring in the JSON digest fed to the LLM. Belt-and-suspenders against hallucinated PR IDs (Pitfall #9). Hallucinated `[PR 99999]` fails because "99999" isn't in any ActivityItem the LLM was shown. Bullets that fail this check are dropped silently; a structured log line records the drop so dry-run reveals it.
- **D-12:** **25-word soft cap per bullet.** Prompt instructs LLM to keep bullets under 25 words. Post-validator emits a warn log line for over-cap bullets but does NOT drop them — legitimate technical context occasionally needs more. Caps the activity-trap risk (Pitfall #14) without becoming brittle. Hard-cap is reserved for v2 if drift shows up during the first weeks of real use.

### Forbidden-Phrase List & Empty-Day Shape
- **D-13:** **Forbidden-phrase list, prompt-enforced only (no post-validator drop).** The prompt lists banned phrases and instructs the LLM to avoid them. Post-validation does NOT scan markdown for these phrases; the only post-validation enforcement is citation presence (D-11) and citation verification (D-11). Starting list, versioned in the prompt file:
  ```
  collaborated, collaborated cross-functionally, cross-functional, drove alignment,
  aligned with, partnered with, stakeholder, leveraged, facilitated, unblocked,
  spearheaded, orchestrated, championed, evangelized
  ```
  Calibration during dry-runs will surface what to add; the list is meant to grow as Mihir notices fluff slipping through. Phrase list is one-per-line in the prompt file for easy diffing.
- **D-14:** **Empty-day shape — header + zero-status + explicit no-activity marker:**
  ```markdown
  ## 2026-05-10
  _ADO: 0→0 | Sessions: 0→0_
  _(no substantive activity)_
  ```
  The day's section is always written (preserves JOUR-02 idempotency and the "did the script run?" signal). The status header still appears even with zero counts so the journal shows the script ran and the day was genuinely quiet.
- **D-15:** **Empty-day trigger: `kept_count == 0` across all sources after Layer-1.** If Layer-1 dropped everything substantive — even when sources fetched a nonzero raw count — the LLM is NOT invoked (FILT-05). Saves a Copilot CLI subprocess call on quiet days and rules out hallucinated activity on no-activity days. The marker `_(no substantive activity)_` is written deterministically by the writer, not generated by the LLM.

### Claude's Discretion
The following are not gray areas for the user — planner / researcher decides during implementation:
- **Copilot CLI subprocess flag set** — `--no-ask-user`, `NO_COLOR=1`, `TERM=dumb`, `stdin=DEVNULL`, timeout (suggested 120–180s, planner picks), explicit `encoding='utf-8'`, prompt via stdin if >8KB. Pitfall #8 already specifies the shape; researcher confirms exact flags against current Copilot CLI version.
- **ANSI strip regex** — standard `\x1b\[[0-9;]*[a-zA-Z]` plus banner-prefix detection; researcher pins exact post-processing pipeline.
- **JSON fence detection strategy** — prefer the LAST fenced JSON block in stdout (banners come first; output comes last). Planner picks the parse fallback if no fence found (likely: treat as `fetch_status="failed"`, write empty-day section, fall through to notify ladder).
- **Retry policy on Copilot CLI failure** — single attempt vs retry-once-with-clean-env; planner picks. NOT a `tenacity` retry loop — LLM calls are deterministic-ish; retry doesn't help with most failure modes (auth, banner pollution, model output).
- **Per-bullet length enforcement detail** — soft cap means "warn"; exact threshold for the warn (literal 25, or 25±10% slack) is planner's call.
- **`dry-run --date` output destination** — stdout by default; planner decides whether to also accept `--out FILE` for diffing. Not asked.
- **Status header exact format** — D-09 shows one form; planner may tighten / loosen punctuation. The data points (per-source raw → kept) are locked.
- **`filter/inclusion.py` API shape** — single `filter(items: list[ActivityItem]) -> tuple[list[ActivityItem], dict[reason, count]]` is the natural signature; planner picks.
- **Whether the post-validator's drop reasons feed back into the status header** — could replace `5 → 2 substantive` with `5 → 3 → 2 (post-validation: 1 dropped, no_citation)` if useful. Planner / dry-run calibration decides.

</decisions>

<canonical_refs>
## Canonical References

**Downstream agents MUST read these before planning or implementing.**

### Project-level (read first)
- `.planning/PROJECT.md` — Core Value (anti-inflation, "real outcomes or empty"), constraints (Copilot CLI as the LLM, Python 3.x, OneDrive storage), explicit out-of-scope items (no raw transcripts to LLM, no activity-count metrics, no Anthropic API).
- `.planning/REQUIREMENTS.md` — 10 Phase 3 requirements (FILT-01..05, SUMM-01..04, CLI-04) with explicit acceptance language.
- `.planning/ROADMAP.md` §"Phase 3: Filter + Summarize" — goal statement and 5 success criteria. SC #2 (every bullet cites a source artifact) and SC #3 (no forbidden phrases) are the post-validation gates.
- `.planning/STATE.md` — current project state; Phase 3 is the active phase.

### Phase 2 carry-forward (sources contract)
- `.planning/phases/02-sources/02-CONTEXT.md` — **read the entire `<pivot>` section** to understand why v1 has only 4 `ActivityKind` values and no M365 data. D-06 (`FetchResult`/`FetchStats` shape — the structure Phase 3's `inclusion.py` consumes), D-07 (frozen `ActivityItem` — Phase 3 MUST NOT mutate), D-14 (session payload shape — what Phase 3 reads to apply D-01), D-17 (PR review payload shape — has `threads[]` with per-user word counts), D-19 (starting thresholds for PR review and work-item comment).
- `src/work_journal/sources/base.py` — `ActivityItem` dataclass, `FetchResult`, `FetchStats`, `ActivityKind` literal. Phase 3 consumes these; do not extend the kind enum (v2 work).
- `src/work_journal/sources/harvest.py` — `harvest_all(window, sources) -> dict[name, FetchResult]`. Phase 3's filter sits downstream of this; Phase 4's orchestrator passes harvest output into `filter/inclusion.py`.

### Phase 1 carry-forward (journal writer + notify ladder)
- `src/work_journal/journal/writer.py` — atomic read-splice-temp-replace writer. Phase 3's `dry-run` MUST NOT call this; only the Phase 4 orchestrator does. Phase 3 only renders markdown to a string.
- `src/work_journal/journal/onedrive.py` — OneDrive path discovery; not touched by Phase 3.
- `src/work_journal/notify/ladder.py` — failure-notify ladder. Phase 3's Copilot CLI subprocess failure must classify cleanly so Phase 4 can route to the ladder. New exception class likely: `SummarizeFailed` (or reuse `WorkJournalError`-derived) — planner picks.
- `src/work_journal/obs/logging.py` — `get_logger`. All filter/summarize structured events go through this.

### Research outputs
- `.planning/research/PITFALLS.md` — Phase 3 mitigates Pitfall #8 (Copilot CLI subprocess hardening, D-05 + Claude's Discretion), Pitfall #9 (LLM hallucination — D-05 + D-11), Pitfall #10 (activity-trap drift — D-01 + D-13), Pitfall #14 (Connect-fluff — D-12 + D-13). Read these four pitfalls in full before planning.
- `.planning/research/STACK.md` — no new dependencies expected for Phase 3 (stdlib `subprocess`, stdlib `json`, stdlib `re`). Copilot CLI is a system dep, not a Python dep.
- `.planning/research/ARCHITECTURE.md` — `filter/` and `summarize/` module placement (or `filter/` only with `summarize/` as a submodule — planner picks).

### External (Microsoft / vendor docs)
- GitHub Copilot CLI automation — https://docs.github.com/en/copilot/how-tos/copilot-cli/automate-copilot-cli/automate-with-actions (flags: `-p`, `--no-ask-user`).

</canonical_refs>

<code_context>
## Existing Code Insights

### Reusable Assets
- **`src/work_journal/sources/base.py`** — `ActivityItem` (frozen dataclass, immutable), `FetchResult`, `FetchStats`. Phase 3's `filter/inclusion.py` takes a `dict[source_name, FetchResult]` (the shape `harvest_all` returns) and produces a filtered version plus a `dropped_breakdown: dict[reason, count]` for SUMM-03.
- **`src/work_journal/sources/harvest.py`** — the upstream caller. Phase 3 should NOT import `harvest_all`; the (Phase 4) orchestrator wires harvest → filter → summarize → write. Phase 3 owns the middle two boxes.
- **`src/work_journal/obs/logging.py`** — `get_logger(__name__)` everywhere. Structured fields: `event="filter.drop"`, `source="ado"`, `kind="pr_review"`, `reason="words_below_threshold"`, `kept=N`, `raw=M`. Used both by `inclusion.py` and by the post-validator drops.
- **`src/work_journal/exceptions.py`** — `WorkJournalError` is the base; `AuthExpired` exists. Planner may add `SummarizeFailed(WorkJournalError)` or `PromptOutputInvalid(WorkJournalError)` if needed to give the notify ladder distinct rungs.
- **`src/work_journal/cli/fetch.py`** — existing per-source debug subcommand. Phase 3's `dry-run` mirrors its CLI surface (argparse subcommand under the `work-journal` console script).
- **`src/work_journal/config.py`** — likely already exposes ADO org/project for URL reconstruction (D-10). Researcher to confirm; if absent, planner adds.

### Established Patterns
- **Port + adapter at orchestration boundary** — Phase 4 (orchestrator) is the only caller of harvest/filter/summarize. Phase 3's modules expose pure-ish functions, not classes-with-state.
- **`fetch_status` as the source-of-truth for whole-source failure** — Phase 3's summarize wrapper should produce an equivalent `summarize_status: Literal["ok","failed"]` (or reuse) so the orchestrator handles "Copilot CLI failed" the same way it handles "ADO source failed" (write empty day + queue notify-ladder).
- **No async / no parallelism** — Pitfall #2 / D-21 carry over. Phase 3 is sequential: filter → write prompt → spawn subprocess → wait → parse → validate → render.
- **Atomic temp+replace for any persisted artifact** — Phase 3 doesn't persist; only Phase 4 does. `dry-run` writes to stdout, not to the journal file.
- **Pure-function utilities testable without IO** — `filter/inclusion.py` and the post-validator both take dicts/lists in, return dicts/lists out. Copilot CLI subprocess is the only IO-bound piece, isolated to `summarize/copilot.py` (or equivalent).
- **Structured logging with `event=` namespace prefixes** — Phase 1 set this idiom (`auth.token.refresh`, `journal.write.start`). Phase 3 follows: `filter.drop`, `summarize.subprocess.start`, `summarize.parse.fail`, `validate.drop_bullet`.

### Integration Points
- **Input:** `dict[source_name, FetchResult]` from `sources/harvest.py` (Phase 4 passes it in).
- **Output (programmatic):** rendered markdown string for the day. Phase 4 hands this to `journal/writer.py` for atomic append.
- **Output (CLI `dry-run`):** same rendered markdown string, printed to stdout. No call to `journal/writer`. No state-file mutation. No notify-ladder triggering on dry-run failures (planner: dry-run errors print to stderr, exit non-zero, do NOT page).
- **Copilot CLI on PATH** — `doctor` already checks for `copilot` per Phase 1; Phase 3 reuses that check at startup. `shutil.which("copilot")` in the summarize module; raise on absence (don't silently downgrade).
- **Prompt file** at `src/work_journal/filter/prompts/daily_v1.txt` — packaged with the wheel (`pyproject.toml` `package-data`). Planner confirms the packaging incantation.

</code_context>

<specifics>
## Specific Ideas

- **Citation is the whole game.** The prompt's most important sentence is "every bullet MUST cite a source artifact." Post-validation's substring-match against the digest (D-11) is the integrity gate that makes the journal Connect-trustworthy. If only one piece of the Phase 3 contract survives a refactor years from now, it must be this one.
- **Layer-1 is the *only* line between "everything fetched" and "what the LLM sees."** All cross-cutting drops live here. Source-local drops in Phase 2 D-12 / D-13 already culled the dumbest stuff; Layer-1 is calibrated against real data via `dry-run --date YYYY-MM-DD` and the thresholds in D-01 (sessions), D-19 (PR-review ≥ 20 words, work-item ≥ 15 words) are starting points to retune during the first week of dry-runs.
- **The forbidden-phrase list is meant to grow.** Versioned in the prompt file (D-07, D-13) so Mihir can add phrases as he notices them. NOT enforced by the post-validator — prompt-only enforcement keeps the gate at the LLM (which can rephrase) rather than the post-filter (which can only drop and lose signal).
- **Sessions without same-day PRs are kept.** D-04 is a deliberate departure from a pure "shipped only" rule because Mihir's exploration work (spikes, false starts, in-progress refactors) is real contribution. The LLM contract (citation, forbidden phrases) is what keeps this from becoming activity-theater.
- **One LLM call per day.** No per-source prompting, no two-stage merge. The cross-source view is what lets the model write "merged the auth refactor that yesterday's session designed [PR 12345]" instead of two redundant bullets. Single Copilot CLI subprocess invocation per day.

</specifics>

<deferred>
## Deferred Ideas

- **Hard 25-word cap on bullets** — D-12 made this soft. Revisit if dry-runs show consistent over-length bullets that drift into prose. Future tightening, not a Phase 3 surprise.
- **Anti-example few-shot prompt** — D-08 is zero-shot. If dry-run calibration shows the LLM still emits forbidden phrases or skips citations, planner may add one anti-example pair. Held in reserve.
- **Post-validator drop on forbidden phrase match** — D-13 picked prompt-only enforcement. If dry-runs show the LLM ignoring the rule, add the post-validator substring scan. Held in reserve.
- **Status header reason breakdown** — D-09 shows `raw → kept`. Could expand to `raw → layer-1 → post-validated` once calibration shows whether post-validation drops are common. Future polish.
- **`dry-run --out FILE` flag for diffing** — Claude's Discretion; planner may add. Not requested today.
- **Drift-audit job (monthly rollup)** — REQUIREMENTS.md V2-AUDIT-01. Not Phase 3.
- **Redaction list (V2-REDACT-01)** — privacy / codename redactions before the LLM call. Pitfall #12 calls this out as Phase 3 territory but PROJECT.md and REQUIREMENTS.md both defer to v2 (trusting the work-OneDrive boundary). Stays deferred. If the v2 redaction layer ever lands, it inserts between Layer-1 and Layer-2 — Phase 3's `filter/inclusion.py` API should leave room for that without requiring redesign (planner notes).
- **Local-git source emitting `coding_session`-equivalent items** (V2-LOCALGIT-01) — surfaced as a "do dry-runs show ADO PR-only misses pre-push work?" question. Phase 3's dry-runs are the natural place to answer it; if a real gap appears, file a v2 ticket. NOT a Phase 3 deliverable.
- **Prompt model selection (which Copilot CLI model)** — Copilot CLI picks its default model; planner may expose a flag if Copilot CLI supports it stably. Not requested today.

</deferred>

---

*Phase: 3-Filter + Summarize*
*Context gathered: 2026-05-10*
