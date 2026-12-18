"""Command runner for bounded agent conversations."""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path
from typing import Any

from pr_auto_reviewer.application.ports.outbound.agent_conversation_command_runner_port import (
    AgentConversationCommandRunnerPort,
)
from pr_auto_reviewer.application.services.agent_conversation_citation_grounder import (
    CitationGrounder,
)
from pr_auto_reviewer.application.services.agent_conversation_coverage_tracker import (
    CoverageTracker,
)
from pr_auto_reviewer.application.services.agent_conversation_dependencies import (
    AgentConversationDependencies,
)
from pr_auto_reviewer.application.services.agent_conversation_tool_turn_handler import (
    ToolTurnHandler,
)
from pr_auto_reviewer.application.services.agent_conversation_transcript_recorder import (
    ConversationTranscriptRecorder,
)
from pr_auto_reviewer.application.services.conversation_budget_session import (
    ConversationBudgetSession,
)
from pr_auto_reviewer.application.services.conversation_runner import (
    ConversationRunner,
)
from pr_auto_reviewer.application.services.conversation_turn_processor import (
    ConversationTurnProcessor,
)
from pr_auto_reviewer.application.services.phase_result_builder import (
    PhaseResultBuilder,
)
from pr_auto_reviewer.application.services.pr_identifier_service import (
    PRIdentifierService,
)
from pr_auto_reviewer.application.services.review_timing_controller import (
    ReviewTimingController,
)
from pr_auto_reviewer.application.services.verdict_turn_handler import (
    VerdictTurnHandler,
)
from pr_auto_reviewer.domain.messages.commands.run_agent_conversation_command import (
    RunAgentConversationCommand,
)
from pr_auto_reviewer.domain.value_objects.conversation_purpose import (
    ConversationPurpose,
)
from pr_auto_reviewer.domain.value_objects.guardrail_scaling_config import (
    GuardrailScalingConfig,
)
from pr_auto_reviewer.domain.value_objects.phase_result import PhaseResult


class AgentConversationCommandRunner(AgentConversationCommandRunnerPort):
    """Run domain conversation commands through focused collaborators."""

    def __init__(
        self,
        dependencies: AgentConversationDependencies | None = None,
        **legacy: Any,
    ) -> None:
        self._dependencies = dependencies or self._legacy_dependencies(legacy)
        coverage_tracker = CoverageTracker()
        grounder = CitationGrounder(logger=self._dependencies.logger)
        builder = PhaseResultBuilder(grounder, logger=self._dependencies.logger)
        recorder = ConversationTranscriptRecorder(
            self._dependencies.conversation_logger,
            self._dependencies.command_bus,
            logger=self._dependencies.logger,
        )
        verdict_handler = VerdictTurnHandler(
            self._dependencies,
            coverage_tracker,
            builder,
            recorder,
        )
        tool_handler = ToolTurnHandler(self._dependencies, coverage_tracker)
        turn_processor = ConversationTurnProcessor(
            self._dependencies,
            tool_handler,
            verdict_handler,
            recorder,
        )
        self._runner = ConversationRunner(
            self._dependencies,
            turn_processor,
            verdict_handler,
            recorder,
            (
                ReviewTimingController(self._dependencies.clock)
                if self._dependencies.clock is not None
                else None
            ),
        )
        self._guardrails_for_files = self._runner.guardrails_for_files
        self._build_phase_result = builder.build_legacy
        self._find_mentioned_file = grounder.find_mentioned_file
        self._derive_pr_identifier = self._derive_identifier
        self._log_conversation = recorder.legacy_record
        self._log_conversation_debug = recorder.debug
        self._publish = recorder.publish

    def run(self, command: RunAgentConversationCommand) -> PhaseResult:
        """Run a domain command through the internal runner seam."""
        normalized = replace(command, model=command.model.strip())
        self._runner.guardrails_for_files = self._guardrails_for_files
        return self._runner.run(normalized)

    @classmethod
    def _budget_session_id(
        cls,
        review_session: str,
        phase_name: str,
        purpose: ConversationPurpose,
        role: str = "",
    ) -> str:
        """Scope each model agent budget to its phase and role."""
        effective_role = role or ConversationBudgetSession.role_for_purpose(purpose)
        del cls
        return ConversationBudgetSession.for_phase(
            review_session, phase_name, effective_role,
        )

    def _legacy_dependencies(
        self,
        values: dict[str, Any],
    ) -> AgentConversationDependencies:
        return AgentConversationDependencies(
            chat_port=values.pop("chat_port"),
            command_bus=values.pop("command_bus"),
            prompt_renderer=values.pop("prompt_renderer"),
            logger=values.pop("logger"),
            conversation_logger=values.pop("conversation_logger", None),
            tool_execution_factory=values.pop("tool_execution_factory", None),
            max_turns=values.pop("max_turns"),
            max_empty_responses=values.pop("max_empty_responses", 3),
            max_unparseable_responses=values.pop("max_unparseable_responses", 3),
            turn_observer=values.pop("turn_observer", None),
            max_advisor_blocks=values.pop("max_advisor_blocks", 2),
            guardrail_scaling=values.pop(
                "guardrail_scaling",
                GuardrailScalingConfig(),
            ),
        )

    def _derive_identifier(self, repo_path: Path | None) -> str:
        """Return the stable PR identifier for transcript observers."""
        return PRIdentifierService.derive(repo_path)
