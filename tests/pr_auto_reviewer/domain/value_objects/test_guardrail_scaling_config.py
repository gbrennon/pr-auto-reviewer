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
