# Phase 3: Filter + Summarize - Discussion Log

> **Audit trail only.** Do not use as input to planning, research, or execution agents.
> Decisions are captured in CONTEXT.md — this log preserves the alternatives considered.

**Date:** 2026-05-10
**Phase:** 3-Filter + Summarize
**Areas discussed:** Substantive bar for coding_session, Prompt contract & output format, Daily entry layout & citation format, Forbidden-phrase list & empty-day shape

---

## Substantive bar for coding_session

### Q1: Layer-1 floor for dropping a coding_session as not-substantive?

| Option | Description | Selected |
|--------|-------------|----------|
| Activity floor | Drop sessions with prompt_count < 3 AND files_modified empty AND commands_run empty | ✓ |
| Outcome-only floor | Drop sessions with files_modified empty AND commands_run empty (regardless of prompt_count) | |
| Intent + activity | Drop where intent length < 40 chars OR (prompt_count < 2 AND files_modified empty) | |

### Q2: How should sessions become bullets in the digest fed to the LLM?

| Option | Description | Selected |
|--------|-------------|----------|
| One bullet per session | project_path as citation; LLM gets full payload per session | ✓ |
| Roll up by project_path | One bullet per project_path; merged intent | |
| Let LLM decide grouping | Raw payload to LLM; LLM picks bullets and count | |

### Q3: How is the session 'intent' field handled when surfaced in the bullet?

| Option | Description | Selected |
|--------|-------------|----------|
| Verbatim intent | Pass intent verbatim (already 500-char truncated); LLM preserves wording | ✓ |
| Strip code from intent | Remove code blocks/file dumps before sending | |
| LLM normalizes intent | LLM rewrites intent into a compact phrase | |

### Q4: Session has files_modified but no PR authored that day touching those files — drop or keep?

| Option | Description | Selected |
|--------|-------------|----------|
| Drop — not Mihir's outcome | A session is the AI doing work; unmerged ≠ outcome | |
| Keep — captures exploration | Sessions show learning + exploration even without a PR | ✓ |
| Keep but tag | Keep with no_pr_correlation=true; LLM deprioritizes | |

---

## Prompt contract & output format

### Q1: How does the LLM emit results, and how does post-validation parse them?

| Option | Description | Selected |
|--------|-------------|----------|
| Structured JSON output | Fenced JSON block; post-validator parses, drops bullets without citation | ✓ |
| Markdown bullets + regex | Markdown bullets with inline tags; regex-validate citation | |
| Delimited markdown block | ===BULLETS=== ... ===END=== with tagged bullets | |

### Q2: One LLM call per day, or per source?

| Option | Description | Selected |
|--------|-------------|----------|
| Single combined prompt | All sources in one digest; one subprocess call per day | ✓ |
| Per-source prompts | One prompt per source; N subprocess calls | |
| Two-stage | Per-source bullets, then merge-and-dedupe prompt | |

### Q3: Where does the prompt live?

| Option | Description | Selected |
|--------|-------------|----------|
| Versioned prompt file | src/work_journal/filter/prompts/daily_v1.txt; version echoed back in JSON | ✓ |
| In-code constant | Python string in filter/prompts.py | |
| Jinja template | prompts/daily.j2 with conditional sections | |

### Q4: Zero-shot or few-shot?

| Option | Description | Selected |
|--------|-------------|----------|
| Zero-shot | Rules + forbidden phrases + JSON schema only; no examples | ✓ |
| Few-shot (1–2 examples) | Sample digest + expected JSON output in prompt | |
| Anti-example few-shot | Show wrong fluffy output + right outcome-only output | |

---

## Daily entry layout & citation format

### Q1: Daily entry's body layout?

| Option | Description | Selected |
|--------|-------------|----------|
| Flat list, status one-liner | Flat bullets under date header; italicized one-line status | ✓ |
| Grouped by source | ### sub-headers per source with own counts | |
| No status header | Counts go to log file only | |

