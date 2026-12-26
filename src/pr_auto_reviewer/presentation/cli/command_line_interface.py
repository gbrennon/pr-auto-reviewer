"""CLI entry point for PR Auto Reviewer."""

from __future__ import annotations

import argparse
import getpass
import os
import subprocess
import sys
from typing import Any

from pr_auto_reviewer.infrastructure.conversation_browser import FileConversationBrowser

from ..composition_root import (
    bootstrap,
    read_service_logs,
    run_daemon,
    show_status,
    status_snapshot,
)
from ..tui.navigation import NavigationMode
from ..tui.navigation_controller import NavigationController
from ..tui.status_dashboard import StatusDashboard
from .settings_cli import SettingsCli

SERVICE_NAME = "prar.service"


class CommandLineInterface:
    """Dispatches command-line arguments to presentation services."""

    def run(self, argv: list[str] | None = None) -> None:
        """Parse arguments and dispatch the selected command."""
        parser = self._build_parser()
        args = parser.parse_args(argv)
        if args.group is None:
            parser.print_help()
            return
        self._dispatch(args)

    def _build_parser(self) -> argparse.ArgumentParser:
        parser = argparse.ArgumentParser(
            prog="prar", description="PR AI Auto-Reviewer"
        )
        groups = parser.add_subparsers(dest="group")
        self._add_daemon_parsers(groups)
        self._add_repository_parsers(groups)
        self._add_review_parsers(groups)
        self._add_config_parser(groups)
        self._add_app_parsers(groups)
        self._add_tui_parsers(groups)
        return parser

    def _add_daemon_parsers(self, groups: Any) -> None:
        daemon = groups.add_parser("daemon", help="Manage the PR reviewer daemon")
        commands = daemon.add_subparsers(dest="command", required=True)
        commands.add_parser("start", help="Start the systemd service")
        commands.add_parser("stop", help="Stop the systemd service")
        commands.add_parser("restart", help="Restart the systemd service")
        commands.add_parser("status", help="Show plain daemon status")
        commands.add_parser("logs", help="Follow service logs")

    def _add_repository_parsers(self, groups: Any) -> None:
        repository = groups.add_parser("repo", help="Manage allowed repositories")
        commands = repository.add_subparsers(dest="command", required=True)
        add = commands.add_parser("add", help="Add a repository and credentials")
        add.add_argument("repository", help="platform:owner/name")
        remove = commands.add_parser("rm", help="Remove a repository")
        remove.add_argument("repository", help="platform:owner/name")
        commands.add_parser("list", help="List allowed repositories")

    def _add_review_parsers(self, groups: Any) -> None:
        review = groups.add_parser("review", help="Run and inspect reviews")
        commands = review.add_subparsers(dest="command", required=True)
        watch = commands.add_parser("watch", help="Watch PRs for reviews")
        watch.add_argument("-i", "--interval", type=int, default=60)
        watch.add_argument("-r", "--repo", help="Watch specific repo")
        watch.add_argument("--once", action="store_true")
        watch.add_argument("-p", "--pr", "--force", type=int, dest="force_pr")
        watch.add_argument("-v", "--verbose", action="store_true")
        for name, help_text in (
            ("run", "Review a specific PR"),
            ("commands", "Process issue commands for a PR"),
            ("items", "List review items for a PR"),
        ):
            command = commands.add_parser(name, help=help_text)
            command.add_argument("-r", "--repo", required=True)
            command.add_argument("-p", "--pr", required=True, type=int)
            command.add_argument("--force", action="store_true")
            command.add_argument("-v", "--verbose", action="store_true")

    def _add_config_parser(self, groups: Any) -> None:
        config = groups.add_parser("config", help="Read and write application settings")
        commands = config.add_subparsers(dest="config_command", required=True)
        set_command = commands.add_parser("set", help="Set a setting")
        set_command.add_argument("name")
        set_command.add_argument("value")
        for name, help_text in (("get", "Get a setting"), ("unset", "Unset a setting")):
            command = commands.add_parser(name, help=help_text)
            command.add_argument("name")
        commands.add_parser("set-encryption-key", help="Set the encryption key")
        commands.add_parser("list", help="List settings")

    def _add_app_parsers(self, groups: Any) -> None:
        app = groups.add_parser("app", help="Bootstrap and clean application state")
        commands = app.add_subparsers(dest="command", required=True)
        commands.add_parser("bootstrap", help="Bootstrap the application")
        commands.add_parser("clean", help="Clean state files")

    def _add_tui_parsers(self, groups: Any) -> None:
        tui = groups.add_parser("tui", help="Open interactive terminal screens")
        commands = tui.add_subparsers(dest="command", required=True)
        commands.add_parser("dashboard", help="Open the live status dashboard")

    def _dispatch(self, args: argparse.Namespace) -> None:
        if args.group == "daemon":
            self._handle_lifecycle(args.command)
            return
        if args.group == "review" and args.command == "watch":
            self._handle_watch(args)
            return
        if args.group == "config":
            raise SystemExit(SettingsCli().run(self._build_config_argv(args)))
        if args.group == "repo" and args.command in {"add", "rm"}:
            self._handle_repository_command(args)
            return
        if args.group == "app" and args.command == "bootstrap":
            bootstrap()
            return
        if args.group == "tui" and args.command == "dashboard":
            self._run_status_interface("dashboard")
            return
        self._handle_runner_command(args)

    def _build_config_argv(self, args: argparse.Namespace) -> list[str]:
        command = [args.config_command]
        if hasattr(args, "name"):
            command.append(args.name)
        if hasattr(args, "value"):
            command.append(args.value)
        return command

    def _handle_repository_command(self, args: argparse.Namespace) -> None:
        settings = SettingsCli()
        if args.command == "add":
            settings.add_repository(args.repository)
            settings.save_repository_credentials(
                args.repository,
                getpass.getpass("Manager token: "),
                getpass.getpass("Reviewer token: "),
            )
            print(f"Added repository {args.repository}")
            return
        settings.remove_repository(args.repository)
        print(f"Removed repository {args.repository}")

    def _handle_lifecycle(self, command: str) -> bool:
        if command in {"start", "stop", "restart"}:
            self._run_systemctl(command)
            return True
        if command in {"status", "dashboard"}:
            self._run_status_interface(command)
            return True
        if command == "logs":
            self._run_journalctl()
            return True
        if command == "bootstrap":
            bootstrap()
            return True
        return False

    def _set_env_if_truthy(self, key: str, val: str | None) -> None:
        if val:
            os.environ[key] = val

    def _apply_watch_env(self, args: argparse.Namespace) -> None:
        if args.interval != 60:
            os.environ["POLL_INTERVAL"] = str(args.interval)
        os.environ["RUN_ONCE"] = "true" if args.once else "false"
        self._set_env_if_truthy("REPOS_FILTER", args.repo)
        self._set_env_if_truthy(
            "FORCE_PR", str(args.force_pr) if args.force_pr else None
        )
        self._set_env_if_truthy("DEBUG", "1" if args.verbose else None)

    def _handle_watch(self, args: argparse.Namespace) -> None:
        self._apply_watch_env(args)
        run_daemon()

    def _build_runner_argv(self, args: argparse.Namespace) -> list[str]:
        command_names = {
            ("review", "run"): "review",
            ("review", "commands"): "process-commands",
            ("review", "items"): "list-items",
            ("repo", "list"): "list-allowed-repositories",
            ("app", "clean"): "clean",
        }
        command = command_names[(args.group, args.command)]
        cmd_argv = [sys.argv[0], command]
        repo = getattr(args, "repo", None)
        if repo:
            cmd_argv.extend(["--repo", repo])
        pr = getattr(args, "pr", None)
        if pr:
            cmd_argv.extend(["--pr", str(pr)])
        if getattr(args, "force", False):
            cmd_argv.append("--force")
        if getattr(args, "verbose", False):
            cmd_argv.append("--verbose")
        return cmd_argv

    def _handle_runner_command(self, args: argparse.Namespace) -> None:
        if getattr(args, "verbose", False):
            os.environ["DEBUG"] = "1"
        components = bootstrap()
        cmd_argv = self._build_runner_argv(args)
        sys.exit(components.cli_runner.run(cmd_argv))

    def _run_systemctl(self, action: str) -> None:
        if action in {"start", "restart"} and os.environ.get("SSH_AUTH_SOCK"):
            subprocess.run(
                ["systemctl", "--user", "import-environment", "SSH_AUTH_SOCK"],
                check=False,
            )
        subprocess.run(["systemctl", "--user", action, SERVICE_NAME], check=False)

    def _run_journalctl(self) -> None:
        subprocess.run(["journalctl", "--user", "-u", SERVICE_NAME, "-f"], check=False)

    def _run_status_interface(self, command: str) -> None:
        if command == "status":
            print(show_status())
            return
        settings = SettingsCli()
        StatusDashboard(
            status_snapshot,
            settings=settings,
            navigation_mode=NavigationMode.parse(settings.navigation_mode()),
            navigation_controller=NavigationController(
                NavigationMode.parse(settings.navigation_mode())
            ),
            log_provider=read_service_logs,
            conversation_browser=FileConversationBrowser(),
        ).run()


def main() -> None:
    """Main CLI entry point."""
    CommandLineInterface().run()


if __name__ == "__main__":
    main()
