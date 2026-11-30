import json
from types import SimpleNamespace

from tests.e2e.vcr_matchers import ChatRequestRoleMatcher


class TestChatRequestRoleMatcher:
    def test_manager_prompts_match_across_prompt_revisions(self) -> None:
        recorded = self._request(
            "https://api.example.test/v1/chat/completions",
            "Manager brief: inspect the staged review.",
        )
        current = self._request(
            "http://localhost:11434/v1/chat/completions",
            "The manager plans the review like a delivery.",
        )

        assert ChatRequestRoleMatcher.matches(current, recorded)

    def test_manager_marker_can_appear_in_later_message(self) -> None:
        recorded = self._request(
            "http://localhost:11434/v1/chat/completions",
            messages=[
                {"content": "The manager plans the review."},
                {"content": "Manager brief: inspect the staged review."},
            ],
        )
        current = self._request(
            "http://localhost:11434/v1/chat/completions",
            "The manager plans the review like a delivery.",
        )

        assert ChatRequestRoleMatcher.matches(current, recorded)

    def test_advisor_grade_matches_empty_recorded_messages(self) -> None:
        recorded = self._request(
            "http://localhost:11434/v1/chat/completions",
            messages=[],
        )
        current = self._request(
            "http://localhost:11434/v1/chat/completions",
            messages=[
                {
                    "content": (
                        "The advisor is a mix of a coach and a hall monitor."
                    ),
                },
                {"content": "Phase: Bug Hunt — Diff\nPhase verdict: approved"},
            ],
        )
        assert ChatRequestRoleMatcher.matches(current, recorded)


    def test_advisor_turn_grade_is_distinct_from_phase_grade(self) -> None:
        recorded = self._request(
            "http://localhost:11434/v1/chat/completions",
            messages=[
                {"content": "Legacy advisor prompt."},
                {"content": "Structured peer-turn evidence:\n- turn kind: tool"},
            ],
        )
        current = self._request(
            "http://localhost:11434/v1/chat/completions",
            messages=[
                {"content": "The advisor watches one peer turn."},
                {
                    "content": (
                        "Structured peer-turn evidence:\n"
                        "- turn kind: tool\n"
                        "- tool: read_file"
                    ),
                },
            ],
        )

        assert ChatRequestRoleMatcher.matches(current, recorded)


    def test_non_chat_requests_match_without_body_inspection(self) -> None:
        github = self._request("https://api.github.com/repos/example/project")
        other_api = self._request("https://api.github.com/repos/other/project")

        assert ChatRequestRoleMatcher.matches(github, other_api)

    @staticmethod
    def _request(uri: str, system: str = "", messages: list | None = None):
        payload = {"messages": messages if messages is not None else [{"content": system}]}
        return SimpleNamespace(uri=uri, body=json.dumps(payload))
