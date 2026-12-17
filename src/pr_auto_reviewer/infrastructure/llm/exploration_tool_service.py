"""ExplorationToolService — executes file read, search, list, and git operations against a cloned repo."""

from __future__ import annotations

import logging
import os
import re
import subprocess
import tempfile
from pathlib import Path
from typing import Any

from pr_auto_reviewer.domain.value_objects.tool_call import ToolCall
from pr_auto_reviewer.domain.value_objects.tool_result import ToolResult

logger = logging.getLogger(__name__)

_MAX_FILE_BYTES = 100 * 1024
_MAX_READ_PREVIEW_CHARS = 24 * 1024
_MAX_SNIPPET_OUTPUT_CHARS = 24 * 1024
_MAX_SEARCH_HITS = 50
_MAX_DIR_ENTRIES = 200
_SHELL_SYNTAX_PATTERN = re.compile(r"(?:[|;&<>`]|\$\(|[\r\n])")
_ARGUMENT_KEY_ALIASES = (
    "args",
    "arg",
    "path",
    "file_path",
    "file",
    "directory",
    "code",
)
_GIT_READONLY_SUBCOMMANDS = frozenset({
    "diff",
    "log",
    "show",
    "branch",
    "status",
    "blame",
    "rev-parse",
    "rev-list",
    "ls-tree",
    "cat-file",
    "for-each-ref",
    "ls-files",
})


