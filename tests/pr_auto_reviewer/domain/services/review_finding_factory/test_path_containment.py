from ._helpers import FakeLogger, ReviewFindingFactory


class TestReviewFindingFactoryPathContainment:
    """Tests for repository containment during finding path resolution."""

    def test_rejects_parent_traversal_candidate(self, tmp_path) -> None:
        """A relative parent traversal must not resolve outside the repository."""
        repo = tmp_path / "repo"
        repo.mkdir()
        outside = tmp_path / "outside.py"
        outside.write_text("secret = True\n")

        resolved_path, normalized_path = ReviewFindingFactory._resolve_file_path(
            "../outside.py", repo, None,
        )

        assert resolved_path is None
        assert normalized_path == "../outside.py"

    def test_rejects_direct_symlink_to_outside(self, tmp_path) -> None:
        """A repository symlink pointing outside must not be read."""
        repo = tmp_path / "repo"
        repo.mkdir()
        outside = tmp_path / "outside.py"
        outside.write_text("secret = True\n")
        (repo / "linked.py").symlink_to(outside)

        resolved_path, normalized_path = ReviewFindingFactory._resolve_file_path(
            "linked.py", repo, ["linked.py"],
        )

        assert resolved_path is None
        assert normalized_path == "linked.py"

    def test_rejects_changed_file_symlink_when_grounding_evidence(
        self, tmp_path,
    ) -> None:
        """Changed-file evidence must not read through an outside symlink."""
        repo = tmp_path / "repo"
        repo.mkdir()
        outside_directory = tmp_path / "outside"
        outside_directory.mkdir()
        outside_file = outside_directory / "module.py"
        outside_file.write_text("def leaked_symbol():\n    return True\n")
        (repo / "src").symlink_to(outside_directory, target_is_directory=True)

        grounded = ReviewFindingFactory._ground_description(
            "The leaked_symbol implementation is unsafe.",
            repo,
            ["src/module.py"],
        )

        assert grounded is None

    def test_preserves_valid_in_root_and_cache_mappings(self, tmp_path) -> None:
        """Valid repository files and cache-prefixed citations still resolve."""
        repo = tmp_path / "repo"
        source_file = repo / "src" / "main.py"
        source_file.parent.mkdir(parents=True)
        source_file.write_text("x = 1\n")

        direct_path, direct_metadata = ReviewFindingFactory._resolve_file_path(
            "main.py", repo, ["src/main.py"],
        )
        cache_path, cache_metadata = ReviewFindingFactory._resolve_file_path(
            "/cache/clones/repo/src/main.py", repo, ["src/main.py"],
        )

        assert direct_path == source_file
        assert direct_metadata == "src/main.py"
        assert cache_path == source_file
        assert cache_metadata == "src/main.py"
        assert source_file.read_text() == "x = 1\n"

        items, skip_reasons = ReviewFindingFactory(logger=FakeLogger()).create(
            [
                {
                    "file": "src/main.py",
                    "description": "Use the named value",
                    "severity": "minor",
                    "category": "bug",
                    "line": "1",
                    "current_code": "x = 1",
                },
            ],
            repo,
            ["src/main.py"],
        )

        assert len(items) == 1
        assert skip_reasons == []
        assert items[0].file_path == "src/main.py"
