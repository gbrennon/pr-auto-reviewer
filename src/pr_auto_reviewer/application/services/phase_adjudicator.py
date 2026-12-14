"""Advisor adjudication for completed review phases."""

from __future__ import annotations

from dataclasses import replace

from pr_auto_reviewer.domain.exceptions.review_budget_exhausted_error import (
    ReviewBudgetExhaustedError,
)
from pr_auto_reviewer.domain.value_objects.advisor_directive import AdvisorDirective
from pr_auto_reviewer.domain.value_objects.conversation_prompt import (
    ConversationPrompt,
)
from pr_auto_reviewer.domain.value_objects.phase_result import PhaseResult
from pr_auto_reviewer.domain.value_objects.review_interaction_context import (
    ReviewInteractionContext,
)
from pr_auto_reviewer.domain.value_objects.review_phase import ReviewPhase

from .multi_phase_review_dependencies import MultiPhaseReviewDependencies
from .phase_adjudication_request import PhaseAdjudicationRequest


class PhaseAdjudicator:
    """Accept a phase result or restart it once after an advisor block."""

    def __init__(self, dependencies: MultiPhaseReviewDependencies) -> None:
        self._dependencies = dependencies
        self._identifier_filter = dependencies.identifier_filter

    def adjudicate(
        self,
        phase: ReviewPhase,
        request: PhaseAdjudicationRequest,
    ) -> PhaseResult:
        """Grade output and replan only this phase until it is acceptable."""
        if self._dependencies.advisor is None:
            return request.phase_result
        current = request
        correction_limit = max(0, self._dependencies.max_advisor_corrections)
        for correction_count in range(correction_limit + 1):
            directive = self._assess(phase, current)
            if not directive.blocks_output:
                return current.phase_result
            if correction_count == correction_limit:
                raise ReviewBudgetExhaustedError(
                    "Advisor correction budget exhausted for phase "
                    f"{phase.phase_name}"
                )
            current = self._restart(phase, current, directive)
        raise RuntimeError("Unreachable: advisor correction loop exhausted")

    def _assess(
        self,
        phase: ReviewPhase,
        request: PhaseAdjudicationRequest,
    ) -> AdvisorDirective:
        advisor = self._dependencies.advisor
        assert advisor is not None
        return advisor.assess(
            phase=phase,
            assignment=request.assignment,
            phase_result=request.phase_result,
            interaction=ReviewInteractionContext(
                review_session=request.context.review_session,
                pr_identifier_service=request.context.pr_identifier_service,
            ),
        )

    def _restart(
        self,
        phase: ReviewPhase,
        request: PhaseAdjudicationRequest,
        directive: AdvisorDirective,
    ) -> PhaseAdjudicationRequest:
        correction = self._correction(request, directive)
        manager_replan = self._manager_replan(phase, request, directive)
        corrected_prompt = self._corrected_prompt(
            request.prompt, correction, manager_replan
        )
        existing_ids = frozenset(
            item.id for item in request.phase_result.items if item.id
        )
        rerun_result = request.rerun(
            corrected_prompt,
            existing_ids,
            request.phase_result.conversation_messages,
        )
        return PhaseAdjudicationRequest(
            phase_result=self._merge_evidence(
                request.phase_result,
                rerun_result,
            ),
            context=request.context,
            prompt=corrected_prompt,
            assignment=manager_replan or request.assignment,
            rerun=request.rerun,
        )

    def _correction(
        self,
        request: PhaseAdjudicationRequest,
        directive: AdvisorDirective,
    ) -> str:
        correction = self._advisor_guidance(directive)
        if self._identifier_filter is None:
            return correction
        evidence = self._evidence(
            request.prompt, request.assignment, request.phase_result
        )
        return self._identifier_filter.strip_unobserved(correction, evidence)

    def _corrected_prompt(
        self,
        prompt: str,
        correction: str,
        manager_replan: str,
    ) -> str:
        renderer = self._dependencies.prompt_renderer
        if renderer is not None:
            return renderer.render(
                ConversationPrompt.ADVISOR_CORRECTION,
                {
                    "phase_prompt": prompt,
                    "correction": correction,
                    "manager_replan": manager_replan,
                },
            ).content
        return (
            f"{prompt}\n\nADVISOR CORRECTION — {correction}"
            f"\n\n{manager_replan}"
        )

    def _manager_replan(
        self,
        phase: ReviewPhase,
        request: PhaseAdjudicationRequest,
        directive: AdvisorDirective,
    ) -> str:
        manager = self._dependencies.manager
        if manager is None:
            return ""
        findings_summary = self._manager_input(request, directive)
        return manager.brief(
            phase=phase,
            findings_summary=findings_summary,
            interaction=ReviewInteractionContext(
                review_session=request.context.review_session,
                pr_identifier_service=request.context.pr_identifier_service,
            ),
        )
    @staticmethod
    def _manager_input(
        request: PhaseAdjudicationRequest,
        directive: AdvisorDirective,
    ) -> str:
        evidence = PhaseAdjudicator._evidence(
            request.prompt, request.assignment, request.phase_result
        )
        feedback = directive.feedback or "phase drifted off its task"
        expected_response = directive.improved_prompt or "(not provided)"
        return (
            f"Advisor grade: {directive.grade}.\n"
            f"Advisor feedback: {feedback}\n"
            f"Advisor improved/expected response:\n{expected_response}\n"
            "Analyze the failed response and simplify the assignment for the "
            "same sub-agent. Preserve only the original task's essential goal.\n"
            f"Failed response evidence:\n{evidence}"
        )

    @staticmethod
    def _advisor_guidance(directive: AdvisorDirective) -> str:
        feedback = directive.feedback or "phase drifted off its task"
        if not directive.improved_prompt:
            return feedback
        return (
            f"{feedback}\n"
            "Advisor improved/expected response:\n"
            f"{directive.improved_prompt}"
        )

    @staticmethod
    def _merge_evidence(
        previous: PhaseResult,
        current: PhaseResult,
    ) -> PhaseResult:
        if not any(
            (
                previous.turn_count,
                previous.read_file_calls,
                previous.read_file_paths,
                previous.run_snippet_calls,
                previous.unread_changed_files,
                previous.coverage_gaps,
            )
        ):
            return current
        read_file_paths = tuple(
            sorted(set(previous.read_file_paths) | set(current.read_file_paths))
        )
        unread_changed_files = tuple(
            sorted(
                (
                    set(previous.unread_changed_files)
                    | set(current.unread_changed_files)
                )
                - set(read_file_paths)
            )
        )
        return replace(
            current,
            turn_count=previous.turn_count + current.turn_count,
            read_file_calls=previous.read_file_calls + current.read_file_calls,
            read_file_paths=read_file_paths,
            run_snippet_calls=(
                previous.run_snippet_calls + current.run_snippet_calls
            ),
            unread_changed_files=unread_changed_files,
            coverage_gaps=unread_changed_files,
        )

    @staticmethod
    def _evidence(
        prompt: str, assignment: str, result: PhaseResult
    ) -> str:
        item_text = "\n".join(
            f"{getattr(item, 'description', '')} "
            f"{getattr(item, 'file_path', '')}"
            for item in result.items
        )
        return (
            f"{prompt}\n{assignment}\n{result.llm_reason}\n"
            f"{result.llm_summary}\n{item_text}"
        )
