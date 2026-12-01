"""Primitive input data for verifying review findings."""

from dataclasses import dataclass

from pr_auto_reviewer.application.dtos.primitive_json import JsonObject


@dataclass(frozen=True)
class VerifyFindingsRequest:
    """Verify review items against repository evidence without domain objects."""

    items: tuple[JsonObject, ...]
    repo_path: str
    changed_files: tuple[str, ...]
    review_session: str
    base_sha: str = ""
