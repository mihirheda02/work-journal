"""`work-journal init`: interactive wizard for config.toml (INIT-01..06).

Plan 02 implements the wizard core for INIT-01..05 + D-15 (Ctrl-C abort) +
D-16 (silent mkdir + stale tmp cleanup). Plan 03 wires `--reconfigure`
(INIT-06): load current config, coerce pydantic types into questionary-native
shapes, thread `current` into every prompt as both `[current: X]` annotation
and `default=` value (D-09); flip-enabled preserves the inert sessions_path
in the rendered TOML (D-10); every field is re-validated even on hit-enter
(D-11 — emerges naturally because validators re-run regardless of equality).

Decision map:
- D-04: ADO probe retry loop capped at MAX_ADO_PROBE_RETRIES=3
- D-05: per-source enabled bool with sessions_path omitted when enabled=false
- D-06: journal output dir prompt offers to create missing path; sessions
  paths re-prompt only (no offer to create)
- D-07: render omits sessions_path when enabled=false
- D-08: unparseable IANA timezone re-prompts (no fuzzy match)
- D-14: atomic write with Config.load(tmp) final-gate validation
- D-15: KeyboardInterrupt prints "Aborted, no config written" + exit 1
- D-16: silent mkdir-p + stale `.tmp.*` cleanup at wizard start
- Pitfall 1: every prompt uses `.unsafe_ask()`, never `.ask()`
- Pitfall 3: ADO_PROBE_URL_TEMPLATE imported from bootstrap (not redefined)
- Pitfall 4: journal.output_dir written as literal template (never resolved)
- Pitfall 5: `import questionary` (module-level) for monkeypatchability
- Pitfall 8: TOML output uses forward slashes (never backslashes)
"""
from __future__ import annotations

import importlib.resources
import os
import re
import sys
import tomllib
import zoneinfo
from pathlib import Path
from typing import Any

import httpx
import questionary  # module-level — Pitfall 5

from work_journal import auth
from work_journal.cli.bootstrap import ADO_PROBE_URL_TEMPLATE, PROBE_TIMEOUT_SEC
from work_journal.config import Config, default_config_path
from work_journal.exceptions import AuthExpired, WorkJournalError
from work_journal.obs import get_logger

log = get_logger(__name__)

# D-04: cap retry attempts on ADO probe failure (org/project/email re-prompt).
MAX_ADO_PROBE_RETRIES = 3

# Template path for --write-default.
_TEMPLATE_PACKAGE = "work_journal.resources.config"
_TEMPLATE_NAME = "default.toml.template"

# HH:MM 24h zero-padded validator.
_SCHEDULE_TIME_RE = re.compile(r"^([01]\d|2[0-3]):[0-5]\d$")


class WizardAborted(WorkJournalError):
    """ADO probe exceeded MAX_ADO_PROBE_RETRIES (D-04) or wizard otherwise aborted.

    Routes through cli/__init__.py:262 WorkJournalError handler so the failure-
    notify ladder fires with a class name the user can grep for.
    """


# ---------------------------------------------------------------------------
# TOML render helpers (Pattern C — mirror doctor._format_effective_config)
# ---------------------------------------------------------------------------


def _q(v: Any) -> str:
    """Quote a value for TOML output; forward-slash for Windows (Pitfall 8)."""
    return '"' + str(v).replace("\\", "/") + '"'


def _b(v: bool) -> str:
    return "true" if v else "false"