### Q2: Citation token format inside each bullet?

| Option | Description | Selected |
|--------|-------------|----------|
| Short tags | [PR 12345] / [WI 67890] / [session: <path>]; URLs reconstructed at render | ✓ |
| Markdown links | [PR 12345](https://dev.azure.com/.../pullrequest/12345) | |
| Plain inline IDs | "… PR 12345" without brackets | |

### Q3: How aggressive is post-validation on citations?

| Option | Description | Selected |
|--------|-------------|----------|
| Verify citation against digest | citation must appear as substring in input digest fed to LLM | ✓ |
| Regex shape only | Match [PR \d+] / [session: …] pattern; doesn't catch invented IDs | |
| Exact ID match against ActivityItems | Strictest: citation references actual ID from input | |

### Q4: Per-bullet length cap?

| Option | Description | Selected |
|--------|-------------|----------|
| 25-word cap, hard | Bullets exceeding cap truncated or dropped | |
| 25-word cap, soft | Prompt instructs under 25 words; post-validator warns, doesn't drop | ✓ |
| No length cap | Trust prompt | |

---

## Forbidden-phrase list & empty-day shape

### Q1: Forbidden-phrase list scope?

| Option | Description | Selected |
|--------|-------------|----------|
| Pitfalls list + MS extension | Pitfalls #14 phrases + collaborated/aligned/partnered/spearheaded/etc. | ✓ |
| Pitfalls list only | Just drove alignment / facilitated / collaborated cross-functionally / stakeholder / leveraged | |
| Principles only, no list | "Avoid management-speak; prefer concrete verbs" | |

### Q2: Enforcement strength on forbidden phrases?

| Option | Description | Selected |
|--------|-------------|----------|
| Prompt + post-validator drop | Belt-and-suspenders; post-validator scans markdown, drops bullets containing forbidden phrase | |
| Prompt + warn-only | Prompt names them; post-validator warns to log but doesn't drop | |
| Prompt only | Trust the model; no post-validator scan | ✓ |

### Q3: What does an empty / near-empty day look like in the markdown?

| Option | Description | Selected |
|--------|-------------|----------|
| Header + zero-status + marker | `## YYYY-MM-DD` + `_ADO: 0→0 \| Sessions: 0→0_` + `_(no substantive activity)_` | ✓ |
| Header + marker only | Header + marker; no status header on empty days | |
| Skip the day entirely | No section written; risks idempotency check confusion | |

### Q4: What triggers the empty-day path (no LLM call)?

| Option | Description | Selected |
|--------|-------------|----------|
| Zero kept_count = empty | After Layer-1, if zero items survive across all sources, skip LLM | ✓ |
| Below-threshold = empty | If kept_count < 2 total, skip LLM | |
| Only zero raw = empty | Only if sources fetched zero items at all | |

---

## Claude's Discretion

- Copilot CLI exact subprocess flag set (planner pins against current CLI version per Pitfall #8 shape)
- ANSI strip regex / banner-prefix detection pipeline
- JSON fence detection strategy (prefer the last fenced block in stdout)
- Retry policy on Copilot CLI failure (single attempt vs retry-once)
- Soft-cap warn threshold tolerance (literal 25 vs 25±10%)
- `dry-run --date` whether to also accept `--out FILE`
- Status header exact punctuation form
- `filter/inclusion.py` API signature
- Whether post-validator drop reasons feed back into the status header

## Deferred Ideas

- Hard 25-word cap (revisit after dry-run calibration)
- Anti-example few-shot prompt (held in reserve)
- Post-validator drop on forbidden phrase match (held in reserve)
- Status header reason breakdown extension
- `dry-run --out FILE` flag
- Drift-audit monthly rollup (V2-AUDIT-01)
- Redaction list (V2-REDACT-01) — explicitly v2 per PROJECT.md
- Local-git source for pre-push work (V2-LOCALGIT-01)
- Prompt model selection flag
