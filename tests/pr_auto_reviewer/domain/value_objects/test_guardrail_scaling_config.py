from dataclasses import replace

from pr_auto_reviewer.domain.value_objects.conversation_guardrails import (
    ConversationGuardrails,
)
from pr_auto_reviewer.domain.value_objects.guardrail_scaling_config import (
    GuardrailScalingConfig,
)


class TestGuardrailScalingConfig:
    """Verify shared guardrail scaling parameters."""

    def test_scales_guardrails_from_one_shared_configuration(self) -> None:
        base = ConversationGuardrails(
            min_turns=1,
            max_turns=3,
            max_tool_calls=4,
        )
        config = GuardrailScalingConfig(
            min_turns_base=2,
            min_turns_per_file=3,
            max_turns_base=5,
            max_turns_per_file=4,
            max_tool_calls_base=6,
            max_tool_calls_per_file=2,
        )

        scaled = config.apply(base, readable_file_count=2)

        assert scaled == replace(
            base,
            min_turns=8,
            max_turns=13,
            max_tool_calls=10,
        )

    def test_caps_scaled_max_turns_for_many_readable_files(self) -> None:
        base = ConversationGuardrails(max_turns=10)
        config = GuardrailScalingConfig(
            max_turns_base=12,
            max_turns_per_file=2,
            max_turns_cap=20,
        )

        scaled = config.apply(base, readable_file_count=41)

        # 12 + 41*2 = 94 uncapped, must be capped at 20
        assert scaled.max_turns == 20

    def test_does_not_cap_when_scaled_value_is_under_cap(self) -> None:
        base = ConversationGuardrails(max_turns=10)
        config = GuardrailScalingConfig(
            max_turns_base=12,
            max_turns_per_file=2,
            max_turns_cap=20,
        )

        scaled = config.apply(base, readable_file_count=2)

        assert scaled.max_turns == 16

    def test_default_cap_bounds_extreme_file_counts(self) -> None:
        config = GuardrailScalingConfig()

        scaled = config.apply(
            ConversationGuardrails(max_turns=10),
            readable_file_count=1000,
        )

        assert scaled.max_turns <= config.max_turns_cap
