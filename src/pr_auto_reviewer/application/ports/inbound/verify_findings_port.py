"""VerifyFindingsPort — inbound port for verifying blocking findings against source code."""

from typing import Protocol

from pr_auto_reviewer.application.dtos.requests.verify_findings_request import (
    VerifyFindingsRequest,
)
from pr_auto_reviewer.application.dtos.responses.verify_findings_response import (
    VerifyFindingsResponse,
)


class VerifyFindingsPort(Protocol):
    """Verify findings against source code and return primitive item data."""

    def execute(self, request: VerifyFindingsRequest) -> VerifyFindingsResponse:
        ...
