"""Advisor adjudication for completed review phases."""

from __future__ import annotations

from pr_auto_reviewer.domain.exceptions.domain_error import DomainError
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
        retry_limit = 2
        for attempt in range(retry_limit):
            self._dependencies.logger.info(
                f"LIFECYCLE event=advisor_assessment phase={phase.phase_name} "
                f"attempt={attempt + 1}/{retry_limit}"
            )
            directive = self._assess(phase, current)
            if not directive.blocks_output:
                return current.phase_result
            self._dependencies.logger.info(
                f"LIFECYCLE event=advisor_retry phase={phase.phase_name} "
                f"attempt={attempt + 1}/{retry_limit} grade={directive.grade}"
            )
            if attempt == retry_limit - 1:
                return self._recover_with_peer(phase, current, directive)
            current = self._restart(phase, current, directive)
        raise RuntimeError("Unreachable: max_retries must be positive")

    def _recover_with_peer(
        self,
        phase: ReviewPhase,
        request: PhaseAdjudicationRequest,
        directive: AdvisorDirective,
    ) -> PhaseResult:
        manager = self._dependencies.manager
        if manager is None:
            self._dependencies.logger.warning(
                f"Advisor blocked phase {phase.phase_name}; "
                "continuing with the latest phase result because no peer is configured"
            )
            return request.phase_result
        self._dependencies.logger.info(
            f"LIFECYCLE event=advisor_peer_escalation phase={phase.phase_name}"
        )
        try:
            assignment = manager.brief(
                phase=phase,
                findings_summary=(
                    f"Advisor feedback: {directive.feedback}\n"
                    f"{self._evidence(request.prompt, request.assignment, request.phase_result)}"
                ),
                interaction=ReviewInteractionContext(
                    review_session=request.context.review_session,
                    pr_identifier_service=request.context.pr_identifier_service,
                ),
            )
            recovered = self._restart(phase, request, directive, assignment)
            self._dependencies.logger.info(
                f"LIFECYCLE event=advisor_peer_recovery phase={phase.phase_name}"
            )
            return recovered.phase_result
        except (DomainError, RuntimeError) as error:
            self._dependencies.logger.warning(
                f"Advisor peer recovery failed for phase {phase.phase_name}: {error}; "
                "continuing with the latest phase result"
            )
            self._dependencies.logger.info(
                f"LIFECYCLE event=advisor_fallback phase={phase.phase_name}"
            )
            return request.phase_result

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
        manager_replan: str = "",
    ) -> PhaseAdjudicationRequest:
        correction = self._correction(request, directive)
        corrected_prompt = self._corrected_prompt(
            request.prompt, correction, manager_replan
        )
        existing_ids = frozenset(
            item.id for item in request.phase_result.items if item.id
        )
        return PhaseAdjudicationRequest(
            phase_result=request.rerun(corrected_prompt, existing_ids),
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
        if self._identifier_filter is None:
            return directive.improved_prompt or directive.feedback
        evidence = self._evidence(
            request.prompt, request.assignment, request.phase_result
        )
        return self._identifier_filter.strip_unobserved(
            directive.improved_prompt or directive.feedback,
            evidence,
        )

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
