"""Sequential execution of the configured review phases."""

from __future__ import annotations

import json
import time
from dataclasses import replace

from pr_auto_reviewer.domain.exceptions.advisor_blocked_error import AdvisorBlockedError
from pr_auto_reviewer.domain.exceptions.max_turns_exceeded_error import (
    MaxTurnsExceededError,
)
from pr_auto_reviewer.domain.exceptions.review_budget_exhausted_error import (
    ReviewBudgetExhaustedError,
)
from pr_auto_reviewer.domain.exceptions.unparseable_review_response_error import (
    UnparseableReviewResponseError,
)
from pr_auto_reviewer.domain.messages.commands.run_agent_conversation_command import (
    RunAgentConversationCommand,
)
from pr_auto_reviewer.domain.messages.events.phase_completed_event import (
    PhaseCompletedEvent,
)
from pr_auto_reviewer.domain.value_objects.conversation_prompt import (
    ConversationPrompt,
)
from pr_auto_reviewer.domain.value_objects.conversation_purpose import (
    ConversationPurpose,
)
from pr_auto_reviewer.domain.value_objects.phase_result import PhaseResult
from pr_auto_reviewer.domain.value_objects.phase_sequence_checkpoint import (
    PhaseSequenceCheckpoint,
)
from pr_auto_reviewer.domain.value_objects.review_execution_context import (
    ReviewExecutionContext,
)
from pr_auto_reviewer.domain.value_objects.review_execution_control import (
    ReviewExecutionControl,
)
from pr_auto_reviewer.domain.value_objects.review_interaction_context import (
    ReviewInteractionContext,
)
from pr_auto_reviewer.domain.value_objects.review_phase import ReviewPhase
from pr_auto_reviewer.domain.value_objects.review_plan import ReviewPlan
from pr_auto_reviewer.domain.value_objects.sub_agent_role import SubAgentRole

from .multi_phase_review_dependencies import MultiPhaseReviewDependencies
from .phase_adjudication_request import PhaseAdjudicationRequest
from .phase_adjudicator import PhaseAdjudicator
from .phase_prompt_request import PhasePromptRequest
from .phase_run_data import PhaseRunData
from .phase_run_request import PhaseRunRequest
from .phase_sequence_state import PhaseSequenceState
from .review_outcome_assembler import ReviewOutcomeAssembler
from .review_telemetry import ReviewTelemetry


