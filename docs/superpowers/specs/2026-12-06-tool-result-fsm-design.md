# Tool-Result Conversation FSM

This design covers application-layer sub-agent tool handoff and its domain tests.

## Goal

Prevent conclusive-looking reviews when a sub-agent requested tools but the
application did not successfully execute, deliver, and collect the corresponding
tool results.

## Context

A review phase is a multi-turn conversation. The sub-agent emits a tool call, the
application executes the tool through `ToolExecutionPort`, appends the serialized
`ToolResult` to the conversation, and sends the updated context back to the same
sub-agent. A verdict is valid only after the phase's required exploration
evidence is satisfied.

The existing publication and advisor fixes do not replace this handoff guarantee.
The implementation must preserve isolated phase contexts, existing guardrails,
retries, advisor observation, and transcript persistence.

## Design

Model the conversation loop as an explicit finite-state machine:

```text
AwaitingModelTurn
  -> ToolRequested
  -> ToolExecuted
  -> ResultDelivered
  -> AwaitingModelTurn

AwaitingModelTurn -> Completed
AwaitingModelTurn -> Reprompting -> AwaitingModelTurn
```

Each tool cycle records the parsed `ToolCall`, the returned `ToolResult`, delivery
into `state.messages`, and the subsequent model turn. Existing application
services and ports remain the integration boundary; no external FSM framework is
introduced.

A verdict may transition to `Completed` only when the required tool exploration
evidence is present. A verdict without that evidence is reprompted or fails
closed under the existing bounded retry policy. An incomplete tool cycle cannot
produce `APPROVED`, `CHANGES_REQUESTED`, or publication.

Tool errors remain represented as `ToolResult` errors and remain visible to the
sub-agent. Existing repeated-call replay and guardrails continue to apply.
Exhausted retries produce an explicit unavailable or exhausted outcome.

Transcripts must preserve tool calls, results, delivery evidence, state
transitions, and final phase outcomes so a failed handoff is diagnosable.

## Testing

Tests will be written first and must cover:

1. Tool calls execute through the outbound port.
2. Returned results are serialized and appended to the next model context.
3. The next model turn can use the delivered result.
4. A verdict before a completed tool cycle is rejected or reprompted.
5. Tool execution failures remain visible and follow bounded failure handling.
6. A complete tool cycle permits a conclusive verdict.
7. Existing clean approved reviews still publish.
8. Domain-layer coverage remains 100 percent.

The full project quality gate remains:

```bash
python -m pytest tests/ -x -q
```

Domain coverage must be measured explicitly and must not decrease below 100 percent.
