# Architecture

Durable architecture reference for the pr-auto-reviewer application.
This document describes *rules* — layer responsibilities, dependency
direction, and invariants that hold regardless of feature details.
Companion documents: `review-flow/review-flow-architecture.md` (runtime flow and
adapter wiring) and `verdict-event-mapping.md` (verdict-to-platform
event mapping).

---

## 1. Hexagonal Boundaries

The application is built as a hexagonal (ports & adapters) architecture
with four layers. Dependencies point **inward** — inner layers never
import from outer ones.

```
Domain ──── Application ──── Infrastructure ──── Presentation
  |              |                |                    |
entities      use cases       HTTP/LLM/FS            CLI/daemon
value objs    ports           adapters               DI wiring
```

| Dependency rule | Enforced by |
|---|---|
| Domain + Application import nothing from Infrastructure or Presentation | repository grep: `grep -r "infrastructure\|presentation" src/pr_auto_reviewer/domain src/pr_auto_reviewer/application` |
| App I/O: application outbound ports; diagnostics: domain-owned `LoggerPort` | Port directories |
| Infrastructure implements ports; it never defines new public interfaces Application depends on | code review |
| Dependency injection happens only in the presentation layer's composition root | `presentation/composition_root.py` |

---

## 2. Layer Responsibilities

### 2.1 Domain

Pure business logic with no concrete I/O. Diagnostic output uses the
domain-owned `LoggerPort`; infrastructure owns its Python logging adapter.

`LoggerPort` operations accept one formatted message. Linux priorities are
`emerg` (0), `alert` (1), `crit` (2), `err` (3), `warning` (4),
`notice` (5), `info` (6), and `debug` (7). `notice` is the default
threshold; the debug configuration overrides it.

- **Entities** — mutable-free state with behavior (`ReviewFinding`, `PullRequest`).
- **Value objects** — `frozen=True` dataclasses (`CodeReview`,
  `ReviewVerdict`, `ItemSeverity`, `PullRequestDiff`, …). Mutation means
  `dataclasses.replace()`, never attribute assignment. Frozen objects
  must not gain mutable fields or side-effectful `__post_init__`.
- **Domain services** — stateless validators/factories
  (`ReviewFindingFactory`, `IssueCommandParser`, …).
- **Messages** — commands (intent) and events (facts) that cross
  application boundaries.
- **Agent phase model** — `SubAgent` roles, `ReviewPlan`, `ReviewPhase`,
  `PhaseResult`, tool-call primitives. A `ReviewPlan` names the ordered
  phases and, via `suggestions_phase_id`, which phase's suggestions feed
  the final review.
- **Exceptions** — hierarchy rooted at `DomainError`.

### 2.2 Application

Orchestration only — it decides *what* to do, never *how* the outside
world does it.

- **Use cases / services** — inbound ports (use-case interfaces) and their
  implementations; they coordinate domain objects and dispatch commands.
- **Outbound ports** — `Protocol` classes declaring the I/O the
  application needs (changeset fetch, LLM review, review publish,
  persistence, conversation logging, …). Method signatures are contracts.
- Each use-case service implements an inbound `Protocol` with exactly
  one public operation: `execute`.
- **Serializers / handlers** — turn domain objects into payloads or
  react to events.

An application service never instantiates an infrastructure object; it
receives port implementations through its constructor.

### 2.3 Infrastructure

Adapters that implement the outbound ports, plus concrete
implementations of infrastructure concerns:

- Git host clients (Forgejo/Codeberg, GitHub) and their publishers/readers.
- LLM adapters (OpenAI-compatible) and prompt fragments/renderers.
- Persistence (JSON file repository, rate-limit/token/state stores).
- Command bus, conversation logger, tool execution, notifiers.
- Diagnostic logging (`PythonLoggerAdapter`) and event logging
  (`EventLoggerAdapter`), both using the domain-owned `LoggerPort`.

An adapter owns platform-specific details (endpoints, headers, quirks)
behind its port. When a port signature changes, every adapter and every
test fake implementing it must change in the same commit.

### 2.4 Presentation

Entry points only:

- CLI runner and polling daemon.
- The DI container and composition root — the **only** place concrete
  implementations are wired to ports.

---

## 3. Review Pipeline (End to End)

1. CLI/daemon constructs a `ReviewPullRequestCommand` and invokes the
   review use case.
2. The use case loads the PR and fetches the diff. Before normal review
   phases run, it audits the complete historical set of findings and
   suggestions from every persisted `CodeReview` snapshot.
3. The audit returns lifecycle projections while preserving each record's
   immutable evidence, source section, and ID. `created` records become
   `open` when they remain present on the next audit, or `resolved` only
   with positive proof. `resolved` and `dismissed` records are terminal.
4. The use case composes the review context/prompt, then runs the review
   plan: the multi-phase orchestrator walks `plan.phases`, and for each
   phase runs an agent conversation (multi-turn LLM loop with tool access:
   read_file, search_codebase, list_directory, run_git).
5. Each phase yields a `PhaseResult` (items, verdict, reason, summary,
   suggestions, praise). New findings and suggestions receive `created`
   status before publication.
6. The aggregator deduplicates only within the new review. It must not
   match a new record to a terminal historical ID; recurrence is represented
   by a new ID.
7. Findings verification drops items that do not survive re-checking
   against source.
8. The publisher renders the body and posts a formal review or comment
   (platform-specific), and the use case persists the PR without discarding
   prior `CodeReview` snapshots.

### Review-item lifecycle

