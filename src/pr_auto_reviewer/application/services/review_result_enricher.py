"""Enrich model reviews with grounded suggestions and deterministic findings."""

from __future__ import annotations

from dataclasses import replace

from pr_auto_reviewer.domain.entities.review_finding import ReviewFinding
from pr_auto_reviewer.domain.services.deterministic_review_finding_policy import (
    DeterministicReviewFindingPolicy,
)
from pr_auto_reviewer.domain.services.review_finding_factory import ReviewFindingFactory
from pr_auto_reviewer.domain.services.suggestion_scope_policy import (
    SuggestionScopePolicy,
)
from pr_auto_reviewer.domain.value_objects.code_review import CodeReview
from pr_auto_reviewer.domain.value_objects.pull_request_diff import PullRequestDiff

from .suggestion_path_policy import SuggestionPathPolicy


class ReviewResultEnricher:
    """Ground suggestion targets and append deterministic review findings."""

    def __init__(self) -> None:
        self._deterministic = DeterministicReviewFindingPolicy()
        self._paths = SuggestionPathPolicy()

    def enrich(self, review: CodeReview, diff: PullRequestDiff) -> CodeReview:
        """Return an enriched review while preserving the model verdict."""
        kept = []
        for suggestion in review.suggestions:
            materialized = self._materialize_suggestion(suggestion, diff)
            if materialized is not None:
                kept.append(materialized)
        scoped = replace(review, suggestions=kept)
        enriched = self._deterministic.merge(scoped, diff.diff_content)
        return ReviewFindingFactory.ensure_unique_ids(enriched)

    def _materialize_suggestion(
        self, suggestion: ReviewFinding, diff: PullRequestDiff
    ) -> ReviewFinding | None:
        file_path = str(suggestion.file_path or "").strip()
        if not file_path:
            return suggestion
        normalized = self._paths.safe_path(file_path, diff)
        if normalized is None:
            return None
        if not SuggestionScopePolicy.keep(
            file_path, suggestion.description, diff.changed_paths, normalized
        ):
            return None
        return replace(suggestion, file_path=normalized)
