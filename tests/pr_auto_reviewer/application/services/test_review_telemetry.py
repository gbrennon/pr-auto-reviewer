from pr_auto_reviewer.application.services.review_telemetry import ReviewTelemetry
from pr_auto_reviewer.domain.value_objects.tool_result import ToolResult
from tests.pr_auto_reviewer.application.services.fake_logger import FakeLoggerPort


class TestReviewTelemetry:
    def test_peer_turn_record_contains_bounded_diagnostic_fields(self) -> None:
        logger = FakeLoggerPort()
        telemetry = ReviewTelemetry(logger)

        telemetry.record_peer_llm_turn(
            review_session="session with spaces",
            phase_name="phase=one",
            phase_index=2,
            turn=3,
            history_messages=4,
            estimated_history_tokens=5,
            response_chars=6,
            parse_kind="verdict",
            duration_seconds=1.25,
            verdict_nudged=True,
        )

        message = logger.calls[-1][1]
        assert message.startswith("review_telemetry event=peer_llm_turn ")
        assert "review_session=session_with_spaces" in message
        assert "phase_name=phase_one" in message
        assert "phase_index=2" in message
        assert "turn=3" in message
        assert "history_messages=4" in message
        assert "estimated_history_tokens=5" in message
        assert "response_chars=6" in message
        assert "parse_kind=verdict" in message
        assert "duration_seconds=1.250" in message
        assert "verdict_nudged=true" in message

    def test_tool_turn_record_reports_sizes_without_result_contents(self) -> None:
        logger = FakeLoggerPort()
        telemetry = ReviewTelemetry(logger)
        result = ToolResult(
            status="ok",
            data={
                "stdout": "private stdout",
                "stderr": "private stderr",
                "stdout_total_chars": 40,
                "stderr_total_chars": 12,
                "stdout_truncated": True,
                "stderr_truncated": False,
            },
        )

        telemetry.record_tool_turn(
            review_session="session",
            phase_name="phase",
            phase_index=1,
            turn=2,
            tool_name="run_snippet",
            serialized_tool_result_size=99,
            result=result,
            duration_seconds=0.5,
        )

        message = logger.calls[-1][1]
        assert message.startswith("review_telemetry event=tool_turn ")
        assert "tool_name=run_snippet" in message
        assert "serialized_tool_result_size=99" in message
        assert "stdout_size=40" in message
        assert "stdout_truncated=true" in message
        assert "stderr_size=12" in message
        assert "stderr_truncated=false" in message
        assert "duration_seconds=0.500" in message
        assert "private stdout" not in message
        assert "private stderr" not in message

    def test_phase_retry_and_publication_records_include_outcomes(self) -> None:
        logger = FakeLoggerPort()
        telemetry = ReviewTelemetry(logger)

        telemetry.record_phase_attempt(
            review_session="session",
            phase_name="phase",
            phase_index=1,
            attempt=2,
            elapsed_seconds=3.5,
            turns=4,
            read_file_calls=5,
            run_snippet_calls=6,
            outcome="UnparseableReviewResponseError",
        )
        telemetry.record_publication_attempt(
            review_session="session",
            pr_identifier="owner/repo#42",
            duration_seconds=0.75,
            outcome="completed",
            item_count=3,
            verdict="changes_requested",
        )

        phase_message = logger.calls[-2][1]
        publication_message = logger.calls[-1][1]
        assert "event=phase_attempt" in phase_message
        assert "attempt=2" in phase_message
        assert "elapsed_seconds=3.500" in phase_message
        assert "turns=4" in phase_message
        assert "read_file_calls=5" in phase_message
        assert "run_snippet_calls=6" in phase_message
        assert "outcome=UnparseableReviewResponseError" in phase_message
        assert "event=publication_attempt" in publication_message
        assert "pr_identifier=owner/repo#42" in publication_message
        assert "duration_seconds=0.750" in publication_message
        assert "outcome=completed" in publication_message
        assert "item_count=3" in publication_message
        assert "verdict=changes_requested" in publication_message

    def test_tool_result_error_is_recorded_as_error_outcome(self) -> None:
        logger = FakeLoggerPort()
        telemetry = ReviewTelemetry(logger)

        telemetry.record_tool_turn(
            review_session="session",
            phase_name="phase",
            phase_index=1,
            turn=2,
            tool_name="read_file",
            serialized_tool_result_size=10,
            result=ToolResult(status="error", error="tool failed"),
            duration_seconds=0.5,
        )

        assert "outcome=error" in logger.calls[-1][1]

    def test_logger_failure_does_not_escape_telemetry(self) -> None:
        class RaisingLogger(FakeLoggerPort):
            def info(self, _message: str) -> None:
                raise RuntimeError("logger unavailable")

        telemetry = ReviewTelemetry(RaisingLogger())

        telemetry.record_peer_llm_turn(
            review_session="session",
            phase_name="phase",
            phase_index=1,
            turn=1,
            history_messages=1,
            estimated_history_tokens=1,
            response_chars=1,
            parse_kind="verdict",
            duration_seconds=0.1,
            verdict_nudged=False,
        )
