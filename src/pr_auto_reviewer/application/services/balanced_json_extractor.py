"""Balanced JSON extraction for arbitrary verifier response text."""

from __future__ import annotations

import json


class BalancedJsonExtractor:
    """Extract the first valid JSON value from arbitrary response text."""

    def extract(self, candidate: str) -> str | None:
        """Return a raw JSON object or array embedded in *candidate*."""
        if self._is_valid_json(candidate):
            return candidate
        start = self._first_json_start(candidate)
        if start is None:
            return None
        try:
            _, end = json.JSONDecoder().raw_decode(candidate[start:])
        except json.JSONDecodeError:
            return None
        return candidate[start : start + end]

    def _is_valid_json(self, candidate: str) -> bool:
        """Return whether the complete candidate is valid JSON."""
        try:
            json.loads(candidate)
        except json.JSONDecodeError:
            return False
        return True

    def _first_json_start(self, candidate: str) -> int | None:
        """Return the earliest object or array delimiter in the candidate."""
        starts = [candidate.find("{"), candidate.find("[")]
        valid_starts = [start for start in starts if start >= 0]
        return min(valid_starts) if valid_starts else None
