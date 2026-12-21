"""Shared helpers, fixtures, and imports for the split test modules."""

import json
from pathlib import Path

from pr_auto_reviewer.application.services.finding_source_context import (
    FindingSourceContext,
)
from pr_auto_reviewer.application.services.finding_verifier_service import (
    FindingVerifierDependencies,
    FindingVerifierService,
)
from pr_auto_reviewer.application.services.verification_audit_transcript_runner import (
    VerificationAuditTranscriptRunner,
)
from pr_auto_reviewer.application.services.verification_conversation import (
    VerificationConversation,
)
from pr_auto_reviewer.application.services.verification_conversation_request import (
    VerificationConversationRequest,
)
from pr_auto_reviewer.application.services.verification_response_parser import (
    VerificationResponseParser,
)
from pr_auto_reviewer.domain.entities.review_finding import ReviewFinding
from pr_auto_reviewer.domain.messages.commands.verify_findings_command import (
    VerifyFindingsCommand,
)
from pr_auto_reviewer.domain.value_objects.guardrail_scaling_config import (
    GuardrailScalingConfig,
)
from pr_auto_reviewer.domain.value_objects.issue_category import IssueCategory
from pr_auto_reviewer.domain.value_objects.item_severity import ItemSeverity
from pr_auto_reviewer.infrastructure.command_bus.verify_findings_command_adapter import (
    VerifyFindingsCommandAdapter,
)
from tests.fakes import (
    FakeContextPromptRenderer,
    FakeConversationPromptRenderer,
)
from tests.fakes.fake_logger import FakeLogger


def _item(
    item_id: str = "id-1",
    *,
    severity: ItemSeverity = ItemSeverity.MAJOR,
    category: IssueCategory = IssueCategory.BUG,
    file_path: str | None = None,
    current_code: str = "bad",
    suggested_fix: str = "good",
    line: str = "42",
) -> ReviewFinding:
    return ReviewFinding(
        id=item_id,
        severity=severity,
        category=category,
        file_path=file_path,
        description=f"finding {item_id}",
        line=line,
        current_code=current_code,
        suggested_fix=suggested_fix,
    )


def _dependencies(
    mock_chat_port,
    mock_tool_factory,
    responses: list[str] | None = None,
    guardrail_scaling: GuardrailScalingConfig | None = None,
    max_turns: int = 5,
) -> FindingVerifierDependencies:
    if responses is not None:
        mock_chat_port.send.side_effect = responses
    return FindingVerifierDependencies(
        chat_port=mock_chat_port,
        verify_prompt="verify {findings}",
        tool_factory=mock_tool_factory,
        prompt_renderer=FakeContextPromptRenderer(),
        logger=FakeLogger(),
        max_turns=max_turns,
        guardrail_scaling=guardrail_scaling or GuardrailScalingConfig(),
    )


def _verifier(
    mock_chat_port, mock_tool_factory, responses: list[str] | None = None,
) -> FindingVerifierService:
    dependencies = _dependencies(mock_chat_port, mock_tool_factory, responses)
    return FindingVerifierService(
        dependencies,
        VerificationConversation(dependencies, VerificationResponseParser()),
    )


def _transcript_runner(
    mock_chat_port, mock_tool_factory, responses: list[str] | None = None,
) -> VerificationAuditTranscriptRunner:
    dependencies = _dependencies(mock_chat_port, mock_tool_factory, responses)
    conversation = VerificationConversation(
        dependencies, VerificationResponseParser(),
    )
    return VerificationAuditTranscriptRunner(conversation)

def _execute(verifier, command):
    return VerifyFindingsCommandAdapter(verifier).execute(command)


__all__ = ['FakeContextPromptRenderer', 'FakeConversationPromptRenderer', 'FakeLogger', 'FindingSourceContext', 'FindingVerifierDependencies', 'FindingVerifierService', 'GuardrailScalingConfig', 'IssueCategory', 'ItemSeverity', 'Path', 'ReviewFinding', 'VerificationAuditTranscriptRunner', 'VerificationConversation', 'VerificationConversationRequest', 'VerificationResponseParser', 'VerifyFindingsCommand', '_dependencies', '_execute', '_item', '_transcript_runner', '_verifier', 'json']
