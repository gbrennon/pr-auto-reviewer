from datetime import UTC, datetime

from ._helpers import *


class _ReviewClock:
    def now(self) -> datetime:
        return datetime(2026, 12, 16, tzinfo=UTC)


def test_core_services_uses_review_clock_for_conversation_timing(
    forgejo_config: Config,
    repo_context,
    tmp_path,
) -> None:
    clock = _ReviewClock()

    services = wire_core_services(
        forgejo_config,
        repo_context,
        _config_dir=tmp_path,
        clock=clock,
    )

    command_runner = services.conversation_service._runner
    assert command_runner._dependencies.clock is clock
    assert command_runner._runner._timing_controller._clock is clock
