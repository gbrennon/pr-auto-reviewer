"""Duplicate identity and evidence matching for review findings."""

from __future__ import annotations

from ..entities.review_finding import ReviewFinding


class FindingIdentity:
    """Determine whether two review findings describe one issue."""

    _DUPLICATE_SUFFIX = (
        ". This was previously identified but may have additional instances."
    )

    def is_duplicate(self, first: ReviewFinding, second: ReviewFinding) -> bool:
        """Return whether two findings match by file and evidence."""
        if not self.same_file(first, second):
            return False
        first_key = self.key(first)
        second_key = self.key(second)
        if first_key == second_key and first_key[1]:
            return True
        if self._code_overlap(first, second):
            return True
        return self._line_overlap(first, second)

    def same_file(self, first: ReviewFinding, second: ReviewFinding) -> bool:
        """Return whether both findings reference the same non-empty path."""
        return bool(first.file_path) and first.file_path == second.file_path


    def key(self, item: ReviewFinding) -> tuple[str | None, str]:
        """Return the file and normalized description identity."""
        return item.file_path, self._normalize_description(item.description)

    def parse_lines(self, line_text: str) -> set[int]:
        """Parse comma-separated line numbers and inclusive ranges."""
        lines: set[int] = set()
        for part in line_text.split(","):
            normalized_part = part.strip()
            if "-" in normalized_part:
                start_text, _, end_text = normalized_part.partition("-")
                try:
                    start, end = int(start_text), int(end_text)
                except ValueError:
                    continue
                lines.update(range(min(start, end), max(start, end) + 1))
                continue
            if normalized_part.isdigit():
                lines.add(int(normalized_part))
        return lines

    def matches_line_context(self, first: ReviewFinding, second: ReviewFinding) -> bool:
        """Return whether overlapping lines share code or category context."""
        return bool(
            first.current_code and second.current_code
            or first.category == second.category
        )


    def _normalize_description(self, description: str) -> str:
        return description.removesuffix(self._DUPLICATE_SUFFIX).strip()

    def _code_overlap(self, first: ReviewFinding, second: ReviewFinding) -> bool:
        first_code = first.current_code.strip()
        second_code = second.current_code.strip()
        return bool(
            first_code
            and second_code
            and (first_code in second_code or second_code in first_code)
        )

    def _line_overlap(self, first: ReviewFinding, second: ReviewFinding) -> bool:
        if not first.line or not second.line:
            return False
        first_lines = self.parse_lines(first.line)
        second_lines = self.parse_lines(second.line)
        has_overlap = bool(first_lines.intersection(second_lines))
        return has_overlap and self.matches_line_context(first, second)
