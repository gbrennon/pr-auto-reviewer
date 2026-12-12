from dataclasses import replace
from pathlib import Path

import pytest

from pr_auto_reviewer.domain.exceptions.review_budget_exhausted_error import (
    ReviewBudgetExhaustedError,
)
from pr_auto_reviewer.domain.messages.events.findings_aggregated_event import (
    FindingsAggregatedEvent,
)
from pr_auto_reviewer.domain.messages.events.phase_completed_event import (
    PhaseCompletedEvent,
)
from pr_auto_reviewer.infrastructure.event_bus.in_memory_event_bus import (
    InMemoryEventBus,
)

from ._helpers import *


class TestMultiPhaseReviewOrchestrator:
    """Tests for the public multi-phase orchestration facade."""

    def _command(self, plan, repo_path=Path("/tmp"), changed_files=None, model="test"):
        return RunMultiPhaseReviewCommand(
            plan=plan,
            repo_path=repo_path,
            changed_files=changed_files or ["src/main.py"],
            model=model,
            review_session="test-session",
        )

    def _single_plan(self, **kwargs):
        suggestions_phase_id = kwargs.pop("suggestions_phase_id", None)
        return ReviewPlan(
            phases=(ReviewPhase(
                phase_id="engineer",
                phase_name="Engineer Review",
                system_prompt="review",
                **kwargs,
            ),),
            methodology="test",
            suggestions_phase_id=suggestions_phase_id,
        )

    def _wired_runner(self, bus, **kwargs):
        return _build_runner(
            command_bus=bus,
            tool_factory=lambda *args: object(),
            **kwargs,
        )
    def _register_review_handlers(self, bus):
        def aggregate(command):
            return _code_review(
                verdict=ReviewVerdict.coerce(command.phase_result.llm_verdict)
                or ReviewVerdict.APPROVED,
                items=list(command.items),
                suggestions=[
                    _make_review_finding(
                        entry.get("file", ""), entry.get("description", "")
                    )
                    for entry in (
                        command.suggestions_phase_result.llm_suggestions
                        if command.suggestions_phase_result is not None
                        else []
                    )
                ],
            )

        bus.register(AggregateReviewFindingsCommand, aggregate)
        bus.register(VerifyFindingsCommand, lambda command: list(command.items))

    def test_execute_returns_complete_actionable_review(
        self, tmp_path: Path,
    ) -> None:
        (tmp_path / "src").mkdir()
        (tmp_path / "src/main.py").write_text("def main():\n    return 1\n")
        bus = InMemoryCommandBus()
        bus.register(
            RunAgentConversationCommand,
            lambda command: _phase_result(
                verdict="changes_requested",
                reason="A verified issue remains.",
                summary="The change needs correction.",
                items=[
                    _make_review_finding("src/main.py", "fix this", severity="major")
                ],
                read_file_paths=("src/main.py",),
            ),
        )
        self._register_review_handlers(bus)
        runner = self._wired_runner(bus)

        result = runner.run(
            self._command(self._single_plan(), repo_path=tmp_path)
        )

        assert result.verdict is ReviewVerdict.CHANGES_REQUESTED
        assert [item.description for item in result.items] == ["fix this"]

    def test_phase_completion_uses_event_bus(self) -> None:
        command_bus = InMemoryCommandBus()
        command_bus.register(
            RunAgentConversationCommand,
            lambda command: _phase_result(
                verdict="approved",
                reason="No issues found.",
                summary="The change is clean.",
            ),
        )
        command_bus.register(
            PhaseCompletedEvent,
            lambda event: pytest.fail("phase completion used the command bus"),
        )
        self._register_review_handlers(command_bus)
        event_bus = InMemoryEventBus()
        events = []
        event_bus.subscribe(PhaseCompletedEvent, events.append)
        runner = self._wired_runner(command_bus, event_bus=event_bus)

        runner.run(self._command(self._single_plan()))

        assert len(events) == 1
        assert events[0].phase_name == "Engineer Review"
        assert events[0].total_findings == 0

    def test_execute_publishes_complete_clean_review(self) -> None:
        bus = InMemoryCommandBus()
        bus.register(
            RunAgentConversationCommand,
            lambda command: _phase_result(
                verdict="approved",
                reason="No issues found.",
                summary="The change is clean.",
            ),
        )
        runner = self._wired_runner(bus)

        result = runner.run(self._command(self._single_plan()))

        assert result.verdict is ReviewVerdict.APPROVED
        assert result.items == []
    def test_execute_rejects_empty_changes_requested_review(self) -> None:
        bus = InMemoryCommandBus()
        bus.register(
            RunAgentConversationCommand,
            lambda command: _phase_result(
                verdict="changes_requested",
                reason="The review was inconclusive.",
                summary="Evidence was insufficient.",
            ),
        )
        runner = self._wired_runner(bus)

        with _pytest.raises(ReviewVerdictError, match="inconclusive"):
            runner.run(self._command(self._single_plan()))



    def test_execute_propagates_llm_unavailability(self) -> None:
        bus = InMemoryCommandBus()

        def unavailable(command):
            raise LlmUnavailableError("host unreachable")

        bus.register(RunAgentConversationCommand, unavailable)
        runner = self._wired_runner(bus, max_review_attempts=1)

        with _pytest.raises(LlmUnavailableError, match="host unreachable"):
            runner.run(self._command(self._single_plan()))

    def test_execute_propagates_manager_llm_unavailable_error(self) -> None:
        class FailingManager:
            def brief(self, *args, **kwargs):
                raise LlmUnavailableError("manager unavailable")

        bus = InMemoryCommandBus()
        runner = self._wired_runner(bus, manager=FailingManager())

        with _pytest.raises(LlmUnavailableError, match="manager unavailable"):
            runner.run(self._command(self._single_plan()))

    def test_partial_loss_reexamines_and_returns_richer_retry(self) -> None:
        bus = InMemoryCommandBus()
        prompts: list[str] = []
        attempts = iter((
            _phase_result(
                verdict="changes_requested",
                reason="One finding survived verification.",
                summary="Partial result.",
                items=[_make_review_finding("src/main.py", "first", severity="major")],
                rejected_count=2,
            ),
            _phase_result(
                verdict="changes_requested",
                reason="Two findings survived verification.",
                summary="Richer result.",
                items=[
                    _make_review_finding("src/main.py", "first", severity="major"),
                    _make_review_finding("src/main.py", "second", severity="major"),
                ],
            ),
        ))

        def phase(command):
            prompts.append(command.system_prompt)
            return next(attempts)

        bus.register(RunAgentConversationCommand, phase)
        self._register_review_handlers(bus)
        runner = self._wired_runner(bus, max_feedback_attempts=2)

        result = runner.run(self._command(self._single_plan()))

        assert [item.description for item in result.items] == ["first", "second"]
        assert "reported" in prompts[1]
        assert "refuted" in prompts[1]
        assert "accepted" in prompts[1]

    def test_all_refuted_candidates_produce_clean_approved_review(self) -> None:
        bus = InMemoryCommandBus()
        bus.register(
            RunAgentConversationCommand,
            lambda command: _phase_result(
                verdict="approved",
                reason="Findings refuted against source.",
                summary="No genuine issue was confirmed.",
                rejected_count=2,
            ),
        )
        runner = self._wired_runner(bus, max_feedback_attempts=2)

        result = runner.run(self._command(self._single_plan()))

        assert result.verdict is ReviewVerdict.APPROVED
        assert result.items == []

    def test_all_verified_findings_produce_clean_approved_review(self) -> None:
        finding = _make_review_finding("src/main.py", "refuted")
        bus = InMemoryCommandBus()
        bus.register(
            RunAgentConversationCommand,
            lambda command: _phase_result(
                items=[finding],
                suggestions=[
                    {
                        "file": "src/main.py",
                        "description": "Keep the review boundary explicit.",
                    }
                ],
            ),
        )
        self._register_review_handlers(bus)
        bus.register(VerifyFindingsCommand, lambda command: [])
        events: list[FindingsAggregatedEvent] = []
        bus.register(FindingsAggregatedEvent, events.append)
        runner = self._wired_runner(bus)
        result = runner.run(
            self._command(self._single_plan(suggestions_phase_id="engineer"))
        )

        assert result.verdict is ReviewVerdict.APPROVED
        assert result.items == []
        assert events == []

    def test_feedback_reaches_every_phase(self) -> None:
        plan = ReviewPlan(
            phases=(
                ReviewPhase(
                    phase_id="engineer",
                    phase_name="Engineer Review",
                    system_prompt="EEP",
                ),
                ReviewPhase(
                    phase_id="architect",
                    phase_name="Architecture Review",
                    system_prompt="AAP",
                ),
            ),
            methodology="test",
        )
        bus = InMemoryCommandBus()
        prompts: list[str] = []
        first = True

        def phase(command):
            nonlocal first
            prompts.append(command.system_prompt)
            is_architecture = command.phase_name == "Architecture Review"
            result = _phase_result(
                verdict=(
                    "changes_requested"
                    if is_architecture
                    else "approved"
                ),
                reason=(
                    "A finding was reported."
                    if is_architecture
                    else "No issues found."
                ),
                summary=(
                    "The change needs correction."
                    if is_architecture
                    else "The change is safe."
                ),
                items=(
                    []
                    if not is_architecture
                    else [_make_review_finding(
                        "src/main.py",
                        "Initial finding" if first else "Recovered finding",
                        severity="major",
                    )]
                ),
                rejected_count=1 if is_architecture and first else 0,
            )
            if command.phase_name == "Architecture Review":
                first = False
            return result

        bus.register(RunAgentConversationCommand, phase)
        self._register_review_handlers(bus)
        runner = self._wired_runner(bus, max_feedback_attempts=2)

        result = runner.run(self._command(plan))

        assert [item.description for item in result.items] == ["Recovered finding"]
        assert any("reported" in prompt for prompt in prompts)
        feedback_prompts = [prompt for prompt in prompts if "reported" in prompt]
        assert len(feedback_prompts) == 2
        assert all("reported" in prompt for prompt in feedback_prompts)

    def test_only_first_phase_receives_changed_file_coverage(self) -> None:
        plan = ReviewPlan(
            phases=(
                ReviewPhase(phase_id="diff", phase_name="Diff", system_prompt="D"),
                ReviewPhase(phase_id="branch", phase_name="Branch", system_prompt="B"),
            ),
            methodology="test",
        )
        bus = InMemoryCommandBus()
        commands: list[RunAgentConversationCommand] = []

        def phase(command):
            commands.append(command)
            return _phase_result()

        bus.register(RunAgentConversationCommand, phase)
        runner = self._wired_runner(bus)

        result = runner.run(self._command(plan, changed_files=["first.py", "second.py"]))

        assert result.verdict is ReviewVerdict.APPROVED

        assert [command.coverage_files for command in commands] == [
            ("first.py", "second.py"),
            (),
        ]

    def test_role_and_manager_briefs_reach_phase_prompts(self) -> None:
        class Manager:
            def brief(self, *args, **kwargs):
                return "MANAGER BRIEF TEXT"

        plan = ReviewPlan(
            phases=(ReviewPhase(
                phase_id="engineer",
                phase_name="Engineer Review",
                system_prompt="EEP",
                role=EngineerAgent(),
            ),),
            methodology="test",
        )
        bus = InMemoryCommandBus()
        prompts: list[str] = []

        def phase(command):
            prompts.append(command.system_prompt)
            return _phase_result()

        bus.register(RunAgentConversationCommand, phase)
        runner = self._wired_runner(bus, manager=Manager())
        result = runner.run(self._command(plan))

        assert result.verdict is ReviewVerdict.APPROVED

        assert prompts[0].startswith("MANAGER BRIEF TEXT")
        assert "Your role: engineer" in prompts[0]

    def test_conversation_budget_fails_closed_before_partial_phase_result(
        self, tmp_path: Path
    ) -> None:
        source_file = tmp_path / "src" / "main.py"
        source_file.parent.mkdir()
        source_file.write_text("print('ok')\n")
        plan = ReviewPlan(
            phases=(
                ReviewPhase(
                    phase_id="engineer",
                    phase_name="Engineer",
                    system_prompt="",
                ),
                ReviewPhase(
                    phase_id="architect",
                    phase_name="Architect",
                    system_prompt="",
                ),
            ),
            methodology="test",
            suggestions_phase_id="architect",
        )
        item = _make_review_finding("src/main.py", "budget item")
        bus = InMemoryCommandBus()
        phase_calls: list[str] = []

        def phase(command):
            phase_calls.append(command.phase_name)
            return _phase_result(
                items=[item],
                suggestions=[
                    {
                        "file": "src/main.py",
                        "description": "Keep review responsibilities separated.",
                    }
                ],
            )

        bus.register(RunAgentConversationCommand, phase)
        self._register_review_handlers(bus)
        runner = self._wired_runner(bus, max_conversations=1)

        with pytest.raises(ReviewBudgetExhaustedError):
            runner.run(self._command(plan, repo_path=tmp_path))

        assert phase_calls == ["Engineer"]

    def test_suggestions_and_praise_aggregate_all_phases(self) -> None:
        plan = ReviewPlan(
            phases=(
                ReviewPhase(phase_id="engineer", phase_name="Engineer", system_prompt=""),
                ReviewPhase(phase_id="architect", phase_name="Architect", system_prompt=""),
            ),
            methodology="test",
            suggestions_phase_id="architect",
        )
        attempts = iter((
            _phase_result(
                items=[_make_review_finding("src/main.py", "grounded finding")],
                suggestions=[
                    {"file": "src/main.py", "description": "cross-phase suggestion"},
                    {"description": "engineer suggestion"},
                ],
            ),
            _phase_result(
                items=[_make_review_finding("src/main.py", "grounded finding")],
                suggestions=[
                    {"file": "src/main.py", "description": "cross-phase suggestion"},
                    {"description": "architect suggestion"},
                ],
                praise=[{"description": "clean architecture"}],
            ),
        ))
        bus = InMemoryCommandBus()
        bus.register(RunAgentConversationCommand, lambda command: next(attempts))
        bus.register(
            AggregateReviewFindingsCommand,
            lambda command: _code_review(
                items=list(command.items),
                suggestions=[
                    _make_review_finding("src/main.py", description)
                    for description in (
                        "cross-phase suggestion",
                        "engineer suggestion",
                        "architect suggestion",
                    )
                ],
                praise=[_make_review_finding("", "clean architecture")],
            ),
        )

        runner = self._wired_runner(bus)

        result = runner.run(self._command(plan))

        assert [item.description for item in result.suggestions] == [
            "cross-phase suggestion",
            "engineer suggestion",
            "architect suggestion",
        ]
        assert [item.description for item in result.praise] == ["clean architecture"]

    def test_review_without_findings_is_rejected(self) -> None:
        bus = InMemoryCommandBus()
        bus.register(
            RunAgentConversationCommand,
            lambda command: _phase_result(
                verdict="changes_requested",
                reason="the code is wrong",
                summary="The phase found a design flaw.",
            ),
        )
        runner = self._wired_runner(bus)

        with pytest.raises(ReviewVerdictError, match="inconclusive"):
            runner.run(self._command(self._single_plan()))

    def test_zero_item_metadata_paths_are_published(self, tmp_path: Path) -> None:
        relative_path = "crates/application/src/services/run_workflow_service.rs"
        absolute_path = tmp_path / relative_path
        absolute_path.parent.mkdir(parents=True)
        absolute_path.write_text("pub struct RunWorkflowService;\n")
        plan = ReviewPlan(
            phases=(ReviewPhase(
                phase_id="architect",
                phase_name="Architecture Review",
                system_prompt="",
            ),),
            methodology="test",
            suggestions_phase_id="architect",
        )
        bus = InMemoryCommandBus()
        bus.register(
            RunAgentConversationCommand,
            lambda command: _phase_result(
                suggestions=[{"file": str(absolute_path), "description": "suggestion"}],
                praise=[{"file": str(absolute_path), "description": "praise"}],
            ),
        )
        runner = self._wired_runner(bus)

        result = runner.run(self._command(
            plan,
            repo_path=tmp_path,
            changed_files=[relative_path],
        ))

        assert result.verdict is ReviewVerdict.APPROVED
        assert result.items == []

    def test_history_retains_resolved_regenerated_finding(self) -> None:
        historical = replace(
            _make_review_finding("src/main.py", "Role comparison is incorrect"),
            status="resolved",
        )
        regenerated = _make_review_finding(
            "src/main.py", "Role comparison is incorrect", severity="major"
        )
        bus = InMemoryCommandBus()
        bus.register(
            RunAgentConversationCommand,
            lambda command: _phase_result(
                verdict="changes_requested",
                reason="Needs changes",
                summary="A finding remains.",
                items=[regenerated],
                read_file_paths=("src/main.py",),
            ),
        )
        self._register_review_handlers(bus)
        runner = self._wired_runner(bus)

        result = runner.run(RunMultiPhaseReviewCommand(
            plan=self._single_plan(),
            repo_path=Path("/tmp"),
            changed_files=["src/main.py"],
            model="test",
            review_session="test-session",
            prior_items=[historical],
        ))

        assert result.items == [historical]

    def test_nonblocking_requested_verdict_fails_closed(self) -> None:
        bus = InMemoryCommandBus()
        bus.register(
            RunAgentConversationCommand,
            lambda command: _phase_result(
                verdict="changes_requested",
                reason="Minor issue remains.",
                summary="Needs changes.",
                items=[_make_review_finding("src/main.py", "Minor issue")],
            ),
        )
        self._register_review_handlers(bus)
        runner = self._wired_runner(bus)

        with pytest.raises(ReviewVerdictError, match="inconclusive"):
            runner.run(self._command(self._single_plan()))
