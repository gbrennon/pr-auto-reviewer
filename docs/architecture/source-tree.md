# Source Tree
## Source Tree (266 Python Files)

```
src/pr_auto_reviewer/
├── __init__.py
├── __main__.py
├── presentation/
│   ├── __init__.py
│   ├── composition_root/
│   │   ├── __init__.py
│   │   ├── application_components.py
│   │   └── composition_root.py
│   ├── cli/
│   │   ├── __init__.py
│   │   ├── cli_runner.py
│   │   ├── command_line_interface.py
│   │   └── settings_cli.py
│   ├── tui/
│   │   ├── __init__.py
│   │   ├── components/
│   │   │   ├── __init__.py
│   │   │   ├── active_review_display.py
│   │   │   ├── navigation.py
│   │   │   ├── theme.py
│   │   │   └── theme_panel.py
│   │   ├── handlers/
│   │   │   ├── __init__.py
│   │   │   ├── navigation_controller.py
│   │   │   └── navigation_intent.py
│   │   ├── mappers/
│   │   │   ├── __init__.py
│   │   │   ├── status_error_formatter.py
│   │   │   ├── status_snapshot_mapper.py
│   │   │   └── status_text_formatter.py
│   │   ├── screens/
│   │   │   ├── __init__.py
│   │   │   ├── active_review_screen.py
│   │   │   ├── capabilities_screen.py
│   │   │   ├── dashboard.tcss
│   │   │   ├── general_settings_screen.py
│   │   │   ├── global_credentials_screen.py
│   │   │   ├── log_screen.py
│   │   │   ├── navigation_help_screen.py
│   │   │   ├── quit_confirmation_screen.py
│   │   │   ├── repositories_screen.py
│   │   │   ├── repository_credentials_screen.py
│   │   │   ├── repository_management_screen.py
│   │   │   ├── repository_removal_screen.py
│   │   │   ├── settings_screen.py
│   │   │   ├── snapshot_detail_screen.py
│   │   │   └── status_dashboard.py
│   │   ├── general_settings_port.py
│   │   ├── global_credential_port.py
│   │   ├── repository_credential_port.py
│   │   ├── repository_management_port.py
│   │   ├── settings_models.py
│   │   └── settings_services_port.py
│   ├── polling_daemon/
│   │   ├── __init__.py
│   │   ├── polling_daemon.py       # Polling daemon
│   │   └── polling_daemon_config.py
│   └── ports/
│       ├── __init__.py
│       ├── open_pull_request.py
│       ├── repo_info.py
│       ├── pr_lister_port.py
│       └── repo_lister_port.py
├── application/
│   ├── __init__.py
│   ├── ports/
│   │   ├── __init__.py
│   │   ├── inbound/
│   │   │   ├── __init__.py
│   │   │   ├── review_pull_request_use_case.py
│   │   │   ├── process_issue_commands_use_case.py
│   │   │   ├── run_multi_phase_review_use_case.py
│   │   │   ├── run_agent_conversation_use_case.py
│   │   │   ├── verify_findings_use_case.py
│   │   │   ├── aggregate_review_findings_use_case.py
│   │   │   ├── parse_review_turn_use_case.py
│   │   │   └── register_issue_port.py
│   │   └── outbound/
│   │       ├── __init__.py
│   │       ├── changeset_fetcher_port.py
│   │       ├── review_context_factory_port.py
│   │       ├── llm_review_port.py
│   │       ├── review_publisher_port.py
│   │       ├── pull_request_repository.py
│   │       ├── repository_context_port.py
│   │       ├── fragment_repository_port.py
│   │       ├── prompt_renderer_port.py
│   │       ├── compose_review_prompt_port.py
│   │       ├── comment_reader_port.py
│   │       ├── comment_publisher_port.py
│   │       ├── issue_tracker_port.py
│   │       ├── command_bus_port.py
│   │       ├── review_reader_port.py
│   │       ├── token_verifier_port.py
│   │       ├── clone_url_resolver_port.py
│   │       ├── local_repository_port.py
│   │       ├── agent_chat_port.py
│   │       ├── tool_execution_port.py
│   │       ├── notifier_port.py
│   │       ├── response_parser_port.py
│   │       ├── conversation_logger_port.py
│   │       └── reason_builder_port.py
│   ├── services/
│   │   ├── __init__.py
│   │   ├── review_pull_request_service.py
│   │   ├── process_issue_commands_service.py
│   │   ├── multi_phase_review_orchestrator.py
│   │   ├── agent_conversation_service.py
│   │   ├── finding_verifier.py
│   │   ├── finding_aggregator.py
│   │   ├── event_logging_handler.py
│   │   ├── register_issue_service.py
│   │   └── turn_parser.py
├── domain/
│   ├── __init__.py
│   ├── entities/
│   │   ├── __init__.py
│   │   ├── pull_request.py
│   │   ├── review_finding.py
│   │   ├── review_suggestion.py
│   │   ├── review_praise.py
│   │   └── issue.py
│   ├── value_objects/
│   │   ├── __init__.py
│   │   ├── code_review.py
│   │   ├── review_verdict.py
│   │   ├── review_finding.py
│   │   ├── item_severity.py
│   │   ├── issue_category.py
│   │   ├── pull_request_id.py
│   │   ├── commit_sha.py
│   │   ├── pull_request_diff.py
│   │   ├── repository_context.py
│   │   ├── comment_id.py
│   │   ├── issue_command.py
│   │   ├── pr_comment.py
│   │   └── token_slug.py
│   ├── messages/
│   │   ├── __init__.py
│   │   ├── commands/
│   │   │   ├── __init__.py
│   │   │   ├── review_pull_request_command.py
│   │   │   ├── process_issue_commands_command.py
│   │   │   ├── run_multi_phase_review_command.py
│   │   │   ├── run_agent_conversation_command.py
│   │   │   ├── verify_findings_command.py
│   │   │   ├── aggregate_review_findings_command.py
│   │   │   ├── parse_review_turn_command.py
│   │   │   └── register_issue_command.py
│   │   ├── events/
│   │   │   ├── __init__.py
│   │   │   ├── phase_completed_event.py
│   │   │   ├── findings_aggregated_event.py
│   │   │   ├── conversation_completed_event.py
│   │   │   └── review_turn_parsed_event.py
│   │   └── messages.py
│   ├── services/
│   │   ├── __init__.py
│   │   ├── review_finding_parser.py
│   │   ├── review_finding_factory.py
│   │   └── issue_command_parser.py
│   ├── agent/
│   │   ├── __init__.py
│   │   ├── advisor_agent.py
│   │   ├── architect_agent.py
│   │   ├── conversation.py
│   │   ├── conversation_decision.py
│   │   ├── conversation_guardrails.py
│   │   ├── conversation_message.py
│   │   ├── engineer_agent.py
│   │   ├── explorer_agent.py
│   │   ├── manager_agent.py
│   │   ├── phase_result.py
│   │   ├── reviewer_agent.py
│   │   ├── sub_review_guardrails.py
│   │   ├── turn_parse_result.py
│   │   └── review_phase.py
│   ├── fragments/
│   │   ├── __init__.py
│   │   └── entities/
│   │       ├── __init__.py
│   │       ├── composed_prompt.py
│   │       ├── prompt_fragment.py
│   │       └── review_context.py
│   └── exceptions/
│       ├── __init__.py
│       ├── domain_error.py
│       ├── empty_diff_error.py
│       ├── invalid_comment_id_error.py
│       ├── invalid_commit_sha_error.py
│       ├── invalid_issue_body_error.py
│       ├── invalid_pull_request_id_error.py
│       ├── issue_creation_error.py
│       ├── llm_response_malformed_error.py
│       ├── llm_unavailable_error.py
│       ├── preflight_verification_error.py
│       ├── pull_request_not_found_error.py
│       ├── repository_corrupted_error.py
│       ├── review_finding_not_found_error.py
│       └── review_publish_error.py
├── infrastructure/
│   ├── __init__.py
│   ├── config/
│   │   ├── __init__.py
│   │   ├── config.py
│   │   ├── config_builder.py
│   │   ├── config_dataclass.py
│   │   ├── environment_detector.py
│   │   ├── org_token_overrides.py
│   │   ├── org_token_entry.py
│   │   ├── forgejo_api_url_normalizer.py
│   │   ├── repo_root.py
│   │   └── role_suffix_parser.py
│   ├── container/
│   │   ├── __init__.py
│   │   ├── container.py
│   │   ├── _platform_clients.py
│   │   ├── platform_adapters.py
│   │   └── _core_services.py
│   ├── client/
│   │   ├── __init__.py
│   │   ├── git_platform_http_client.py
│   │   ├── http_request_counter.py
│   │   ├── preflight_verifier.py
│   │   ├── repo_update_tracker.py
│   │   ├── token_verifier.py
│   │   ├── preflight/
│   │   │   ├── __init__.py
│   │   │   ├── preflight_verifier.py
│   │   │   ├── requests_http_client.py
│   │   │   ├── github_auth_headers.py
│   │   │   └── forgejo_auth_headers.py
│   │   ├── rate_limit_tracker/
│   │   │   ├── __init__.py
│   │   │   ├── rate_limit_tracker.py
│   │   │   ├── rate_limit_store.py
│   │   │   └── rate_limit_waiter.py
│   │   ├── token_resolver/
│   │   │   ├── __init__.py
│   │   │   ├── token_resolver.py
│   │   │   ├── role_suffix_parser.py
│   │   │   ├── org_extractor.py
│   │   │   ├── env_token_scanner.py
│   │   │   └── token_role_defaults.py
│   │   └── token_defaults.py
│   ├── local_repository/
│   │   ├── __init__.py
│   │   ├── local_changeset_fetcher.py
│   │   ├── local_git_repository.py
│   │   └── local_repository_context.py
│   ├── clone_url_resolvers/
│   │   ├── __init__.py
│   │   ├── https_clone_url_resolver.py
│   │   └── ssh_clone_url_resolver.py
│   ├── llm/
│   │   ├── __init__.py
│   │   ├── ollama_llm_adapter.py
│   │   ├── ollama_chat_client.py
│   │   ├── ollama_agent_adapter.py
│   │   ├── prompt_builder.py
│   │   ├── prompt_budget.py
│   │   ├── response_normalizer.py
│   │   ├── review_response_parser.py
│   │   ├── retry_orchestrator.py
│   │   ├── review_finding_schema.py
│   │   ├── diff_analyzer.py
│   │   └── exploration_tool_service.py
│   ├── fragments/
│   │   ├── __init__.py
│   │   ├── compose_review_prompt_adapter.py
│   │   ├── file_system_fragment_repository.py
│   │   ├── jinja2_renderer.py
│   │   └── token_budget_manager.py
│   ├── review_publishers/
│   │   ├── __init__.py
│   │   ├── review_publishing_service.py
│   │   ├── terminal_review_publisher_adapter.py
│   │   ├── review_body_renderer.py
│   │   ├── _shared.py
│   │   └── _review_processor.py
│   ├── forgejo/
│   │   ├── __init__.py
│   │   ├── forgejo_review_publisher.py
│   │   ├── pr_lister.py
│   │   ├── repo_lister.py
│   │   ├── issue_tracker.py
│   │   ├── comment_reader.py
│   │   ├── comment_publisher.py
│   │   └── review_reader.py
│   ├── github/
│   │   ├── __init__.py
│   │   ├── github_review_publisher.py
│   │   ├── pr_lister.py
│   │   ├── repo_lister.py
│   │   ├── issue_tracker.py
│   │   ├── comment_reader.py
│   │   ├── comment_publisher.py
│   │   └── review_reader.py
│   ├── git_platform/
│   │   ├── __init__.py
│   │   ├── git_provider.py
│   │   ├── multi_platform/
│   │   │   ├── __init__.py
│   │   │   ├── composite_changeset_fetcher.py
│   │   │   ├── composite_repository_context.py
│   │   │   ├── composite_review_publisher.py
│   │   │   ├── composite_review_reader.py
│   │   │   ├── composite_comment_reader.py
│   │   │   ├── composite_comment_publisher.py
│   │   │   ├── composite_issue_tracker.py
│   │   │   ├── composite_repo_lister.py
│   │   │   ├── composite_pr_lister.py
│   │   │   └── _parse_platform_prefix.py
│   │   └── practices/
│   │       └── python/
│   │           └── pep_store/
│   │               ├── __init__.py
│   │               ├── fetcher.py
│   │               ├── filter.py
│   │               ├── formatter.py
│   │               ├── matcher.py
│   │               ├── ranker.py
│   │               ├── store.py
│   │               └── types.py
│   ├── context/
│   │   ├── __init__.py
│   │   ├── review_context_factory.py
│   │   ├── architecture_detector.py
│   │   ├── context_serializer.py
│   │   ├── language_detector.py
│   │   └── python_version_detector.py
│   ├── command_bus/
│   │   ├── __init__.py
│   │   └── in_memory_command_bus.py
│   ├── notifier/
│   │   ├── __init__.py
│   │   └── linux_notifier.py
│   ├── conversation_logger.py
│   └── temp_file_cleaner.py
└── fragments/                      # Prompt fragment content (not Python)
    └── content/
        ├── universal/
        │   ├── reviewer-system-prompt.md
        │   ├── solid-principles.md
        │   ├── naming-conventions.md
        │   └── ...
        └── python/
            ├── type-hints.md
            ├── error-handling.md
            └── ...
```
