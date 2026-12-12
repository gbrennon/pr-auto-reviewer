import pytest

from pr_auto_reviewer.domain.exceptions.review_budget_exhausted_error import (
    ReviewBudgetExhaustedError,
)

from ._helpers import *


class TestRunVerificationConversation:
    """Multi-turn agentic loop with tools, retries, and abort paths."""

    def test_audit_run_seeds_audit_result_schema(
        self, mock_chat_port, mock_tool_factory,
    ) -> None:
        mock_chat_port.send.side_effect = [
            json.dumps({"action": "read_file", "args": "src/a.py"}),
            json.dumps({"results": [{
                "finding_id": "a1",
                "record_type": "item",
                "status": "resolved",
                "reasoning": "src/a.py: tests pass; acceptance met",
            }]}),
        ]
        mock_tool_factory.return_value.execute.return_value = {
            "status": "success", "data": {}
        }
        runner = _transcript_runner(mock_chat_port, mock_tool_factory)

        results, _transcript = runner.run(
            system_prompt="audit prompt",
            repo_path=Path("."),
            changed_files=["src/a.py"],
            base_sha="",
        )

        initial_user = mock_chat_port.send.call_args_list[0].args[0][1]
        assert "finding_id" in initial_user.content
        assert "finding_index" not in initial_user.content
        assert results is not None
        assert results[0]["status"] == "resolved"

    def test_tool_call_then_results(
        self, mock_chat_port, mock_tool_factory,
    ) -> None:
        mock_chat_port.send.side_effect = [
            json.dumps({"action": "read_file", "args": "src/a.py"}),
            json.dumps({"results": [{"finding_index": 0, "verified": True}]}),
        ]
        tool_service = mock_tool_factory.return_value
        tool_service.execute.return_value = {"status": "success", "data": {}}
        runner = _transcript_runner(mock_chat_port, mock_tool_factory)

        results = runner.run(
            "prompt", Path("."), ["src/a.py"], "",
        )[0]

        assert results == [{"finding_index": 0, "verified": True}]
        tool_service.execute.assert_called_once_with(
            "read_file", "src/a.py"
        )


    def test_markdown_fenced_tool_call_then_markdown_results(
        self, mock_chat_port, mock_tool_factory,
    ) -> None:
        mock_chat_port.send.side_effect = [
            '```json\n{"action": "read_file", "args": "src/a.py"}\n```',
            '```json\n{"results": [{"finding_index": 0, "verified": true}]}\n```',
        ]
        tool_service = mock_tool_factory.return_value
        tool_service.execute.return_value = {"status": "success", "data": {}}
        runner = _transcript_runner(mock_chat_port, mock_tool_factory)

        results = runner.run(
            "prompt", Path("."), ["src/a.py"], "",
        )[0]

        assert results == [{"finding_index": 0, "verified": True}]
        tool_service.execute.assert_called_once_with(
            "read_file", "src/a.py"
        )
    def test_empty_response_reprompts_then_succeeds(
        self, mock_chat_port, mock_tool_factory,
    ) -> None:
        mock_chat_port.send.side_effect = [
            "", json.dumps({"action": "read_file", "args": "a.py"}),
            json.dumps({"results": []}),
        ]
        mock_tool_factory.return_value.execute.return_value = {
            "status": "success", "data": {}
        }
        runner = _transcript_runner(mock_chat_port, mock_tool_factory)

        results = runner.run("prompt", Path("."), [], "")[0]

        assert results == []

    def test_unparseable_response_reprompts_then_succeeds(
        self, mock_chat_port, mock_tool_factory,
    ) -> None:
        mock_chat_port.send.side_effect = [
            "garbage",
            json.dumps({"action": "read_file", "args": "a.py"}),
            json.dumps({"results": []}),
        ]
        mock_tool_factory.return_value.execute.return_value = {
            "status": "success", "data": {}
        }
        runner = _transcript_runner(mock_chat_port, mock_tool_factory)

        results = runner.run("prompt", Path("."), [], "")[0]

        assert results == []

    def test_max_turns_exceeded_returns_none(
        self, mock_chat_port, mock_tool_factory,
    ) -> None:
        mock_chat_port.send.side_effect = [
            json.dumps({"action": "read_file", "args": "a.py"})
        ] * 5
        mock_tool_factory.return_value.execute.return_value = {
            "status": "success", "data": {}
        }
        runner = _transcript_runner(mock_chat_port, mock_tool_factory)

        results = runner.run("prompt", Path("."), [], "")[0]

        assert results is None
        assert mock_chat_port.send.call_count == 3

    def test_budget_exhaustion_returns_none_without_tool_execution(
        self, mock_chat_port, mock_tool_factory,
    ) -> None:
        dependencies = _dependencies(mock_chat_port, mock_tool_factory)
        mock_chat_port.send.side_effect = ReviewBudgetExhaustedError(
            "verifier budget exhausted"
        )
        conversation = VerificationConversation(
            dependencies, VerificationResponseParser(),
        )

        results, messages = conversation.run(
            VerificationConversationRequest(
                system_prompt="prompt",
                repo_path=Path("."),
                changed_files=[],
            )
        )

        assert results is None
        assert len(messages) == 2
        mock_tool_factory.return_value.execute.assert_not_called()
        assert any(
            severity == "warning" and "budget" in message.lower()
            for severity, message in dependencies.logger.calls
        )

    def test_generic_chat_error_is_not_swallowed(
        self, mock_chat_port, mock_tool_factory,
    ) -> None:
        dependencies = _dependencies(mock_chat_port, mock_tool_factory)
        mock_chat_port.send.side_effect = RuntimeError("connection failed")
        conversation = VerificationConversation(
            dependencies, VerificationResponseParser(),
        )

        with pytest.raises(RuntimeError, match="connection failed"):
            conversation.run(
                VerificationConversationRequest(
                    system_prompt="prompt",
                    repo_path=Path("."),
                    changed_files=[],
                )
            )

    def test_aborts_after_repeated_invalid_tool_results(
        self, mock_chat_port, mock_tool_factory,
    ) -> None:
        invalid_tool = json.dumps({"action": "run_snippet", "args": ""})
        mock_chat_port.send.side_effect = [invalid_tool] * 5
        mock_tool_factory.return_value.execute.return_value = {
            "status": "error", "error": "run_snippet requires a non-empty snippet argument"
        }
        runner = _transcript_runner(mock_chat_port, mock_tool_factory)

        results = runner.run("prompt", Path("."), [], "")[0]

        assert results is None
        assert mock_chat_port.send.call_count == 3

    def test_aborts_after_interleaved_invalid_tool_results(
        self, mock_chat_port, mock_tool_factory,
    ) -> None:
        invalid = json.dumps({"action": "run_snippet", "args": {"snippet": "x"}})
        valid = json.dumps({"action": "read_file", "args": "src/a.py"})
        mock_chat_port.send.side_effect = [invalid, valid, invalid, valid, invalid]
        mock_tool_factory.return_value.execute.side_effect = [
            {"status": "error", "error": "invalid snippet"},
            {"status": "success", "data": {}},
            {"status": "error", "error": "invalid snippet"},
            {"status": "success", "data": {}},
            {"status": "error", "error": "invalid snippet"},
        ]
        runner = _transcript_runner(mock_chat_port, mock_tool_factory)

        results = runner.run("prompt", Path("."), [], "")[0]

        assert results is None
        assert mock_chat_port.send.call_count == 5

    def test_demands_exploration_when_results_without_tool_calls(
        self, mock_chat_port, mock_tool_factory,
    ) -> None:
        mock_chat_port.send.side_effect = [
            json.dumps(
                {"results": [{"finding_index": 0, "verified": True}]}
            ),
            json.dumps({"action": "read_file", "args": "src/a.py"}),
            json.dumps(
                {"results": [{"finding_index": 0, "verified": True}]}
            ),
        ]
        mock_tool_factory.return_value.execute.return_value = {
            "status": "success", "data": {}
        }
        runner = _transcript_runner(mock_chat_port, mock_tool_factory)

        results = runner.run("prompt", Path("."), [], "")[0]

        assert results == [{"finding_index": 0, "verified": True}]
        assert mock_chat_port.send.call_count == 3

    def test_aborts_when_model_refuses_exploration(
        self, mock_chat_port, mock_tool_factory,
    ) -> None:
        results_json = json.dumps(
            {"results": [{"finding_index": 0, "verified": True}]}
        )
        mock_chat_port.send.side_effect = [
            results_json, results_json, results_json,
        ]
        runner = _transcript_runner(mock_chat_port, mock_tool_factory)

        results = runner.run("prompt", Path("."), [], "")[0]

        assert results is None
        assert mock_chat_port.send.call_count == 3

    def test_verifier_scales_turn_budget_from_changed_files(
        self, mock_chat_port, mock_tool_factory,
    ) -> None:
        config = GuardrailScalingConfig(
            max_turns_base=1,
            max_turns_per_file=1,
            max_tool_calls_base=10,
            max_tool_calls_per_file=0,
        )
        mock_chat_port.send.side_effect = [
            json.dumps({"action": "read_file", "args": "src/a.py"}),
            json.dumps({"action": "read_file", "args": "src/b.py"}),
            json.dumps({"action": "read_file", "args": "src/c.py"}),
        ]
        mock_tool_factory.return_value.execute.return_value = {
            "status": "success", "data": {},
        }
        dependencies = _dependencies(
            mock_chat_port,
            mock_tool_factory,
            guardrail_scaling=config,
            max_turns=1,
        )
        conversation = VerificationConversation(
            dependencies, VerificationResponseParser(),
        )

        results, _ = conversation.run(
            VerificationConversationRequest(
                system_prompt="verify",
                repo_path=Path("."),
                changed_files=["src/a.py", "src/b.py"],
            )
        )

        assert results is None
        assert mock_chat_port.send.call_count == 3
