"""Calculate normalized identities for review history entries."""

from ..entities.review_finding import ReviewFinding


class ReviewHistoryEntryIdentity:
    """Calculate normalized identities used when merging review entries."""

    def signature(self, item: ReviewFinding) -> tuple[str, str]:
        """Return the normalized path and content identity for *item*."""
        code = " ".join(item.current_code.split())
        path = str(item.file_path) if item.file_path else ""
        if code:
            return path, code
        return path, " ".join(item.description.split())
