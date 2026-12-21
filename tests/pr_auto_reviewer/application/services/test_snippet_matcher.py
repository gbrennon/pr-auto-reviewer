from pathlib import Path

from pr_auto_reviewer.application.services.snippet_matcher import SnippetMatcher


class TestSnippetMatcher:
    def test_matches_snippet_with_different_indentation_and_spacing(
        self, tmp_path: Path,
    ) -> None:
        source = tmp_path / "workflow.yml"
        source.write_text(
            "jobs:\n"
            "  release:\n"
            "    if: ${{ github.ref }}\n"
            "    runs-on: ubuntu-latest\n"
        )

        assert SnippetMatcher().matches(
            "release:\nif: ${{ github.ref }}\nruns-on: ubuntu-latest",
            source,
        )

    def test_matches_snippet_with_markdown_fences(self, tmp_path: Path) -> None:
        source = tmp_path / "workflow.yml"
        source.write_text("jobs:\n  release:\n    runs-on: ubuntu-latest\n")

        assert SnippetMatcher().matches(
            "```yaml\njobs:\n  release:\n    runs-on: ubuntu-latest\n```",
            source,
        )

    def test_matches_snippet_against_loaded_file_text(self) -> None:
        assert SnippetMatcher().matches_text(
            "release:\nruns-on: ubuntu-latest",
            "jobs:\n  release:\n    runs-on: ubuntu-latest\n",
        )
