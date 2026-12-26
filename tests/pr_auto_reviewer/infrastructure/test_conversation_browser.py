from pathlib import Path

from pr_auto_reviewer.infrastructure.conversation_browser import FileConversationBrowser
from pr_auto_reviewer.presentation.tui.conversation_browser_port import (
    ConversationReview,
)


def test_browse_reviews_sessions_and_files_in_reading_order(tmp_path: Path) -> None:
    review = tmp_path / "owner_repo_42"
    session = review / "20260101_010101"
    session.mkdir(parents=True)
    (session / "02-verifier.md").write_text("verifier", encoding="utf-8")
    (session / "01-reviewer.md").write_text("reviewer", encoding="utf-8")

    browser = FileConversationBrowser(tmp_path)

    reviews = browser.reviews()
    assert [item.identifier for item in reviews] == ["owner_repo_42"]
    assert browser.sessions(reviews[0]) == ("20260101_010101",)
    assert [item.name for item in browser.files(reviews[0], reviews[0].identifier.replace("owner_repo_42", "20260101_010101"))] == [
        "01-reviewer.md",
        "02-verifier.md",
    ]


def test_sessions_returns_empty_when_review_directory_was_removed(tmp_path: Path) -> None:
    review_path = tmp_path / "owner_repo_42"
    review_path.mkdir()
    review = FileConversationBrowser(tmp_path).reviews()[0]
    review_path.rmdir()

    assert FileConversationBrowser(tmp_path).sessions(review) == ()


def test_latest_live_file_follows_latest_session_and_phase_file(tmp_path: Path) -> None:
    review = tmp_path / "owner_repo_42"
    old = review / "20260101_010101"
    latest = review / "20260102_010101"
    old.mkdir(parents=True)
    latest.mkdir(parents=True)
    (old / "99-old.md").write_text("old", encoding="utf-8")
    latest_file = latest / "02-verifier.md"
    latest_file.write_text("live", encoding="utf-8")

    browser = FileConversationBrowser(tmp_path)

    live = browser.latest_live_file(
        ConversationReview("owner_repo_42", review)
    )
    assert live is not None
    assert live.path == latest_file
    assert browser.read(live.path) == "live"