class PhaseSequenceRunner:
    """Run phases and hand immutable evidence to the outcome assembler."""

    def __init__(
        self,
        dependencies: MultiPhaseReviewDependencies,
        adjudicator: PhaseAdjudicator | None = None,
        assembler: ReviewOutcomeAssembler | None = None,
        started: list[int] | None = None,
    ) -> None:
        self._dependencies = dependencies
        self._adjudicator = adjudicator or PhaseAdjudicator(dependencies)
        self._assembler = assembler or ReviewOutcomeAssembler(dependencies)
        self._telemetry = ReviewTelemetry(dependencies.logger)
        self._started = started if started is not None else [0]

    def run(
        self,
        plan: ReviewPlan,
        context: ReviewExecutionContext,
        initial_feedback: str = "",
    ):
        """Run every phase in order and assemble the resulting review."""
        state = PhaseSequenceState(plan, context, initial_feedback, self._started)
        checkpoint = (
            context.execution_control.checkpoint
            if context.execution_control is not None
            else None
        )
        state.restore(checkpoint)
        state.next_brief = state.next_brief or self._initial_brief(plan, context)
        start_index = checkpoint.phase_index if checkpoint is not None else 0
        for index, phase in enumerate(plan.phases):
            if index < start_index:
                continue
            try:
                result = self._run_iteration(state, index, phase, len(plan.phases))
            except ReviewBudgetExhaustedError:
                self._dependencies.logger.warning(
                    f"Conversation budget exhausted before phase {phase.phase_name}"
                )
                break
            self._record_phase(state, index, phase, result)
        data = PhaseRunData(
            items=tuple(state.items),
            phase_results=tuple(state.phase_results.items()),
            last_phase_result=state.last_phase_result,
            suggestions_phase_result=self._suggestion_source(
                plan, state.phase_results, state.last_phase_result
            ),
        )
        return self._assembler.assemble(data, context, plan)

    def _run_iteration(
        self,
        state: PhaseSequenceState,
        index: int,
        phase: ReviewPhase,
        total_phases: int = 0,
    ) -> PhaseResult:
        assignment = getattr(state.plan, "manager_brief", "") or state.next_brief
        prompt = self._prompt(
            PhasePromptRequest(
                plan=state.plan,
                phase=phase,
                assignment=assignment,
                feedback=state.initial_feedback,
                previous_findings=state.previous_findings,
            )
        )
        existing_ids = state.context.existing_item_ids | frozenset(
            item.id for item in state.items if item.id
        )
        coverage = state.context.changed_files if index == 0 else ()
        execution_control = state.context.execution_control
        checkpoint = (
            execution_control.checkpoint if execution_control is not None else None
        )
        if (
            execution_control is not None
            and checkpoint is not None
            and checkpoint.phase_index != index
        ):
            execution_control = replace(execution_control, checkpoint=None)
        sequence_checkpoint = PhaseSequenceCheckpoint(
            phase_name=phase.phase_name,
            phase_index=index,
            completed_turn=0,
            completed_phase_results=tuple(state.phase_results.values()),
            completed_findings=tuple(state.items),
            next_phase_brief=state.next_brief,
            accumulated_praise=(),
            accumulated_suggestions=(),
        )
        request = PhaseRunRequest(
            phase=phase,
            prompt=prompt,
            state=state,
            coverage=coverage,
            existing_ids=existing_ids,
            phase_index=index,
            total_phases=total_phases,
            execution_control=execution_control,
            sequence_checkpoint=sequence_checkpoint,
        )
        result = self._run_phase(request)
        rerun = lambda corrected, ids: self._run_phase(
            replace(
                request,
                prompt=corrected,
                existing_ids=request.existing_ids | ids,
                continuation_messages=(),
                execution_control=self._clear_checkpoint(request.execution_control),
            )
        )
        return self._adjudicator.adjudicate(
            phase,
            PhaseAdjudicationRequest(
                phase_result=result,
                context=state.context,
                prompt=prompt,
                assignment=assignment,
                rerun=rerun,
            ),
        )

    def _run_phase(self, request: PhaseRunRequest) -> PhaseResult:
        """Run one conversation with bounded phase retries."""
        tool = self._tool_for(request.state)
        for attempt in range(max(1, self._dependencies.max_retries)):
            if self._budget_exhausted(request.state):
                raise ReviewBudgetExhaustedError("Review conversation budget exhausted")
            request.state.started[0] += 1
            phase_request = (
                request
                if attempt == 0
                else replace(
                    request,
                    execution_control=self._clear_checkpoint(request.execution_control),
                )
            )
            started_at = time.perf_counter()
            try:
                result = self._dispatch_phase(phase_request, tool)
            except Exception as exc:
                self._record_attempt(
                    request,
                    attempt,
                    time.perf_counter() - started_at,
                    None,
                    type(exc).__name__,
                    exc,
                )
                if not isinstance(
                    exc,
                    (
                        MaxTurnsExceededError,
                        UnparseableReviewResponseError,
                        AdvisorBlockedError,
                    ),
                ):
                    raise
                if attempt == self._dependencies.max_retries - 1:
                    raise
                tool = self._tool_for(request.state)
            else:
                self._record_attempt(
                    request,
                    attempt,
                    time.perf_counter() - started_at,
                    result,
                    "completed",
                )
                return result
        raise RuntimeError("Unreachable: max_retries must be positive")

    def _record_attempt(
        self,
        request: PhaseRunRequest,
        attempt: int,
        elapsed_seconds: float,
        result: PhaseResult | None,
        outcome: str,
        error: Exception | None = None,
    ) -> None:
        context = request.state.context
        partial = getattr(error, "partial_metrics", ())
        turns, read_file_calls, run_snippet_calls = (
            partial if isinstance(partial, tuple) and len(partial) == 3
            else (0, 0, 0)
        )
        self._telemetry.record_phase_attempt(
            review_session=context.review_session,
            phase_name=request.phase.phase_name,
            phase_index=request.phase_index,
            attempt=attempt + 1,
            elapsed_seconds=elapsed_seconds,
            turns=getattr(result, "turn_count", turns),
            read_file_calls=getattr(result, "read_file_calls", read_file_calls),
            run_snippet_calls=getattr(result, "run_snippet_calls", run_snippet_calls),
            outcome=outcome,
        )

    def _dispatch_phase(self, request: PhaseRunRequest, tool: object) -> PhaseResult:
        context = request.state.context
        return self._dependencies.command_bus.dispatch(
            RunAgentConversationCommand(
                system_prompt=request.prompt,
                repo_path=context.repo_path,
                changed_files=list(context.changed_files),
                coverage_files=tuple(request.coverage),
                continuation_messages=request.continuation_messages,
                model=context.model.strip(),
                tool_execution=tool,
                phase_name=request.phase.phase_name,
                phase_index=request.phase_index,
                total_phases=request.total_phases,
                subagent_role=(
                    request.phase.role.role if request.phase.role is not None else ""
                ),
                existing_item_ids=request.existing_ids,
                review_session=context.review_session,
                purpose=self._purpose(request.phase),
                execution_control=request.execution_control,
                sequence_checkpoint=request.sequence_checkpoint,
            )
        )

    @staticmethod
    def _clear_checkpoint(
        execution_control: ReviewExecutionControl | None,
    ) -> ReviewExecutionControl | None:
        if execution_control is None or execution_control.checkpoint is None:
            return execution_control
        return replace(execution_control, checkpoint=None)

    def _tool_for(self, state: PhaseSequenceState) -> object:
        return self._dependencies.tool_factory(
            state.context.repo_path,
            list(state.context.changed_files),
            state.context.base_sha,
        )

    def _budget_exhausted(self, state: PhaseSequenceState) -> bool:
        limit = self._dependencies.max_conversations
        return limit is not None and state.started[0] >= limit

    def _record_phase(
        self,
        state: PhaseSequenceState,
        index: int,
        phase: ReviewPhase,
        result: PhaseResult,
    ) -> None:
        self._accumulate(state.items, state.phase_results, result, phase.phase_id)
        state.last_phase_result = result
        self._publish_phase(phase, result, len(state.items))
        state.previous_findings = self._findings_text(state.items)
        if self._manager_required(state, index):
            state.next_brief = self._next_brief(state, index)

    def _manager_required(self, state: PhaseSequenceState, index: int) -> bool:
        return (
            self._dependencies.manager is not None
            and index < len(state.plan.phases) - 1
        )

    def _next_brief(self, state: PhaseSequenceState, index: int) -> str:
        manager = self._dependencies.manager
        assert manager is not None
        phase = state.plan.phases[index + 1]
        return manager.brief(
            phase=phase,
            findings_summary=state.previous_findings,
            interaction=ReviewInteractionContext(
                review_session=state.context.review_session,
                pr_identifier_service=state.context.pr_identifier_service,
            ),
        )

    @staticmethod
    def _accumulate(
        items: list,
        results: dict[str, PhaseResult],
        result: PhaseResult,
        phase_id: str,
    ) -> None:
        keys = {(item.file_path or "", item.description) for item in items}
        items.extend(PhaseSequenceRunner._new_items(result.items, keys))
        results[phase_id] = result

    @staticmethod
    def _new_items(items: list, keys: set[tuple[str, str]]) -> list:
        added = []
        for item in items:
            key = (item.file_path or "", item.description)
            if key not in keys:
                added.append(item)
                keys.add(key)
        return added

    def _prompt(self, request: PhasePromptRequest) -> str:
        renderer = self._dependencies.prompt_renderer
        if renderer is None:
            parts = (
                request.feedback,
                request.assignment,
                request.phase.role_brief(),
                request.plan.methodology,
                request.phase.system_prompt,
            )
            prompt = "\n\n".join(part for part in parts if part)
        else:
            prompt = renderer.render(
                ConversationPrompt.PHASE,
                {
                    "feedback": request.feedback,
                    "assignment": request.assignment,
                    "role_brief": request.phase.role_brief(),
                    "methodology": request.plan.methodology,
                    "system_prompt": request.phase.system_prompt,
                },
            ).content
        return prompt.replace(
            "__PREVIOUS_FINDINGS__",
            request.previous_findings or "No findings from prior phases.",
        )

    def _initial_brief(self, plan: ReviewPlan, context: ReviewExecutionContext) -> str:
        manager = self._dependencies.manager
        if manager is None or not plan.phases or plan.manager_brief:
            return ""
        phase = plan.phases[0]
        return manager.brief(
            phase=phase,
            findings_summary="(Review start — no findings recorded yet.)",
            interaction=ReviewInteractionContext(
                review_session=context.review_session,
                pr_identifier_service=context.pr_identifier_service,
            ),
        )

    @staticmethod
    def _suggestion_source(
        plan: ReviewPlan,
        results: dict[str, PhaseResult],
        last: PhaseResult | None,
    ) -> PhaseResult | None:
        selected = getattr(plan, "suggestions_phase_id", None)
        return results.get(selected) or last if selected else last

    @staticmethod
    def _findings_text(items: list) -> str:
        return json.dumps(
            [
                {"file": item.file_path, "description": item.description}
                for item in items
            ],
            indent=2,
        )

    @staticmethod
    def _purpose(phase: ReviewPhase) -> ConversationPurpose:
        role = phase.role.role if phase.role is not None else None
        if role == SubAgentRole.ENGINEER:
            return ConversationPurpose.ENGINEER_PHASE
        if role == SubAgentRole.ARCHITECT:
            return ConversationPurpose.ARCHITECT_PHASE
        return ConversationPurpose.REVIEWER_PHASE

    def _publish_phase(
        self, phase: ReviewPhase, result: PhaseResult, total: int
    ) -> None:
        event = PhaseCompletedEvent(
            phase_name=phase.phase_name,
            phase_result=result,
            total_findings=total,
        )
        if self._dependencies.event_bus is not None:
            self._dependencies.event_bus.publish(event)
            return
        self._dependencies.command_bus.dispatch(event)
