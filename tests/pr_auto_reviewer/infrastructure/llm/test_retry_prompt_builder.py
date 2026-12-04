"""Tests for RetryPromptBuilder using captured fixtures."""

from pr_auto_reviewer.domain.entities.review_finding import ReviewFinding
from pr_auto_reviewer.domain.value_objects.code_review import CodeReview
from pr_auto_reviewer.domain.value_objects.item_severity import ItemSeverity
from pr_auto_reviewer.domain.value_objects.review_verdict import ReviewVerdict
from pr_auto_reviewer.infrastructure.llm.response_normalizer import RetryPromptBuilder

RETRY_FAILURES_SINGLE = ["missing_severity"]
RETRY_FAILURES_MULTIPLE = ["missing_severity", "invalid_category"]
RETRY_FAILURES_UNKNOWN = ["unknown_key"]


class TestRetryPromptBuilder:
    def test_build_correction_prompt_single_failure(self):
        builder = RetryPromptBuilder()
        result = builder.build_correction_prompt(
            "original prompt", RETRY_FAILURES_SINGLE
        )
        assert "original prompt" in result
        assert len(result) > len("original prompt")

    def test_build_correction_prompt_multiple_failures(self):
        builder = RetryPromptBuilder()
        result = builder.build_correction_prompt("prompt", RETRY_FAILURES_MULTIPLE)
        assert "prompt" in result

    def test_build_correction_prompt_unknown_failure(self):
        builder = RetryPromptBuilder()
        result = builder.build_correction_prompt("prompt", RETRY_FAILURES_UNKNOWN)
        assert isinstance(result, str)

    def test_diagnose_failures_reports_incomplete_items(self):
        builder = RetryPromptBuilder()
        review = CodeReview(
            verdict=ReviewVerdict.CHANGES_REQUESTED, summary="s",
            items=[ReviewFinding(id="i1", severity="minor", category="quality",
                              file_path="", description="",
                              current_code="", suggested_fix="")],
            model_used="m",
            reason="test reason",
        )
        failures = builder.diagnose_failures(review)
        assert any("item 0 is missing 'file'" in f for f in failures)
        assert any("item 0 is missing 'description'" in f for f in failures)
        assert any("item 0 is missing 'current_code'" in f for f in failures)
        assert any("item 0 is missing 'suggested_fix'" in f for f in failures)

    def test_diagnose_failures_approved_with_summary_no_items(self):
        builder = RetryPromptBuilder()
        review = CodeReview(
            verdict=ReviewVerdict.APPROVED, summary="s", items=[], model_used="m",
            reason="test reason",
        )
        failures = builder.diagnose_failures(review)
        assert not any("no review items found" in f for f in failures)

    def test_diagnose_failures_clean_review_reports_nothing(self):
        builder = RetryPromptBuilder()
        review = CodeReview(
            verdict=ReviewVerdict.APPROVED, summary="s", items=[], model_used="m",
            reason="test reason",
        )
        assert builder.diagnose_failures(review) == []

    def test_diagnose_failures_missing_description(self):
        builder = RetryPromptBuilder()
        review = CodeReview(
            verdict=ReviewVerdict.CHANGES_REQUESTED, summary="s",
            items=[ReviewFinding(id="id-1,", severity=ItemSeverity.MINOR, category="bug",
                              description="", file_path="f.py", current_code="c", suggested_fix="x")],
            model_used="m",
            reason="test reason",
        )
        failures = builder.diagnose_failures(review)
        assert any("missing 'description'" in f for f in failures)

    def test_diagnose_failures_missing_current_code(self):
        builder = RetryPromptBuilder()
        review = CodeReview(
            verdict=ReviewVerdict.CHANGES_REQUESTED, summary="s",
            items=[ReviewFinding(id="id-1,", severity=ItemSeverity.MINOR, category="bug",
                              description="d", file_path="f.py", current_code="", suggested_fix="x")],
            model_used="m",
            reason="test reason",
        )
        failures = builder.diagnose_failures(review)
        assert any("missing 'current_code'" in f for f in failures)

    def test_diagnose_failures_missing_suggested_fix(self):
        builder = RetryPromptBuilder()
        review = CodeReview(
            verdict=ReviewVerdict.CHANGES_REQUESTED, summary="s",
            items=[ReviewFinding(id="id-1,", severity=ItemSeverity.MINOR, category="bug",
                              description="d", file_path="f.py", current_code="c", suggested_fix="")],
            model_used="m",
            reason="test reason",
        )
        failures = builder.diagnose_failures(review)
        assert any("missing 'suggested_fix'" in f for f in failures)

    def test_diagnose_failures_missing_file(self):
        builder = RetryPromptBuilder()
        review = CodeReview(
            verdict=ReviewVerdict.CHANGES_REQUESTED, summary="s",
            items=[ReviewFinding(id="id-1,", severity=ItemSeverity.MINOR, category="bug",
                              description="d", file_path="", current_code="c", suggested_fix="x")],
            model_used="m",
            reason="test reason",
        )
        failures = builder.diagnose_failures(review)
        assert any("missing 'file'" in f for f in failures)

    def test_diagnose_failures_all_ok(self):
        builder = RetryPromptBuilder()
        review = CodeReview(
            verdict=ReviewVerdict.CHANGES_REQUESTED, summary="s",
            items=[ReviewFinding(id="id-1,", severity=ItemSeverity.MINOR, category="bug",
                              description="d", file_path="f.py", current_code="c", suggested_fix="x")],
            model_used="m",
            reason="test reason",
        )
        failures = builder.diagnose_failures(review)
        assert failures == []