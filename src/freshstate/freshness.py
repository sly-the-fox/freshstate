"""Git-based document freshness detection."""

from __future__ import annotations

import subprocess
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path, PurePosixPath

from freshstate.config import FreshstateConfig


@dataclass(frozen=True)
class FreshnessResult:
    """Result of checking a single file's freshness."""

    file_path: str
    last_modified: datetime | None
    age: timedelta | None
    max_age: timedelta
    is_stale: bool
    severity: str
    exists: bool = True
    tracked: bool = True

    @property
    def age_days(self) -> float | None:
        """Age in fractional days, or None if unknown."""
        if self.age is None:
            return None
        return self.age.total_seconds() / 86400

    @property
    def max_age_days(self) -> float:
        """Max age in fractional days."""
        return self.max_age.total_seconds() / 86400


def _get_last_modified(file_path: str, repo_path: Path) -> datetime | None:
    """Get the last modification timestamp of a file from git history.

    Returns None if the file has no git history (untracked or new).
    """
    try:
        result = subprocess.run(
            ["git", "log", "-1", "--format=%ct", "--", file_path],
            capture_output=True,
            text=True,
            cwd=str(repo_path),
            check=False,
        )
        output = result.stdout.strip()
        if not output:
            return None
        timestamp = int(output)
        return datetime.fromtimestamp(timestamp, tz=timezone.utc)
    except (subprocess.SubprocessError, ValueError):
        return None


def _resolve_glob(pattern: str, repo_path: Path) -> list[str]:
    """Resolve a glob pattern to matching file paths relative to repo root."""
    matches: list[str] = []
    for path in repo_path.rglob("*"):
        if path.is_file() and not path.is_symlink():
            rel = str(path.relative_to(repo_path))
            if PurePosixPath(rel).match(pattern):
                matches.append(rel)
    return sorted(matches)


def _is_glob(pattern: str) -> bool:
    """Check if a pattern contains glob characters."""
    return any(c in pattern for c in ("*", "?", "["))


def check_freshness(
    config: FreshstateConfig,
    repo_path: str | Path,
    now: datetime | None = None,
) -> list[FreshnessResult]:
    """Check freshness of all files specified in the config.

    Args:
        config: Parsed freshstate configuration.
        repo_path: Path to the git repository root.
        now: Override for current time (useful for testing).

    Returns:
        List of FreshnessResult for each file checked.
    """
    repo_path = Path(repo_path)
    if now is None:
        now = datetime.now(tz=timezone.utc)

    results: list[FreshnessResult] = []

    for rule in config.file_rules:
        if _is_glob(rule.path):
            file_paths = _resolve_glob(rule.path, repo_path)
        else:
            file_paths = [rule.path]

        for file_path in file_paths:
            full_path = repo_path / file_path

            if not full_path.exists():
                results.append(
                    FreshnessResult(
                        file_path=file_path,
                        last_modified=None,
                        age=None,
                        max_age=rule.max_age,
                        is_stale=True,
                        severity=rule.severity,
                        exists=False,
                    )
                )
                continue

            last_modified = _get_last_modified(file_path, repo_path)

            if last_modified is None:
                results.append(
                    FreshnessResult(
                        file_path=file_path,
                        last_modified=None,
                        age=None,
                        max_age=rule.max_age,
                        is_stale=False,
                        severity=rule.severity,
                        tracked=False,
                    )
                )
                continue

            age = now - last_modified
            is_stale = age > rule.max_age

            results.append(
                FreshnessResult(
                    file_path=file_path,
                    last_modified=last_modified,
                    age=age,
                    max_age=rule.max_age,
                    is_stale=is_stale,
                    severity=rule.severity,
                )
            )

    return results
