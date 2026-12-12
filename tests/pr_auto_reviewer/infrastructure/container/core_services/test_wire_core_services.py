from dataclasses import replace

from ._helpers import *


class TestWireCoreServices:
    """Behaviour of wire_core_services(config, repository_context)."""

    @pytest.mark.parametrize("attr,expected_type", CORE_SERVICES_INSTANCE_TYPES)
    def test_core_services_instance_types(
        self,
        forgejo_config: Config,
        repo_context,
        attr: str,
        expected_type,
    ) -> None:
        result = wire_core_services(forgejo_config, repo_context)
        assert isinstance(getattr(result, attr), expected_type)

    def test_returns_core_services(
        self,
        forgejo_config: Config,
        repo_context,
    ) -> None:
        result = wire_core_services(forgejo_config, repo_context)
        assert isinstance(result, CoreServices)

    def test_orchestration_retry_limits_follow_config(
        self,
        forgejo_config: Config,
        repo_context,
    ) -> None:
        config = replace(
            forgejo_config,
            review_max_phase_attempts=7,
            review_max_retries=3,
            review_max_tries=5,
            advisor_max_corrections=4,
        )

        result = wire_core_services(config, repo_context)
        dependencies = result.llm_review._orchestrator._runner._dependencies

        assert dependencies.max_phase_attempts == 7
        assert dependencies.max_review_attempts == 3
        assert dependencies.max_feedback_attempts == 5
        assert dependencies.max_advisor_corrections == 4

    def test_all_fields_non_null(
        self,
        forgejo_config: Config,
        repo_context,
    ) -> None:
        result = wire_core_services(forgejo_config, repo_context)

        for attr in [
            "pr_repository",
            "llm_review",
            "command_bus",
            "notifier",
            "fragment_repository",
            "fragment_renderer",
            "review_context_factory",
            "review_plan",
        ]:
            assert getattr(result, attr) is not None, f"{attr} is None"

    def test_review_plan_sources_suggestions_from_architect_phase(
        self,
        forgejo_config: Config,
        repo_context,
    ) -> None:
        result = wire_core_services(forgejo_config, repo_context)

        assert result.review_plan.suggestions_phase_id == "architecture-review"
        assert any(
            phase.phase_id == "architecture-review"
            for phase in result.review_plan.phases
        )

    def test_architecture_phase_forbids_test_induced_design_changes(
        self,
        forgejo_config: Config,
        repo_context,
    ) -> None:
        result = wire_core_services(forgejo_config, repo_context)

        architecture_phase = next(
            phase
            for phase in result.review_plan.phases
            if phase.phase_id == "architecture-review"
        )
        assert "test-induced design damage" in architecture_phase.system_prompt

    def test_llm_review_uses_config_llm_host(
        self,
        repo_context,
    ) -> None:
        config = Config(
            env="test",
            platform_mode=GitProvider.FORGEJO,
            forgejo_manager_token="fj-own",
            llm_host="http://custom-llm:9999",
        )

        result = wire_core_services(config, repo_context)

        assert result.llm_review._chat_client._host == "http://custom-llm:9999/v1"

    def test_llm_review_uses_config_llm_model(
        self,
        repo_context,
    ) -> None:
        config = Config(
            env="test",
            platform_mode=GitProvider.FORGEJO,
            forgejo_manager_token="fj-own",
            llm_model="custom-model:v2",
        )

        result = wire_core_services(config, repo_context)

        assert result.llm_review._chat_client._model == "custom-model:v2"

    def test_llm_review_uses_config_llm_timeout(
        self,
        repo_context,
    ) -> None:
        config = Config(
            env="test",
            platform_mode=GitProvider.FORGEJO,
            forgejo_manager_token="fj-own",
            llm_timeout=300,
        )

        result = wire_core_services(config, repo_context)

        assert result.llm_review._chat_client._timeout == 300

    def test_fragment_max_tokens_is_none_when_not_in_config(
        self,
        forgejo_config: Config,
        repo_context,
    ) -> None:
        result = wire_core_services(forgejo_config, repo_context)

        assert result.fragment_max_tokens is None

    def test_fragment_max_tokens_flows_from_config(
        self,
        repo_context,
    ) -> None:
        config = Config(
            env="test",
            platform_mode=GitProvider.FORGEJO,
            forgejo_manager_token="fj-own",
        )
        object.__setattr__(config, "fragment_max_tokens", 4096)

        result = wire_core_services(config, repo_context)

        assert result.fragment_max_tokens == 4096

    def test_review_context_factory_uses_provided_repository_context(
        self,
        forgejo_config: Config,
        repo_context,
    ) -> None:
        result = wire_core_services(forgejo_config, repo_context)

        assert result.review_context_factory._repository_context is repo_context

    def test_max_prompt_tokens_zero_means_default_chars(
        self,
        forgejo_config: Config,
        repo_context,
    ) -> None:
        config = Config(
            env="test",
            platform_mode=GitProvider.FORGEJO,
            forgejo_manager_token="fj-own",
            max_prompt_tokens=0,
        )

        result = wire_core_services(config, repo_context)

        assert (
            result.review_context_factory._compose_review_prompt._max_total_chars
            == 60_000
        )

    def test_max_prompt_tokens_non_zero_uses_formula(
        self,
        repo_context,
    ) -> None:
        config = Config(
            env="test",
            platform_mode=GitProvider.FORGEJO,
            forgejo_manager_token="fj-own",
            max_prompt_tokens=500,
        )

        result = wire_core_services(config, repo_context)

        assert (
            result.review_context_factory._compose_review_prompt._max_total_chars
            == 2000
        )

    def test_strict_selection_false_by_default(
        self,
        forgejo_config: Config,
        repo_context,
    ) -> None:
        result = wire_core_services(forgejo_config, repo_context)

        assert (
            result.review_context_factory._compose_review_prompt._strict_selection
            is False
        )

    def test_strict_selection_true_when_config_set(
        self,
        forgejo_config: Config,
        repo_context,
    ) -> None:
        config = Config(
            env="test",
            platform_mode=GitProvider.FORGEJO,
            forgejo_manager_token="fj-own",
            use_strict_fragment_selection=True,
        )

        result = wire_core_services(config, repo_context)

        assert (
            result.review_context_factory._compose_review_prompt._strict_selection
            is True
        )

    def test_custom_fragments_dir_is_used(
        self,
        forgejo_config: Config,
        repo_context,
        tmp_path,
    ) -> None:
        custom_dir = tmp_path / "custom" / "fragments"
        custom_dir.mkdir(parents=True)

        config = Config(
            env="test",
            platform_mode=GitProvider.FORGEJO,
            forgejo_manager_token="fj-own",
            fragments_dir=str(custom_dir),
        )

        result = wire_core_services(config, repo_context)

        assert isinstance(result.fragment_repository, FileSystemFragmentRepository)
        assert result.fragment_repository.base_path == custom_dir

    def test_pr_repository_database_is_in_config_dir(
        self,
        forgejo_config: Config,
        repo_context,
        tmp_path,
    ) -> None:
        result = wire_core_services(forgejo_config, repo_context, _config_dir=tmp_path)

        assert isinstance(result.pr_repository, SqlitePullRequestRepository)
        state_path = result.pr_repository._file_path
        assert str(state_path).startswith(str(tmp_path))
        assert str(state_path).endswith("state.sqlite3")

    def test_conversation_logger_transcripts_are_in_config_dir(
        self,
        forgejo_config: Config,
        repo_context,
        tmp_path,
    ) -> None:
        result = wire_core_services(forgejo_config, repo_context, _config_dir=tmp_path)

        assert result.conversation_logger._base_dir == tmp_path / "conversations"


    def test_default_artifact_root_when_config_dir_omitted_then_uses_app_paths_state_dir(
        self,
        forgejo_config: Config,
        repo_context,
        monkeypatch,
        tmp_path,
    ) -> None:
        """Verify artifact root defaults to AppPaths.state_dir() when _config_dir is None."""
        monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path))

        result = wire_core_services(forgejo_config, repo_context)

        expected_state_dir = tmp_path / "pr-auto-reviewer"
        assert result.pr_repository._file_path == expected_state_dir / "state.sqlite3"
        assert result.conversation_logger._base_dir == expected_state_dir / "conversations"
