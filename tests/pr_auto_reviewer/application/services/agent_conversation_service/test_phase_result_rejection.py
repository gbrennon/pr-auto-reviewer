from pathlib import Path
from unittest.mock import MagicMock

from pr_auto_reviewer.domain.value_objects.turn_kind import TurnKind
from pr_auto_reviewer.domain.value_objects.turn_parse_result import TurnParseResult
from tests.fakes import FakeConversationPromptRenderer

from ._helpers import _agent_service


class TestPhaseResultRejection:
    """Test factory rejection evidence in phase results."""

    def test_factory_rejections_are_carried_as_diagnostic_reasons(self) -> None:
        parsed = TurnParseResult(
            kind=TurnKind.VERDICT,
            raw_items=[{"file": "missing.py", "description": "rejected"}],
            metadata={
                "verdict": "approved",
                "reason": "Reviewed source.",
                "summary": "No validated issue.",
                "suggestions": [],
                "praise": [],
            },
        )
        service = _agent_service(
            chat_port=MagicMock(), command_bus=MagicMock(), max_turns=10,
            prompt_renderer=FakeConversationPromptRenderer(),
        )
        result = service._build_phase_result(
            parsed, Path("/tmp"), ["src/a.py"],
        )

        assert result.skip_reasons == ["file not found: missing.py"]
        assert len(result.rejections) == 1
        assert result.rejections[0].kind.value == "invalid_path"
