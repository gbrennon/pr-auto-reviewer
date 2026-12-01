"""JSON shape parsing for verifier responses."""

from __future__ import annotations

import json
from typing import Any


class VerificationJsonParser:
    """Parse one extracted JSON value into a verifier result or tool call."""

    def parse(self, content: str) -> list[dict[str, Any]] | dict[str, Any] | None:
        """Return a supported result list or exploration action mapping."""
        try:
            data = json.loads(content)
        except json.JSONDecodeError:
            return None
        if isinstance(data, dict):
            return self._parse_mapping(data)
        if isinstance(data, list):
            return self._parse_list(data)
        return None

    def _parse_mapping(
        self, data: dict[str, Any]
    ) -> list[dict[str, Any]] | dict[str, Any] | None:
        """Return a results list or action mapping from a JSON object."""
        results = data.get("results")
        if isinstance(results, list):
            return results
        if isinstance(data.get("action"), str):
            return data
        return None

    def _parse_list(self, data: list[Any]) -> list[dict[str, Any]] | None:
        """Return a list only when every entry is an object."""
        if all(isinstance(item, dict) for item in data):
            return data
        return None
