"""Inbound verifier facade and its immutable dependency bundle."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from pr_auto_reviewer.application.dtos.requests.verify_findings_request import (
    VerifyFindingsRequest,
)
from pr_auto_reviewer.application.dtos.responses.verify_findings_response import (
    VerifyFindingsResponse,
)
from pr_auto_reviewer.application.ports.inbound.verify_findings_port import (
    VerifyFindingsPort,
)
from pr_auto_reviewer.application.ports.outbound.agent_chat_port import AgentChatPort
from pr_auto_reviewer.application.ports.outbound.command_bus_port import CommandBusPort
from pr_auto_reviewer.application.ports.outbound.conversation_prompt_renderer_port import (
    ConversationPromptRendererPort,
)
from pr_auto_reviewer.application.services.fail_closed_result_selector import (
    FailClosedResultSelector,
)
from pr_auto_reviewer.application.services.finding_source_context import (
    FindingSourceContext,
)
from pr_auto_reviewer.application.services.review_item_payload_codec import (
    ReviewItemPayloadCodec,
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
from pr_auto_reviewer.application.services.verification_response_parser import (
    VerificationResponseParser,
)
from pr_auto_reviewer.domain.ports.logger_port import LoggerPort
from pr_auto_reviewer.domain.value_objects.conversation_message import (
    ConversationMessage,
)

_VERIFY_MAX_TURNS = 5


@dataclass(frozen=True)
class FindingVerifierDependencies:
    """Ports and configuration required by one finding-verification facade."""

    chat_port: AgentChatPort
    verify_prompt: str
    tool_factory: Callable[[Path, list[str], str], Any]
    prompt_renderer: ConversationPromptRendererPort
    logger: LoggerPort
    command_bus: CommandBusPort | None = None
    max_turns: int = _VERIFY_MAX_TURNS

class FindingVerifierService(VerifyFindingsPort):
    """Filter synthetic findings and verify the remaining findings with an agent."""

    def __init__(self, dependencies: FindingVerifierDependencies) -> None:
        self._dependencies = dependencies
        parser = VerificationResponseParser()
        self._filter = SyntheticFindingFilter(logger=dependencies.logger)
        self._context = FindingSourceContext()
        self._conversation = VerificationConversation(dependencies, parser)
        self._publisher = VerificationExchangePublisher(dependencies.command_bus)
        self._selector = FailClosedResultSelector(logger=dependencies.logger)

    def run(
        self, *args: Any, **kwargs: Any
    ) -> tuple[list[dict[str, Any]] | None, list[ConversationMessage]]:
        """Run an audit-schema verification transcript."""
        return self._conversation.run(self._request_from_call(args, kwargs))

    def _request_from_call(
        self, args: tuple[Any, ...], kwargs: dict[str, Any]
    ) -> VerificationConversationRequest:
        """Normalize positional and keyword calls to the historical run contract."""
        values = dict(kwargs)
        positional = list(args)
        system_prompt = self._required_value(
            "system_prompt", positional, values
        )
        repo_path = self._required_value("repo_path", positional, values)
        changed_files = self._required_value(
            "changed_files", positional, values
        )
        base_sha = self._required_value("base_sha", positional, values)
        session_id = positional.pop(0) if positional else values.pop("session_id", "")
        if positional or values:
            raise TypeError("run() received too many or unknown arguments")
        return VerificationConversationRequest(
            system_prompt=system_prompt,
            repo_path=repo_path,
            changed_files=changed_files,
            base_sha=base_sha,
            audit=True,
            session_id=session_id,
        )

    def _required_value(
        self,
        name: str,
        positional: list[Any],
        values: dict[str, Any],
    ) -> Any:
        """Take one required value from positional or keyword arguments."""
        if positional:
            return positional.pop(0)
        if name in values:
            return values.pop(name)
        raise TypeError(f"run() missing required argument: {name}")

    def execute(self, request: VerifyFindingsRequest) -> VerifyFindingsResponse:
        """Verify primitive item payloads and return surviving payloads."""
        items = [
            ReviewItemPayloadCodec.from_payload(payload)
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
                session_id=request.review_session,
            )
        )
        self._publisher.publish(repo_path, request.review_session, transcript)
        verified = self._selector.select(survivors, results)
        return VerifyFindingsResponse(
            items=tuple(ReviewItemPayloadCodec.to_payload(item) for item in verified)
        )
