"""Parse JSON and narrative verifier responses."""

from __future__ import annotations

import re
from typing import Any

from pr_auto_reviewer.application.services.balanced_json_extractor import (
    BalancedJsonExtractor,
)
from pr_auto_reviewer.application.services.verification_json_parser import (
    VerificationJsonParser,
)

_FINDING_RESULT_LINE = re.compile(
    r"(?:- |#### )?\*?\*?(?:Finding|Item)\s*(\d+)\*?\*?\s*[:—-]\s*(.+)",
    re.IGNORECASE,
)


class VerificationResponseParser:
    """Parse verifier result lists and exploration-tool call objects."""

    def __init__(self) -> None:
        self._extractor = BalancedJsonExtractor()
        self._json_parser = VerificationJsonParser()

    def parse(self, content: str) -> list[dict[str, Any]] | dict[str, Any] | None:
        """Parse JSON or fall back to the supported narrative result format."""
        extracted = self._extract_outermost_json(content)
        if extracted is not None:
            parsed = self.parse_json(extracted)
            if parsed is not None:
                return parsed
        return self._parse_prose(content)

    def parse_json(self, content: str) -> list[dict[str, Any]] | dict[str, Any] | None:
        """Parse one extracted JSON object or result array."""
        return self._json_parser.parse(content)

    def parse_prose(self, content: str) -> list[dict[str, Any]] | None:
        """Parse narrative finding-result lines without JSON coercion."""
        return self._parse_prose(content)

    def _extract_outermost_json(self, text: str) -> str | None:
        """Extract balanced JSON from a fenced block or surrounding prose."""
        fence_match = re.search(
            r"```(?:json)?\s*([\s\S]*?)\s*```", text, re.IGNORECASE,
        )
        candidates = [fence_match.group(1).strip()] if fence_match else []
        candidates.append(text)
        for candidate in candidates:
            parsed = self._extractor.extract(candidate)
            if parsed is not None:
                return parsed
        return None

    def _parse_prose(self, content: str) -> list[dict[str, Any]] | None:
        """Parse ``Finding N: ...`` lines into verification result records."""
        results: list[dict[str, Any]] = []
        for match in _FINDING_RESULT_LINE.finditer(content):
            rest = match.group(2).strip().lower()
            verified = not any(
                keyword in rest
                for keyword in (
                    "refuted",
                    "not found",
                    "doesn't exist",
                    "hallucinated",
                    "cannot verify",
                    "unable to",
                )
            )
            results.append({
                "finding_index": int(match.group(1)),
                "verified": verified,
                "reasoning": match.group(2).strip()[:200],
            })
        return results if results else None
