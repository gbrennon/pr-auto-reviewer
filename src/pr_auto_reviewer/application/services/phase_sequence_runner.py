"""Sequential execution of the configured review phases."""

from __future__ import annotations

import json
from dataclasses import replace

from pr_auto_reviewer.application.dtos.phase_result_payload_codec import (
    PhaseResultPayloadCodec,
)
from pr_auto_reviewer.application.dtos.review_finding_payload_codec import (
    ReviewFindingPayloadCodec,
)
from pr_auto_reviewer.domain.exceptions.advisor_blocked_error import AdvisorBlockedError
from pr_auto_reviewer.domain.exceptions.max_turns_exceeded_error import (
    MaxTurnsExceededError,
)
from pr_auto_reviewer.domain.exceptions.review_budget_exhausted_error import (
    ReviewBudgetExhaustedError,
)
from pr_auto_reviewer.domain.exceptions.review_verdict_error import ReviewVerdictError
from pr_auto_reviewer.domain.exceptions.unparseable_review_response_error import (
    UnparseableReviewResponseError,
)
from pr_auto_reviewer.domain.messages.commands.run_agent_conversation_command import (
    RunAgentConversationCommand,
)
from pr_auto_reviewer.domain.messages.events.phase_completed_event import (
    PhaseCompletedEvent,
)
from pr_auto_reviewer.domain.messages.events.review_phase_started_event import (
    ReviewPhaseStartedEvent,
)
from pr_auto_reviewer.domain.value_objects.conversation_message import (
    ConversationMessage,
)
from pr_auto_reviewer.domain.value_objects.conversation_prompt import (
    ConversationPrompt,
)
from pr_auto_reviewer.domain.value_objects.conversation_purpose import (
    ConversationPurpose,
)
from pr_auto_reviewer.domain.value_objects.phase_result import PhaseResult
from pr_auto_reviewer.domain.value_objects.review_execution_context import (
    ReviewExecutionContext,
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
        self._started = started if started is not None else [0]

    def run(
        self,
        plan: ReviewPlan,
        context: ReviewExecutionContext,
        initial_feedback: str = "",
    ):
        """Run every phase in order and assemble the resulting review."""
        state = PhaseSequenceState(
            plan,
            context,
            initial_feedback,
            list(self._started),
        )
        self._restore_checkpoint_state(state)
        state.next_brief = state.next_brief or self._initial_brief(plan, context)
        start_index = (
            context.execution_control.phase_index
            if context.execution_control is not None
            else 0
        )
        for index, phase in enumerate(plan.phases):
            if index < start_index:
                continue
            result = self._run_iteration(state, index, phase)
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
    ) -> PhaseResult:
        assignment = (
            state.next_brief
            if self._dependencies.manager is not None
            else getattr(state.plan, "manager_brief", "")
        )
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
        continuation_messages = self._checkpoint_messages(state, index)
        request = PhaseRunRequest(
            phase,
            prompt,
            state,
            coverage,
            existing_ids,
            continuation_messages=continuation_messages,
            phase_index=index,
        )
        self._publish_phase_started(state, index, phase)
        result = self._run_phase(request)
        rerun = lambda corrected, ids: self._run_phase(
            replace(
                request,
                prompt=corrected,
                existing_ids=request.existing_ids | ids,
                continuation_messages=(),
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
                raise ReviewBudgetExhaustedError(
                    "Review conversation budget exhausted"
                )
            is_continuation = bool(request.continuation_messages) and (
                request.phase_index
                == request.state.context.execution_control.phase_index
                if request.state.context.execution_control is not None
                else False
            )
            if not is_continuation:
                request.state.started[0] += 1
            try:
                return self._dispatch_phase(request, tool)
            except MaxTurnsExceededError as error:
                if attempt == self._dependencies.max_retries - 1:
                    raise
                if error.conversation_messages:
                    request = replace(
                        request,
                        continuation_messages=error.conversation_messages,
                        continuation_turn=error.turn,
                        continuation_tool_calls=error.tool_calls,
                        continuation_demands_issued=error.demands_issued,
                        continuation_read_file_paths=error.read_file_paths,
                    )
                tool = self._tool_for(request.state)
            except (
                UnparseableReviewResponseError,
                AdvisorBlockedError,
            ):
                if attempt == self._dependencies.max_retries - 1:
                    raise
                tool = self._tool_for(request.state)
        raise RuntimeError("Unreachable: max_retries must be positive")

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
                total_phases=len(request.state.plan.phases),
                aggregate_state=self._aggregate_state(request.state),
                review_conversations=request.state.started[0],
                existing_item_ids=request.existing_ids,
                review_session=context.review_session,
                purpose=self._purpose(request.phase),
                continuation_turn=request.continuation_turn,
                continuation_tool_calls=request.continuation_tool_calls,
                continuation_demands_issued=request.continuation_demands_issued,
                continuation_read_file_paths=request.continuation_read_file_paths,
                execution_control=context.execution_control,
            )
        )

    @staticmethod
    def _aggregate_state(state: PhaseSequenceState) -> str:
        return json.dumps(
            {
                "items": [
                    ReviewFindingPayloadCodec.to_payload(item)
                    for item in state.items
                ],
                "phase_results": {
                    phase_id: PhaseResultPayloadCodec.to_payload(result)
                    for phase_id, result in state.phase_results.items()
                },
                "next_brief": state.next_brief,
                "previous_findings": state.previous_findings,
            },
            sort_keys=True,
        )

    def _restore_checkpoint_state(self, state: PhaseSequenceState) -> None:
        control = state.context.execution_control
        checkpoint = control.checkpoint if control is not None else None
        if checkpoint is None:
            return
        counters = dict(checkpoint.counters)
        state.started[0] = max(
            state.started[0],
            int(counters.get("review_conversations", 0)),
        )
        if not checkpoint.aggregate_state:
            return
        try:
            payload = json.loads(checkpoint.aggregate_state)
            state.items = [
                ReviewFindingPayloadCodec.from_payload(item)
                for item in payload.get("items", [])
                if isinstance(item, dict)
            ]
            state.phase_results = {
                phase_id: result
                for phase_id, value in payload.get("phase_results", {}).items()
                if isinstance(phase_id, str)
                and (
                    result := PhaseResultPayloadCodec.from_payload(value)
                ) is not None
            }
            state.previous_findings = str(
                payload.get("previous_findings", state.previous_findings)
            )
            state.next_brief = str(payload.get("next_brief", ""))
        except (TypeError, ValueError, json.JSONDecodeError) as error:
            raise ReviewVerdictError(
                "Review checkpoint aggregate state is invalid."
            ) from error
        prior_results = [
            state.phase_results.get(phase.phase_id)
            for phase in state.plan.phases[: control.phase_index]
        ]
        prior_results = [result for result in prior_results if result is not None]
        state.last_phase_result = prior_results[-1] if prior_results else None
        if state.last_phase_result is not None:
            state.suggestions_phase_result = state.last_phase_result


    def _checkpoint_messages(
        self,
        state: PhaseSequenceState,
        index: int,
    ):
        """Return saved messages when resuming the paused phase."""
        control = state.context.execution_control
        if control is None or control.phase_index != index or control.checkpoint is None:
            return ()
        return tuple(
            ConversationMessage(role=role, content=content)
            for role, content in control.checkpoint.messages
        )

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
            findings_summary=self._manager_findings(
                state.context, state.previous_findings
            ),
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

    def _initial_brief(
        self, plan: ReviewPlan, context: ReviewExecutionContext
    ) -> str:
        manager = self._dependencies.manager
        if manager is None or not plan.phases:
            return ""
        phase = plan.phases[0]
        return manager.brief(
            phase=phase,
            findings_summary=self._manager_findings(
                context, "(Review start — no findings recorded yet.)"
            ),
            interaction=ReviewInteractionContext(
                review_session=context.review_session,
                pr_identifier_service=context.pr_identifier_service,
            ),
        )
    @staticmethod
    def _manager_findings(
        context: ReviewExecutionContext, findings: str
    ) -> str:
        changed_files = "\n".join(f"- {path}" for path in context.changed_files)
        return f"Changed files in this review:\n{changed_files}\n\n{findings}"

    @staticmethod
    def _suggestion_source(
        plan: ReviewPlan, results: dict[str, PhaseResult], last: PhaseResult | None,
    ) -> PhaseResult | None:
        selected = getattr(plan, "suggestions_phase_id", None)
        return results.get(selected) or last if selected else last

    @staticmethod
    def _findings_text(items: list) -> str:
        return json.dumps(
            [{"file": item.file_path, "description": item.description} for item in items],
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

    def _publish_phase_started(
        self, state: PhaseSequenceState, index: int, phase: ReviewPhase
    ) -> None:
        event = ReviewPhaseStartedEvent(
            phase_name=phase.phase_name,
            phase_index=index,
            total_phases=len(state.plan.phases),
            subagent_role=phase.role.role if phase.role is not None else "reviewer",
            max_turns=0,
        )
        if self._dependencies.event_bus is not None:
            self._dependencies.event_bus.publish(event)

    def _publish_phase(self, phase: ReviewPhase, result: PhaseResult, total: int) -> None:
        event = PhaseCompletedEvent(
            phase_name=phase.phase_name,
            phase_result=result,
            total_findings=total,
        )
        if self._dependencies.event_bus is not None:
            self._dependencies.event_bus.publish(event)
            return
        self._dependencies.command_bus.dispatch(event)
