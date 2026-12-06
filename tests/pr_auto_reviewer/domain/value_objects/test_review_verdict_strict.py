from pr_auto_reviewer.domain.value_objects.review_verdict import ReviewVerdict


class TestReviewVerdictStrictCoercion:
    """Verify verdict coercion accepts only explicit values."""

    def test_accepts_canonical_values_and_explicit_aliases(self) -> None:
        assert ReviewVerdict.coerce("approved") is ReviewVerdict.APPROVED
        assert ReviewVerdict.coerce("approve") is ReviewVerdict.APPROVED
        assert ReviewVerdict.coerce("changes requested") is ReviewVerdict.CHANGES_REQUESTED
        assert ReviewVerdict.coerce("request changes") is ReviewVerdict.CHANGES_REQUESTED

    def test_rejects_ambiguous_or_non_string_values(self) -> None:
        for value in (
            "not approved",
            "approved but critical problems remain",
            "not changes requested",
            "changes requested but approved",
            "pass",
            "needs work",
            1,
            None,
        ):
            assert ReviewVerdict.coerce(value) is None