def _render_toml(
    answers: dict[str, Any],
    *,
    inert_paths: dict[str, str | None] | None = None,
) -> str:
    """Hand-render config.toml from the wizard answers dict (Pattern C).

    Keys consumed from `answers`:
      ado_org, ado_project, ado_user_email
      claude_enabled, claude_sessions_path (only when enabled)
      copilot_enabled, copilot_sessions_path (only when enabled)
      journal_output_dir (literal template — Pitfall 4)
      journal_timezone (non-empty IANA string)
      schedule_daily_time
      catchup_window_days (int)

    `inert_paths` (Plan 03 / D-10): optional preservation hook for the
    reconfigure path. When a source is `enabled=false` AND `inert_paths`
    carries a non-empty value for that source, the prior `sessions_path`
    is EMITTED into the rendered TOML even though enabled=false. This lets
    a user flip a source off without losing the path string for a future
    re-enable. Defaults to None (fresh-init path): the historical
    omit-on-disabled behavior is preserved exactly.
    """
    lines: list[str] = []
    lines.append("schema_version = 1")
    lines.append("")
    lines.append("[ado]")
    lines.append(f"org = {_q(answers['ado_org'])}")
    lines.append(f"project = {_q(answers['ado_project'])}")
    lines.append(f"user_email = {_q(answers['ado_user_email'])}")
    lines.append("")
    lines.append("[claude]")
    lines.append(f"enabled = {_b(answers['claude_enabled'])}")
    if answers["claude_enabled"]:
        # D-07 + Phase 6 D-05: sessions_path emitted ONLY when enabled=true.
        lines.append(f"sessions_path = {_q(answers['claude_sessions_path'])}")
    elif inert_paths is not None:
        inert = inert_paths.get("claude")
        if inert:
            # D-10: preserve prior on-disk sessions_path even though enabled=false.
            lines.append(f"sessions_path = {_q(inert)}")
    lines.append("")
    lines.append("[copilot]")
    lines.append(f"enabled = {_b(answers['copilot_enabled'])}")
    if answers["copilot_enabled"]:
        lines.append(f"sessions_path = {_q(answers['copilot_sessions_path'])}")
    elif inert_paths is not None:
        inert = inert_paths.get("copilot")
        if inert:
            lines.append(f"sessions_path = {_q(inert)}")
    lines.append("")
    lines.append("[journal]")
    # Pitfall 4: write the LITERAL template string (e.g. "${OneDriveCommercial}/...")
    # not the env-resolved absolute path.
    lines.append(f"output_dir = {_q(answers['journal_output_dir'])}")
    lines.append(f"timezone = {_q(answers['journal_timezone'])}")
    lines.append("")
    lines.append("[schedule]")
    lines.append(f"daily_time = {_q(answers['schedule_daily_time'])}")
    lines.append("")
    lines.append("[catchup]")
    lines.append(f"window_days = {int(answers['catchup_window_days'])}")
    # Trailing newline so editors that show "no newline at EOF" don't complain.
    return "\n".join(lines) + "\n"


# ---------------------------------------------------------------------------
# Atomic write (Pattern B + D-14 final-gate + D-16 stale cleanup)
# ---------------------------------------------------------------------------


def _cleanup_stale_tmps(target: Path) -> None:
    """Unlink any sibling `<target.name>.tmp.*` left from a prior aborted run (D-16)."""
    for stale in target.parent.glob(f"{target.name}.tmp.*"):
        try:
            stale.unlink()
        except OSError:
            # Best-effort: leave it for the next run; not fatal.
            pass


def _write_config_atomic(rendered_toml: str, *, validate: bool = True) -> Path:
    """Write `rendered_toml` to default_config_path() atomically.

    Sequence (Pattern B + D-14 + D-16):
      1. mkdir -p parent (silent — D-16)
      2. glob+unlink sibling stale tmps (D-16)
      3. open `<target>.tmp.<pid>` for write
      4. write + flush + fsync
      5. (if validate) Config.load(path=tmp) gate — raises on schema/env-var failure
      6. on failure: unlink tmp, propagate
      7. os.replace(tmp, target) — atomic
    """
    target = default_config_path()
    target.parent.mkdir(parents=True, exist_ok=True)
    _cleanup_stale_tmps(target)
    tmp = target.with_name(f"{target.name}.tmp.{os.getpid()}")
    with open(tmp, "w", encoding="utf-8", newline="\n") as f:
        f.write(rendered_toml)
        f.flush()
        os.fsync(f.fileno())
    if validate:
        try:
            Config.load(path=tmp)
        except Exception:
            # D-14: temp file must NEVER survive a failed validation gate so a
            # subsequent run doesn't pick it up. Best-effort unlink, then
            # propagate (no os.replace).
            try:
                tmp.unlink()
            except OSError:
                pass
            raise
    os.replace(str(tmp), str(target))
    return target


