from pr_auto_reviewer.domain.value_objects.conversation_prompt import ConversationPrompt


class TestConversationPrompt:
    def test_initial_and_phase_templates_have_stable_values(self) -> None:
        assert ConversationPrompt.INITIAL_USER.value == "initial_user"
        assert ConversationPrompt.PHASE.value == "phase"

    def test_prompt_is_a_string_enum_for_port_boundaries(self) -> None:
        assert isinstance(ConversationPrompt.FEEDBACK, str)
        assert ConversationPrompt("feedback") is ConversationPrompt.FEEDBACK
