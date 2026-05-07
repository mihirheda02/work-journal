# Feature Research

**Domain:** Automated personal work-journal / activity-digest pipeline (single-user, Windows, M365 + ADO + local AI sessions, Copilot CLI summarization, OneDrive output)
**Researched:** 2026-05-07
**Confidence:** MEDIUM-HIGH (patterns from Range/Reflect/brag-doc tradition are well-established; AI-summarization anti-patterns are well-documented; specific behaviors of competitor tools partly inferred from public marketing pages and confirmed via Julia Evans' brag-document essay and Range product page)

---

## Orienting Frame

The product space here is a hybrid of three traditions:

1. **Async standup tools** (Range, Geekbot, Standuply, Friday) — pull activity from Slack/Jira/GitHub, prompt the user, post a structured update. Team-oriented, but the pull-and-format mechanics are the closest analog.
2. **AI personal note systems** (Reflect, Mem.ai, Notion AI, Reflect's GPT-4 features) — capture notes, summarize, retrieve. They mostly *don't* automate "what did I do today" from external systems.
3. **Brag documents** (Julia Evans' "Get your work recognized: write a brag document"; Lara Hogan's accomplishment journals) — the cultural reference point for *why* and *how* engineers should keep dated records of contribution. Strong influence on entry structure and review-time use.

Mihir's tool sits in the gap none of those occupies: **fully automated, single-user, on-device, low-fluff dated record sourced from work systems, optimized for Connect-style review writing**. Most existing tools either (a) require manual entry, (b) are team-shared (which changes the inflation incentive), or (c) summarize one source (only PRs, only meetings) instead of the full work surface.

The dominant failure mode in this category is **activity theater** — the journal becomes a list of things touched rather than things produced. Every feature decision below should be evaluated against: does this push toward outcomes, or does it pad the entry?

---

## Feature Landscape

### Table Stakes (Users Expect These)

Features without which the tool is not a credible work journal. These align with what brag-doc culture and async-standup tools have normalized.

| Feature | Why Expected | Complexity | Notes |
|---------|--------------|------------|-------|
| **Dated daily entries in monthly markdown files** | Brag-doc tradition: dated record is the whole point. Markdown + monthly rotation is the de-facto standard for "journal you'll actually re-read" — small enough files to scroll, large enough to span a useful unit (month maps to status updates / sprints / reviews). | LOW | Already in PROJECT.md: `<OneDrive>/work-journal/YYYY/MM.md`. Append-only writes. Auto-create year/month. |
| **Multi-source pull: Teams + Outlook + Calendar + ADO** | A journal that only sees PRs misses meetings; one that only sees meetings misses code. Single-source journals consistently underrepresent the work. | MEDIUM | Graph for M365, ADO REST for ADO. Already scoped. |
| **Local AI session capture (Claude Code, Copilot CLI)** | Increasingly large fraction of an MS engineer's day is in AI-assisted coding sessions; a journal that ignores them looks empty on heavy-IC days. This is the differentiator-against-Range/Geekbot — they can't see your terminal. | MEDIUM | Deterministic pre-filter on JSONL/session-state; extract user prompts, files modified, commands run, time range. |
| **Catch-up / backfill for missed days** | Laptops are off, people are sick, on vacation, in all-day offsites. A journal that breaks the moment you skip a day fails the durability test. | MEDIUM | Already scoped: `(last_successful_run, now)`, partitioned by day, capped at 7 days. The 7-day cap is correct — older gaps have lost source-data freshness. |
| **AI summarization that runs unattended** | Daily manual review = it doesn't get done = no journal. Automation is non-negotiable here; this is the entire premise. | MEDIUM | Copilot CLI `copilot -p` subprocess. Must be headless, must not require interactive sign-in for each run. |
| **Authenticated to corp systems via standard auth** | PATs rotate, leak, and signal "shadow tooling." Entra/MSAL is the policy-clean path inside Microsoft. | MEDIUM | Already scoped: MSAL device-code flow, cached refresh token. |
| **Failure visibility (you must know when it broke)** | A silent journal that's been broken for 3 weeks during a busy quarter is worse than no journal — it produces false confidence. | LOW | Already scoped: Teams "Notes to Self" message via Graph on failure. Right call vs email or log file (you'll see it on phone). |
| **Phone read-access** | Performance reviews, status updates, and "wait, when did I do X?" all happen from phones, planes, hallways. The journal must be readable without a laptop. | LOW | OneDrive app renders markdown adequately. No build needed. Already scoped. |
| **Outcomes-first inclusion bar (not activity log)** | This is the *defining* feature. Without it the tool is a noise-amplifier. Brag docs work because they describe impact; activity logs fail because they describe motion. | HIGH | The hard problem. See "Inclusion Heuristic" below. Already scoped as "Outcomes + key threads." |
| **Append-only / never-rewrite past entries** | A journal whose past entries change can't be trusted as evidence. Connect uses the dated record as proof; if past entries can be silently rewritten by a re-run, the trust collapses. | LOW | Implementation: only ever append `## YYYY-MM-DD` blocks; if a date already exists, skip or append a "addendum" block — never overwrite. |
| **Honest emptiness** | If a day was light, the entry must be light or empty. Inflating to "fill the page" destroys credibility (your future self knows you weren't really doing five things on a day you took the kids to the dentist). | LOW | Prompt-level: explicit "if there's nothing substantive, write nothing or one line." See AI-Quality section below. |

### Differentiators (Competitive Advantage)

Features that distinguish this from "I keep a Notion page" or "I use Range." Each tied to the Connect / honest-record use case.

| Feature | Value Proposition | Complexity | Notes |
|---------|-------------------|------------|-------|
| **Substantive-thread detection in Teams** | "Sent message" is a weak signal; what matters is multi-turn threads where Mihir added context, made a decision, or unblocked someone. Range/Geekbot can't do this — they pull "what you posted in #standup," not "what conversations you actually moved forward." | HIGH | Heuristic: thread where Mihir posted ≥2 times, OR where Mihir was @mentioned and replied substantively (>1 sentence, not "thanks"/"+1"/emoji). |
| **PR-review distinction: drive-by approve vs substantive comment** | "Reviewed 8 PRs" is theater if 7 were rubber-stamps. "Found and blocked a regression on PR X, suggested redesign on PR Y" is review *work*. ADO's PR comment thread structure can support this. | MEDIUM | Filter to PRs where Mihir left ≥1 comment with body length > N chars, or where the PR thread changed state due to his feedback (rejected → revised → approved). |
| **Email triage: produced vs received** | Inbox clutter dominates Outlook. The interesting events are *sent* mail (especially replies in long threads) and mail Mihir was directly addressed in (To, not CC) where he replied with substance. Mass-broadcast and FYI receive should never make the journal. | MEDIUM | Filter by: sent items with body length > N AND not in auto-template (no "Out of Office," no "Meeting accepted"); replies where Mihir is in To and reply length is substantive. |
| **Meeting filtering: attended substantively vs declined-but-on-cal vs notification** | Outlook calendar is full of optional meetings, all-hands, and "FYI on calendar" events. Counting them all = inflation. Counting only meetings Mihir accepted, attended, and (ideally) where he's organizer or has a speaking role is honest. | MEDIUM | Filter: ResponseStatus=Accepted AND (Mihir is organizer OR Mihir's name in agenda/title OR meeting has <8 attendees implying working meeting). Defer all-hands / optional / declined. |
| **Session-file prompt mining: "what was I trying to do"** | Claude Code / Copilot CLI prompts are the *clearest* signal of intent on a coding day. They're literally the user articulating what they want done. Journal entry quality jumps when grouped by session intent rather than file-touched lists. | MEDIUM | Already scoped (extract user prompts). Group prompts in a session by repo/project; the *first* prompt per session is usually the day's actual task. |
| **Connect-aligned framing in summary** | The end use is performance reviews. Asking the LLM to frame outcomes as "what shipped / what changed / who benefited" rather than "tasks completed" makes the journal directly mineable at review time. | LOW | Prompt engineering only. See AI-Quality section. |
| **Linkbacks to artifacts (PR URL, work item, meeting title, email subject)** | Six months later, "fixed the auth bug" is useless; "fixed the auth bug — PR 12345, WI 67890" is a citation. Future-Mihir writing Connect needs to *find* the evidence, not just remember it existed. | LOW | The data is in hand at digest time; the prompt just has to be told to keep URLs and identifiers. Important: do not let the LLM hallucinate URLs — pre-attach them as facts in the digest, not as something it generates. |
| **Weekly + monthly auto-rollup at file boundaries** | Daily entries are good for capture; weekly/monthly summaries are what Connect actually consumes ("here's what I did in Q3"). Generating these on the fly each review cycle = reading 90 entries. Generating them at month-end = a mineable artifact. | MEDIUM | Defer to v1.x — daily must work first. Could be "at end of MM.md, append a `## Month summary` block on first run of new month." |
| **No-network / no-corp-VPN graceful degradation** | If VPN's down, Graph fails. Tool should still capture local session-file activity and write a partial entry rather than skip the day. | LOW | Per-source try/except; emit per-source status in the entry header ("Teams: skipped — Graph unreachable"). Honesty over completeness. |
| **Dry-run / preview mode** | Trust takes time. Being able to run "show me what tomorrow's entry would look like with today's data, but don't write it" is how the user calibrates the inclusion bar before committing weeks of journal entries. | LOW | `--dry-run` flag prints the entry to stdout and skips the OneDrive write. |

### Anti-Features (Commonly Requested, Often Problematic)

Things that *seem* like obvious additions but undermine the journal's core value or violate the constraints.

| Feature | Why Requested | Why Problematic | Alternative |
|---------|---------------|-----------------|-------------|
| **Sentiment / mood tracking** | Range and similar tools include "how are you feeling today?" Adds emotional context. | Mihir is the only reader; he knows how he felt. Adds noise that future-Mihir will skim past at Connect time. Also creates an awkward "should I be honest in a corporate-OneDrive file?" surface. | Skip. If user wants reflective journaling, do it elsewhere (paper journal, Day One, etc.). This tool is a *work* journal. |
| **Goal tracking / OKR linkage** | Tability and Range do this; "tie daily activity to quarterly goals" sounds great. | Requires a goals-data-model that doesn't exist on Mihir's laptop, would need manual upkeep, and the inferred linkage from LLMs is unreliable. Connect framing is at *review* time, not daily. | Defer. At review time, Mihir reads the journal and maps to goals himself; that human judgment is exactly what reviews require. |
| **Real-time streaming / multi-times-per-day runs** | "Capture activity as it happens." Pretty graphs. | Kills the laptop with constant Graph polling, fragments daily entries, and the journal's value is *retrospective summarization* — not live feed. | One run/day at 5:30pm is correct. Catch-up handles the laptop-was-off case. |
| **Sensitivity-label–aware redaction** | "Be safe with confidential content." | Already addressed in PROJECT.md (Out of Scope). Re-stating: corp content stored in corp OneDrive = policy-clean boundary. Adding redaction logic adds bugs and false negatives without changing the security posture. | Trust the corporate storage boundary. Don't summarize content that the LLM hasn't been authorized to see — but Copilot CLI on a Microsoft machine summarizing Microsoft-OneDrive content is the same trust boundary as the user reading it. |
| **Web UI / dashboard / search interface** | "It would be nice to search the journal." | Massive scope expansion (web app, hosting, auth) for a use case OneDrive's built-in search and Ctrl-F-in-VSCode already serves on flat markdown files. | Markdown + OneDrive search + (later) Obsidian on the same folder. Already noted as deferred in PROJECT.md. |
| **Multi-user / team-shared journal** | "What if my manager wants to see it?" | Changes the inflation incentive overnight (anything visible to others gets puffed). Also crosses into "shared work artifact" which has a totally different policy/auth surface. | Keep it strictly personal. At Connect time, Mihir manually mines the journal into a separate Connect document; that human filter is the right boundary. Already in Out of Scope. |
| **Auto-categorization / tagging** | "Tag entries by project so I can filter later." | LLM-generated tags drift over time (same project tagged "auth-redesign" on day 1 and "authn-v2" on day 14), creating false fragmentation. Untagged prose is more reliable for retrospective grep. | Skip. If categorization is needed at review time, do it at review time with full context. |
| **Activity rollups like "you sent 47 emails today"** | Quantification feels rigorous. | Pure activity theater — exactly the failure mode this whole tool exists to avoid. "47 emails" tells future-Mihir nothing about whether any of them mattered. | Outcomes-only inclusion bar; counts only as supporting context if there's an outcome attached ("triaged the storage incident across 12 emails over 4 hours, decision: roll back to v3.2"). |
| **Prompts/asks ("write 3 wins for today")** | Standard async-standup pattern. | Defeats the automation premise. The whole point is the journal writes itself; if Mihir has to fill in fields daily, he won't, and the journal dies. | Fully unattended. The user can edit entries by hand later if they want, but no required interaction. |
| **Inflation-prone framings ("you collaborated extensively with the team")** | Easy LLM output, sounds professional. | Vague theater. Future-Mihir reads this at Connect time and has nothing to cite. Reviewers see straight through it. | Prompt-level constraint: every claim must reference a specific artifact (PR, WI, meeting, email subject, file path). No claim without a citation. |
| **Backfilling beyond 7 days** | "Catch up on the whole month I missed." | Source-data freshness is gone (Teams 30-day retention quirks, calendar reschedules, session files rotated/cleared); reconstruction becomes fabrication. | 7-day cap is correct. Older gaps just get "## YYYY-MM-DD: no entry (gap >7d)" or simply remain absent. |
| **Sending raw transcripts to the LLM** | "More context = better summary." | Cost explosion (Copilot CLI has limits/quotas), summary quality *decreases* under noise, and exposes more data surface than necessary. | Already scoped: deterministic pre-filter, then LLM. The 95% reduction is doing real work. |
| **Auto-publish to a blog / share button** | Some journals become public ("learn in public"). | Different product, different incentive structure (public-facing journals self-edit toward audience). Out of scope per PROJECT.md (multi-user). | Strictly local + work-OneDrive. If Mihir wants a public version someday, that's a manual derivation. |
| **Editable web/desktop UI for fixing entries** | "I want to correct a wrong claim." | Trivially achieved by editing the markdown file in any editor (VS Code, Obsidian, Notepad). Building a UI for it is gold-plating. | Markdown files are the UI. Append-only at the *automation* layer; manual edits by the human are fine. |
| **Cloud runner (GitHub Actions, Azure Functions)** | "Don't depend on the laptop being on." | Already addressed (Out of Scope): can't see local session files, conditional access blocks corp data access from non-managed runners, and Task Scheduler + catch-up logic solves the "laptop off" case adequately. | Local Task Scheduler with 7-day catch-up window. |

---

## Inclusion Heuristic (Detail — this is the load-bearing feature)

Because "outcomes vs activity" is the entire credibility question, the heuristic deserves explicit articulation. Two layers:

**Layer 1 — Deterministic pre-filter (drop before the LLM ever sees it):**
- Teams: drop messages <40 chars unless they're a thread-start; drop pure emoji/reaction-only messages; drop "thanks"/"+1"/"sgtm"/"lgtm"/"ack" stand-alones.
- Outlook: drop sent items with body <100 chars unless reply-in-thread; drop auto-templates ("Out of Office," "Meeting accepted/declined"); drop bcc blasts (>10 recipients) unless authored.
- Calendar: drop declined; drop optional + non-attended; drop all-hands / company broadcasts (heuristic: organizer not in Mihir's org chart neighborhood OR attendee count >50).
- ADO: drop PRs where Mihir's only action was an "Approved" with no comment; drop work items where the only update was a state-only change with no comment.
- Sessions: drop sessions <2 user prompts (likely abandoned); drop sessions where no files were modified and no commands run (pure exploration).

**Layer 2 — LLM-driven outcome framing (after pre-filter):**
- Prompt explicitly asks: for each candidate item, produce *one line of outcome* or drop it. No "you worked on X" — only "X shipped" / "X decided" / "X unblocked" / "X reviewed and pushed back on Y" / "X investigated, root cause was Z."
- Prompt explicitly forbids: vague verbs (collaborated, engaged, contributed, participated), adverb inflation (extensively, deeply, significantly), and counts without context.
- Prompt is given the date and told to write *zero entry* if no item passes the outcome bar.

This combination is the difference between a useful journal and a noise machine.

---

## AI Summarization Quality (Anti-Inflation Patterns)

Anti-patterns to forbid in the system prompt (each has been observed in LLM-summarized standup tools):

- **Praise inflation:** "great progress on X" — strip; future-Mihir is the audience, no one needs encouragement.
- **Vague collaboration verbs:** "collaborated with the team," "engaged stakeholders," "drove alignment" — replace with specific person + topic + outcome or drop.
- **Adverb stacking:** "extensively reviewed," "deeply investigated" — drop the adverb; the artifact is the evidence.
- **Restating the title:** if a meeting is "Q3 planning," don't write "attended Q3 planning meeting" — only write something if Mihir produced output (a decision, a doc, a follow-up).
- **Hallucinated linkage:** "this connects to your Q3 goal of X" — forbidden; the LLM doesn't know Mihir's goals and will guess. Citations only to data given in the digest.
- **Synthesizing themes across unrelated items:** "today was a focus on infrastructure" — usually false; group only when the user-prompt evidence supports it (e.g., 3 sessions all touching the same repo).

Patterns to require:
- Outcome-verb-first sentences ("Shipped X.", "Decided Y.", "Unblocked Z by doing W.").
- Citations: every line ends with `(PR 12345)` or `(WI 67890)` or `(thread: <subject>)` or similar.
- Empty days are fine: if there's nothing to say, the date heading appears with one line: "Light day — admin/email only" or the date is omitted entirely.

---

## Catch-up / Backfill Behavior (Detail)

The PROJECT.md constraint of `(last_successful_run, now)` partitioned by calendar day with a 7-day cap is the right policy. Add:

- **Per-day reconstruction**, not single multi-day blob. A 4-day backfill produces 4 dated entries, each with that day's bounded data window. Multi-day blobs lose the dated-evidence property that makes the journal useful for Connect.
- **Honest gap markers** for skipped days where data is *truly* unavailable (e.g., Mihir was in vacation, no activity): the date heading + "Out of office / no activity." Better than absent days because absent days look like the tool failed.
- **Don't re-summarize already-written days.** If today's run finds that 2026-05-05 already has an entry, skip it. Re-running would either duplicate or (worse) silently change history.

---

## Storage / Revisit Behavior

The monthly markdown file (`YYYY/MM.md`) approach is excellent for the read-back use case:

- **Connect (annual):** open all 12 months, Ctrl-F for project/feature names, copy outcome lines into Connect doc. Better than a DB because flat text grep works on phone, on plane, in any tool.
- **Mid-year status updates:** open last 3 months, scan headings.
- **"When did I make decision X?":** OneDrive search across the folder. Phone-readable.
- **No DB lock-in:** if Mihir wants to switch tools, the journal is portable markdown.

The only friction at scale: by year 3, the user will have 36 markdown files. That's still totally fine for grep/search; if it ever grows beyond that, an Obsidian vault on the same folder is the natural escalation (already noted as deferred in PROJECT.md).

---

## Phone Read-Access (Mobile Story)

Realistic state of art for "read my markdown journal on my phone" in 2026:

- **OneDrive app** renders markdown reasonably (headings, bullets, links). Adequate for skimming. Search works across the folder. **This is the v1 answer — already scoped.**
- **Obsidian Mobile pointed at the same OneDrive folder**: better rendering, internal linking, full-text search. Free-tier works. Best phone experience but adds an app dependency. Defer.
- **GitHub web view of a synced repo**: rejected — pulling work content out of corp storage to a personal GitHub crosses the policy boundary for negligible UX win.
- **A custom mobile reader app**: massive overengineering for a one-user product. Don't.

---

## Failure / Observability

Standard practice across these tools is silent-failure (nobody notices for weeks). Mihir's "Notes to Self via Graph" is materially better than the norm. Add:

- **Per-source status in entry header:** at the top of every entry, a one-line "Sources: Teams ✓, Outlook ✓, Calendar ✓, ADO ✗ (timeout), Sessions ✓" — so even if the entry was written, partial failures are visible in the entry itself.
- **Heartbeat in the journal itself:** if the daily run succeeded but found nothing, write a one-line "## YYYY-MM-DD\n\n_No substantive activity captured._" rather than skipping. This distinguishes "tool ran, nothing to say" from "tool didn't run."
- **Error → Notes to Self message** with: timestamp, which source/step failed, error message, hint on remediation (e.g., "MSAL refresh token expired — re-run with `--reauth`"). Already scoped.

---

## Connect-Style Framing (Specific Features)

Microsoft Connect ("impact framing") rewards: *what shipped / what was the impact / who benefited / what was your specific contribution vs the team's.* Features that directly support this:

- **Outcome-verb-first sentences** (above) — naturally maps to Connect's "deliverables" framing.
- **Per-entry citations** — Connect requires evidence; pre-attached PR/WI URLs make Connect-writing a copy-paste.
- **Monthly auto-rollup at file boundaries** (deferred to v1.x) — the per-quarter / per-half / per-year aggregations Connect actually consumes.
- **Distinction between "I drove" vs "I contributed to"** — when summarizing, the LLM should preserve agency markers (organizer of meeting, author of PR, decision-maker on thread) vs participation. This shows up as the difference between "Drove resolution of incident X (PR 12345)" and "Reviewed PR 12345."

What *not* to do for Connect support:
- Don't auto-classify by "Connect category" — those categories shift, and LLM classification will drift; Mihir does this judgment manually at review time.
- Don't generate a "Connect draft" — that's a separate annual ritual and benefits from human editorial control. The journal is the *source*, not the *product*.

---

## Feature Dependencies

```
[Multi-source pull (Teams/Outlook/Cal/ADO)]
    └──requires──> [MSAL/Entra auth]
[Local session capture]
    └──requires──> [Deterministic pre-filter on JSONL/session-state]
                       └──requires──> [Knowledge of session-file schema]
[AI summarization]
    └──requires──> [Pre-filter outputs from all sources merged into a digest]
    └──requires──> [Copilot CLI installed & authenticated for the script's user context]
[Outcomes-first inclusion bar]
    ├──requires──> [Layer 1 deterministic pre-filter]
    └──requires──> [Layer 2 outcome-framing prompt]
[Catch-up/backfill]
    └──requires──> [Persisted last-successful-run timestamp]
    └──requires──> [Per-day partitioning of the data window]
[Failure → Teams Notes-to-Self]
    └──requires──> [Graph auth (already required by Teams pull)]
[Append to monthly markdown]
    └──requires──> [Dated entries (trivial)]
    └──requires──> [Append-only discipline (skip if date already present)]
[Phone read-access]
    └──requires──> [OneDrive sync of the journal folder]
[Connect-style framing]
    └──enhances──> [AI summarization]
    └──requires──> [Linkbacks to artifacts]
[Per-source status header]
    └──enhances──> [Failure observability]
[Dry-run preview]
    └──enhances──> [Outcomes-first inclusion bar (calibration)]

[Real-time streaming] ──conflicts──> [One-run-per-day model + Copilot CLI quota]
[Sentiment tracking] ──conflicts──> [Outcomes-first / no-fluff design]
[Auto-categorization tags] ──conflicts──> [Markdown-portability / future-grep simplicity]
```

### Dependency Notes

- **All pulls require MSAL auth:** auth must be the very first thing built and validated; without a stable refresh-token loop everything else is academic.
- **AI summarization sits on top of the merged digest:** the deterministic pre-filter is the contract. The LLM should never be asked to filter — only to reframe.
- **Append-only is a hard invariant** that depends on every write path checking "does this date already exist?" before writing. Cheap to enforce, expensive if forgotten (corrupts the trust property).
- **Catch-up depends on a single durable state file** (last-successful-run timestamp). Loss of that file isn't catastrophic — worst case is one day of double-write or one day of skip — but it should live in a known location and be rewritten atomically.
- **Real-time streaming and one-run-per-day are mutually exclusive** by design; pick one and don't drift.

---

## MVP Definition

### Launch With (v1)

The minimum that delivers the Core Value: a real, dated, low-fluff record that survives memory loss.

- [ ] **MSAL/Entra auth** with cached refresh token — without this, nothing works
- [ ] **Daily Task Scheduler trigger** at 5:30pm with catch-up logic (≤7 days)
- [ ] **Multi-source pull**: Teams (sent + @mentions), Outlook (substantive sent/replied), Calendar (attended), ADO (PRs authored, PRs reviewed substantively, WI updates)
- [ ] **Local session pre-filter**: Claude Code JSONLs + Copilot CLI session-state → prompts/files/commands/timerange
- [ ] **Layer 1 deterministic pre-filter**: drop the noise patterns above (acks, auto-templates, declined meetings, drive-by approvals, abandoned sessions)
- [ ] **Copilot CLI summarization** with the outcomes-first / no-fluff prompt and citation requirement
- [ ] **Append to `<OneDrive>/work-journal/YYYY/MM.md`** with append-only date-existence check
- [ ] **Per-source status line** in the entry header
- [ ] **Failure → Teams Notes-to-Self** message via Graph
- [ ] **Dry-run preview mode** (`--dry-run`) so Mihir can calibrate the inclusion bar before trusting it

### Add After Validation (v1.x)

Once daily entries are landing reliably and Mihir has 4–8 weeks of journal to read back from.

- [ ] **Monthly auto-rollup** at the bottom of each `MM.md` ("Month summary" block written on first run of the new month) — trigger when manual review at month-end becomes a chore
- [ ] **Tunable inclusion bar** via a simple config (length thresholds, attendee-count thresholds) — trigger when Mihir notices a specific filter is too aggressive or too lax
- [ ] **PR-review nuance** distinguishing "drive-by approve" from "substantive review" with finer signal (e.g., comments-per-file ratio) — trigger when current heuristic misses important review work
- [ ] **Re-summarize a single past day** with `--rewrite-date YYYY-MM-DD` (escape hatch for when a day was clearly summarized wrong) — trigger when first miscategorization is noticed; manual edit is the workaround until then

### Future Consideration (v2+)

Defer until the daily journal is durable and the read-back use case (Connect) has been exercised at least once.

- [ ] **Quarterly auto-rollup / Connect-prep digest** — defer because mid-year and Connect are infrequent enough that a manual pass over the journal is cheap and gives Mihir editorial control over the framing
- [ ] **Obsidian-on-OneDrive read enhancement** — defer; this is a *user choice*, not a feature to build (just point Obsidian at the folder)
- [ ] **Smarter session-file mining** (e.g., extracting the *commit messages* of work done during a Claude Code session, not just files modified) — defer; first-cut prompts/files/commands proves enough signal
- [ ] **Cross-source linking** ("this PR connects to that meeting") — defer; LLM-inferred linking is unreliable and the journal-as-flat-text already supports manual cross-reference
- [ ] **Local search UI** — defer indefinitely; OneDrive search + VS Code grep are sufficient

---

## Feature Prioritization Matrix

| Feature | User Value | Implementation Cost | Priority |
|---------|------------|---------------------|----------|
| MSAL/Entra auth + refresh-token cache | HIGH | MEDIUM | P1 |
| Daily Task Scheduler trigger + catch-up (≤7 days) | HIGH | MEDIUM | P1 |
| Multi-source pull (Teams/Outlook/Cal/ADO) | HIGH | MEDIUM | P1 |
| Local session pre-filter (Claude Code + Copilot CLI) | HIGH | MEDIUM | P1 |
| Layer 1 deterministic noise filter | HIGH | LOW | P1 |
| Copilot CLI summarization with outcomes-first prompt | HIGH | MEDIUM | P1 |
| Append-only monthly markdown writes | HIGH | LOW | P1 |
| Per-source status header in each entry | MEDIUM | LOW | P1 |
| Failure → Teams Notes-to-Self | HIGH | LOW | P1 |
| Dry-run preview | MEDIUM | LOW | P1 |
| Linkbacks/citations to PR/WI/email | HIGH | LOW | P1 |
| Substantive-thread detection (Teams) | MEDIUM | HIGH | P2 |
| PR-review substance distinction (ADO) | MEDIUM | MEDIUM | P2 |
| Monthly auto-rollup | MEDIUM | MEDIUM | P2 |
| Tunable inclusion-bar config | LOW | LOW | P2 |
| `--rewrite-date` escape hatch | LOW | LOW | P2 |
| Quarterly / Connect-prep rollup | MEDIUM | MEDIUM | P3 |
| Cross-source linkage inference | LOW | HIGH | P3 |
| Local search UI | LOW | HIGH | P3 (unlikely) |
| Sentiment / mood tracking | NEGATIVE | LOW | DON'T BUILD |
| Goal/OKR auto-linkage | NEGATIVE | HIGH | DON'T BUILD |
| Real-time streaming | NEGATIVE | HIGH | DON'T BUILD |
| Auto-tagging / categorization | NEGATIVE | MEDIUM | DON'T BUILD |
| Web UI / dashboard | NEGATIVE | HIGH | DON'T BUILD |
| Activity counts ("47 emails sent") | NEGATIVE | LOW | DON'T BUILD |
| Cloud runner | NEGATIVE | MEDIUM | DON'T BUILD (already Out of Scope) |
| Multi-user share | NEGATIVE | HIGH | DON'T BUILD (already Out of Scope) |

**Priority key:**
- P1: Must have for launch (delivers the Core Value)
- P2: Should have, add when the daily-journal habit is proven and a specific gap is felt
- P3: Future consideration; revisit only after Connect-cycle exercise validates the journal
- DON'T BUILD: explicitly anti-feature; reasons documented above

---

## Competitor Feature Analysis

| Feature | Range / Geekbot | Reflect / Mem.ai | Brag-document tradition | Our Approach |
|---------|-----------------|------------------|-------------------------|--------------|
| Multi-source activity pull | Yes (Slack/Jira/GitHub/Cal) — team-shared | No — manual capture | N/A — manual | Yes, single-user, including local AI sessions (unique angle) |
| AI summarization | Some (Range AI summary of check-ins) | Yes (GPT-4 in Reflect) | N/A | Yes, via Copilot CLI; outcomes-first prompt |
| Daily prompts to user | Yes — explicit asks | Optional | Manual habit | No — fully unattended (key differentiator) |
| Mood / sentiment | Yes | Sometimes | No | No (anti-feature) |
| Multi-user shared | Yes (team standup) | Per-user notes | Personal | Strictly personal (anti-feature for shared) |
| Dated record | Yes | Yes | Yes (core property) | Yes — append-only monthly markdown |
| Linkbacks to artifacts | Partial | Manual | Manual | Yes, pre-attached citations from source data |
| Connect/review-export | Range generates digest views | Manual | Yes (the whole point) | Markdown is the export; manual mining at review time |
| Phone access | Native apps | Native apps | Whatever the doc lives in | OneDrive app on flat markdown |
| On-device / private | Cloud SaaS | Cloud SaaS | Whatever you choose | Fully local + work-OneDrive (no third-party SaaS) |
| Captures local AI sessions | No | No | No | **Yes — unique to this tool** |
| Anti-inflation discipline | Weak (team visibility encourages padding) | N/A | Strong (Julia Evans: "make it sound exactly as good as it is") | Strong — explicit prompt constraints + deterministic pre-filter |

The closest competitor by *mechanism* is Range; the closest competitor by *spirit* is the brag-document tradition. This tool is positioned as **brag-document discipline + Range-style automation, single-user, on-device, including the AI-coding surface that no SaaS tool can see.**

---

## Sources

- Julia Evans, "Get your work recognized: write a brag document" — https://jvns.ca/blog/brag-documents/ (HIGH confidence; foundational reference for engineer journals & review prep, including the "make it sound exactly as good as it is" anti-inflation principle)
- Range product page — https://www.range.co/ (MEDIUM confidence on specific filtering mechanics; HIGH confidence on the async-check-in / multi-integration model and team-sharing design)
- Reflect product page — https://reflect.app/ (LOW-MEDIUM confidence; confirmed AI summarization / GPT-4 features but not specific journal-from-firehose mechanics)
- Project context: `C:/Users/mihirheda/source/repos/work-journal/.planning/PROJECT.md` (HIGH confidence; primary requirements & constraints document)
- Industry pattern knowledge (training-data-derived; LOW-MEDIUM confidence individually, MEDIUM in aggregate where multiple tools converge): async-standup tools (Geekbot, Standuply, Friday, DailyBot), AI-summarization anti-patterns (vague-verb inflation, hallucinated linkage), engineering-journaling traditions (Lara Hogan accomplishment journal, "learn in public" by swyx)

---
*Feature research for: automated personal work-journal pipeline (Microsoft 365 + ADO + local AI sessions, Copilot CLI summarization, OneDrive output)*
*Researched: 2026-05-07*