class ExplorationToolService:
    """Executes tool calls from the LLM against the cloned repository.

    All operations are sandboxed to the repo root — path traversal is blocked.
    Results are JSON-serializable dicts suitable for injection into chat messages.
    """

    def __init__(
        self,
        repo_path: Path | str,
        changed_files: list[str] | None = None,
        base_sha: str = "",
    ) -> None:
        if not repo_path:
            raise ValueError("repo_path cannot be empty")
        resolved = Path(repo_path).resolve()
        if not resolved.is_dir():
            raise ValueError(f"repo_path is not a directory: {repo_path}")
        self._repo_root = resolved
        self._changed_files = changed_files or []
        self._base_sha = base_sha

    def _parse_read_args(self, args: str) -> tuple[str, int | None, int | None]:
        """Parse the read_file argument string.

        Returns: ``(path, start_line | None, end_line | None)``.
        """
        match = re.fullmatch(
            r"(?P<path>\S+?)(?:\s+|:)(?i:L)?(?P<start>\d+)"
            r"(?:-(?i:L)?(?P<end>\d+))?",
            args.strip(),
        )
        if match:
            path = match.group("path")
            start = int(match.group("start"))
            end_value = match.group("end")
            end = int(end_value) if end_value else None
            return path, start, end
        return args.strip(), None, None

    def execute(
        self,
        operation: str,
        args: str | list[str] | dict[str, Any],
    ) -> dict[str, Any]:
        """Dispatch an operation by name.

        Args:
        operations: read_file, search_codebase, list_directory, run_git, run_snippet, get_changed_files
            args: Operation-specific arguments string, list of tokens, or a dict with
                a single key mapping to the argument value.

        Returns:
            A dict with status and result/error fields.
        """
        if operation == "run_snippet" and isinstance(args, dict):
            snippet = args.get("snippet") or args.get("code")
            if isinstance(snippet, str) and snippet.strip():
                return self.run_snippet(snippet)
            return {
                "status": "error",
                "error": "run_snippet requires a non-empty snippet argument",
            }
        if isinstance(args, dict):
            args = next(iter(args.values()), "")
        if isinstance(args, list):
            if not all(isinstance(value, str) for value in args):
                return {
                    "status": "error",
                    "error": "Tool arguments must be a string or list of strings",
                }
            args = " ".join(args)
        if not isinstance(args, str):
            return {
                "status": "error",
                "error": "Tool arguments must be a string or list of strings",
            }
        if operation == "read_file":
            return self.read_file(args)
        if operation == "search_codebase":
            return self.search_codebase(args)
        if operation == "list_directory":
            return self.list_directory(args)
        if operation == "run_snippet":
            return self.run_snippet(args)
        if operation == "run_git":
            return self.run_git(args)
        if operation == "get_changed_files":
            return self.get_changed_files()
        return {"status": "error", "error": f"Unknown operation: {operation}"}


    def execute_tool(self, tool_call: ToolCall) -> ToolResult:
        """Execute a ``ToolCall`` and return a ``ToolResult``.

        Delegates to the existing ``execute()`` method, mapping the
        dict return value to a ``ToolResult``.
        """
        result = self.execute(
            tool_call.tool_name,
            self._extract_arguments(tool_call.arguments),
        )
        return ToolResult(
            status=result.get("status", "error"),
            data=result if result.get("status") == "ok" else None,
            error=result.get("error"),
        )

    @staticmethod
    def _extract_arguments(
        arguments: dict[str, Any],
    ) -> str | list[str]:
        """Return the normalized argument payload from common LLM shapes."""
        candidate = next(
            (
                value
                for key in _ARGUMENT_KEY_ALIASES
                if (value := arguments.get(key))
                and isinstance(value, (str, list))
                and (not isinstance(value, str) or value.strip())
            ),
            "",
        )
        if isinstance(candidate, list):
            return candidate
        path = candidate.strip() if isinstance(candidate, str) else ""
        if not path:
            strings = [
                value for value in arguments.values()
                if isinstance(value, str) and value.strip()
            ]
            path = strings[0] if len(strings) == 1 else ""
        line_range = arguments.get("line_range")
        if path and isinstance(line_range, (list, tuple)) and len(line_range) == 2:
            start, end = line_range
            if isinstance(start, int) and isinstance(end, int):
                return f"{path} L{start}-L{end}"
        return path

    @staticmethod
    def _read_content(
        content: str, start_line: int | None, end_line: int | None,
    ) -> tuple[str, bool, int, int, int]:
        """Return bounded content and its source-size metadata."""
        lines = content.splitlines()
        total_chars = len(content)
        total_lines = len(lines)
        if start_line is not None:
            end = min(end_line or total_lines, total_lines)
            if start_line < 1 or start_line > total_lines:
                raise ValueError(
                    f"Line {start_line} out of range (file has {total_lines} lines)"
                )
            selected = "\n".join(lines[start_line - 1 : end])
            return selected, False, total_chars, total_lines, len(selected.splitlines())
        if len(content) <= _MAX_READ_PREVIEW_CHARS:
            return content, False, total_chars, total_lines, total_lines
        preview = content[:_MAX_READ_PREVIEW_CHARS]
        preview = preview[:preview.rfind("\n")]
        returned_lines = len(preview.splitlines())
        bounded = (
            f"{preview}\n\n... (file truncated after {returned_lines} lines; "
            "Use read_file with a line range to inspect the remainder.)"
        )
        return bounded, True, total_chars, total_lines, returned_lines

    def read_file(self, args: str) -> dict[str, Any]:
        """Read a file (or line range) relative to the repo root.

        Args: ``<relative_path> [L1-L50]`` or ``<relative_path>:1-50`` —
        path is required, optional line range.
        """
        path_str, start_line, end_line = self._parse_read_args(args)
        resolved = self._resolve_safe(path_str)
        if resolved is None:
            return {"status": "error", "error": f"Path traversal blocked: {path_str}"}
        if not resolved.is_file():
            return {"status": "error", "error": f"File not found: {path_str}"}
        if resolved.stat().st_size > _MAX_FILE_BYTES:
            return {
                "status": "error",
                "error": f"File exceeds {_MAX_FILE_BYTES} byte limit",
            }
        try:
            raw_content = resolved.read_text(encoding="utf-8")
            content, truncated, total_chars, total_lines, returned_lines = (
                self._read_content(raw_content, start_line, end_line)
            )
        except UnicodeDecodeError:
            return {"status": "error", "error": "Binary file — cannot read as text"}
        except ValueError as error:
            return {"status": "error", "error": str(error)}
        return {
            "status": "ok",
            "path": path_str,
            "content": content,
            "truncated": truncated,
            "total_chars": total_chars,
            "total_lines": total_lines,
            "returned_lines": returned_lines,
        }

    def search_codebase(self, args: str) -> dict[str, Any]:
        """Search for a pattern in the repo using ``grep -rn``.

        Args: ``<pattern>`` — regex or literal text to search for.
        """
        pattern = args.strip()
        if not pattern:
            return {"status": "error", "error": "Empty search pattern"}
        try:
            result = subprocess.run(
                ["grep", "-Ern", "-e", pattern, "."],
                capture_output=True,
                text=True,
                cwd=str(self._repo_root),
                timeout=15,
                check=False,
            )
        except subprocess.TimeoutExpired:
            return {"status": "error", "error": "Search timed out"}
        lines = result.stdout.splitlines()
        if len(lines) > _MAX_SEARCH_HITS:
            lines = lines[:_MAX_SEARCH_HITS]
            truncated = True
        else:
            truncated = False
        hits = []
        for line in lines:
            parts = line.split(":", 2)
            if len(parts) == 3:
                hits.append({
                    "file": parts[0],
                    "line": int(parts[1]),
                    "text": parts[2],
                })
        return {
            "status": "ok",
            "pattern": pattern,
            "hits": hits,
            "truncated": truncated,
        }

    def list_directory(self, args: str) -> dict[str, Any]:
        """List entries in a directory relative to the repo root.

        Args: ``<relative_path>`` — directory to list (use ``.`` for root).
        """
        path_str = args.strip() or "."
        resolved = self._resolve_safe(path_str)
        if resolved is None:
            return {"status": "error", "error": f"Path traversal blocked: {path_str}"}
        if not resolved.is_dir():
            return {"status": "error", "error": f"Not a directory: {path_str}"}
        entries = []
        try:
            for entry in sorted(resolved.iterdir()):
                if len(entries) >= _MAX_DIR_ENTRIES:
                    break
                entry_type = "dir" if entry.is_dir() else "file"
                entries.append({
                    "name": entry.name,
                    "type": entry_type,
                })
        except PermissionError:
            return {"status": "error", "error": f"Permission denied: {path_str}"}
        return {
            "status": "ok",
            "path": path_str,
            "entries": entries,
            "truncated": len(entries) >= _MAX_DIR_ENTRIES,
        }

    def run_git(self, args: str) -> dict[str, Any]:
        """Execute a read-only git subcommand against the repo.

        Args: ``<subcommand> [args...]`` — subcommand must be in the whitelist.

        When a base SHA is configured and the subcommand is a
        range-sensitive read (``diff``/``log``), a bare invocation with no
        explicit commit range or ref is scoped to ``<base>..HEAD`` so it
        reflects the PR's changes instead of the (clean) checked-out
        working tree.
        """
        if _SHELL_SYNTAX_PATTERN.search(args):
            return {
                "status": "error",
                "error": (
                    "Shell operators are not supported in run_git; use a "
                    "direct read-only git command or read_file instead"
                ),
            }
        tokens = args.strip().split()
        if not tokens:
            return {"status": "error", "error": "Empty git args"}
        subcommand = tokens[0]
        if subcommand not in _GIT_READONLY_SUBCOMMANDS:
            return {
                "status": "error",
                "error": f"Git subcommand '{subcommand}' is not allowed. "
                f"Allowed: {', '.join(sorted(_GIT_READONLY_SUBCOMMANDS))}",
            }
        command_args = list(tokens[1:])
        if (
            self._base_sha
            and subcommand in ("diff", "log")
            and self._is_bare_range_call(command_args)
        ):
            command_args = [f"{self._base_sha}..HEAD", *command_args]
        try:
            result = subprocess.run(
                ["git", subcommand, *command_args],
                capture_output=True,
                text=True,
                cwd=str(self._repo_root),
                timeout=30,
                check=False,
            )
        except subprocess.TimeoutExpired:
            return {"status": "error", "error": "Git command timed out"}
        if result.returncode != 0:
            return {
                "status": "error",
                "error": result.stderr.strip() or f"git {subcommand} failed",
            }
        return {
            "status": "ok",
            "subcommand": subcommand,
            "output": result.stdout,
        }

    def _is_bare_range_call(self, args: list[str]) -> bool:
        """Whether *args* carry no explicit commit range or ref to anchor a diff.

        Returns: ``True`` when the invocation only carries flags and path
            arguments — nothing that already pins the PR range.
        """
        ref_markers = ("..", "HEAD", "origin/", "main", "master")
        return not any(
            marker in arg for arg in args for marker in ref_markers
        )

    def get_changed_files(self) -> dict[str, Any]:
        """Return the list of files modified in the PR under review.

        Returns:
            A dict with status ``ok`` and a ``files`` list of
            repo-relative paths, or ``files`` may be empty.
        """
        return {"status": "ok", "files": list(self._changed_files)}

    @staticmethod
    def _bounded_snippet_output(
        output: str,
        stream_name: str,
    ) -> tuple[str, bool]:
        """Bound snippet output while preserving an explicit truncation marker."""
        if len(output) <= _MAX_SNIPPET_OUTPUT_CHARS:
            return output, False
        preview = output[:_MAX_SNIPPET_OUTPUT_CHARS]
        last_newline = preview.rfind("\n")
        if last_newline >= 0:
            preview = preview[:last_newline]
        message = (
            f"{preview}\n\n... ({stream_name} truncated after "
            + f"{len(preview)} chars; total {len(output)} chars.)"
        )
        return message, True

    def run_snippet(self, args: str) -> dict[str, Any]:
        """Execute a Python code snippet against the repo root.

        Writes the snippet to a temp ``.py`` file inside
        ``.pr-auto-reviewer-tmp/`` and runs it with ``python3`` from the
        repo root (so relative imports resolve).  The temp file is
        removed as soon as execution finishes.

        Args:
            args: Raw Python source code to execute.

        Returns:
            A dict with ``status`` (``ok``, ``timeout``, or ``error``),
            ``stdout``, ``stderr``, and ``exit_code`` on success;
            ``error`` on failure.
        """
        tmp_dir = self._repo_root / ".pr-auto-reviewer-tmp"
        tmp_dir.mkdir(exist_ok=True)
        try:
            with tempfile.NamedTemporaryFile(
                suffix=".py", dir=tmp_dir, delete=False, mode="w"
            ) as f:
                f.write(args)
                tmp_path = f.name
        except OSError as exc:
            return {"status": "error", "error": str(exc)}

        try:
            result = subprocess.run(
                ["python3", tmp_path],
                capture_output=True,
                text=True,
                timeout=15,
                cwd=self._repo_root,
                env={
                    **os.environ,
                    "PYTHONPATH": str(self._repo_root),
                },
                check=False,
            )
        except subprocess.TimeoutExpired:
            return {
                "status": "timeout",
                "error": "Snippet execution timed out after 15 seconds",
            }
        except OSError as exc:
            return {"status": "error", "error": str(exc)}
        except UnicodeDecodeError as exc:
            return {"status": "error", "error": str(exc)}
        finally:
            Path(tmp_path).unlink(missing_ok=True)

        logger.debug(
            "action=run_snippet exit_code=%d", result.returncode
        )
        stdout, stdout_truncated = self._bounded_snippet_output(
            result.stdout,
            "stdout",
        )
        stderr, stderr_truncated = self._bounded_snippet_output(
            result.stderr,
            "stderr",
        )
        return {
            "status": "ok",
            "stdout": stdout,
            "stderr": stderr,
            "stdout_truncated": stdout_truncated,
            "stderr_truncated": stderr_truncated,
            "stdout_total_chars": len(result.stdout),
            "stderr_total_chars": len(result.stderr),
            "exit_code": result.returncode,
        }

    def _resolve_safe(self, relative_path: str) -> Path | None:
        """Resolve a path against the repo root, blocking escapes.

        Accepts both relative paths (``src/foo.py``) and absolute paths
        that sit inside the repo root (common when the LLM echoes the
        repo path it was given).

        Returns ``None`` if the path escapes the repo root.
        """
        stripped = relative_path.strip()
        if os.path.isabs(stripped):
            candidate = Path(stripped).resolve()
        else:
            candidate = (self._repo_root / stripped.lstrip("/")).resolve()
        try:
            candidate.relative_to(self._repo_root)
        except ValueError:
            return None
        return candidate
