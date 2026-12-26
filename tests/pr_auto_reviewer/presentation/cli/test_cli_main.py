"""End-to-end tests for CLI entry point (service commands)."""

import os
from contextlib import nullcontext
from unittest.mock import call, patch

import pytest

from pr_auto_reviewer.presentation.cli.command_line_interface import (
    SERVICE_NAME,
    CommandLineInterface,
    main,
)
from pr_auto_reviewer.presentation.cli.settings_cli import SettingsCli
from pr_auto_reviewer.presentation.composition_root import read_service_logs


class TestCliServiceCommands:
    def test_flat_commands_are_rejected(self) -> None:
        with pytest.raises(SystemExit) as exc_info:
            CommandLineInterface().run(["start"])

        assert exc_info.value.code == 2

    def test_daemon_start_dispatches_systemctl(self) -> None:
        with patch("subprocess.run") as mock_run:
            CommandLineInterface().run(["daemon", "start"])

        assert mock_run.call_args_list[-1] == call(
            ["systemctl", "--user", "start", SERVICE_NAME], check=False
        )

    def test_repo_add_uses_repository_subcommand(self) -> None:
        with (
            patch("pr_auto_reviewer.presentation.cli.command_line_interface.SettingsCli") as settings_type,
            patch("pr_auto_reviewer.presentation.cli.command_line_interface.getpass.getpass", side_effect=("manager", "reviewer")),
        ):
            CommandLineInterface().run(["repo", "add", "github:acme/widget"])

        settings = settings_type.return_value
        settings.add_repository.assert_called_once_with("github:acme/widget")
        settings.save_repository_credentials.assert_called_once_with(
            "github:acme/widget", "manager", "reviewer"
        )
    """E2E tests for prar service subcommands."""

    @pytest.mark.parametrize(
        "command,expected_action",
        [
            ("start", "start"),
            ("stop", "stop"),
            ("restart", "restart"),
        ],
    )
    def test_systemctl_command_dispatches_correct_action(
        self, command: str, expected_action: str
    ) -> None:
        with (
            patch("sys.argv", ["prar", "daemon", command]),
            patch.dict("os.environ", {"SSH_AUTH_SOCK": "/run/user/1000/agent.sock"}),
            patch("subprocess.run") as mock_run,
        ):
            main()

        expected_calls = []
        if command in {"start", "restart"}:
            expected_calls.append(
                call(
                    ["systemctl", "--user", "import-environment", "SSH_AUTH_SOCK"],
                    check=False,
                )
            )
        expected_calls.append(
            call(["systemctl", "--user", expected_action, SERVICE_NAME], check=False)
        )
        assert mock_run.call_args_list == expected_calls

    @pytest.mark.parametrize("is_tty", [False, True])
    def test_status_command_always_prints_plain_output(
        self, is_tty: bool,
    ) -> None:
        with (
            patch("sys.argv", ["prar", "daemon", "status"]),
            patch(
                "pr_auto_reviewer.presentation.cli.command_line_interface.show_status",
                return_value="Status output",
            ) as mock_status,
            patch(
                "pr_auto_reviewer.presentation.cli.command_line_interface.sys.stdout.isatty",
                return_value=is_tty,
            ),
            patch("builtins.print") as mock_print,
            patch(
                "pr_auto_reviewer.presentation.cli.command_line_interface.StatusDashboard"
            ) as dashboard,
        ):
            main()

        mock_status.assert_called_once_with()
        mock_print.assert_called_once_with("Status output")
        dashboard.assert_not_called()

    def test_dashboard_command_runs_dashboard(self) -> None:
        with (
            patch("sys.argv", ["prar", "tui", "dashboard"]),
            patch(
                "pr_auto_reviewer.presentation.cli.command_line_interface.status_snapshot",
                return_value=object(),
            ) as snapshot,
            patch(
                "pr_auto_reviewer.presentation.cli.command_line_interface.StatusDashboard"
            ) as dashboard,
        ):
            main()

        assert dashboard.call_args.args == (snapshot,)
        assert isinstance(dashboard.call_args.kwargs["settings"], SettingsCli)
        assert dashboard.call_args.kwargs["log_provider"] is read_service_logs
        dashboard.return_value.run.assert_called_once_with()

    def test_logs_command_dispatches_journalctl(self) -> None:
        with (
            patch("sys.argv", ["prar", "daemon", "logs"]),
            patch("subprocess.run") as mock_run,
        ):
            main()

        mock_run.assert_called_once_with(
            ["journalctl", "--user", "-u", SERVICE_NAME, "-f"], check=False
        )

    def test_help_flag_shows_service_commands(self) -> None:
        with patch("sys.argv", ["prar", "--help"]), pytest.raises(SystemExit) as exc_info:
            main()

        assert exc_info.value.code == 0

    @pytest.mark.parametrize("arguments", [[], ["-h"]])
    def test_root_help_is_printed_for_empty_or_explicit_help(
        self,
        arguments: list[str],
        capsys: pytest.CaptureFixture[str],
    ) -> None:
        with pytest.raises(SystemExit) if arguments else nullcontext():
            CommandLineInterface().run(arguments)

        output = capsys.readouterr().out
        assert output.startswith("usage: prar [-h] {daemon,repo,review,config,app,tui} ...")

    def test_nested_help_prints_nested_help(
        self, capsys: pytest.CaptureFixture[str]
    ) -> None:
        with pytest.raises(SystemExit) as exc_info:
            CommandLineInterface().run(["repo", "-h"])

        assert exc_info.value.code == 0
        output = capsys.readouterr().out
        assert output.startswith("usage: prar repo [-h] {add,rm,list} ...")

    @pytest.mark.parametrize(
        ("arguments", "usage"),
        [
            (["unknown"], "usage: prar [-h] {daemon,repo,review,config,app,tui} ..."),
            (["repo", "unknown"], "usage: prar repo [-h] {add,rm,list} ..."),
        ],
    )
    def test_invalid_command_prints_relevant_usage(
        self,
        arguments: list[str],
        usage: str,
        capsys: pytest.CaptureFixture[str],
    ) -> None:
        with pytest.raises(SystemExit) as exc_info:
            CommandLineInterface().run(arguments)

        assert exc_info.value.code == 2
        error = capsys.readouterr().err
        assert error.startswith(usage)

    @pytest.mark.parametrize("group", ["review", "repo", "daemon", "config", "app", "tui"])
    def test_group_without_subcommand_prints_group_usage(
        self, group: str, capsys: pytest.CaptureFixture[str]
    ) -> None:
        with pytest.raises(SystemExit) as exc_info:
            CommandLineInterface().run([group])

        assert exc_info.value.code == 2
        error = capsys.readouterr().err
        assert error.startswith(f"usage: prar {group} ")
        required_argument = "config_command" if group == "config" else "command"
        assert f"the following arguments are required: {required_argument}" in error

    def test_watch_mode_clears_stale_once_flag(self) -> None:
        with (
            patch.dict(os.environ, {}, clear=True),
            patch(
                "pr_auto_reviewer.presentation.cli.command_line_interface.bootstrap",
                return_value=object(),
            ),
            patch(
                "pr_auto_reviewer.presentation.cli.command_line_interface.run_daemon"
            ) as run_daemon,
            patch("sys.argv", ["prar", "review", "watch", "--once"]),
        ):
            main()
            assert os.environ["RUN_ONCE"] == "true"
            assert run_daemon.call_args.args == ()

            with patch("sys.argv", ["prar", "review", "watch"]):
                main()
            assert os.environ["RUN_ONCE"] == "false"