def _emit_default_template() -> int:
    """`work-journal init --write-default` — copy the shipped template verbatim.

    Refuses to overwrite an existing config (Research Open Q 3): returns 0 with
    a hint pointing at `init --reconfigure`. Bypasses the Config.load() final
    gate because the template carries placeholder values like "your-ado-org"
    and `${OneDriveCommercial}` that won't pass per-field validation on a
    machine where OneDrive isn't signed in — the user is expected to edit the
    file and re-run `work-journal doctor` (per INIT-05).
    """
    target = default_config_path()
    if target.exists():
        print(
            f"config exists at {target}; use `init --reconfigure` to overwrite",
            file=sys.stderr,
        )
        log.info("init.write_default.skipped_existing", path=str(target))
        return 0

    template_text = (
        importlib.resources.files(_TEMPLATE_PACKAGE)
        .joinpath(_TEMPLATE_NAME)
        .read_text(encoding="utf-8")
    )
    _write_config_atomic(template_text, validate=False)
    log.info("init.write_default.ok", path=str(target))
    print(f"Wrote default template to {target}. Edit values, then run `work-journal doctor`.")
    return 0


# ---------------------------------------------------------------------------
# ADO probe (Pattern D — import constants from bootstrap; Pitfall 3)
# ---------------------------------------------------------------------------


def _probe_ado(org: str) -> None:
    """Light `connectionData` probe to verify org slug + token usability.

    Lets `AuthExpired` and `httpx.HTTPError` propagate to the retry loop in
    `_prompt_ado_with_probe`; the outer wizard catches nothing here.
    """
    token = auth.get_token(auth.ADO_RESOURCE)
    url = ADO_PROBE_URL_TEMPLATE.format(org=org)
    r = httpx.get(
        url,
        headers={"Authorization": f"Bearer {token}"},
        timeout=PROBE_TIMEOUT_SEC,
    )
    r.raise_for_status()


# ---------------------------------------------------------------------------
# Prompt helpers (Pitfall 1: every prompt uses .unsafe_ask())
# ---------------------------------------------------------------------------


def _label(base: str, current: str | None) -> str:
    if current is not None and current != "":
        return f"{base} [current: {current}]:"
    return f"{base}:"


def _prompt_ado_org(current: str | None = None) -> str:
    def _validate(value: str) -> bool | str:
        v = value.strip()
        if not v:
            return "Required"
        # T-07-04 mitigation: org slug must not contain `/` or whitespace —
        # otherwise it could inject path segments into ADO_PROBE_URL.
        if "/" in v or any(c.isspace() for c in v):
            return "Must be a single org slug (no slashes or spaces)"
        return True

    answer: str = questionary.text(
        _label("Azure DevOps organization", current),
        default=current or "msazure",
        validate=_validate,
    ).unsafe_ask()
    return answer.strip()


def _prompt_ado_project(current: str | None = None) -> str:
    def _validate(value: str) -> bool | str:
        if not value.strip():
            return "Required"
        return True

    answer: str = questionary.text(
        _label("Azure DevOps project", current),
        default=current or "One",
        validate=_validate,
    ).unsafe_ask()
    return answer.strip()


def _prompt_ado_user_email(current: str | None = None) -> str:
    def _validate(value: str) -> bool | str:
        v = value.strip()
        if not v:
            return "Required"
        if "@" not in v:
            return "Must look like an email address (contain '@')"
        return True

    answer: str = questionary.text(
        _label("Your work email (used to filter ADO contributions)", current),
        default=current or "",
        validate=_validate,
    ).unsafe_ask()
    return answer.strip()


