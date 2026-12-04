from pr_auto_reviewer.domain.exceptions.review_verdict_error import ReviewVerdictError

from ._helpers import *


class TestApprovedMultilang:

    def test_rust_clean_service_is_rejected_without_findings(self) -> None:
        with pytest.raises(ReviewVerdictError, match="findings"):
            _run_review("rust-clean-service",
                CodeReview(items=[], verdict=ReviewVerdict.APPROVED, reason="test reason", summary="test summary", model_used="test model"),
                "src/services/user_service.rs")

    def test_kotlin_clean_service_is_rejected_without_findings(self) -> None:
        with pytest.raises(ReviewVerdictError, match="findings"):
            _run_review("kotlin-clean-service",
                CodeReview(items=[], verdict=ReviewVerdict.APPROVED, reason="test reason", summary="test summary", model_used="test model"),
                "src/main/kotlin/com/example/UserService.kt")

