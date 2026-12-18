"""CliRunner - CLI entry point with subcommands."""

from __future__ import annotations

import argparse
import logging
import sys
import time
import traceback

import requests

from pr_auto_reviewer.application.dtos.requests.list_allowed_repositories_request import (
    ListAllowedRepositoriesRequest,
)
from pr_auto_reviewer.application.dtos.requests.process_issue_commands_request import (
    ProcessIssueCommandsRequest,
)
from pr_auto_reviewer.application.dtos.requests.review_pull_request_request import (
    ReviewPullRequestRequest,
)
from pr_auto_reviewer.application.ports.inbound.list_allowed_repositories import (
    ListAllowedRepositories,
)
from pr_auto_reviewer.application.ports.inbound.process_issue_commands_port import (
    ProcessIssueCommandsPort,
)
from pr_auto_reviewer.application.ports.inbound.review_pull_request_port import (
    ReviewPullRequestPort,
)
from pr_auto_reviewer.application.ports.outbound.notifier_port import NotifierPort
from pr_auto_reviewer.application.ports.outbound.pull_request_repository_port import (
    PullRequestRepositoryPort,
)
from pr_auto_reviewer.application.ports.outbound.review_reader_port import (
    ReviewReaderPort,
)
from pr_auto_reviewer.application.ports.outbound.token_verifier_port import (
    TokenVerifierPort,
)
from pr_auto_reviewer.application.services.pr_identifier_service import (
    PRIdentifierService,
)
from pr_auto_reviewer.application.services.review_execution_control_service import (
    ReviewExecutionControlService,
)
from pr_auto_reviewer.domain.exceptions.advisor_blocked_error import (
    AdvisorBlockedError,
)
from pr_auto_reviewer.domain.exceptions.domain_error import DomainError
from pr_auto_reviewer.domain.exceptions.llm_unavailable_error import LlmUnavailableError
from pr_auto_reviewer.domain.exceptions.pull_request_not_found_error import (
    PullRequestNotFoundError,
)
from pr_auto_reviewer.domain.exceptions.review_publish_error import ReviewPublishError
from pr_auto_reviewer.domain.exceptions.review_verdict_error import ReviewVerdictError
from pr_auto_reviewer.domain.services.review_finding_parser import ReviewFindingParser
from pr_auto_reviewer.domain.value_objects.pull_request_id import PullRequestId
from pr_auto_reviewer.infrastructure.client.http_request_counter import (
    HttpRequestCounter,
)
from pr_auto_reviewer.presentation.ports import PrListerPort

logger = logging.getLogger(__name__)



