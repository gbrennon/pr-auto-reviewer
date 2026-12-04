"""Kinds of review-item rejection."""

from enum import Enum


class ReviewFindingRejectionKind(Enum):
    """Reason a reported candidate did not become an accepted item."""

    INVALID_PATH = "invalid_path"
    INVALID_LINE = "invalid_line"
    INVALID_SNIPPET = "invalid_snippet"
    MISSING_DESCRIPTION = "missing_description"
    VERIFIER_REFUTED = "verifier_refuted"
    COVERAGE_GAP = "coverage_gap"
