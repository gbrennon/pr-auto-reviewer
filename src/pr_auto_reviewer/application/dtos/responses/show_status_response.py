from dataclasses import dataclass

from pr_auto_reviewer.application.dtos.primitive_json import JsonObject


@dataclass(frozen=True)
class ShowStatusResponse:
    """Response containing a primitive daemon status snapshot."""

    snapshot: JsonObject
