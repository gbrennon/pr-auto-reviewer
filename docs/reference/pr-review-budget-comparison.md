# PR review budget comparison

This note compares four external reviewers with the `pr-auto-reviewer`
exhaustion incident observed on PR #344.

## Findings from the PR #344 run

Before the parser fix, the Bug Hunt phase repeatedly emitted structured
`run_snippet` calls such as `{"args": {"snippet": "print(1+1)"}}`, but the tool
result was `status=ok`, empty `stdout`, empty `stderr`, and `exit_code=0`.

`TurnParserService._extract_dict_args()` had no `run_snippet` mapping, so it
passed the string representation of the argument dictionary to Python. The
model then spent its remaining exploration turns probing a tool that appeared
to work but produced no evidence. The advisor correctly rejected the resulting
zero-execution approval; the advisor was not the root cause.

The fix maps `run_snippet` arguments (`snippet`, `code`, and `args`) in
`src/pr_auto_reviewer/application/services/turn_parser_service.py`.
Regression tests exercise the parser through the real
`ExplorationToolService`, including successful output and a nonzero Python
failure.

The post-fix live run reached a valid Bug Hunt — Diff approval with the exact
PR head and then paused in Bug Hunt — Branch at the configured active-duration
boundary. That is a resumable pause, not a hard review-budget exhaustion.

## External implementations

### PR-Agent

Source: <https://github.com/The-PR-Agent/pr-agent>

- One completion per review; large diffs use bounded independent chunks.
- Model-bound token budgets and a 120-second request timeout.
- Classified same-model retries plus finite fallback models.
- Successful chunks are retained and only pending chunks are retried.
- Adaptation: retry unfinished work units, not the whole review; keep verified
  chunks; retain fail-closed publication for this project.

### autonomous-pr-review-agent

Source: <https://github.com/rajshrinivasan/autonomous-pr-review-agent>

- Finite LangGraph DAG: context, routing, three parallel specialists,
  synthesis, and HITL/post.
- No review-wide turn/tool/time budget; per-call token limits.
- PostgreSQL checkpointing supports HITL pause/resume.
- Adaptation: keep explicit phase boundaries and durable pause/resume, but add
  independent application budgets and stale-SHA/claim checks.

### PR_ReviewAgent

Source: <https://github.com/VinayParmar555/PR_ReviewAgent>

- Finite LangGraph DAG: diff analysis, two parallel detectors, and a judge.
- Five-attempt retries for selected transient provider errors.
- 120-second request timeout; no global duration budget.
- Adaptation: separate transport retries from semantic retries; debit every
  attempt against a parent budget.

### mastra-pr-reviewer

Source: <https://github.com/zengenuity/mastra-pr-reviewer>

- Two parallel analysis agents followed by one summarizer and publication.
- No tool-call loop, retry policy, or review budget.
- Context discovery caps files and truncates each file to 10,000 characters.
- Adaptation: bound context selection separately from execution; never treat
  missing context as valid empty evidence.

Detailed source reports from the cloned repositories are in
`/tmp/pr-review-research/`.

## Recommended adjustments

### P0 — keep the parser fix

Treat every model tool shape as a contract test from parser to the real
adapter. A successful adapter response with empty evidence must not be accepted
as proof that the requested operation ran.

### P1 — make budgets independent and observable

Keep separate finite ledgers for:

- active review seconds;
- model turns per phase;
- tool calls per phase;
- advisor, manager, verifier, and retry calls;
- provider retry attempts; and
- total review attempts.

Debit before each call, persist counters in the checkpoint, and log the
effective limits at review start. A resumed phase must restore only that phase's
counters; another phase must start with a fresh phase budget.

### P1 — stop spending turns on broken tools

When a required tool call returns empty or structurally suspicious evidence,
classify it as a tool-contract failure and issue one deterministic correction.
If the same contract failure repeats, stop the phase with a typed bounded
failure or pause; do not let the model burn the rest of the turn budget on
harness probes.

### P1 — split large phases into bounded work units

The external reviewers avoid long conversational exploration by using a DAG or
bounded diff chunks. For this architecture, retain the phase ports but partition
a large changed-file set into small owned work units. Persist completed,
validated units and resume only pending units after an advisor correction or
pause. Do not replay the entire phase transcript.

### P2 — do not raise the global turn cap blindly

The configured default is `LLM_MAX_TURNS=10`; the container caps it at 20
(`GuardrailScalingConfig.max_turns_cap`). The pre-fix failure was caused by the
parser defect, not evidence that 10 turns were intrinsically insufficient.
Raising the cap globally would make a silent tool failure slower and more
expensive.

First fix tool-contract validation and add per-phase telemetry; then measure
clean runs before changing the default. If clean large-PR runs still hit the
cap with valid tool evidence, raise only the phase/work-unit budget and keep
total active-time and retry caps unchanged.

### P2 — preserve fail-closed terminal behavior

A paused run is neither success nor failure. A hard budget exhaustion, invalid
verdict, or unverified finding must publish nothing and must not become
approval. Only a validated terminal review may clear the checkpoint and
publish.