The lifecycle projection is shared by findings and suggestions. Its status
labels are rendered as `CREATED`, `OPEN`, `RESOLVED`, or `DISMISSED`.
`RESOLVED` and `DISMISSED` are terminal; they are still included in
all-history audits, but cannot be reopened. A recurrence after a terminal
status is a genuinely new record with a new ID, not a transition on the old
record. The latest transition explanation is retained with the lifecycle
and rendered when the current output model exposes it.

### Suggestion Policy

`CodeReview.suggestions` is **architecture-only**: the plan's
`suggestions_phase_id` names the phase whose `llm_suggestions` populate
the final suggestions (in the production plan, the architecture phase).
The other phases emit no suggestions, and rejected/dropped items are never
promoted into suggestions — a suggestion is an improvement (design,
coupling, patterns, layering), never a re-stated issue.

Suggestions are persisted alongside findings as actionable historical
records. They are included in the pre-review all-history audit, including
terminal suggestions, while genuinely new suggestions enter the lifecycle
as `created`. A suggestion keeps its source section and ID; the Auditor
does not convert it into a finding or reuse a terminal ID.

### Sub-Agent Phases

Each phase is a `ReviewPhase` whose `system_prompt` comes from a prompt
fragment (`infrastructure/fragments/content/universal/*.md`). Roles are
expressed through these prompts AND the `SubAgent` role classes in the
domain model, which now attach to phases via `ReviewPhase.role` and are
composed into the phase prompt as a role brief.

The **manager sub-agent plans every phase, including the first**: it
briefs the opening phase before any conversation starts and re-briefs
between phases (`MultiPhaseReviewOrchestrator._run_phases`). A static
`plan.manager_brief` is only a fallback when no manager is wired.

The **advisor observes every peer turn live** through a
`PhaseTurnObserver` wired into `AgentConversationService`, grading on
the S/A/B/C/D/F scale and interrupting drift with an in-conversation
correction. On a post-phase F the output is blocked and handed back to
the manager, who re-plans the task before the phase restarts — a restart
never replays a failed prompt.

The **teacher** role is the coaching layer formed by those manager tasks
and advisor feedback plus this documentation set; see
[teacher.md](../sub-agents/teacher.md).

To change what a sub-agent does, edit the phase fragment or the role's
page in `docs/sub-agents/`; to change which phase produces what, edit
the plan builder in `infrastructure/container/_core_services.py`.

The role team is documented per page in [docs/sub-agents/](../sub-agents/README.md):

- [manager](../sub-agents/manager.md) — plans, assigns, owns technical context
- [advisor](../sub-agents/advisor.md) — watches every turn, grades S/A/B/C/D/F,
  hands blockers to the manager
- [engineer](../sub-agents/engineer.md) — principal-engineer bug/security review
  incl. indirect callers; audits tests for bias
- [architect](../sub-agents/architect.md) — structure, coupling, anti-patterns
- [teacher](../sub-agents/teacher.md) — the coaching tone; expressed through
  manager tasks, advisor feedback, and transcripts

---

## 4. Core Invariants

1. **Domain value objects are frozen.** Unfreezing, mutable fields, or
   side-effectful `__post_init__` are breaking changes.
2. **Port signatures are contracts.** Renaming/adding/removing a method
   on an outbound port requires updating all adapters and test fakes.
3. **No silent defaults.** A `CodeReview` always carries an explicit
   `APPROVED` or `CHANGES_REQUESTED` verdict and a non-empty `reason`,
   `summary`, and `model_used`; `COMMENTED` is a pipeline failure and
   constructing one raises `ReviewVerdictError`.
4. **Verdict preservation.** When reconstructing a `CodeReview` from LLM
   output, always carry `verdict=review.verdict` — never hardcode an
   outcome. See `verdict-event-mapping.md`.
5. **Blocking threshold.** `ItemSeverity.is_blocking` (CRITICAL/MAJOR,
   or SECURITY category) decides whether a review is a formal
   `CHANGES_REQUESTED` case.
6. **Lifecycle history is lossless.** Every historical `CodeReview`
   snapshot and every actionable finding or suggestion remains auditable;
   lifecycle projection updates never replace immutable evidence.
7. **Terminal statuses stay terminal.** `RESOLVED` and `DISMISSED` cannot
   be reopened. A recurrence receives a new ID and is never matched to the
   terminal record by the Auditor.
8. **No comments, classes only.** Python source uses docstrings, not
   comments; behavior lives in classes, not standalone functions. See
   the AI guardrails file at the repo root.
9. **External contracts are verified upstream.** Platform API behavior
   (endpoints, headers, review payloads, rate-limit headers) matches the
   official docs; quirks the hosts actually exhibit are preserved, not
   "fixed" — documented in `review-flow/review-flow-architecture.md`.

---

## 5. Changing Things

| You want to… | Change |
|---|---|
| Tweak a review phase's instructions | The phase prompt fragment under `infrastructure/fragments/content/universal/` |
| Add/remove a review phase | The plan builder (prompt fragments + phase list); register the fragment |
| Change what suggestions contain | The suggestion phase prompt (fragment) + the orchestrator's suggestion source (`plan.suggestions_phase_id`) |
| Add an LLM capability | The agent conversation loop and its tool registry |
| Add a git-host | A new adapter set implementing the platform ports |
| Change persistence | The repository adapter — never the domain entity |
| Change wiring | The composition root / DI container |


Every change ships with tests and a full-suite run:

```bash
uv run pytest
```

That command will also show in terminal the test coverage report.
