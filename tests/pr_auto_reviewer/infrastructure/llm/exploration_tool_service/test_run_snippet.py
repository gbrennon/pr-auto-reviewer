from ._helpers import *


class TestRunSnippet:
    """Exercises run_snippet code execution."""

    def test_executes_python_and_returns_output(self, repo) -> None:
        (repo / "hello.py").write_text("print(42)")
        service = _service(repo)

        result = service.run_snippet("import hello")

        assert result["status"] == "ok"
        assert "42" in result["stdout"]
        assert result["exit_code"] == 0

    def test_reports_syntax_error(self, repo) -> None:
        service = _service(repo)

        result = service.run_snippet("def broken(")

        assert result["status"] == "ok"
        assert result["exit_code"] != 0
        assert "SyntaxError" in result["stderr"]

    def test_bounds_large_stdout_with_truncation_metadata(self, repo) -> None:
        service = _service(repo)

        result = service.run_snippet("print('x' * 30000)")

        assert result["status"] == "ok"
        assert result["stdout_truncated"] is True
        assert result["stdout_total_chars"] == 30001
        assert len(result["stdout"]) < result["stdout_total_chars"]
        assert "truncated" in result["stdout"]

    def test_preserves_single_line_output_before_truncation_marker(self, repo) -> None:
        service = _service(repo)

        result = service.run_snippet("print('y' * 30000, end='')")

        assert result["status"] == "ok"
        assert result["stdout_total_chars"] == 30000
        assert result["stdout"].startswith("y" * (24 * 1024))
        assert "truncated" in result["stdout"]
