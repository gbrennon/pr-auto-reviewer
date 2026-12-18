from pathlib import Path

from pr_auto_reviewer.application.dtos.agent_conversation_conversation_context import (
    ConversationContext,
)
from pr_auto_reviewer.application.dtos.agent_conversation_coverage_facts import (
    CoverageFacts,
)
from pr_auto_reviewer.application.dtos.agent_conversation_loop_state import (
    ConversationLoopState,
)
from pr_auto_reviewer.application.services.agent_conversation_evidence_builder import (
    ConversationEvidenceBuilder,
)
from pr_auto_reviewer.domain.messages.commands.run_agent_conversation_command import (
    RunAgentConversationCommand,
)
from pr_auto_reviewer.domain.value_objects.conversation_guardrails import (
    ConversationGuardrails,
)
from pr_auto_reviewer.domain.value_objects.conversation_message import (
    ConversationMessage,
)
from pr_auto_reviewer.domain.value_objects.conversation_turn_state_machine import (
    ConversationTurnStateMachine,
)
from pr_auto_reviewer.domain.value_objects.tool_call import ToolCall


def _context() -> ConversationContext:
    return ConversationContext(
        command=RunAgentConversationCommand(
            system_prompt="inspect",
            repo_path=Path("."),
            changed_files=[],
            tool_execution=object(),
            review_session="session",
        ),
        coverage=CoverageFacts(),
        initial_guardrails=ConversationGuardrails(),
    )


def _state(messages: list[ConversationMessage]) -> ConversationLoopState:
    return ConversationLoopState(
        messages=messages,
        guardrails=ConversationGuardrails(max_tool_calls=3),
        coverage=CoverageFacts(),
        seen_tool_calls=set(),
        read_file_results={},
        accumulated_praise=[],
        accumulated_suggestions=[],
        consecutive_blocks=0,
        verdict_nudged=False,
        coverage_autofill_attempted=False,
        run_snippet_count=0,
        repeated_tool_call_streak=0,
        read_file_replays={},
        last_verdict=None,
        turn_state=ConversationTurnStateMachine.initial(),
    )


def test_build_extracts_ordered_tool_names_with_a_bounded_sequence() -> None:
    messages = [
        ConversationMessage(
            role="assistant",
            content="tool call",
            tool_call=ToolCall(tool_name=name, arguments={"secret": "hidden"}),
        )
        for name in (
            "get_changed_files",
            "run_git",
            "read_file",
            "run_snippet",
        )
    ]
    evidence = ConversationEvidenceBuilder().build(_state(messages), _context())

    assert evidence.tool_actions == ("get_changed_files", "run_git", "read_file")
