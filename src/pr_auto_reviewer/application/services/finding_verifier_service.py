"""Inbound facade for finding verification."""

from __future__ import annotations

from pathlib import Path

from pr_auto_reviewer.application.dtos.requests.verify_findings_request import (
    VerifyFindingsRequest,
)
from pr_auto_reviewer.application.dtos.responses.verify_findings_response import (
    VerifyFindingsResponse,
)
from pr_auto_reviewer.application.dtos.review_finding_payload_codec import (
    ReviewFindingPayloadCodec,
)
from pr_auto_reviewer.application.ports.inbound.verify_findings_port import (
    VerifyFindingsPort,
)
from pr_auto_reviewer.application.services.conversation_budget_session import (
    ConversationBudgetSession,
)
from pr_auto_reviewer.application.services.fail_closed_result_selector import (
    FailClosedResultSelector,
)
from pr_auto_reviewer.application.services.finding_source_context import (
    FindingSourceContext,
)
from pr_auto_reviewer.application.services.finding_verifier_dependencies import (
    FindingVerifierDependencies,
)
from pr_auto_reviewer.application.services.synthetic_finding_filter import (
    SyntheticFindingFilter,
)
from pr_auto_reviewer.application.services.verification_conversation import (
    VerificationConversation,
    VerificationConversationRequest,
)
from pr_auto_reviewer.application.services.verification_exchange_publisher import (
    VerificationExchangePublisher,
)
from pr_auto_reviewer.domain.exceptions.review_verdict_error import ReviewVerdictError
from pr_auto_reviewer.domain.value_objects.sub_agent_role import SubAgentRole


class FindingVerifierService(VerifyFindingsPort):
    """Filter synthetic findings and verify the remaining findings with an agent."""

    def __init__(
        self,
        dependencies: FindingVerifierDependencies,
        conversation: VerificationConversation,
    ) -> None:
        self._dependencies = dependencies
        self._filter = SyntheticFindingFilter(logger=dependencies.logger)
        self._context = FindingSourceContext()
        self._conversation = conversation
        self._publisher = VerificationExchangePublisher(dependencies.command_bus)
        self._selector = FailClosedResultSelector(logger=dependencies.logger)

    def execute(self, request: VerifyFindingsRequest) -> VerifyFindingsResponse:
        """Verify primitive item payloads and return surviving payloads."""
        items = [
            ReviewFindingPayloadCodec.from_payload(payload)
            for payload in request.items
        ]
        repo_path = Path(request.repo_path)
        survivors = self._filter.filter(items, repo_path)
        if not survivors:
            self._publisher.publish_empty(
                repo_path,
                request.review_session,
                len(items),
            )
            return VerifyFindingsResponse(items=())
        findings_text = self._context.format_findings(survivors, repo_path)
        prompt = self._dependencies.verify_prompt.replace("{findings}", findings_text)
        results, transcript = self._conversation.run(
            VerificationConversationRequest(
                system_prompt=prompt,
                repo_path=repo_path,
                changed_files=list(request.changed_files),
                base_sha=request.base_sha,
                session_id=ConversationBudgetSession.for_phase(
                    request.review_session,
                    "finding-verification",
                    SubAgentRole.VERIFIER.value,
                ),
            )
        )
        self._publisher.publish(repo_path, request.review_session, transcript)
        if results is None:
            raise ReviewVerdictError(
                "Finding verification exhausted before producing a validated result."
            )
        verified = self._selector.select(survivors, results)
        return VerifyFindingsResponse(
            items=tuple(ReviewFindingPayloadCodec.to_payload(item) for item in verified)
        )
