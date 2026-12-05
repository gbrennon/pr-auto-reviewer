from __future__ import annotations


class StatusErrorFormatter:
    """Translate runtime errors into actionable dashboard messages."""

    def format(self, error: str) -> str:
        """Return a headline, cause, next step, and original error detail."""
        headline, cause, next_step = self._classify(error)
        return (
            f"{headline}\n"
            f"Cause: {cause}\n"
            f"Next step: {next_step}\n"
            f"Details: {error}"
        )

    def _classify(self, error: str) -> tuple[str, str, str]:
        lowered = error.casefold()
        if "reviewverdicterror" in lowered and "no publishable review" in lowered:
            return (
                "Review completed without a publishable result",
                "No findings survived verification, so no review was published.",
                "Open Logs to inspect verifier output, then retry after confirming the review produced findings.",
            )
        if "repositoryfetcherror" in lowered or "permission denied (publickey)" in lowered:
            return (
                "Repository could not be fetched",
                "The daemon could not authenticate while cloning the repository.",
                "Configure the daemon's SSH key or switch CLONE_PROTOCOL to https.",
            )
        if "llmunavailableerror" in lowered:
            return (
                "Review could not contact the language model",
                "The configured LLM service was unavailable.",
                "Check the LLM service and its configured endpoint, then retry the review.",
            )
        return (
            "Review failed",
            "The daemon reported an error while processing the review.",
            "Open Logs for the full trace and resolve the reported dependency before retrying.",
        )
