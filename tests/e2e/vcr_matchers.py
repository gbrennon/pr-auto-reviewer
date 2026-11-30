import json


class ChatRequestRoleMatcher:
    @classmethod
    def matches(cls, request: object, recorded: object) -> bool:
        request_is_chat = cls._is_chat(request)
        recorded_is_chat = cls._is_chat(recorded)
        if request_is_chat != recorded_is_chat:
            return False
        if not request_is_chat:
            return True
        return cls._role(request) == cls._role(recorded)

    @classmethod
    def _is_chat(cls, request: object) -> bool:
        return str(getattr(request, "uri", "")).endswith(
            "/v1/chat/completions"
        )

    @classmethod
    def _role(cls, request: object) -> str:
        body = getattr(request, "body", None)
        if isinstance(body, bytes):
            body = body.decode("utf-8")
        try:
            payload = json.loads(body or "{}")
        except (TypeError, ValueError):
            return "unknown"
        messages = payload.get("messages", [])
        if not messages:
            return "advisor_phase"
        system = str(messages[0].get("content", ""))
        user = str(messages[1].get("content", "")) if len(messages) > 1 else ""
        combined = "\n".join(
            str(message.get("content", "")) for message in messages
        )
        lowered = combined.lower()
        system_lower = system.lower()
        user_lower = user.lower()
        manager_prompt = (
            "manager brief" in lowered
            or "manager plans" in lowered
            or "assign exactly one focused task" in system_lower
            or (
                "upcoming phase:" in user_lower
                and "findings already recorded" in user_lower
            )
        )
        if "phase:" in user_lower or "phase verdict:" in user_lower:
            return "advisor_phase"
        if "structured peer-turn evidence:" in user_lower:
            return "advisor_turn"
        if manager_prompt:
            return "manager"
        for role in (
            "architect",
            "engineer",
            "security",
            "tester",
            "documenter",
            "auditor",
            "verifier",
        ):
            if role in lowered:
                return role
        return "other"
