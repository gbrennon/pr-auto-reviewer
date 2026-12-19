"""MaxTurnsExceededError — a conversation exhausted its injected turn limit."""

from pr_auto_reviewer.domain.exceptions.llm_unavailable_error import (
    LlmUnavailableError,
)
from pr_auto_reviewer.domain.value_objects.conversation_message import (
    ConversationMessage,
)


class MaxTurnsExceededError(LlmUnavailableError):
    """Raised when a conversation reaches its maximum turn count
    without producing a verdict.
    """

    def __init__(
        self,
        message: str,
        conversation_messages: tuple[ConversationMessage, ...] = (),
        turn: int | None = None,
        tool_calls: int | None = None,
        demands_issued: int | None = None,
        read_file_paths: tuple[str, ...] = (),
    ) -> None:
        super().__init__(message)
        self.conversation_messages = conversation_messages
        self.turn = turn
        self.tool_calls = tool_calls
        self.demands_issued = demands_issued
        self.read_file_paths = read_file_paths
