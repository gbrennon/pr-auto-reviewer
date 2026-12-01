"""VerificationConversationRequest — inputs for one verifier conversation."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class VerificationConversationRequest:
    """Inputs needed to run one verifier conversation."""

    system_prompt: str
    repo_path: Path
    changed_files: list[str]
    base_sha: str = ""
    audit: bool = False
    session_id: str = ""
