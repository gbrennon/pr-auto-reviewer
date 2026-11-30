from dataclasses import replace

from pr_auto_reviewer.domain.entities.architect_agent import ArchitectAgent
from pr_auto_reviewer.domain.value_objects.review_execution_context import (
    ReviewExecutionContext,
)

from ._helpers import *


class TestMultiPhaseReviewOrchestrator:
    """Tests for the MultiPhaseReviewOrchestratorService."""
    def test_phase_loop_assigns_one_based_index_total_and_role(
        self, mock_command_bus, mock_tool_factory,
    ) -> None:
        orchestrator = MultiPhaseReviewOrchestratorService(
            command_bus=mock_command_bus,
            tool_factory=mock_tool_factory,
        )
        seen: list[dict[str, object]] = []
        orchestrator.__dict__["_run_phase_with_retry"] = (
            lambda **kwargs: (seen.append(kwargs) or _phase_result())
        )
        orchestrator.__dict__["_adjudicate_phase"] = (
            lambda **kwargs: kwargs["phase_result"]
        )
        plan = ReviewPlan(
            phases=(
                ReviewPhase(
                    phase_id="engineer",
                    phase_name="Engineer Review",
                    system_prompt="",
                    role=EngineerAgent(),
                ),
                ReviewPhase(
                    phase_id="architect",
                    phase_name="Architect Review",
                    system_prompt="",
                    role=ArchitectAgent(),
                ),
            ),
            methodology="",
        )

        orchestrator._run_phases_with_context(
            plan,
            ReviewExecutionContext(
                repo_path=Path("."),
                changed_files=(),
                model="test",
                base_sha="",
                existing_item_ids=frozenset(),
                pr_identifier_service="owner/repo#1",
                review_session="session",
            ),
        )

        assert [
            (
                item["phase_index"],
                item["total_phases"],
                item["subagent_role"],
            )
            for item in seen
        ] == [(1, 2, "engineer"), (2, 2, "architect")]


    def test_execute_full_retry(
        self, mock_command_bus, mock_tool_factory,
    ) -> None:
        """Full execution returns the review produced by the phase run."""
        orchestrator = MultiPhaseReviewOrchestratorService(
            command_bus=mock_command_bus,
            tool_factory=mock_tool_factory,
            max_retries=2,
        )
        plan = ReviewPlan(phases=_plan(), methodology="sub-agent-multi-phase")
        orchestrator.__dict__["_run_phases"] = lambda plan, repo_path=None, changed_files=None, model="", accumulated_items=None, initial_feedback="", existing_item_ids=frozenset(), pr_identifier_service="", review_session="", base_sha="", **kwargs: _outcome(
            verdict=ReviewVerdict.CHANGES_REQUESTED,
            items=[_make_review_item("src/main.py", "found")],
        )
        result = orchestrator.execute(
            RunMultiPhaseReviewCommand(
                plan=plan,
                repo_path=Path("/tmp"),
                changed_files=["src/main.py"],
                model="test",
                review_session="test-session",
            )
        )
        assert result is not None
        assert len(result.items) == 1

    def test_execute_with_llm_unavailable(
        self, mock_command_bus, mock_tool_factory,
    ) -> None:
        """Test execution when LLM is unavailable."""
        orchestrator = MultiPhaseReviewOrchestratorService(
            command_bus=mock_command_bus,
            tool_factory=mock_tool_factory,
            max_retries=1,
        )
        plan = ReviewPlan(phases=_plan(), methodology="sub-agent-multi-phase")

        def failing_run_phases(*args, **kwargs):
            raise MaxTurnsExceededError("Phase exceeded max turns (attempt 1)")

        orchestrator.__dict__["_run_phases"] = failing_run_phases
        # After max retries with no findings, refusing a default outcome is
        # mandatory: no silent COMMENTED fallback may be published.

        with _pytest.raises(ReviewVerdictError) as error_info:
            orchestrator.execute(
                RunMultiPhaseReviewCommand(
                    plan=plan,
                    repo_path=Path("/tmp"),
                    changed_files=["src/main.py"],
                    model="test",
                    review_session="test-session",
                )
            )

        error = error_info.value
        assert "Phase exceeded max turns (attempt 1)" in str(error)
        assert isinstance(error.__cause__, MaxTurnsExceededError)

    def test_coverage_exhaustion_is_not_retried(
        self, mock_command_bus, mock_tool_factory,
    ) -> None:
        orchestrator = MultiPhaseReviewOrchestratorService(
            command_bus=mock_command_bus,
            tool_factory=mock_tool_factory,
            max_retries=3,
        )
        plan = ReviewPlan(phases=_plan(), methodology="sub-agent-multi-phase")
        attempts = iter([
            ReviewCoverageExhaustedError(
                phase_name="coverage",
                turn=18,
                tool_calls=8,
                missing_files=("src/main.py",),
            ),
            _outcome(
                items=[_make_review_item("src/main.py", "retried")],
            ),
        ])

        def run_phases(*args, **kwargs):
            outcome = next(attempts)
            if isinstance(outcome, Exception):
                raise outcome
            return outcome

        orchestrator.__dict__["_run_phases"] = run_phases

        with _pytest.raises(
            ReviewCoverageExhaustedError, match="missing coverage",
        ):
            orchestrator._run_phases_full_retry(
                plan=plan,
                repo_path=Path("/tmp"),
                changed_files=["src/main.py"],
                model="test",
                review_session="test-session",
            )


    def test_execute_propagates_manager_llm_unavailable_error(
        self, mock_command_bus, mock_tool_factory,
    ) -> None:
        manager = MagicMock()
        manager.brief.side_effect = LlmUnavailableError("host unreachable")
        orchestrator = MultiPhaseReviewOrchestratorService(
            command_bus=mock_command_bus,
            tool_factory=mock_tool_factory,
            manager=manager,
            max_retries=3,
        )
        plan = ReviewPlan(
            phases=_plan(), methodology="sub-agent-multi-phase"
        )

        with _pytest.raises(LlmUnavailableError, match="host unreachable"):
            orchestrator.execute(
                RunMultiPhaseReviewCommand(
                    plan=plan,
                    repo_path=Path("/tmp"),
                    changed_files=["src/main.py"],
                    model="test",
                    review_session="test-session",
                )
            )

        conversation_calls = [
            call for call in mock_command_bus.dispatch.call_args_list
            if isinstance(call.args[0], RunAgentConversationCommand)
        ]
        assert conversation_calls == []

    def test__run_phases_full_retry_no_items(
        self, mock_command_bus, mock_tool_factory,
    ) -> None:
        """Test _run_phases_full_retry when no items are found."""
        orchestrator = MultiPhaseReviewOrchestratorService(
            command_bus=mock_command_bus,
            tool_factory=mock_tool_factory,
            max_retries=3,
        )

        plan = ReviewPlan(phases=_plan(), methodology="sub-agent-multi-phase")

        # Make _run_phases return a result with no items
        orchestrator.__dict__["_run_phases"] = lambda plan, repo_path=None, changed_files=None, model="", accumulated_items=None, initial_feedback="", existing_item_ids=frozenset(), pr_identifier_service="", review_session="", base_sha="", **kwargs: _outcome(
            verdict=ReviewVerdict.APPROVED,
            reason="No issues found",
            summary="No issues found",
            dropped_findings=1,
        )
        orchestrator.__dict__["_run_feedback_loop"] = lambda plan, repo_path, changed_files, model, previous_result, existing_item_ids=frozenset(), pr_identifier_service="", review_session="", base_sha="", prior_items=None, prior_suggestions=None, previous_dropped_findings=0: _outcome(
            verdict=ReviewVerdict.APPROVED,
            reason="Recovered after feedback",
            summary="Issues resolved",
            items=[_make_review_item("src/main.py", "kept")],
        ).review

        result = orchestrator._run_phases_full_retry(
            plan=plan,
            repo_path=Path("/tmp"),
            changed_files=["src/main.py"],
            model="test",
            review_session="test-session",
        )

        assert result.verdict == ReviewVerdict.APPROVED.value
        assert len(result.items) == 1


    def test__run_phases_full_retry_with_items(
        self, mock_command_bus, mock_tool_factory,
    ) -> None:
        """Test _run_phases_full_retry when items are found."""
        orchestrator = MultiPhaseReviewOrchestratorService(
            command_bus=mock_command_bus,
            tool_factory=mock_tool_factory,
            max_retries=1,
        )

        plan = ReviewPlan(phases=_plan(), methodology="sub-agent-multi-phase")

        # Make _run_phases return a result with items
        orchestrator.__dict__["_run_phases"] = lambda plan, repo_path=None, changed_files=None, model="", accumulated_items=None, initial_feedback="", existing_item_ids=frozenset(), pr_identifier_service="", review_session="", base_sha="", **kwargs: _outcome(
            verdict=ReviewVerdict.APPROVED,
            reason="LGTM",
            summary="Looks good",
            items=[_make_review_item("src/main.py", "fix something")],
        )

        result = orchestrator._run_phases_full_retry(
            plan=plan,
            repo_path=Path("/tmp"),
            changed_files=["src/main.py"],
            model="test",
            review_session="test-session",
        )

        assert result.verdict == ReviewVerdict.APPROVED.value
        assert len(result.items) == 1

    def test__run_feedback_loop(
        self, mock_command_bus, mock_tool_factory,
    ) -> None:
        """Test _run_feedback_loop logic."""
        orchestrator = MultiPhaseReviewOrchestratorService(
            command_bus=mock_command_bus,
            tool_factory=mock_tool_factory,
            max_feedback_rounds=2,
        )

        plan = ReviewPlan(phases=_plan(), methodology="sub-agent-multi-phase")

        # Second round returns items
        orchestrator.__dict__["_run_phases"] = lambda plan, repo_path=None, changed_files=None, model="", accumulated_items=None, initial_feedback="", existing_item_ids=frozenset(), pr_identifier_service="", review_session="", base_sha="", **kwargs: _outcome(
            verdict=ReviewVerdict.APPROVED,
            reason="Fixed",
            summary="Issues fixed",
            items=[_make_review_item("src/main.py", "fixed")],
        )

        result = orchestrator._run_feedback_loop(
            plan=plan,
            repo_path=Path("/tmp"),
            changed_files=["src/main.py"],
            model="test",
            review_session="test-session",
            pr_identifier_service="o/r#1",
            previous_result=_code_review(verdict=ReviewVerdict.CHANGES_REQUESTED),
        )

        assert result.verdict == ReviewVerdict.APPROVED.value
        assert len(result.items) == 1

    def test__build_feedback_context(
        self, mock_command_bus, mock_tool_factory,
    ) -> None:
        """Test _build_feedback_context."""
        orchestrator = MultiPhaseReviewOrchestratorService(
            command_bus=mock_command_bus,
            tool_factory=mock_tool_factory,
        )

        result = _code_review(
            verdict=ReviewVerdict.CHANGES_REQUESTED,
            reason="No issues",
            summary="No issues found",
        )

        context = orchestrator._build_feedback_context(result, 1, [])
        assert "Attempt #1" in context
        assert "No issues found" in context

    def test_feedback_prepended_to_every_phase_not_just_first(
        self, mock_command_bus, mock_tool_factory,
    ) -> None:
        """Escalation reaches ALL phases in a feedback round, so logs differ."""
        plan = ReviewPlan(
            phases=(
                ReviewPhase(
                    phase_id="engineer", phase_name="Engineer Review",
                    system_prompt="EEP",
                ),
                ReviewPhase(
                    phase_id="architect", phase_name="Architecture Review",
                    system_prompt="AAP",
                ),
            ),
            methodology="MM",
        )
        orchestrator = MultiPhaseReviewOrchestratorService(
            command_bus=mock_command_bus,
            tool_factory=mock_tool_factory,
        )
        phase_result = _phase_result(verdict="approved")
        mock_command_bus.dispatch.side_effect = [
            phase_result, MagicMock(), phase_result, MagicMock(),
            phase_result, MagicMock(), phase_result, MagicMock(),
        ]
        feedback = orchestrator._build_feedback_context(
            _code_review(verdict=ReviewVerdict.CHANGES_REQUESTED), 1, []
        )

        orchestrator._run_phases(
            plan, Path("/tmp"), ["src/main.py"], "test",
            initial_feedback=feedback,
        )

        prompts = [
            call[0][0].system_prompt
            for call in mock_command_bus.dispatch.call_args_list
            if isinstance(call[0][0], RunAgentConversationCommand)
        ]
        assert len(prompts) == 2  # one conversation command per phase
        phase_prompts = [p for p in prompts if "EEP" in p or "AAP" in p]
        assert len(phase_prompts) == 2
        assert all(feedback in p for p in phase_prompts)

    def test_only_first_phase_requires_complete_changed_file_coverage(
        self, mock_command_bus, mock_tool_factory,
    ) -> None:
        plan = ReviewPlan(
            phases=(
                ReviewPhase(
                    phase_id="diff", phase_name="Diff", system_prompt="D",
                ),
                ReviewPhase(
                    phase_id="branch", phase_name="Branch", system_prompt="B",
                ),
            ),
            methodology="MM",
        )
        phase_result = _phase_result(verdict="approved")
        mock_command_bus.dispatch.side_effect = [
            phase_result, MagicMock(), phase_result, MagicMock(),
        ]
        orchestrator = MultiPhaseReviewOrchestratorService(
            command_bus=mock_command_bus,
            tool_factory=mock_tool_factory,
        )

        orchestrator._run_phases(
            plan, Path("/tmp"), ["first.py", "second.py"], "test",
        )

        commands = [
            call.args[0]
            for call in mock_command_bus.dispatch.call_args_list
            if isinstance(call.args[0], RunAgentConversationCommand)
        ]
        assert [command.coverage_files for command in commands] == [
            ("first.py", "second.py"),
            (),
        ]

    def test_role_brief_and_manager_brief_reach_phase_prompts(
        self, mock_command_bus, mock_tool_factory,
    ) -> None:
        """Phase role and plan manager brief are composed into phase prompts."""
        plan = ReviewPlan(
            phases=(
                ReviewPhase(
                    phase_id="engineer", phase_name="Engineer Review",
                    system_prompt="EEP", role=EngineerAgent(),
                ),
                ReviewPhase(
                    phase_id="architect", phase_name="Architecture Review",
                    system_prompt="AAP",
                ),
            ),
            methodology="MM",
            manager_brief="MANAGER BRIEF TEXT",
        )
        orchestrator = MultiPhaseReviewOrchestratorService(
            command_bus=mock_command_bus,
            tool_factory=mock_tool_factory,
        )
        phase_result = _phase_result(verdict="approved")
        mock_command_bus.dispatch.side_effect = [
            phase_result, MagicMock(), phase_result, MagicMock(),
        ]

        orchestrator._run_phases(
            plan, Path("/tmp"), ["src/main.py"], "test",
        )

        prompts = [
            call[0][0].system_prompt
            for call in mock_command_bus.dispatch.call_args_list
            if isinstance(call[0][0], RunAgentConversationCommand)
        ]
        assert len(prompts) == 2
        phase_prompts = [p for p in prompts if "EEP" in p or "AAP" in p]
        assert phase_prompts[0].startswith("MANAGER BRIEF TEXT")
        assert "Your role: engineer" in phase_prompts[0]
        assert "Your role: engineer" not in phase_prompts[1]

    def test__run_phases_with_feedback(
        self, mock_command_bus, mock_tool_factory,
    ) -> None:
        """Test _run_phases with initial_feedback."""
        orchestrator = MultiPhaseReviewOrchestratorService(
            command_bus=mock_command_bus,
            tool_factory=mock_tool_factory,
        )

        plan = ReviewPlan(phases=_plan(), methodology="sub-agent-multi-phase")

        # First run returns no items
        orchestrator.__dict__["_run_phases"] = lambda plan, repo_path=None, changed_files=None, model="", accumulated_items=None, initial_feedback="", existing_item_ids=frozenset(), pr_identifier_service="", review_session="", base_sha="", **kwargs: _outcome(
            verdict=ReviewVerdict.APPROVED,
            reason="No issues",
            summary="No issues",
        )

        # Second run with feedback returns items
        orchestrator.__dict__["_run_phases"] = lambda plan, repo_path=None, changed_files=None, model="", accumulated_items=None, initial_feedback="", existing_item_ids=frozenset(), pr_identifier_service="", review_session="", base_sha="", **kwargs: _outcome(
            verdict=ReviewVerdict.APPROVED,
            reason="Fixed",
            summary="Issues fixed",
            items=[_make_review_item("src/main.py", "fixed")],
        )

        result = orchestrator._run_phases_full_retry(
            plan=plan,
            repo_path=Path("/tmp"),
            changed_files=["src/main.py"],
            model="test",
            review_session="test-session",
        )

        assert result.verdict == ReviewVerdict.APPROVED.value

    def test__rebuild_after_verification(
        self, mock_command_bus, mock_tool_factory,
    ) -> None:
        """Test _rebuild_after_verification."""
        orchestrator = MultiPhaseReviewOrchestratorService(
            command_bus=mock_command_bus,
            tool_factory=mock_tool_factory,
        )

        verified_items = [_make_review_item("src/main.py", "kept item")]
        previous = _code_review(
            verdict=ReviewVerdict.CHANGES_REQUESTED,
            items=[_make_review_item("src/main.py", "dropped item")],
        )

        result = orchestrator._rebuild_after_verification(
            verified_items=verified_items,
            model="test",
            previous=previous,
        )

        assert len(result.items) == 1
        assert result.items[0].description == "kept item"

    def test_rebuild_after_verification_preserves_dropped_finding_disposition(
        self, mock_command_bus, mock_tool_factory,
    ) -> None:
        orchestrator = MultiPhaseReviewOrchestratorService(
            command_bus=mock_command_bus,
            tool_factory=mock_tool_factory,
        )

        previous = _code_review(
            verdict=ReviewVerdict.CHANGES_REQUESTED,
            items=[_make_review_item("src/main.py", "dropped item")],
        )

        result = orchestrator._rebuild_after_verification(
            verified_items=[],
            model="test",
            previous=previous,
        )

        assert result.verdict is ReviewVerdict.CHANGES_REQUESTED
        assert result.items == []
        assert "did not survive verification" in result.reason

    def test__is_max_turns_exceeded(self, mock_command_bus, mock_tool_factory) -> None:
        """Only MaxTurnsExceededError counts as turn exhaustion."""
        orchestrator = MultiPhaseReviewOrchestratorService(
            command_bus=mock_command_bus,
            tool_factory=mock_tool_factory,
        )

        assert orchestrator._is_max_turns_exceeded(
            MaxTurnsExceededError("Phase exceeded max turns (10)")
        )
        assert not orchestrator._is_max_turns_exceeded(
            AdvisorBlockedError("Advisor blocked phase after 2 blocking grades")
        )
        assert not orchestrator._is_max_turns_exceeded(
            LlmUnavailableError("Ollama unreachable")
        )
        assert not orchestrator._is_max_turns_exceeded(
            ReviewCoverageExhaustedError(
                phase_name="coverage",
                turn=18,
                tool_calls=8,
                missing_files=("src/main.py",),
            )
        )


    def test_execute_with_command_bus(
        self, mock_command_bus, mock_tool_factory,
    ) -> None:
        """Test full execute flow with command bus."""
        orchestrator = MultiPhaseReviewOrchestratorService(
            command_bus=mock_command_bus,
            tool_factory=mock_tool_factory,
        )

        plan = ReviewPlan(phases=_plan(), methodology="sub-agent-multi-phase")

        # Make _run_phases return a result with items
        orchestrator.__dict__["_run_phases"] = lambda plan, repo_path=None, changed_files=None, model="", accumulated_items=None, initial_feedback="", existing_item_ids=frozenset(), pr_identifier_service="", review_session="", base_sha="", **kwargs: _outcome(
            verdict=ReviewVerdict.APPROVED,
            reason="LGTM",
            summary="Looks good",
            items=[_make_review_item("src/main.py", "fix something")],
        )

        result = orchestrator.execute(
            RunMultiPhaseReviewCommand(
                plan=plan,
                repo_path=Path("/tmp"),
                changed_files=["src/main.py"],
                model="test",
                review_session="test-session",
            )
        )

        assert result.verdict == ReviewVerdict.APPROVED.value
        assert len(result.items) == 1

    def test_execute_respects_conversation_budget(
        self, mock_command_bus, mock_tool_factory, tmp_path,
    ) -> None:
        """A conversation budget caps the total peer conversations per review."""
        source_file = tmp_path / "src" / "main.py"
        source_file.parent.mkdir()
        source_file.write_text("print('ok')\n")
        plan = ReviewPlan(
            phases=(
                ReviewPhase(
                    phase_id="engineer", phase_name="Engineer Review",
                    system_prompt="",
                ),
                ReviewPhase(
                    phase_id="architect", phase_name="Architecture Review",
                    system_prompt="",
                ),
            ),
            methodology="m",
            suggestions_phase_id="architect",
        )
        orchestrator = MultiPhaseReviewOrchestratorService(
            command_bus=mock_command_bus,
            tool_factory=mock_tool_factory,
            max_conversations=1,
        )
        engineer_result = _phase_result(
            verdict="approved",
            items=[ReviewItem(
                file_path="src/main.py",
                line="1",
                severity="minor",
                category="style",
                description="budget item",
                current_code="print('ok')",
                suggested_fix="print('fixed')",
            )],
        )
        # The first conversation consumes the budget; the second phase must
        # never start one. Event publishes are satisfied ad hoc so they don't
        # exhaust the mock — only the conversation dispatch is budgeted.
        def dispatch(command):
            if isinstance(command, RunAgentConversationCommand):
                return engineer_result
            if isinstance(command, VerifyFindingsCommand):
                return command.items
            if isinstance(command, AggregateReviewFindingsCommand):
                return _code_review(items=list(command.items))
            return MagicMock()

        mock_command_bus.dispatch.side_effect = dispatch

        result = orchestrator.execute(
            RunMultiPhaseReviewCommand(
                plan=plan,
                repo_path=tmp_path,
                changed_files=["src/main.py"],
                model="test",
                review_session="test-session",
            )
        )

        conversation_calls = [
            call
            for call in mock_command_bus.dispatch.call_args_list
            if isinstance(call.args[0], RunAgentConversationCommand)
        ]
        assert len(conversation_calls) == 1
        # The first phase's item is salvaged into the published review rather
        # than everything being lost to the budget stop.
        assert len(result.items) == 1
        assert result.items[0].description == "budget item"

    def test_run_phases_sources_suggestions_from_plan_suggestions_phase(
        self, mock_command_bus, mock_tool_factory,
    ) -> None:
        """The architect phase's llm_suggestions feed the final review's suggestions."""
        plan = ReviewPlan(
            phases=(
                ReviewPhase(
                    phase_id="engineer", phase_name="Engineer Review",
                    system_prompt="",
                ),
                ReviewPhase(
                    phase_id="architect", phase_name="Architecture Review",
                    system_prompt="",
                ),
            ),
            methodology="m",
            suggestions_phase_id="architect",
        )
        orchestrator = MultiPhaseReviewOrchestratorService(
            command_bus=mock_command_bus,
            tool_factory=mock_tool_factory,
        )
        engineer_result = _phase_result(
            suggestions=[{"description": "engineer suggestion"}],
        )
        architect_result = _phase_result(
            verdict="approved",
            suggestions=[{"description": "architect suggestion"}],
            praise=[{"description": "clean architecture"}],
        )
        mock_command_bus.dispatch.side_effect = [
            engineer_result,
            MagicMock(),
            architect_result,
            MagicMock(),
        ]

        result = orchestrator._run_phases(
            plan, Path("/tmp"), ["src/main.py"], "test",
        ).review

        assert [s.description for s in result.suggestions] == [
            "architect suggestion"
        ]
        assert len(result.praise) == 1
        assert result.praise[0].description == "clean architecture"

    def test_explicit_changes_requested_without_items_is_preserved(
        self, mock_command_bus, mock_tool_factory,
    ) -> None:
        plan = ReviewPlan(
            phases=(
                ReviewPhase(
                    phase_id="architect", phase_name="Architecture Review",
                    system_prompt="",
                ),
            ),
            methodology="m",
            suggestions_phase_id="architect",
        )
        orchestrator = MultiPhaseReviewOrchestratorService(
            command_bus=mock_command_bus,
            tool_factory=mock_tool_factory,
        )
        architect_result = _phase_result(
            verdict="changes_requested",
            items=[],
            reason="the code is wrong",
        )
        mock_command_bus.dispatch.side_effect = [
            architect_result,
            MagicMock(),
        ]

        result = orchestrator._run_phases(
            plan, Path("/tmp"), ["src/main.py"], "test",
        ).review

        assert result.verdict == ReviewVerdict.CHANGES_REQUESTED
        assert result.items == []
        assert result.reason == "the code is wrong"

    def test_zero_item_metadata_paths_are_repository_relative(
        self, mock_command_bus, mock_tool_factory, tmp_path: Path,
    ) -> None:
        relative_path = "crates/application/src/services/run_workflow_service.rs"
        absolute_path = tmp_path / relative_path
        absolute_path.parent.mkdir(parents=True)
        absolute_path.write_text("pub struct RunWorkflowService;\n")
        plan = ReviewPlan(
            phases=(
                ReviewPhase(
                    phase_id="architect", phase_name="Architecture Review",
                    system_prompt="",
                ),
            ),
            methodology="m",
            suggestions_phase_id="architect",
        )
        orchestrator = MultiPhaseReviewOrchestratorService(
            command_bus=mock_command_bus,
            tool_factory=mock_tool_factory,
        )
        architect_result = _phase_result(
            verdict="approved",
            suggestions=[{"file": str(absolute_path), "description": "suggestion"}],
            praise=[{"file": str(absolute_path), "description": "praise"}],
        )
        mock_command_bus.dispatch.side_effect = [
            architect_result,
            MagicMock(),
        ]

        result = orchestrator._run_phases(
            plan, tmp_path, [relative_path], "test",
        ).review

        assert result.suggestions[0].file_path == relative_path
        assert result.praise[0].file_path == relative_path

    def test_merge_prior_records_drops_regenerated_resolved_finding(
        self, mock_command_bus, mock_tool_factory,
    ) -> None:
        orchestrator = MultiPhaseReviewOrchestratorService(
            command_bus=mock_command_bus,
            tool_factory=mock_tool_factory,
        )
        historical = _make_review_item(
            "src/main.py", "Role comparison is incorrect",
        )
        historical = replace(historical, status="resolved")
        regenerated = _make_review_item(
            "src/main.py", "Role comparison is incorrect",
        )
        review = CodeReview(
            verdict=ReviewVerdict.CHANGES_REQUESTED,
            items=[regenerated],
            summary="Needs changes",
            reason="Explicit phase verdict",
            model_used="test",
        )

        merged = orchestrator._merge_prior_records(review, [historical], [])

        assert merged.items == [historical]

    def test_merge_prior_records_preserves_nonblocking_requested_verdict(
        self, mock_command_bus, mock_tool_factory,
    ) -> None:
        orchestrator = MultiPhaseReviewOrchestratorService(
            command_bus=mock_command_bus,
            tool_factory=mock_tool_factory,
        )
        review = CodeReview(
            verdict=ReviewVerdict.CHANGES_REQUESTED,
            items=[_make_review_item("src/main.py", "Minor issue")],
            summary="Needs changes",
            reason="Explicit phase verdict",
            model_used="test",
        )

        merged = orchestrator._merge_prior_records(review, [], [])

        assert merged.verdict is ReviewVerdict.CHANGES_REQUESTED