class CliRunner:
    """CLI runner with subcommands for manual operations."""

    def __init__(
        self,
        review_service: ReviewPullRequestPort,
        process_commands_service: ProcessIssueCommandsPort,
        review_reader: ReviewReaderPort,
        pr_lister: PrListerPort,
        review_finding_parser: ReviewFindingParser,
        pr_repository: PullRequestRepositoryPort | None = None,
        notifier: NotifierPort | None = None,
        token_verifier: TokenVerifierPort | None = None,
        output_mode: str = "forgejo",
        list_allowed_repositories: ListAllowedRepositories | None = None,
        execution_control_service: ReviewExecutionControlService | None = None,
        current_cycle: int = 0,
    ) -> None:
        self._review_service = review_service
        self._process_commands_service = process_commands_service
        self._list_allowed_repositories = list_allowed_repositories
        self._review_reader = review_reader
        self._pr_lister = pr_lister
        self._review_finding_parser = review_finding_parser
        self._pr_repository = pr_repository
        self._notifier = notifier
        self._token_verifier = token_verifier
        self._output_mode = output_mode
        self._execution_control_service = execution_control_service
        self._current_cycle = current_cycle

    def run(self, argv: list[str]) -> int:
        """Run the CLI with the given arguments."""
        parser = argparse.ArgumentParser(prog="pr-auto-reviewer")
        subparsers = parser.add_subparsers(dest="command", required=True)

        subparsers.add_parser("review", help="Force review a specific PR")
        subparsers.add_parser(
            "process-commands", help="Process issue commands for a PR"
        )
        subparsers.add_parser("list-items", help="List review items for a PR")
        subparsers.add_parser(
            "list-allowed-repositories",
            help="List repositories permitted by the allowlist",
        )
        subparsers.add_parser("clean", help="Reset all reviewed-PR tracking state")

        args, _unknown = parser.parse_known_args(argv[1:])

        if args.command == "review":
            return self._run_review(argv[2:])
        elif args.command == "process-commands":
            return self._run_process_commands(argv[2:])
        elif args.command == "list-items":
            return self._run_list_items(argv[2:])
        elif args.command == "list-allowed-repositories":
            if self._list_allowed_repositories is None:
                raise RuntimeError(
                    "ListAllowedRepositories is not configured"
                )
            response = self._list_allowed_repositories.execute(
                ListAllowedRepositoriesRequest()
            )
            if response.allows_every_repository:
                print("All repositories allowed")
            else:
                print("Allowed repositories:")
                for repository in response.allowed_repositories:
                    print(f"- {repository}")
            return 0
        elif args.command == "clean":
            return self._run_clean()
        else:
            parser.print_help()
            return 1

    def _run_review(self, argv: list[str]) -> int:
        parser = argparse.ArgumentParser(prog="pr-auto-reviewer review")
        parser.add_argument("--repo", required=True, help="Repository (owner/repo)")
        parser.add_argument("--pr", required=True, type=int, help="PR number")
        parser.add_argument(
            "-v", "--verbose", action="store_true", help="Enable debug output"
        )
        parser.add_argument(
            "--force", action="store_true", help="Force re-review even if already reviewed"
        )
        args = parser.parse_args(argv)

        force_mode = args.force or self._output_mode == "terminal"

        if args.verbose:
            print(
                f"[verbose] Fetching PR #{args.pr} from repository '{args.repo}'..."
            )

        open_prs: list = []
        if force_mode:
            pr = self._pr_lister.get_pr(args.repo, args.pr)
            if args.verbose and pr:
                print(f"[verbose] Force-fetching PR #{args.pr} (state-agnostic, found: {pr is not None})")
        else:
            open_prs = self._pr_lister.list_open(args.repo)
            pr = next((p for p in open_prs if p.pr_id.number == args.pr), None)

        if pr is None:
            reason = "not found or not open" if not force_mode else "not found"
            print(f"Error: PR #{args.pr} {reason} in {args.repo}")
            if args.verbose and not force_mode:
                if open_prs:
                    listed = ", ".join(f"#{p.pr_id.number}" for p in open_prs)
                    print(f"[verbose] {len(open_prs)} open PR(s) found: {listed}")
                else:
                    print(f"[verbose] No open PRs found in {args.repo}")
            return 1

        if args.verbose:
            print(
                f"[verbose] PR #{pr.pr_id.number} found "
                f"(title='{pr.title}', head_sha='{pr.head_sha}')"
            )
            print("[verbose] Submitting review...")

        control = None
        if self._execution_control_service is not None:
            preparation = self._execution_control_service.prepare(
                pr.pr_id.repository,
                pr.pr_id.number,
                str(pr.head_sha),
                self._current_cycle,
                manual=True,
            )
            if preparation.should_skip:
                print(f"Review not required for PR #{args.pr}")
                return 0
            control = preparation.control

        request = ReviewPullRequestRequest(
            repository=pr.pr_id.repository,
            pull_request_number=pr.pr_id.number,
            head_sha=str(pr.head_sha),
            title=pr.title,
            description=pr.description,
            force=force_mode,
            review_requested=pr.review_requested,
            review_request_event_id=pr.review_request_event_id,
            latest_review_id=pr.latest_review_id,
            latest_review_dismissed=pr.latest_review_dismissed,
            target_branch=pr.target_branch,
            execution_control=control,
        )

        HttpRequestCounter.instance().reset()
        started_at = time.perf_counter()
        paused = False
        failed = False
        try:
            result = self._review_service.execute(request)
            if result.pause is not None:
                paused = True
                pause = result.pause
                duration = self._format_duration(pause.elapsed_seconds)
                print(
                    f"Review paused for {request.repository} PR #{args.pr} "
                    f"phase={pause.phase_name or 'unknown'} "
                    f"turn={pause.completed_turn} elapsed={duration} "
                    f"checkpoint={pause.checkpoint_id} "
                    f"next-resume-cycle={pause.next_resume_cycle}"
                )
                return 0
            if not result.reviewed:
                print(f"Review not required for PR #{args.pr}")
                return 0
            print(f"Review posted for PR #{args.pr}")
            if self._notifier:
                if result.duration_seconds is None:
                    raise RuntimeError(
                        "Completed review did not report a duration"
                    )
                duration = self._format_duration(result.duration_seconds)
                self._notifier.notify_success(
                    (
                        "Review complete for "
                        f"{PRIdentifierService.normalize_repository(request.repository)} "
                        f"({duration})"
                    ),
                    f"PR #{args.pr}",
                )
            return 0
        except KeyboardInterrupt:
            paused = True
            print(
                f"Review interrupted for {request.repository} PR "
                f"#{request.pull_request_number}; checkpoint retained"
            )
            return 130
        except AdvisorBlockedError as e:
            failed = True
            print(f"Error: advisor blocked the review phase — {e}")
            if self._notifier:
                self._notifier.notify_error(
                    f"Advisor blocked review for PR #{request.pull_request_number}", e
                )
            if args.verbose:
                traceback.print_exc()
            return 1
        except LlmUnavailableError as e:
            failed = True
            print("Error: LLM host unreachable — cancelling review")
            if self._notifier:
                self._notifier.notify_error(
                    f"LLM unavailable for PR #{request.pull_request_number}", e)
            if args.verbose:
                traceback.print_exc()
            return 1
        except ReviewVerdictError as e:
            failed = True
            duration = self._format_duration(
                e.duration_seconds
                if e.duration_seconds is not None
                else time.perf_counter() - started_at
            )
            print(f"Error: {e} ({duration})")
            if self._notifier:
                self._notifier.notify_error(
                    f"Review inconclusive for PR #{request.pull_request_number} ({duration})",
                    e,
                )
            if args.verbose:
                traceback.print_exc()
            return 1
        except ReviewPublishError as e:
            failed = True
            print(f"Error: {e}")
            if self._notifier:
                self._notifier.notify_error("Review publish failed", e)
            return 1
        except (DomainError, requests.RequestException, RuntimeError, ValueError) as e:
            failed = True
            print(f"Error: {e}")
            if self._notifier:
                self._notifier.notify_error(
                    f"Review failed for PR #{request.pull_request_number}", e
                )
            if args.verbose:
                traceback.print_exc()
            return 1
        finally:
            if self._execution_control_service is not None:
                self._execution_control_service.finalize(
                    control,
                    paused=paused,
                    failed=failed,
                    repository=request.repository,
                    pr_number=request.pull_request_number,
                    head_sha=request.head_sha,
                )
            HttpRequestCounter.instance().log_summary()

    def _format_duration(self, duration_seconds: float) -> str:
        total_seconds = max(0, int(duration_seconds))
        minutes, seconds = divmod(total_seconds, 60)
        return f"{minutes}m {seconds:02d}s"

    def _run_process_commands(self, argv: list[str]) -> int:
        parser = argparse.ArgumentParser(prog="pr-auto-reviewer process-commands")
        parser.add_argument("--repo", required=True, help="Repository (owner/repo)")
        parser.add_argument("--pr", required=True, type=int, help="PR number")
        parser.add_argument(
            "-v", "--verbose", action="store_true", help="Enable debug output"
        )
        args = parser.parse_args(argv)

        pr_id = PullRequestId(repository=args.repo, number=args.pr)

        if args.verbose:
            print(
                f"[verbose] Fetching PR #{args.pr} from repository '{args.repo}'..."
            )

        open_prs = self._pr_lister.list_open(args.repo)
        pr = next((p for p in open_prs if p.pr_id.number == args.pr), None)

        if pr is None:
            print(f"Error: PR #{args.pr} not found in local state")
            if args.verbose:
                if open_prs:
                    listed = ", ".join(f"#{p.pr_id.number}" for p in open_prs)
                    print(f"[verbose] {len(open_prs)} open PR(s) found: {listed}")
                else:
                    print(f"[verbose] No open PRs found in {args.repo}")
            return 1

        if args.verbose:
            print(
                f"[verbose] PR #{pr.pr_id.number} found "
                f"(title='{pr.title}', head_sha='{pr.head_sha}')"
            )
            print("[verbose] Processing issue commands...")

        request = ProcessIssueCommandsRequest(
            repository=pr_id.repository,
            pull_request_number=pr_id.number,
        )

        try:
            self._process_commands_service.execute(request)
            print("Command processing complete")
            return 0
        except PullRequestNotFoundError:
            print("Error: PR not in local state")
            return 1
        except LlmUnavailableError as e:
            print("Error: LLM host unreachable — cancelling command processing")
            if self._notifier:
                self._notifier.notify_error(
                    f"LLM unavailable for PR #{args.pr}", e)
            if args.verbose:
                traceback.print_exc()
            return 1
        except (DomainError, requests.RequestException, RuntimeError, ValueError) as e:
            print(f"Error: {e}")
            if self._notifier:
                self._notifier.notify_error(f"Command processing failed for PR #{args.pr}", e)
            if args.verbose:
                traceback.print_exc()
            return 1

    def _run_list_items(self, argv: list[str]) -> int:
        parser = argparse.ArgumentParser(prog="pr-auto-reviewer list-items")
        parser.add_argument("--repo", required=True, help="Repository (owner/repo)")
        parser.add_argument("--pr", required=True, type=int, help="PR number")
        parser.add_argument(
            "-v", "--verbose", action="store_true", help="Enable debug output"
        )
        args = parser.parse_args(argv)

        pr_id = PullRequestId(repository=args.repo, number=args.pr)

        if args.verbose:
            print(
                f"[verbose] Fetching review for PR #{args.pr} "
                f"from repository '{args.repo}'..."
            )

        raw_body = self._review_reader.get_latest_review(pr_id)
        if raw_body is None:
            print(f"No review found for PR #{args.pr}")
            return 1

        if args.verbose:
            print("[verbose] Raw review body:")
            print("---")
            print(raw_body)
            print("---")

        items = self._review_finding_parser.parse(raw_body)
        if not items:
            print("No actionable items found")
            return 0

        print(f"{'#':<4} | {'Severity':<10} | {'Category':<12} | {'File':<30} | Description")
        print("-" * 100)
        for item in items:
            file_path = item.file_path or ""
            print(
                f"{item.id:<4} | {item.severity.value.upper():<10} | "
                f"{item.category:<12} | {file_path:<30} | {item.description}"
            )

        return 0

    def _run_clean(self) -> int:
        """Reset all reviewed-PR tracking state."""
        if self._pr_repository is None:
            print("Error: persistence is disabled (terminal mode); nothing to clean")
            return 1
        self._pr_repository.reset()
        print("Review state cleaned. All PRs will be treated as new.")
        return 0


def main() -> None:
    """Standalone entry point for the inner CLI runner."""
    from pr_auto_reviewer.presentation.composition_root import bootstrap

    components = bootstrap()
    sys.exit(components.cli_runner.run(sys.argv))


if __name__ == "__main__":
    main()
