from pr_auto_reviewer.application.dtos.code_review_payload_codec import (
    CodeReviewPayloadCodec,
)
from pr_auto_reviewer.domain.value_objects.code_review import CodeReview
from pr_auto_reviewer.domain.value_objects.review_verdict import ReviewVerdict


class TestCodeReviewPayloadCodec:
    def test_round_trips_audit_sha(self) -> None:
        review = CodeReview(
            verdict=ReviewVerdict.APPROVED,
            reason="reason",
            summary="summary",
            items=[],
            model_used="model",
            audit_sha="abc123",
        )

        restored = CodeReviewPayloadCodec.from_payload(
            CodeReviewPayloadCodec.to_payload(review)
        )

        assert restored.audit_sha == "abc123"