def _prompt_ado_with_probe(current: dict[str, Any] | None = None) -> dict[str, str]:
    """Prompt the ADO triple then probe; on probe failure, re-prompt up to D-04 cap."""
    current = current or {}
    last_err: Exception | None = None
    for attempt in range(1, MAX_ADO_PROBE_RETRIES + 1):
        org = _prompt_ado_org(current.get("ado_org"))
        project = _prompt_ado_project(current.get("ado_project"))
        email = _prompt_ado_user_email(current.get("ado_user_email"))
        # Quick-task 260519-g8e item 3: surface that the wizard is about to
        # hit the network so the user knows why it pauses. Pre-probe message
        # goes to stderr (matches the existing ADO-probe-failed messages).
        print(
            f"Probing Azure DevOps ({org}/{project})...",
            file=sys.stderr,
            flush=True,
        )
        try:
            _probe_ado(org)
        except (httpx.HTTPError, AuthExpired) as e:
            print(f"  ✗ {e}", file=sys.stderr, flush=True)
            last_err = e
            remaining = MAX_ADO_PROBE_RETRIES - attempt
            log.warning(
                "init.ado_probe_failed",
                attempt=attempt,
                remaining=remaining,
                error=str(e),
                error_type=type(e).__name__,
            )
            print(
                f"\nADO probe failed (attempt {attempt}/{MAX_ADO_PROBE_RETRIES}): {e}",
                file=sys.stderr,
            )
            if remaining > 0:
                print(
                    "Re-prompting — verify org slug, run `az login` if needed.\n",
                    file=sys.stderr,
                )
            continue
        print("  ✓ reachable", file=sys.stderr, flush=True)
        log.info("init.ado_probe_ok", org=org)
        return {
            "ado_org": org,
            "ado_project": project,
            "ado_user_email": email,
        }
    # Exhausted retries — D-04 cap.
    raise WizardAborted(
        f"ADO probe failed {MAX_ADO_PROBE_RETRIES} times; last error: "
        f"{type(last_err).__name__ if last_err else 'unknown'}: {last_err}. "
        f"Verify org slug and run `az login` to refresh tokens."
    )


def _prompt_enabled_select(label: str, current: str | None = None) -> str:
    """Yes/No select prompt; returns the native choice string ('Yes' or 'No').

    Cross-plan handoff contract: returns the questionary-native string so Plan
    03 callers must coerce bool->'Yes'/'No' before passing as `current=`.
    """
    default = current if current in ("Yes", "No") else "Yes"
    answer: str = questionary.select(
        f"{label}?",
        choices=["Yes", "No"],
        default=default,
    ).unsafe_ask()
    return answer


def _prompt_claude_enabled(current: str | None = None) -> bool:
    return _prompt_enabled_select("Enable Claude Code source", current) == "Yes"


def _prompt_copilot_enabled(current: str | None = None) -> bool:
    return _prompt_enabled_select("Enable GitHub Copilot CLI source", current) == "Yes"


def _prompt_sessions_path(label: str, default_path: str, current: str | None = None) -> str:
    """D-06: sessions paths must already exist (re-prompt only — no offer to create)."""

    def _validate(value: str) -> bool | str:
        v = value.strip()
        if not v:
            return "Required"
        p = Path(v).expanduser()
        if not p.exists():
            return f"Path does not exist: {p}"
        return True

    answer: str = questionary.text(
        _label(label, current),
        default=current or default_path,
        validate=_validate,
    ).unsafe_ask()
    return answer.strip()


def _prompt_claude_path(current: str | None = None) -> str:
    return _prompt_sessions_path(
        "Claude Code sessions directory",
        str(Path.home() / ".claude" / "projects"),
        current,
    )


def _prompt_copilot_path(current: str | None = None) -> str:
    return _prompt_sessions_path(
        "Copilot CLI session-state directory",
        str(Path.home() / ".copilot" / "session-state"),
        current,
    )


