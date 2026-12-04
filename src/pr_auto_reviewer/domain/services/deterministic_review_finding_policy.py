"""Deterministic review-item detection for noisy diagnostic logging."""

from __future__ import annotations

from dataclasses import replace

from ..entities.review_finding import ReviewFinding
from ..services.review_finding_factory import ReviewFindingFactory
from ..value_objects.code_review import CodeReview
from ..value_objects.issue_category import IssueCategory
from ..value_objects.item_severity import ItemSeverity


class DeterministicReviewFindingPolicy:
    """Detect and merge concrete noisy logger findings from a diff."""

    _NOISY_MARKERS = (
        "GET ",
        "GET_RAW ",
        "POST ",
        "return:",
        "keys=",
        "chars",
        "tokens",
        "fragments",
        "params=",
        "body_keys=",
        "diff=",
        "files=",
        "commits=",
        "response:",
    )

    def find_noisy_info_logs(self, diff_text: str) -> list[ReviewFinding]:
        """Return at most five newly added noisy info-level log findings."""
        current_file = ""
        items = []
        for line in diff_text.splitlines():
            current_file, item = self._scan_line(line, current_file)
            if item is None:
                continue
            items.append(item)
            if len(items) >= 5:
                break
        return items

    def merge(self, review: CodeReview, diff_text: str) -> CodeReview:
        """Prepend deterministic findings while preserving the incoming verdict."""
        log_items = self.find_noisy_info_logs(diff_text)
        if not log_items:
            return review
        log_code = {item.current_code for item in log_items}
        merged = log_items + [
            item for item in review.items if item.current_code not in log_code
        ]
        return replace(review, items=merged[:8])

    def _scan_line(
        self, line: str, current_file: str
    ) -> tuple[str, ReviewFinding | None]:
        if line.startswith("+++ b/"):
            return line.removeprefix("+++ b/"), None
        if not line.startswith("+") or line.startswith("+++"):
            return current_file, None
        current_code = line[1:]
        stripped = current_code.strip()
        if "logger.info(" not in stripped:
            return current_file, None
        if not any(marker in stripped for marker in self._NOISY_MARKERS):
            return current_file, None
        return current_file, ReviewFinding(
            severity=ItemSeverity.MINOR,
            category=IssueCategory.MAINTAINABILITY,
            file_path=current_file or None,
            description=(
                "This diagnostic log is emitted at info level, so normal runs will "
                "include request/response or internal workflow details. Move it to "
                "debug so verbose output is opt-in."
            ),
            current_code=current_code,
            suggested_fix=current_code.replace("logger.info(", "logger.debug(", 1),
            id=ReviewFindingFactory.generate_id(),
        )
