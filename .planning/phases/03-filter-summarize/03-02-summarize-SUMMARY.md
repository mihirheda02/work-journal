---
phase: 03-filter-summarize
plan: 02
subsystem: summarize
tags: [summarize, copilot-cli, prompt, post-validate, render]
requires:
  - work_journal.filter.report.FilterReport
  - work_journal.cli.fetch._to_jsonable
  - work_journal.exceptions.{SummarizerUnavailable, PromptOutputInvalid}
  - work_journal.obs.get_logger
  - GitHub Copilot CLI (system-installed, on PATH)
provides:
  - work_journal.summarize.prompt.{build_prompt, PROMPT_VERSION}
  - work_journal.summarize.copilot.run_copilot
  - work_journal.summarize.post_validate.{validate_output, ValidationResult}
  - work_journal.summarize.render.render_body
  - work_journal.exceptions.PromptOutputInvalid
affects:
  - downstream Plan 03 CLI dry-run (wires harvest -> filter -> build_prompt -> run_copilot -> validate_output -> render_body)
  - downstream Phase 4 orchestrator (consumes render_body output, prepends ## YYYY-MM-DD header)
tech_stack_added: []
tech_stack_patterns:
  - shutil.which absolute-path subprocess invocation
  - stdin-fed prompt to avoid Windows ~8KB argv cap
  - structured logging with byte-counts only (never prompt/stdout body)
  - LAST-fence regex extraction (banners come first, output last)
  - citation substring check against LLM-input digest (anti-hallucination)
key_files_created:
  - src/work_journal/summarize/__init__.py
  - src/work_journal/summarize/prompt.py
  - src/work_journal/summarize/prompts/daily_v1.txt
  - src/work_journal/summarize/copilot.py
  - src/work_journal/summarize/post_validate.py
  - src/work_journal/summarize/render.py
  - tests/phase3/test_prompt.py
  - tests/phase3/test_copilot_subprocess.py
  - tests/phase3/test_post_validate.py
  - tests/phase3/test_render.py
key_files_modified:
  - src/work_journal/exceptions.py (added PromptOutputInvalid)
decisions:
  - Subprocess flag set: [abs_path, "-p", "-", "--no-ask-user"], shell=False, encoding=utf-8, timeout=180s, env adds NO_COLOR=1, TERM=dumb, PYTHONIOENCODING=utf-8
  - shutil.which resolution at call (not import) so monkeypatch works in tests
  - Prompt fed via input= (stdin) — avoids Windows argv ~8KB cap regardless of length
  - PromptOutputInvalid is a separate exception class from SummarizerUnavailable so the notify ladder (Phase 4) can route differently (parse failure != subprocess failure)
  - Citation substring check is strict literal `in digest_text` — no normalization, no fuzzy match (D-11 anti-hallucination)
  - 25-word soft cap is warn-only (never drop); D-12 leaves room for legitimate technical context
  - render_body returns BODY only; Phase 4 writer owns the `## YYYY-MM-DD` header (D-09)
  - Empty-day path (FilterReport.is_empty_day OR validation_result is None) renders deterministic `_(no substantive activity)_` without invoking Copilot (D-14, D-15)
  - All-bullets-dropped (validation_result.bullets == []) renders distinct `_(no substantive activity after validation)_` marker so dry-run calibration can spot it
metrics:
  duration_min: 12
  completed: 2026-05-10
  tasks: 4
  tests_added: 30
  full_suite: 216/216 passing
---

# Phase 3 Plan 02: Layer-2 Summarize Summary

Layer-2 summarization stack delivered as four pure-ish modules sitting between
Plan 01's `FilterReport` and Phase 4's journal writer: a versioned prompt
template + digest builder, a hardened Copilot CLI subprocess wrapper, a
fenced-JSON post-validator with citation substring check, and a markdown
body renderer with empty-day short-circuit.

## Subprocess Flag Set Used (SUMM-01)

`run_copilot(prompt, *, timeout_s=180)` invokes:

```python
subprocess.run(
    [abs_path, "-p", "-", "--no-ask-user"],
    input=prompt,
    capture_output=True,
    text=True,
    encoding="utf-8",
    timeout=timeout_s,
    shell=False,
    check=False,
    env={**os.environ, "NO_COLOR": "1", "TERM": "dumb", "PYTHONIOENCODING": "utf-8"},
)
```

`abs_path` resolved via `shutil.which("copilot")`. Errors mapped to `SummarizerUnavailable`:
- `which` returns None -> "PATH" message
- non-zero rc -> "rc={n}: {stderr[:500]}"
- `subprocess.TimeoutExpired` -> "timed out after {n}s"
- `FileNotFoundError` -> "exe disappeared after which"

ANSI escape codes stripped from stdout via `re.sub(r"\x1b\[[0-9;]*[a-zA-Z]", "", stdout)` before return.

## Prompt Version

`PROMPT_VERSION = "daily_v1"` — anchored both as the filename
(`prompts/daily_v1.txt`) and as a literal string in the template body. The LLM
echoes it back in the fenced JSON `prompt_version` field, preserved on
`ValidationResult.prompt_version` so Phase 4 can compare and reject mismatches.

## Post-Validator Drop Reasons

Enumerated values in `ValidationResult.dropped`:

| Reason | Trigger |
|--------|---------|
| `no_citation` | `citation` empty OR `citation not in digest_text` (D-11 substring check) |
| `schema_mismatch` | bullet entry is not a dict |

Soft cap (25 words) emits `validate.bullet_over_cap` warn log but does NOT drop (D-12).

`PromptOutputInvalid` is raised (not accumulated as a drop) when:
- no fenced ```json block found in stdout
- JSON parse fails on extracted block
- payload not a dict OR missing `bullets` key
- `bullets` is not a list

## ValidationResult Schema

```python
@dataclass(frozen=True)
class ValidationResult:
    bullets: list[dict]               # kept bullets after substring check
    dropped: dict[str, int]           # {reason: count}
    prompt_version: str | None        # echoed from payload
```

Each surviving bullet preserves the LLM-emitted dict shape `{"text": str, "citation": str, "source_kind": str?}`.

## Renderer Output Shapes (D-09, D-14)

| Case | Output |
|------|--------|
| `is_empty_day` OR `validation_result is None` | `{status_line}\n_(no substantive activity)_` |
| Non-empty, bullets present | `{status_line}\n\n- {text} {citation}\n- ...` |
| Non-empty, all bullets dropped post-validation | `{status_line}\n_(no substantive activity after validation)_` |

`status_line` comes from Plan 01's `FilterReport.status_line()` and looks like
`_ADO: 4→3 substantive | Sessions: 5→2 substantive_`. Renderer never emits
`##` headers (Phase 4 writer owns those).

## Tasks Completed

| # | Task | Commit |
|---|------|--------|
| 1 | Prompt template (daily_v1.txt) + builder + digest serialization | 3fd82e9 |
| 2 | Hardened Copilot CLI subprocess wrapper + PromptOutputInvalid exception | 9fb665b |
| 3 | Post-validator with last-fence extraction + citation substring check | 995625f |
| 4 | Markdown body renderer with empty-day + post-validation-empty branches | dc4d010 |

## Test Coverage

| File | Tests | Covers |
|------|-------|--------|
| `tests/phase3/test_prompt.py` | 7 | template loads + has daily_v1 anchor + forbidden phrases + citation grammar; build_prompt weaves PR/WI/session citation tokens into digest_text |
| `tests/phase3/test_copilot_subprocess.py` | 7 | missing copilot raises; argv shape; stdin via input=; non-zero rc raises; TimeoutExpired raises; ANSI stripped; success returns stdout |
| `tests/phase3/test_post_validate.py` | 10 | no-fence raises; bad JSON raises; missing bullets key raises; LAST fence picked; empty/hallucinated citations dropped; valid citations kept; over-cap warns but keeps; prompt_version preserved; non-dict bullet drops as schema_mismatch |
| `tests/phase3/test_render.py` | 6 | empty-day marker; status header on non-empty; dash-prefix bullets; multi-bullet newlines; post-validation-empty marker; no double `##` header |
| **Plan 02 total** | **30** | |
| **Plan 01+02 phase3** | **48** | passing |
| **Full project suite** | **216/216** | passing |

## Requirements Covered

| ID | Coverage |
|----|----------|
| FILT-02 | Citation grammar locked in prompt template (`[PR <id>] | [WI <id>] | [session: ...]`) |
| FILT-03 | Post-validator citation substring check against LLM-input digest |
| FILT-04 | Bullets without verifiable citation dropped silently with `validate.drop_bullet` log |
| SUMM-01 | Hardened subprocess wrapper: abs path, --no-ask-user, encoding, timeout, env |
| SUMM-02 | Versioned prompt file `daily_v1.txt`, prompt_version echoed in JSON output |
| SUMM-03 | Status header (FILT-05 status_line) + per-source raw→kept counts surfaced via FilterReport |

(SUMM-04 dry-run CLI surface is Plan 03 territory.)

## Deviations from Plan

None — plan executed exactly as written. All four tasks landed with the prescribed file layouts, test counts (7/7/10/6), and acceptance-criteria greps satisfied.

## Threat Model Compliance

All 7 threat-model entries (T-3-02-01..07) addressed:

- T-3-02-01 Tampering / arg injection: argv list-form literals only; `shell=False`; prompt via `input=` (stdin) never argv.
- T-3-02-02 DoS / hung subprocess: `timeout=timeout_s` (default 180s) maps `TimeoutExpired` -> `SummarizerUnavailable`; `--no-ask-user` prevents interactive block.
- T-3-02-03 Info disclosure / log content: `summarize.subprocess.{start,end}` log only `prompt_bytes`, `stdout_bytes`, `stderr_bytes`, `rc`, `abs_path` — never prompt or stdout body.
- T-3-02-04 Tampering / hallucinated citation: `validate_output()` substring check `if not citation or citation not in digest_text: drop`.
- T-3-02-05 Tampering / structural break: renderer template-formats `- {text} {citation}`; never copies LLM heading lines verbatim; never emits `##`.
- T-3-02-06 Info disclosure / corp leakage: accepted — Copilot CLI is in-tenancy; verified no `httpx`/`requests` import in `summarize/`.
- T-3-02-07 DoS / encoding corruption: `encoding="utf-8"` on subprocess + `PYTHONIOENCODING=utf-8` env var.

## Threat Flags

None — no new network endpoints, no new auth surface, no new file-write paths. The Copilot CLI subprocess is bounded by the existing system-dep on `copilot.exe` already declared in Phase 1's doctor check.

## Downstream Hand-off

- **Plan 03 CLI dry-run** wires `harvest_all -> filter_harvest -> build_prompt -> run_copilot -> validate_output -> render_body -> stdout`. Empty-day short-circuit: when `FilterReport.is_empty_day`, skip the `run_copilot` call entirely and pass `validation_result=None` to `render_body`.
- **Phase 4 orchestrator** consumes `render_body()` output as the BODY portion; the writer prepends `## YYYY-MM-DD\n` before atomic-append. `ValidationResult.prompt_version` exposed for the orchestrator to refuse mismatched versions if drift appears.
- **Plan 01's `mock_copilot_subprocess` conftest fixture** monkeypatches `work_journal.summarize.copilot.subprocess.run` — confirmed reachable now that the module exists.

## Self-Check: PASSED

Files exist:
- src/work_journal/summarize/__init__.py — FOUND
- src/work_journal/summarize/prompt.py — FOUND
- src/work_journal/summarize/prompts/daily_v1.txt — FOUND
- src/work_journal/summarize/copilot.py — FOUND
- src/work_journal/summarize/post_validate.py — FOUND
- src/work_journal/summarize/render.py — FOUND
- tests/phase3/test_prompt.py — FOUND
- tests/phase3/test_copilot_subprocess.py — FOUND
- tests/phase3/test_post_validate.py — FOUND
- tests/phase3/test_render.py — FOUND

Commits exist (worktree branch `worktree-agent-a15f05d7b4b8508be`):
- 3fd82e9 feat(03-02): prompt template + digest builder — FOUND
- 9fb665b feat(03-02): hardened Copilot CLI subprocess wrapper — FOUND
- 995625f feat(03-02): post-validator with citation substring check — FOUND
- dc4d010 feat(03-02): markdown body renderer — FOUND

Tests: full project suite 216/216 passing.