def _prompt_journal_output_dir(current: str | None = None) -> str:
    """Prompt for journal output dir.

    Returns the LITERAL ENTERED STRING (e.g. `${OneDriveCommercial}/work-journal`),
    never the env-resolved absolute path (Pitfall 4). On a path that does not
    exist, offers to create it (D-06); on No, re-prompts for an alternative.
    """
    default = current or "${OneDriveCommercial}/work-journal"
    # Quick-task 260519-g8e item 2: surface what `${VAR}` resolves to on this
    # machine so the user sees the absolute path before hitting Enter.
    # Only triggers when the default carries a literal `${...}` reference;
    # absolute paths (typical `current=...` reconfigure case) get no hint.
    if "${" in default:
        resolved_default = os.path.expandvars(default).replace("\\", "/")
        if "${" in resolved_default:
            # Var unset — expansion left the ${VAR} token untouched.
            hint = " [resolves to: <unset>]"
        else:
            hint = f" [resolves to: {resolved_default}]"
    else:
        hint = ""
    # `_label` always returns a trailing colon — splice the hint in BEFORE it.
    base_label = _label("Journal output directory (literal ${VAR} template OK)", current)
    if base_label.endswith(":"):
        prompt_label = base_label[:-1] + hint + ":"
    else:
        prompt_label = base_label + hint
    while True:
        raw: str = questionary.text(
            prompt_label,
            default=default,
        ).unsafe_ask()
        raw = raw.strip()
        if not raw:
            print("Required.", file=sys.stderr)
            continue
        # Expand ${VAR} (and on Windows, %VAR%); leave literal $ untouched.
        expanded = os.path.expandvars(raw)
        # If a ${VAR} reference survived expansion, the env var is unset.
        if "${" in expanded:
            m = re.search(r"\$\{([A-Za-z_][A-Za-z0-9_]*)\}", expanded)
            var_name = m.group(1) if m else "?"
            print(
                f"Env var {var_name} is not set; either define it or enter an absolute path.",
                file=sys.stderr,
            )
            continue
        resolved = Path(expanded).expanduser()
        # CR-01 / INIT-03: reject relative paths. .resolve() would silently
        # absolutize against CWD and defeat the validation, so do NOT call it
        # here. Task Scheduler runs from a different CWD than the wizard, so a
        # relative path written to TOML breaks the journal write silently.
        if not resolved.is_absolute():
            print(
                f"Path must be absolute (got '{raw}'). Use an absolute path "
                f"like C:\\Users\\<you>\\work-journal or "
                f"${{OneDriveCommercial}}\\work-journal.",
                file=sys.stderr,
            )
            continue
        if resolved.exists():
            return raw
        # D-06: offer to create the missing path.
        create = questionary.confirm(
            f"Create {resolved}? (Y/n)",
            default=True,
        ).unsafe_ask()
        if create:
            try:
                resolved.mkdir(parents=True, exist_ok=True)
            except OSError as e:
                print(f"Could not create {resolved}: {e}", file=sys.stderr)
                continue
            return raw
        # User declined — re-prompt for an alternative path.
        print("Re-prompting for journal output directory.", file=sys.stderr)


def _prompt_timezone(current: str | None = None) -> str:
    """IANA timezone prompt; default = tzlocal.get_localzone_name().

    No fuzzy match (D-08). Lazy import of tzlocal so tests can monkeypatch the
    default; emits a non-empty string ALWAYS so rendered TOML never has
    `timezone = ""` (revision-2 pin).
    """
    if current and current.strip():
        default = current
    else:
        import tzlocal  # lazy — Pattern F
        try:
            default = tzlocal.get_localzone_name() or "UTC"
        except Exception:
            default = "UTC"

    def _validate(value: str) -> bool | str:
        v = value.strip()
        if not v:
            return "Required"
        try:
            zoneinfo.ZoneInfo(v)
        except Exception as e:
            return f"Not a valid IANA timezone: {e}"
        return True

    answer: str = questionary.text(
        _label("Local IANA timezone", current),
        default=default,
        validate=_validate,
    ).unsafe_ask()
    return answer.strip()


def _prompt_schedule_time(current: str | None = None) -> str:
    """Daily trigger time (HH:MM, 24h, zero-padded) — Phase 8 awareness."""

    def _validate(value: str) -> bool | str:
        v = value.strip()
        if not _SCHEDULE_TIME_RE.match(v):
            return "Must be HH:MM (24h, zero-padded), e.g. 17:30"
        return True

    answer: str = questionary.text(
        _label("Daily trigger time (HH:MM)", current),
        default=current or "17:30",
        validate=_validate,
    ).unsafe_ask()
    return answer.strip()


def _prompt_catchup_days(current: str | None = None) -> int:
    """Catch-up window in days; PROJECT.md hard cap = 7."""

    def _validate(value: str) -> bool | str:
        v = value.strip()
        try:
            n = int(v)
        except ValueError:
            return "Must be an integer between 1 and 7"
        if not (1 <= n <= 7):
            return "Must be between 1 and 7 (PROJECT.md hard cap)"
        return True

    answer: str = questionary.text(
        _label("Catch-up window (days, 1-7)", current),
        default=current or "7",
        validate=_validate,
    ).unsafe_ask()
    return int(answer.strip())


