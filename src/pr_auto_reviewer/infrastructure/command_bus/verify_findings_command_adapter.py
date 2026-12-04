"""Adapt verify domain commands to the primitive inbound contract."""

from pr_auto_reviewer.application.dtos.requests.verify_findings_request import (
    VerifyFindingsRequest,
)
from pr_auto_reviewer.application.ports.inbound.verify_findings_port import (
    VerifyFindingsPort,
)
from pr_auto_reviewer.application.dtos.review_finding_payload_codec import (
    ReviewFindingPayloadCodec,
)
from pr_auto_reviewer.domain.entities.review_finding import ReviewFinding
from pr_auto_reviewer.domain.messages.commands.verify_findings_command import (
    VerifyFindingsCommand,
)


class VerifyFindingsCommandAdapter:
    """Translate command-bus verify messages across the DTO boundary."""

    def __init__(self, verifier: VerifyFindingsPort) -> None:
        self._verifier = verifier

    def execute(self, command: VerifyFindingsCommand) -> list[ReviewFinding]:
        """Verify a domain command and restore surviving domain items."""
        response = self._verifier.execute(
            VerifyFindingsRequest(
                items=tuple(
                    ReviewFindingPayloadCodec.to_payload(item)
                    for item in command.items
                ),
                repo_path=str(command.repo_path),
                changed_files=tuple(command.changed_files),
                review_session=command.review_session,
                base_sha=command.base_sha,
            )
        )
        return [
            ReviewFindingPayloadCodec.from_payload(payload)
            for payload in response.items
        ]
