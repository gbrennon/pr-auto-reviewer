"""Fail-closed selection of verifier-confirmed findings."""

from __future__ import annotations

from typing import Any

from pr_auto_reviewer.application.services.fail_closed_projection import (
    FailClosedProjection,
)
from pr_auto_reviewer.domain.entities.review_finding import ReviewFinding
from pr_auto_reviewer.domain.ports.logger_port import LoggerPort


class FailClosedResultSelector:
    """Select only findings confirmed by the verifier, dropping blocking aborts."""

    def __init__(self, logger: LoggerPort) -> None:
        self._projection = FailClosedProjection()
        self._logger = logger
    def select(
        self,
        survivors: list[ReviewFinding],
        results: list[dict[str, Any]] | None,
    ) -> list[ReviewFinding]:
        """Return open confirmed findings or non-blocking survivors on abort."""
        if results is None:
            self._logger.warning("Verification aborted; dropping blocking findings")
            return self._projection.non_blocking(survivors)
        verified_indices = self._verified_indices(results)
        self._log_refuted(results, verified_indices)
        kept = self._projection.verified(survivors, verified_indices)
        self._log_dropped(survivors, kept)
        return kept

    def _verified_indices(self, results: list[dict[str, Any]]) -> set[int]:
        """Return result indices explicitly marked verified."""
        return {
            index
            for result in results
            if isinstance((index := result.get("finding_index")), int)
            and result.get("verified", False)
        }

    def _log_refuted(
        self,
        results: list[dict[str, Any]],
        verified_indices: set[int],
    ) -> None:
        """Log results the verifier did not confirm."""
        for result in results:
            index = result.get("finding_index")
            if index in verified_indices:
                continue
            self._logger.debug(
                f"Verifier refuted finding: verified={result.get('verified', False)} "
                f"idx={index} reasoning={result.get('reasoning', '')[:120]}"
            )

    def _log_dropped(
        self,
        survivors: list[ReviewFinding],
        kept: list[ReviewFinding],
    ) -> None:
        """Log how many findings verification dropped."""
        dropped = len(survivors) - len(kept)
        if dropped:
            self._logger.info(
                f"Verification dropped {dropped}/{len(survivors)} findings as hallucinations"
            )
