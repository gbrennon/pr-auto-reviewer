"""Coverage discovery and evidence tracking for agent conversations."""

from __future__ import annotations

import json
from dataclasses import replace
from pathlib import Path
from typing import Any

from pr_auto_reviewer.application.dtos.agent_conversation_conversation_context import (
    ConversationContext,
)
from pr_auto_reviewer.application.dtos.agent_conversation_coverage_facts import (
    CoverageFacts,
)
from pr_auto_reviewer.application.dtos.agent_conversation_loop_state import (
    ConversationLoopState,
)
from pr_auto_reviewer.domain.value_objects.conversation_guardrails import (
    ConversationGuardrails,
)
from pr_auto_reviewer.domain.value_objects.conversation_message import (
    ConversationMessage,
)
from pr_auto_reviewer.domain.value_objects.conversation_turn_state import (
    ConversationTurnState,
)
from pr_auto_reviewer.domain.value_objects.tool_call import ToolCall

_MAX_COVERAGE_FILES = 15
_LOCKFILE_NAMES = frozenset(
    {
        "Cargo.lock",
        "Gemfile.lock",
        "Pipfile.lock",
        "Podfile.lock",
        "composer.lock",
        "go.sum",
        "package-lock.json",
        "pnpm-lock.yaml",
        "pnpm-lock.yml",
        "poetry.lock",
        "uv.lock",
        "yarn.lock",
    }
)



class CoverageTracker:
    """Discover readable targets and carry immutable read evidence."""

    def discover(
        self,
        repo_path: Path,
        changed_files: list[str],
        coverage_files: tuple[str, ...] | None = None,
    ) -> CoverageFacts:
        """Return readable changed and explicitly requested coverage files."""
        targets = changed_files if coverage_files is None else list(coverage_files)
        return CoverageFacts(
            readable_changed_files=self._readable_paths(repo_path, changed_files),
            readable_coverage_files=self._readable_paths(repo_path, targets),
        )

    def record_read(
        self,
        facts: CoverageFacts,
        result: Any,
        repo_path: Path,
        changed_files: tuple[str, ...],
    ) -> CoverageFacts:
        """Return facts updated with one successful changed-file read."""
        updated = replace(facts, read_file_count=facts.read_file_count + 1)
        if getattr(result, "status", "") != "ok":
            return updated
        data = getattr(result, "data", None)
        raw_path = data.get("path") if isinstance(data, dict) else None
        if not isinstance(raw_path, str):
            return updated
        normalized = self._normalize_path(raw_path, repo_path, changed_files)
        if normalized is None:
            return updated
        return replace(
            updated,
            read_file_paths=facts.read_file_paths | {normalized},
        )

    def autofill(
        self,
        state: ConversationLoopState,
        context: ConversationContext,
        reserve_coverage: bool = False,
    ) -> CoverageFacts:
        """Read missing coverage targets while budget remains."""
        missing = sorted(
            set(context.coverage.readable_coverage_files)
            - state.coverage.read_file_paths
        )
        available = (
            len(missing)
            if reserve_coverage
            else max(0, state.guardrails.max_tool_calls - state.guardrails.tool_calls)
        )
        for path in missing[:available]:
            if state.turn_state.current in {
                ConversationTurnState.RESULT_DELIVERED,
                ConversationTurnState.REPROMPTING,
            }:
                state.turn_state = state.turn_state.transition(
                    ConversationTurnState.AWAITING_MODEL_TURN
                )
            state.turn_state = state.turn_state.transition(
                ConversationTurnState.TOOL_REQUESTED
            )
            tool_call = ToolCall(
                tool_name="read_file",
                arguments={"file": path},
            )
            call_key = (
                tool_call.tool_name,
                json.dumps(tool_call.arguments, sort_keys=True),
            )
            state.seen_tool_calls.add(call_key)
            result = context.command.tool_execution.execute_tool(tool_call)
            state.read_file_results[call_key] = result
            state.turn_state = state.turn_state.transition(
                ConversationTurnState.TOOL_EXECUTED
            )
            state.guardrails = state.guardrails.record_tool_call()
            state.coverage = self.record_read(
                state.coverage,
                result,
                context.repo_path,
                context.coverage.readable_changed_files,
            )
            state.messages.extend(
                [
                    ConversationMessage(
                        role="assistant",
                        content=json.dumps({
                            "action": tool_call.tool_name,
                            "args": tool_call.arguments,
                        }),
                        tool_call=tool_call,
                    ),
                    ConversationMessage(
                        role="user",
                        content=json.dumps({
                            "status": result.status,
                            "data": result.data,
                            "error": result.error,
                        }),
                        tool_result=result,
                    ),
                ]
            )
            state.turn_state = state.turn_state.transition(
                ConversationTurnState.RESULT_DELIVERED
            )
        return state.coverage

    def complete(
        self,
        guardrails: ConversationGuardrails,
        coverage: CoverageFacts,
    ) -> bool:
        return (
            guardrails.tool_calls > 0
            and set(coverage.readable_coverage_files).issubset(
                coverage.read_file_paths
            )
        )

    def demand(self, missing_files: list[str]) -> str:
        """Render a short demand naming files that still need inspection."""
        if not missing_files:
            return ""
        files = "\n".join(f"- {path}" for path in missing_files)
        return (
            "\nThe following changed files are still unread. Use read_file "
            "on each before concluding:\n" + files
        )

    def _readable_paths(
        self,
        repo_path: Path,
        paths: list[str],
    ) -> tuple[str, ...]:
        """Return readable paths capped at the coverage limit."""
        return tuple(
            path
            for path in paths
            if Path(path).name not in _LOCKFILE_NAMES
            and self._is_readable(repo_path, path)
        )[:_MAX_COVERAGE_FILES]

    def _is_readable(self, repo_path: Path, file_path: str) -> bool:
        """Return whether a changed path is a readable text file."""
        root = repo_path.resolve()
        candidate = (root / file_path).resolve()
        if not candidate.is_relative_to(root) or not candidate.is_file():
            return False
        try:
            chunk = candidate.read_bytes()[:8192]
            if b"\x00" in chunk:
                return False
            chunk.decode("utf-8")
            return True
        except (OSError, UnicodeDecodeError):
            return False

    def _normalize_path(
        self,
        raw_path: str,
        repo_path: Path,
        changed_files: tuple[str, ...],
    ) -> str | None:
        """Map one successful tool path to changed-file spelling."""
        candidate = Path(raw_path)
        if candidate.is_absolute():
            try:
                candidate = candidate.resolve().relative_to(repo_path.resolve())
            except ValueError:
                return None
        normalized = candidate.as_posix()
        return next(
            (path for path in changed_files if Path(path).as_posix() == normalized),
            None,
        )