# ---------------------------------------------------------------------------
# Wizard orchestration
# ---------------------------------------------------------------------------


def _load_current_for_reconfigure() -> dict[str, Any]:
    """Build the `current` pre-fill dict for `--reconfigure` (D-09 + Plan 03).

    Cross-plan coercion contract (revision-2): pydantic-native types are
    coerced HERE into questionary-native shapes BEFORE threading into the
    `_prompt_*` helpers, so the helpers stay single-purpose (accept the
    shape they emit):

      bool  -> "Yes" / "No"   (for select prompts: claude_enabled, copilot_enabled)
      int   -> str            (for text prompt: catchup_window_days)
      Path  -> str            (for text prompts: sessions paths)
      str   -> pass-through   (everything else)

    Pitfall 4 reminder: `journal_output_dir` MUST be the LITERAL UNRESOLVED
    template string from the on-disk TOML (e.g. `${OneDriveCommercial}/wj`),
    NOT the post-expansion `cfg.journal_output_dir_resolved` Path. We re-read
    the raw TOML via `tomllib.loads(...)` to recover that string.

    Failure modes:
      - config file missing -> WizardAborted (no-config-to-reconfigure)
      - config file present but parse/validate fails -> propagates the
        underlying ConfigInvalid/MissingEnvVar through the central handler
        (D-11 spirit: catch corruption early).
    """
    target = default_config_path()
    if not target.exists():
        print(
            "no config to reconfigure; run `work-journal init` to create one",
            file=sys.stderr,
        )
        raise WizardAborted("no config to reconfigure")

    # Validate the existing config parses cleanly (D-11 spirit). Let any
    # ConfigInvalid / MissingEnvVar propagate so the user sees the real
    # corruption error and can fix it before re-prompting overwrites it.
    cfg = Config.load()

    # Re-read raw TOML to recover the LITERAL unresolved journal.output_dir
    # template string (Pitfall 4). cfg.journal.output_dir is the raw string
    # too — but we re-parse to be explicit about what we want and to avoid
    # any future drift in Config's field semantics.
    raw = tomllib.loads(target.read_text(encoding="utf-8"))
    journal_output_dir_literal = raw.get("journal", {}).get("output_dir", "")

    current: dict[str, Any] = {
        "ado_org": cfg.ado.org,
        "ado_project": cfg.ado.project,
        "ado_user_email": cfg.ado.user_email,
        # Coerce bool -> "Yes"/"No" for the select prompt helper.
        "claude_enabled": "Yes" if cfg.claude.enabled else "No",
        # Coerce Path -> str (forward-slash normalized via str()); None passes through.
        "claude_sessions_path": (
            str(cfg.claude.sessions_path).replace("\\", "/")
            if cfg.claude.sessions_path
            else None
        ),
        "copilot_enabled": "Yes" if cfg.copilot.enabled else "No",
        "copilot_sessions_path": (
            str(cfg.copilot.sessions_path).replace("\\", "/")
            if cfg.copilot.sessions_path
            else None
        ),
        # LITERAL template string — Pitfall 4 (never the resolved Path).
        "journal_output_dir": journal_output_dir_literal,
        # cfg.journal.timezone is the on-disk value (may be None); fall back
        # to the loader-resolved IANA name so the prompt has a real default.
        "journal_timezone": cfg.journal.timezone or str(cfg.local_tz),
        "schedule_daily_time": cfg.schedule.daily_time,
        # Coerce int -> str for the questionary.text catchup prompt default.
        "catchup_window_days": str(cfg.catchup.window_days),
    }
    log.info("init.reconfigure_loaded_current", fields=sorted(current.keys()))
    return current


