"""Full-review retry and sufficiency feedback orchestration."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import replace
from typing import Any

from pr_auto_reviewer.application.services.pr_identifier_service import (
    PRIdentifierService,
)
from pr_auto_reviewer.domain.exceptions.llm_unavailable_error import (
    LlmUnavailableError,
)
from pr_auto_reviewer.domain.exceptions.max_turns_exceeded_error import (
    MaxTurnsExceededError,
)
from pr_auto_reviewer.domain.exceptions.review_pause_requested_error import (
    ReviewPauseRequestedError,
)
from pr_auto_reviewer.domain.exceptions.review_verdict_error import ReviewVerdictError
from pr_auto_reviewer.domain.exceptions.unparseable_review_response_error import (
    UnparseableReviewResponseError,
)
from pr_auto_reviewer.domain.messages.commands.run_multi_phase_review_command import (
    RunMultiPhaseReviewCommand,
)
from pr_auto_reviewer.domain.value_objects.code_review import CodeReview
from pr_auto_reviewer.domain.value_objects.conversation_prompt import (
    ConversationPrompt,
)
from pr_auto_reviewer.domain.value_objects.review_execution_context import (
    ReviewExecutionContext,
)
from pr_auto_reviewer.domain.value_objects.review_verdict import ReviewVerdict

from .multi_phase_review_dependencies import MultiPhaseReviewDependencies
from .phase_run_outcome import _PhaseRunOutcome

PhaseCallback = Callable[[Any, ReviewExecutionContext, str], _PhaseRunOutcome]


class ReviewAttemptRunner:
    """Run full attempts and bounded source-grounded re-examinations."""

    def __init__(self, dependencies: MultiPhaseReviewDependencies) -> None:
        self._dependencies = dependencies

    def run(
        self,
        command: RunMultiPhaseReviewCommand,
        phase_callback: PhaseCallback,
    ) -> CodeReview:
        """Execute a review, retrying only when evidence was discarded."""
        return self._run_full_attempts(command, phase_callback)

    def _run_full_attempts(
        self,
        command: RunMultiPhaseReviewCommand,
        callback: PhaseCallback,
    ) -> CodeReview:
        """Run bounded complete sequences, preserving LLM failure semantics."""
        last_failure: Exception | None = None
        start_attempt = self._resume_attempt(command)
        max_attempts = max(1, self._dependencies.max_retries)
        for attempt in range(start_attempt, max_attempts):
            attempt_command = (
                command if attempt == start_attempt else self._clear_checkpoint(command)
            )
            context = self._context(attempt_command)
            outcome, failure = self._full_attempt(
                attempt_command,
                context,
                callback,
                attempt,
            )
            if failure is not None:
                last_failure = failure
                continue
            result = self._full_result(attempt_command, outcome, callback)
            if result is not None:
                return result
        raise ReviewVerdictError(
            "All full-review attempts exhausted without a validated review result."
        ) from last_failure

    @staticmethod
    def _checkpoint(
        command: RunMultiPhaseReviewCommand,
    ):
        control = command.execution_control
        return control.checkpoint if control is not None else None

    @classmethod
    def _resume_attempt(cls, command: RunMultiPhaseReviewCommand) -> int:
        checkpoint = cls._checkpoint(command)
        return max(0, checkpoint.current_attempt) if checkpoint is not None else 0

    @classmethod
    def _feedback_round(cls, command: RunMultiPhaseReviewCommand) -> int:
        checkpoint = cls._checkpoint(command)
        return max(0, checkpoint.feedback_round) if checkpoint is not None else 0

    @staticmethod
    def _clear_checkpoint(
        command: RunMultiPhaseReviewCommand,
    ) -> RunMultiPhaseReviewCommand:
        control = command.execution_control
        if control is None or control.checkpoint is None:
            return command
        return replace(command, execution_control=replace(control, checkpoint=None))

    @staticmethod
    def _pause_with_state(
        error: ReviewPauseRequestedError,
        *,
        current_attempt: int,
        feedback_round: int,
    ) -> ReviewPauseRequestedError:
        return ReviewPauseRequestedError(
            replace(
                error.checkpoint,
                current_attempt=current_attempt,
                feedback_round=feedback_round,
            ),
            error.outcome,
        )

    def _full_result(
        self,
        command: RunMultiPhaseReviewCommand,
        outcome: _PhaseRunOutcome | None,
        callback: PhaseCallback,
    ) -> CodeReview | None:
        if outcome is None:
            return None
        if not outcome.has_items:
            if outcome.requires_feedback:
                return self._run_feedback(
                    self._clear_checkpoint(command),
                    outcome,
                    callback,
                    self._feedback_round(command),
                    self._resume_attempt(command),
                )
            if outcome.review.verdict is not ReviewVerdict.APPROVED:
                raise ReviewVerdictError(
                    "Review completed without findings; no publishable review exists."
                )
            return outcome.review
        if not outcome.requires_feedback:
            return outcome.review
        return self._run_feedback(
            self._clear_checkpoint(command),
            outcome,
            callback,
            self._feedback_round(command),
            self._resume_attempt(command),
        )

    def _full_attempt(
        self,
        command: RunMultiPhaseReviewCommand,
        context: ReviewExecutionContext,
        callback: PhaseCallback,
        attempt: int,
    ) -> tuple[_PhaseRunOutcome | None, Exception | None]:
        try:
            return callback(command.plan, context, ""), None
        except ReviewPauseRequestedError as exc:
            raise self._pause_with_state(
                exc,
                current_attempt=attempt,
                feedback_round=0,
            ) from exc
        except LlmUnavailableError as exc:
            if not isinstance(
                exc, (MaxTurnsExceededError, UnparseableReviewResponseError)
            ):
                raise
            if isinstance(exc, UnparseableReviewResponseError):
                self._dependencies.logger.warning(
                    f"Full-review attempt {attempt + 1}/"
                    f"{self._dependencies.max_retries} returned an unparseable response"
                )
            else:
                self._dependencies.logger.warning(
                    f"Full-review attempt {attempt + 1}/{self._dependencies.max_retries} "
                    "exceeded max turns"
                )
            return None, exc

    def _run_feedback(
        self,
        command: RunMultiPhaseReviewCommand,
        initial: _PhaseRunOutcome,
        callback: PhaseCallback,
        resume_round: int = 0,
        current_attempt: int = 0,
    ) -> CodeReview:
        """Re-examine every rejected candidate without inventing findings."""
        best = initial
        evidence: list[dict[str, Any]] = []
        last_failure: Exception | None = None
        start_round = max(0, resume_round)
        for attempt in range(start_round, max(1, self._dependencies.max_tries)):
            feedback = self._feedback_context(best, attempt + 1, evidence)
            outcome, failure = self._feedback_attempt(
                command,
                callback,
                feedback,
                attempt,
                current_attempt,
            )
            if failure is not None:
                last_failure = failure
                continue
            best, completed = self._process_feedback(
                outcome, best, attempt + 1, evidence
            )
            if completed is not None:
                return completed
        if best.has_items:
            self._dependencies.logger.warning(
                "Feedback attempts exhausted; publishing the best source-grounded "
                "review with its existing findings"
            )
            return best.review
        raise ReviewVerdictError(
            "Review remained inconclusive after "
            f"{self._dependencies.max_tries} attempts; no genuine verdict is available."
        ) from last_failure

    def _process_feedback(
        self,
        outcome: _PhaseRunOutcome | None,
        best: _PhaseRunOutcome,
        attempt: int,
        evidence: list[dict[str, Any]],
    ) -> tuple[_PhaseRunOutcome, CodeReview | None]:
        if outcome is None:
            return best, None
        if not outcome.has_items and not outcome.requires_feedback:
            return outcome, outcome.review
        if not outcome.has_items:
            return best, None
        if not outcome.requires_feedback:
            return outcome, outcome.review
        evidence.append(self._attempt_evidence(attempt, outcome))
        return (outcome if self._is_better(outcome, best) else best), None

    def _feedback_attempt(
        self,
        command: RunMultiPhaseReviewCommand,
        callback: PhaseCallback,
        feedback: str,
        attempt: int,
        current_attempt: int,
    ) -> tuple[_PhaseRunOutcome | None, Exception | None]:
        try:
            return callback(command.plan, self._context(command), feedback), None
        except ReviewPauseRequestedError as exc:
            raise self._pause_with_state(
                exc,
                current_attempt=current_attempt,
                feedback_round=attempt,
            ) from exc
        except LlmUnavailableError as exc:
            if not isinstance(
                exc, (MaxTurnsExceededError, UnparseableReviewResponseError)
            ):
                raise
            if isinstance(exc, UnparseableReviewResponseError):
                self._dependencies.logger.warning(
                    "Feedback review attempt returned an unparseable response"
                )
            else:
                self._dependencies.logger.warning(
                    "Feedback review attempt exceeded max turns"
                )
            return None, exc

    def _context(self, command: RunMultiPhaseReviewCommand) -> ReviewExecutionContext:
        """Build the immutable context shared by every attempt."""
        identifier = PRIdentifierService.derive(command.repo_path)
        return self._dependencies.context_for(command, identifier)

    def _feedback_context(
        self,
        outcome: _PhaseRunOutcome,
        attempt: int,
        evidence: list[dict[str, Any]],
    ) -> str:
        """Describe loss counts and require evidence re-examination."""
        explanation = outcome.review.summary or outcome.review.reason
        escalation = (
            "Re-examine the source evidence for every reported candidate. "
            "An APPROVED review must include at least one published, "
            "non-blocking finding and at least one concrete architecture "
            "suggestion grounded in the changed code. A "
            "CHANGES_REQUESTED review must include at least one published "
            "blocking finding. Suggestions are improvement opportunities, "
            "not defects. Do not target a number of findings or invent an "
            "issue."
        )
        renderer = self._dependencies.prompt_renderer
        if renderer is not None:
            return renderer.render(
                ConversationPrompt.FEEDBACK,
                {
                    "round_number": attempt,
                    "escalation": escalation,
                    "previous_verdict": str(outcome.review.verdict),
                    "previous_explanation": explanation or "no explanation provided",
                    "attempts": evidence,
                    "reported_count": outcome.reported_count,
                    "invalid_count": outcome.sufficiency.invalid_count,
                    "refuted_count": outcome.sufficiency.refuted_count,
                    "coverage_gap_count": outcome.sufficiency.coverage_gap_count,
                    "accepted_count": outcome.sufficiency.accepted_count,
                },
            ).content
        return (
            f"## Review Re-Examination — Attempt #{attempt}\n\n"
            f"Reported: {outcome.reported_count}; invalid: "
            f"{outcome.sufficiency.invalid_count}; refuted: "
            f"{outcome.sufficiency.refuted_count}; coverage gaps: "
            f"{outcome.sufficiency.coverage_gap_count}; accepted: "
            f"{outcome.sufficiency.accepted_count}.\n\n"
            f"{escalation}\n\n"
            f"Previous verdict: {outcome.review.verdict} — "
            f"{explanation or 'no explanation provided'}\n"
            "An empty review is not publishable. Return a source-grounded "
            "finding when evidence supports one; otherwise explain the "
            "bounded failure."
        )

    def _attempt_evidence(
        self, attempt: int, outcome: _PhaseRunOutcome
    ) -> dict[str, Any]:
        review = outcome.review
        return {
            "attempt": attempt,
            "reported": outcome.reported_count,
            "invalid": outcome.sufficiency.invalid_count,
            "refuted": outcome.sufficiency.refuted_count,
            "coverage_gaps": outcome.sufficiency.coverage_gap_count,
            "survived": len(review.items),
            "verdict": review.verdict.value,
            "explanation": review.summary or review.reason or "no explanation provided",
        }

    def _is_better(
        self, candidate: _PhaseRunOutcome, current: _PhaseRunOutcome
    ) -> bool:
        candidate_count = candidate.sufficiency.accepted_count
        current_count = current.sufficiency.accepted_count
        if candidate_count != current_count:
            return candidate_count > current_count
        candidate_gaps = candidate.sufficiency.coverage_gap_count
        current_gaps = current.sufficiency.coverage_gap_count
        if candidate_gaps != current_gaps:
            return candidate_gaps < current_gaps
        candidate_text = candidate.review.summary or candidate.review.reason
        current_text = current.review.summary or current.review.reason
        return bool(candidate_text) and len(candidate_text) > len(current_text)
