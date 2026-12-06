import pytest

from pr_auto_reviewer.domain.exceptions.review_verdict_error import (
    ReviewVerdictError,
)
from pr_auto_reviewer.domain.value_objects.review_verdict import ReviewVerdict
from pr_auto_reviewer.infrastructure.llm.review_response_parser import (
    ReviewResponseParser,
)


class TestReviewResponseParserStrictVerdict:
    """Verify markdown verdict parsing rejects ambiguous prose."""

    @pytest.mark.parametrize(
        "text",
        (
            "## Verdict\nnot approved",
            "**Verdict:** approved but critical problems remain",
            "Verdict: not changes requested",
            "Verdict: changes requested but approved",
        ),
    )
    def test_rejects_ambiguous_markdown(self, text: str) -> None:
        parser = ReviewResponseParser()

        with pytest.raises(ReviewVerdictError):
            parser.extract_verdict_md(text)

    def test_accepts_explicit_markdown_verdict(self) -> None:
        parser = ReviewResponseParser()

        assert parser.extract_verdict_md("## Verdict\napproved") is ReviewVerdict.APPROVED
        assert parser.extract_verdict_md("Verdict: request changes") is ReviewVerdict.CHANGES_REQUESTED
