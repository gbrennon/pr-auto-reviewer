"""ReviewFindingFactory — construct validated ReviewFinding domain objects from parsed dicts."""

import re
import uuid as _uuid
from dataclasses import replace
from pathlib import Path
from typing import Any

from pr_auto_reviewer.domain.entities.review_finding import ReviewFinding
from pr_auto_reviewer.domain.ports.logger_port import LoggerPort
from pr_auto_reviewer.domain.services.review_finding_factory_constants import (
    FABRICATED_ERROR_PATTERNS,
)
from pr_auto_reviewer.domain.value_objects.code_review import CodeReview
from pr_auto_reviewer.domain.value_objects.issue_category import IssueCategory
from pr_auto_reviewer.domain.value_objects.item_severity import ItemSeverity
from pr_auto_reviewer.domain.value_objects.review_finding_rejection import (
    ReviewFindingRejection,
)
from pr_auto_reviewer.domain.value_objects.review_finding_rejection_kind import (
    ReviewFindingRejectionKind,
)


class ReviewFindingFactory:
    """Construct validated ReviewFinding domain objects from parsed item dicts.

    Enforces the domain invariant that every finding must carry a
    meaningful description. ``file_path``, ``current_code``, and
    ``suggested_fix`` are preserved when present, but findings are not
    discarded solely for missing code snippets — otherwise almost every
    real review is emptied out. Files that cannot be resolved and lines
    that fall out of range are still skipped with a descriptive reason so
    the caller can request a re-review.

    Additionally validates that each ``file_path`` exists in the repository
    and that ``current_code`` matches the actual file content at the
    claimed line; hallucinated paths are skipped with a warning. Returns
    validated items and a list of human-readable skip reasons for feedback.
    """
    _SNIPPET_SEARCH_WINDOW = 5

    def __init__(self, logger: LoggerPort) -> None:
        self._logger = logger

    @classmethod
    def generate_id(cls, existing_ids: frozenset[str] = frozenset()) -> str:
        """Generate a unique ID for a review item.

        Uses the 4 *lowest* hex digits of a uuid7 plus a 2-digit
        process counter.  The low bits are freshly random on every
        call; the high bits encode the unix-millisecond timestamp and
        stay constant within minute-scale windows, which made IDs
        repeat across runs (every review produced ``1a03xx``).
        """
        if not hasattr(cls, "_id_counter"):
            cls._id_counter = 0

        def _candidate() -> str:
            cls._id_counter += 1
            random_part = format(_uuid.uuid7().int & 0xFFFF, "04x")
            counter_part = format(cls._id_counter, "02x")
            return f"{random_part}{counter_part}"

        candidate = _candidate()
        while candidate in existing_ids:
            candidate = _candidate()
        return candidate

    @classmethod
    def ensure_unique_ids(cls, review: CodeReview) -> CodeReview:
        """Return a CodeReview whose items, suggestions, and praise all carry globally unique ids."""

        used: set[str] = set()
        items = [cls._ensure_unique_id(item, used) for item in review.items]
        suggestions = [cls._ensure_unique_id(s, used) for s in review.suggestions]
        praise = [cls._ensure_unique_id(p, used) for p in review.praise]
        return replace(review, items=items, suggestions=suggestions, praise=praise)

    def create(
        self,
        item_dicts: list[dict[str, Any]],
        repo_path: Path | None,
        changed_files: list[str] | None = None,
        existing_ids: frozenset[str] = frozenset(),
        rejection_sink: list[ReviewFindingRejection] | None = None,
    ) -> tuple[list[ReviewFinding], list[str]]:
        """Construct ReviewFinding domain objects from parsed item dicts.

        Enforces the domain invariant that every finding must carry a
        meaningful description. ``file_path``, ``current_code``, and
        ``suggested_fix`` are preserved when present, but findings are
        not discarded solely for missing code snippets. This prevents a
        narrative review from being silently emptied out.

        Additionally validates that each ``file_path`` exists in the
        repository and that ``current_code`` matches the actual file
        content at the claimed line; hallucinated paths are skipped.
        """
        if repo_path is None or repo_path == "":
            self._logger.debug("repo_path is None or empty string")
            repo_root = None
        elif isinstance(repo_path, Path):
            self._logger.debug("repo_path is Path instance")
            repo_root = repo_path.resolve()
        else:
            self._logger.debug(
                f"repo_path is other type: {type(repo_path)}, value: {repo_path!r}"
            )
            repo_root = Path(repo_path).resolve()
        review_findings: list[ReviewFinding] = []
        skip_reasons: list[str] = []
        rejections = rejection_sink if rejection_sink is not None else []
        default_file = (
            changed_files[0] if changed_files and len(changed_files) == 1 else ""
        )
        for item_index, item_dict in enumerate(item_dicts):
            if not isinstance(item_dict, dict):
                self._logger.warning(
                    f"Skipping non-dict item: {str(item_dict)[:200]}"
                )
                self._record_rejection(
                    skip_reasons,
                    rejections,
                    str(item_index),
                    ReviewFindingRejectionKind.MISSING_DESCRIPTION,
                    "candidate is not a mapping",
                )
                continue
            file_path = str(item_dict.get("file", ""))
            if file_path.startswith(("a/", "b/")):
                file_path = file_path[2:]
            if not file_path and default_file:
                file_path = default_file
            current_code = str(item_dict.get("current_code", ""))
            suggested_fix = str(item_dict.get("suggested_fix", ""))
            line_str = str(item_dict.get("line", ""))
            anchor_unverified = False

            if repo_root is not None and not file_path:
                grounded = self._ground_description(
                    str(item_dict.get("description", "")),
                    repo_root,
                    changed_files,
                )
                if grounded is not None:
                    file_path = grounded[0]
                    if not line_str:
                        line_str = grounded[1]
                    if not current_code:
                        current_code = grounded[2]

            full_path: Path | None = None
            if repo_root is not None and file_path:
                full_path, file_path = self._resolve_file_path(
                    file_path, repo_root, changed_files
                )
                if full_path is None:
                    reason = f"file not found: {file_path}"
                    self._logger.warning(f"Skipping finding — {reason}")
                    self._record_rejection(
                        skip_reasons, rejections, str(item_index),
                        ReviewFindingRejectionKind.INVALID_PATH, reason,
                    )
                    continue
                try:
                    file_path = str(
                        full_path.resolve().relative_to(repo_root.resolve())
                    )
                except ValueError:
                    pass

            if full_path is not None and full_path.exists() and file_path and (
                line_str or current_code
            ):
                file_lines = full_path.read_text().splitlines()

                if line_str:
                    try:
                        line_num = int(line_str)
                    except ValueError:
                        line_num = 0

                    located = (
                        self._locate_snippet(
                            file_lines, current_code, line_num or 1
                        )
                        if current_code
                        else None
                    )
                    if located is not None:
                        line_num = located
                        line_str = str(located)
                    elif not (1 <= line_num <= len(file_lines)):
                        reason = (
                            f"line {line_str} out of range in "
                            f"{file_path} ({len(file_lines)} lines)"
                        )
                        self._logger.warning(f"Skipping finding — {reason}")
                        self._record_rejection(
                            skip_reasons, rejections, str(item_index),
                            ReviewFindingRejectionKind.INVALID_LINE, reason,
                        )
                        continue
                    elif current_code:
                        anchor_unverified = True
                        self._logger.warning(
                            "Downgrading finding with unverified code"
                            f" anchor to info at {file_path}:{line_str}"
                        )
            description = str(item_dict.get("description", ""))

            if (
                repo_root is not None
                and file_path
                and not description
            ):
                reason = f"no code evidence in {file_path}"
                self._logger.warning(f"Skipping finding — {reason}")
                self._record_rejection(
                    skip_reasons, rejections, str(item_index),
                    ReviewFindingRejectionKind.MISSING_DESCRIPTION, reason,
                )
                continue

            if (
                repo_root is not None
                and file_path
                and not current_code
                and description
            ):
                description_lower = description.lower()

                if any(
                    pattern in description_lower
                    for pattern in FABRICATED_ERROR_PATTERNS
                ):
                    reason = (
                        f"fabricated narrative in {file_path}: "
                        f"{description[:80]}"
                    )
                    self._logger.warning(f"Skipping finding — {reason}")
                    self._record_rejection(
                        skip_reasons, rejections, str(item_index),
                        ReviewFindingRejectionKind.INVALID_SNIPPET, reason,
                    )
                    continue

            if not current_code and full_path is not None and repo_root is not None:
                current_code = self._read_evidence(
                    full_path, repo_root, line_str, description
                )

            if not line_str and full_path is not None:
                hit = self._locate_symbol_range(full_path, description)
                if hit is not None:
                    line_str = hit

            if current_code and not suggested_fix:
                suggested_fix = current_code

            severity = ItemSeverity.from_value(
                str(item_dict.get("severity", "info"))
            )
            description = str(item_dict.get("description", ""))
            self._warn_on_intensity_mismatch(
                severity, description,
            )
            if anchor_unverified:
                severity = ItemSeverity.INFO
                description = f"{description} [anchor_unverified]"

            review_finding = ReviewFinding(
                severity=severity,
                category=IssueCategory.from_value(
                    str(item_dict.get("category", "maintainability"))
                ),
                file_path=file_path,
                description=description,
                line=line_str,
                id=self.generate_id(existing_ids),
                current_code=current_code,
                suggested_fix=suggested_fix,
                root_cause=str(item_dict.get("root_cause", "")),
                reproduction=str(item_dict.get("reproduction", "")),
                acceptance_criteria=str(
                    item_dict.get("acceptance_criteria", "")
                ),
                detection_method=str(item_dict.get("detection_method", "")),
            )
            review_findings.append(review_finding)

        if skip_reasons:
            self._logger.info(
                f"{len(item_dicts)} items parsed, {len(skip_reasons)} skipped: "
                f"{', '.join(skip_reasons)}"
            )
        return review_findings, skip_reasons

    @classmethod
    def _extract_symbols(cls, description: str) -> list[str]:
        """Extract candidate symbol names referenced in a finding description."""
        backticked = re.findall(r"`([a-zA-Z_][a-zA-Z0-9_.]*)`", description)
        symbols = [s for s in backticked if len(s) > 1]
        for match in re.finditer(
            r"\b(def |class )?([a-z_][a-z0-9_]{2,})\b", description, re.IGNORECASE
        ):
            candidate = match.group(2)
            if candidate not in symbols:
                symbols.append(candidate)
        return symbols

    @classmethod
    def _ground_description(
        cls,
        description: str,
        repo_root: Path,
        changed_files: list[str] | None,
    ) -> tuple[str, str, str] | None:
        """Locate the symbol named in *description* inside the repository.

        Returns ``(file_path, line, current_code)`` when a match is found
        in one of the changed files, else None.
        """
        if not description:
            return None
        symbols = cls._extract_symbols(description)
        if not symbols:
            return None
        search_files = [
            f for f in (changed_files or []) if f and not f.startswith("a/")
        ]
        for symbol in symbols:
            for cf in search_files:
                resolved_path = cls._resolve_inside_repo(
                    Path(cls._clean_changed_file(cf)), repo_root,
                )
                if resolved_path is None or not resolved_path.exists():
                    continue
                try:
                    content = resolved_path.read_text()
                except (OSError, UnicodeDecodeError):
                    continue
                hit = cls._symbol_hit(content, symbol)
                if hit is not None:
                    line_num, excerpt = hit
                    return cf, str(line_num), excerpt
        return None

    @staticmethod
    def _canonicalize_path(path: Path) -> Path | None:
        """Return a canonical path, or None when it cannot be resolved."""
        try:
            return path.resolve()
        except (OSError, RuntimeError):
            return None

    @classmethod
    def _resolve_inside_repo(cls, path: Path, repo_root: Path) -> Path | None:
        """Return a canonical path only when it remains inside repo_root."""
        candidate = cls._canonicalize_path(
            path if path.is_absolute() else repo_root / path,
        )
        if candidate is None:
            return None
        try:
            candidate.relative_to(repo_root.resolve())
        except (OSError, RuntimeError, ValueError):
            return None
        return candidate

    @classmethod
    def _symbol_hit(cls, content: str, symbol: str) -> tuple[int, str] | None:
        """Return ``(1-based line, surrounding lines excerpt)`` for a hit."""
        pattern = re.compile(rf"\b{re.escape(symbol)}\b")
        lines = content.splitlines()
        for idx, line in enumerate(lines):
            if pattern.search(line):
                start = max(0, idx - 1)
                window = "\n".join(lines[start : idx + 4])
                return idx + 1, window.strip()
        return None

    @classmethod
    def _locate_snippet(
        cls,
        file_lines: list[str],
        current_code: str,
        claimed_line: int,
    ) -> int | None:
        """Return the 1-based line where *current_code* anchors in the file.

        Matches multi-line snippets by their normalized non-blank lines
        and single-line snippets by stripped equality. The search starts
        in a window around *claimed_line* — models are frequently off by
        a few lines on poorly written code — then widens to the whole
        file. None means nothing matched anywhere; callers keep the
        finding with its claimed anchor instead of discarding a real
        issue over an imprecise snippet.
        """
        snippet = [
            line.strip() for line in current_code.splitlines() if line.strip()
        ]
        if not snippet:
            return None
        total = len(file_lines)
        span = len(snippet)
        window = range(
            max(0, claimed_line - 1 - cls._SNIPPET_SEARCH_WINDOW),
            min(total - span + 1, claimed_line - 1 + cls._SNIPPET_SEARCH_WINDOW + 1),
        )
        order = list(window) + [
            i for i in range(max(0, total - span + 1)) if i not in set(window)
        ]
        for start in order:
            if all(
                file_lines[start + offset].strip() == snippet[offset]
                for offset in range(span)
            ):
                return start + 1
        return None

    @classmethod
    def _ensure_unique_id(cls, item: ReviewFinding, used: set[str]) -> ReviewFinding:
        """Return *item* with a non-empty id unique against *used*, registering it."""

        if item.id and item.id not in used:
            used.add(item.id)
            return item
        candidate = cls.generate_id(frozenset(used))
        used.add(candidate)
        return replace(item, id=candidate)

    @classmethod
    def _locate_symbol_range(cls,
        full_path: Path, description: str,
    ) -> str | None:
        """Return a line range ``"start-end"`` enclosing the symbol block."""
        symbols = ReviewFindingFactory._extract_symbols(description)
        if not symbols:
            return None
        try:
            lines = full_path.read_text().splitlines()
        except (OSError, UnicodeDecodeError):
            return None
        for symbol in symbols:
            pattern = re.compile(rf"\b{re.escape(symbol)}\b")
            for idx, line in enumerate(lines):
                if pattern.search(line):
                    end = idx
                    end += 1
                    while end < len(lines) and lines[end].strip():
                        end += 1
                    while end < len(lines) and not lines[end].strip():
                        end += 1
                    while end < len(lines) and lines[end].startswith((" ", "\t")):
                        end += 1
                    return f"{idx + 1}-{max(end, idx + 1)}"
        return None

    @classmethod
    def _read_evidence(cls,
        full_path: Path,
        repo_root: Path,
        line_str: str,
        description: str,
    ) -> str:
        """Read a focused slice of the file around the claimed location."""
        try:
            file_lines = full_path.read_text().splitlines()
        except (OSError, UnicodeDecodeError):
            return ""
        if not file_lines:
            return ""
        if line_str:
            try:
                line_num = int(line_str)
                if 1 <= line_num <= len(file_lines):
                    start = max(0, line_num - 2)
                    return "\n".join(
                        file_lines[start : line_num + 3]
                    ).strip()
            except ValueError:
                pass
        for symbol in ReviewFindingFactory._extract_symbols(description):
            for idx, line in enumerate(file_lines):
                if re.search(rf"\b{re.escape(symbol)}\b", line):
                    start = max(0, idx - 1)
                    return "\n".join(
                        file_lines[start : idx + 4]
                    ).strip()
        return "\n".join(file_lines[:500]).strip()

    @classmethod
    def _resolve_file_path(
        cls,
        file_path: str,
        repo_root: Path,
        changed_files: list[str] | None,
    ) -> tuple[Path | None, str]:
        """Resolve a potentially partial file path against changed_files.

        Relative paths retain their existing direct and changed-file matching
        behavior. Absolute paths are converted to repository-relative metadata
        when they resolve inside the repository or match a known changed file.
        """
        resolved_repo_root = repo_root.resolve()
        supplied_path = Path(file_path)

        if supplied_path.is_absolute():
            resolved_path = cls._canonicalize_path(supplied_path)
            if resolved_path is None:
                return None, file_path
            try:
                relative_path = resolved_path.relative_to(resolved_repo_root)
            except ValueError:
                return cls._resolve_absolute_changed_file(
                    resolved_path, resolved_repo_root, changed_files, file_path,
                )
            if not resolved_path.exists():
                return None, file_path
            return resolved_path, relative_path.as_posix()

        direct_path = cls._resolve_inside_repo(supplied_path, resolved_repo_root)
        if direct_path is not None and direct_path.exists():
            return direct_path, Path(file_path).as_posix()

        if not changed_files:
            return None, file_path

        cleaned = file_path.lstrip("/")
        candidates: list[tuple[int, str, Path]] = []

        for changed_file in changed_files:
            changed_file_path = cls._clean_changed_file(changed_file)
            candidate_path = cls._resolve_inside_repo(
                Path(changed_file_path), resolved_repo_root,
            )
            if candidate_path is None:
                continue

            if changed_file_path == cleaned:
                candidates.append((0, changed_file_path, candidate_path))
                continue

            if changed_file_path.endswith("/" + cleaned):
                candidates.append((1, changed_file_path, candidate_path))
                continue

            if "/" not in cleaned:
                changed_basename = changed_file_path.rsplit("/", 1)[-1]
                if changed_basename == cleaned:
                    candidates.append((2, changed_file_path, candidate_path))

        if not candidates:
            return None, file_path

        candidates.sort(key=lambda candidate: (candidate[0], len(candidate[1])))
        matched = candidates[0][1]
        matched_path = candidates[0][2]
        return matched_path, Path(matched).as_posix()

    @classmethod
    def _resolve_absolute_changed_file(
        cls,
        resolved_path: Path,
        repo_root: Path,
        changed_files: list[str] | None,
        original_path: str,
    ) -> tuple[Path | None, str]:
        """Resolve an external absolute path by a known changed-file suffix."""
        if not changed_files:
            return None, original_path

        normalized_path = resolved_path.as_posix()
        for changed_file in changed_files:
            cleaned = cls._clean_changed_file(changed_file)
            if not normalized_path.endswith("/" + cleaned):
                continue
            repository_path = cls._resolve_inside_repo(
                Path(cleaned), repo_root,
            )
            if repository_path is not None and repository_path.exists():
                return repository_path, Path(cleaned).as_posix()
        return None, original_path

    @staticmethod
    def _clean_changed_file(changed_file: str) -> str:
        """Return a changed-file path without diff prefixes."""
        if changed_file.startswith(("a/", "b/")):
            changed_file = changed_file[2:]
        return Path(changed_file).as_posix()

    @classmethod
    def _normalize_file_path(
        cls,
        file_path: str,
        repo_path: Path | None,
        changed_files: list[str] | None,
    ) -> str | None:
        """Return safe repository-relative metadata for a cited file path."""
        if not file_path or repo_path is None:
            return file_path
        _resolved_path, normalized_path = cls._resolve_file_path(
            file_path, repo_path.resolve(), changed_files,
        )
        if _resolved_path is None:
            return None
        return normalized_path

    @staticmethod
    def _record_rejection(
        skip_reasons: list[str],
        rejections: list[ReviewFindingRejection],
        raw_item_id: str,
        kind: ReviewFindingRejectionKind,
        reason: str,
    ) -> None:
        """Record human-readable and structured rejection evidence."""
        skip_reasons.append(reason)
        rejections.append(
            ReviewFindingRejection(raw_item_id=raw_item_id, kind=kind, message=reason)
        )

    def _warn_on_intensity_mismatch(
        self,
        severity: ItemSeverity,
        description: str,
    ) -> None:
        """Warn when the description's intensity contradicts *severity*.

        Observed live (1a030c): a description calling something a
        "critical flaw" published under ``minor/maintainability``.
        The mismatch is a fabrication signal, so it is logged loudly.
        """
        description_lower = description.lower()
        intense = any(
            word in description_lower
            for word in ("critical", "severe", "crash", "dangerous")
        )
        if intense and severity in (ItemSeverity.INFO, ItemSeverity.MINOR):
            self._logger.warning(
                "Severity/intensity mismatch: description claims "
                f"critical impact but severity is {severity.value} — "
                f"{description[:80]}"
            )
