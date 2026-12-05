
from ._helpers import *


class TestApprovedMultilang:

    def test_rust_clean_service_is_approved(self) -> None:
        result, _ = _run_review(
            "rust-clean-service",
            CodeReview(
                items=[],
                verdict=ReviewVerdict.APPROVED,
                reason="test reason",
                summary="test summary",
                model_used="test model",
            ),
            "src/services/user_service.rs",
        )

        assert result.verdict is ReviewVerdict.APPROVED
        assert result.items == []

    def test_kotlin_clean_service_is_approved(self) -> None:
        result, _ = _run_review(
            "kotlin-clean-service",
            CodeReview(
                items=[],
                verdict=ReviewVerdict.APPROVED,
                reason="test reason",
                summary="test summary",
                model_used="test model",
            ),
            "src/main/kotlin/com/example/UserService.kt",
        )

        assert result.verdict is ReviewVerdict.APPROVED
        assert result.items == []

