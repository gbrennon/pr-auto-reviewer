from pr_auto_reviewer.application.dtos.phase_result_payload_codec import (
    PhaseResultPayloadCodec,
)
from pr_auto_reviewer.application.dtos.run_agent_conversation_dto_mapper import (
    RunAgentConversationDtoMapper as ApplicationRunAgentConversationDtoMapper,
)
from pr_auto_reviewer.domain.value_objects.phase_result import PhaseResult
from pr_auto_reviewer.infrastructure.dto_mappers.run_agent_conversation_dto_mapper import (
    RunAgentConversationDtoMapper as InfrastructureRunAgentConversationDtoMapper,
)


def test_tool_actions_survive_payload_and_conversation_dto_roundtrips() -> None:
    expected = PhaseResult(
        items=[],
        tool_actions=("get_changed_files", "run_git", "read_file"),
    )

    payload = PhaseResultPayloadCodec.to_payload(expected)
    restored = PhaseResultPayloadCodec.from_payload(payload)
    application_mapper = ApplicationRunAgentConversationDtoMapper()
    infrastructure_mapper = InfrastructureRunAgentConversationDtoMapper()
    application_response = application_mapper.to_response(expected)
    infrastructure_response = infrastructure_mapper.to_response(expected)
    application_mapped = application_mapper.to_result(application_response)
    infrastructure_mapped = infrastructure_mapper.to_result(infrastructure_response)

    assert payload["tool_actions"] == [
        "get_changed_files",
        "run_git",
        "read_file",
    ]
    assert restored is not None
    assert restored.tool_actions == expected.tool_actions
    assert application_response.tool_actions == expected.tool_actions
    assert infrastructure_response.tool_actions == expected.tool_actions
    assert application_mapped.tool_actions == expected.tool_actions
    assert infrastructure_mapped.tool_actions == expected.tool_actions