def _run_wizard(*, reconfigure: bool, current: dict[str, Any] | None) -> int:
    """Walk the 9-prompt sequence in INIT-01 order; atomically write config.toml."""
    target = default_config_path()
    # D-16: silent mkdir-p + stale tmp cleanup BEFORE any user-visible side effects.
    target.parent.mkdir(parents=True, exist_ok=True)
    _cleanup_stale_tmps(target)

    # INIT-06 no-clobber default — only fires for plain `init` (NOT reconfigure).
    # In the reconfigure branch the user explicitly asked to overwrite.
    if target.exists() and not reconfigure:
        print(
            f"config exists at {target}; use `init --reconfigure` to overwrite",
            file=sys.stderr,
        )
        log.info("init.skipped_existing", path=str(target))
        return 0

    current = current or {}
    log.info("init.start", reconfigure=reconfigure, write_default=False)

    answers: dict[str, Any] = {}
    # Steps 1-3 (ADO triple + probe) — composite per D-04 retry loop. D-11:
    # the probe fires on every reconfigure run, even when the org is unchanged.
    ado = _prompt_ado_with_probe(current=current)
    answers.update(ado)
    # Step 4-5: claude
    answers["claude_enabled"] = _prompt_claude_enabled(current.get("claude_enabled"))
    if answers["claude_enabled"]:
        answers["claude_sessions_path"] = _prompt_claude_path(
            current.get("claude_sessions_path")
        )
    # Step 6-7: copilot
    answers["copilot_enabled"] = _prompt_copilot_enabled(current.get("copilot_enabled"))
    if answers["copilot_enabled"]:
        answers["copilot_sessions_path"] = _prompt_copilot_path(
            current.get("copilot_sessions_path")
        )
    # Step 8: journal output dir
    answers["journal_output_dir"] = _prompt_journal_output_dir(
        current.get("journal_output_dir")
    )
    # Step 9: timezone
    answers["journal_timezone"] = _prompt_timezone(current.get("journal_timezone"))
    # Step 10: schedule
    answers["schedule_daily_time"] = _prompt_schedule_time(
        current.get("schedule_daily_time")
    )
    # Step 11: catchup window
    answers["catchup_window_days"] = _prompt_catchup_days(
        current.get("catchup_window_days")
    )

    # D-10 inert-path preservation (reconfigure only): when a source was
    # flipped from enabled=true to enabled=false (or was already false with a
    # stale on-disk path), preserve the inert sessions_path in the rendered
    # TOML. Fresh-init runs (reconfigure=False) pass inert_paths=None so the
    # standard omit-on-disabled behavior is retained exactly.
    inert_paths: dict[str, str | None] | None = None
    if reconfigure and current:
        inert_paths = {
            "claude": (
                current.get("claude_sessions_path")
                if not answers["claude_enabled"]
                else None
            ),
            "copilot": (
                current.get("copilot_sessions_path")
                if not answers["copilot_enabled"]
                else None
            ),
        }

    rendered = _render_toml(answers, inert_paths=inert_paths)
    written = _write_config_atomic(rendered)
    log.info("init.config_written", path=str(written), reconfigure=reconfigure)
    print(f"\nConfig written to {written}. Run `work-journal doctor` to verify.")
    return 0


def cmd_init(
    run_id: str,
    *,
    write_default: bool = False,
    reconfigure: bool = False,
) -> int:
    """Entry point: route to template emission, wizard, or reconfigure (Plan 03)."""
    if reconfigure:
        try:
            current = _load_current_for_reconfigure()
            return _run_wizard(reconfigure=True, current=current)
        except KeyboardInterrupt:
            # D-15 parity: Ctrl-C mid-reconfigure -> clean abort, no draft.
            target = default_config_path()
            _cleanup_stale_tmps(target)
            print("Aborted, no config written", file=sys.stderr)
            log.info("init.aborted_ctrl_c", phase="reconfigure")
            return 1

    if write_default:
        try:
            return _emit_default_template()
        except KeyboardInterrupt:
            print("Aborted, no config written", file=sys.stderr)
            log.info("init.aborted_ctrl_c", phase="write_default")
            return 1

    try:
        return _run_wizard(reconfigure=False, current=None)
    except KeyboardInterrupt:
        # D-15: Ctrl-C at any prompt → clean abort, no draft file remains.
        # _write_config_atomic only runs AFTER all prompts complete, so an
        # interrupt here cannot leave a partial config.toml.
        target = default_config_path()
        _cleanup_stale_tmps(target)  # belt-and-braces in case fsync ran
        print("Aborted, no config written", file=sys.stderr)
        log.info("init.aborted_ctrl_c", phase="wizard")
        return 1
