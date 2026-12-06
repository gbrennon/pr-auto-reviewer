from pathlib import Path

import pytest

from pr_auto_reviewer.application.dtos.agent_conversation_phase_result_evidence import (
    PhaseResultEvidence,
)
from pr_auto_reviewer.application.services.agent_conversation_citation_grounder import (
    CitationGrounder,
)
from pr_auto_reviewer.application.services.phase_result_builder import (
    PhaseResultBuilder,
)
from pr_auto_reviewer.domain.exceptions.review_verdict_error import ReviewVerdictError
from pr_auto_reviewer.domain.value_objects.turn_kind import TurnKind
from pr_auto_reviewer.domain.value_objects.turn_parse_result import TurnParseResult
from tests.pr_auto_reviewer.application.services.fake_logger import FakeLoggerPort


def _parsed(verdict: str) -> TurnParseResult:
    return TurnParseResult(
        kind=TurnKind.VERDICT,
        raw_items=[],
        metadata={
            "verdict": verdict,
            "reason": "Explicit reason.",
            "summary": "Explicit summary.",
            "suggestions": [],
            "praise": [],
        },
    )


def _evidence(tmp_path: Path) -> PhaseResultEvidence:
    return PhaseResultEvidence(repo_path=tmp_path, changed_files=[])


class TestPhaseResultBuilder:
    """Phase results reject ambiguous verdict prose and canonicalize aliases."""

    @pytest.mark.parametrize(
        "verdict",
        (
            "not approved",
            "approved but critical problems remain",
            "changes requested but no issues remain",
        ),
    )
    def test_build_rejects_negated_or_conflicting_verdict(
        self, tmp_path: Path, verdict: str,
    ) -> None:
        logger = FakeLoggerPort()
        builder = PhaseResultBuilder(CitationGrounder(logger), logger)

        with pytest.raises(ReviewVerdictError):
            builder.build(_parsed(verdict), _evidence(tmp_path), frozenset())

    def test_build_canonicalizes_explicit_alias(self, tmp_path: Path) -> None:
        logger = FakeLoggerPort()
        builder = PhaseResultBuilder(CitationGrounder(logger), logger)

        result = builder.build(
            _parsed("request changes"), _evidence(tmp_path), frozenset()
        )

        assert result.llm_verdict == "changes_requested"
