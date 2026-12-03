"""Audit transcript adapter for the verifier conversation collaborator."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from pr_auto_reviewer.application.ports.outbound.audit_transcript_runner_port import (
    AuditTranscriptRunner,
)
from pr_auto_reviewer.application.services.verification_conversation import (
    VerificationConversation,
    VerificationConversationRequest,
)
from pr_auto_reviewer.domain.value_objects.conversation_message import (
    ConversationMessage,
)


class VerificationAuditTranscriptRunner(AuditTranscriptRunner):
    """Adapt the verifier conversation to remediation-audit's transcript port."""

    def __init__(self, conversation: VerificationConversation) -> None:
        self._conversation = conversation

    def run(
        self,
        system_prompt: str,
        repo_path: Path,
        changed_files: list[str],
        base_sha: str,
    ) -> tuple[list[dict[str, Any]] | None, list[ConversationMessage]]:
        """Run one conversation using the audit response schema."""
        return self._conversation.run(
            VerificationConversationRequest(
                system_prompt=system_prompt,
                repo_path=repo_path,
                changed_files=changed_files,
                base_sha=base_sha,
                audit=True,
            )
        )
