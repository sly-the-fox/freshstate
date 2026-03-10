"""Cross-reference rule engine for enforcing file consistency."""

from __future__ import annotations

import subprocess
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath

from freshstate.config import CrossRefRule, FreshstateConfig


@dataclass(frozen=True)
class RuleResult:
    """Result of evaluating a single cross-reference rule."""

    rule_name: str
    passed: bool
    severity: str
    trigger_file: str
    details: str
    missing_files: list[str] = field(default_factory=list)


def _get_last_commit_hash(file_path: str, repo_path: Path) -> str | None:
    """Get the hash of the last commit that modified a file."""
    try:
        result = subprocess.run(
            ["git", "log", "-1", "--format=%H", "--", file_path],
            capture_output=True,
            text=True,
            cwd=str(repo_path),
            check=False,
        )
        output = result.stdout.strip()
        return output if output else None
    except subprocess.SubprocessError:
        return None


def _get_recent_commit_hashes(
    file_path: str, repo_path: Path, count: int
) -> list[str]:
    """Get the last N commit hashes that modified a file."""
    try:
        result = subprocess.run(
            ["git", "log", f"-{count}", "--format=%H", "--", file_path],
            capture_output=True,
            text=True,
            cwd=str(repo_path),
            check=False,
        )
        output = result.stdout.strip()
        if not output:
            return []
        return output.splitlines()
    except subprocess.SubprocessError:
        return []


def _get_files_in_commit(commit_hash: str, repo_path: Path) -> list[str]:
    """Get the list of files modified in a given commit."""
    try:
        result = subprocess.run(
            ["git", "diff-tree", "--no-commit-id", "-r", "--name-only", commit_hash],
            capture_output=True,
            text=True,
            cwd=str(repo_path),
            check=False,
        )
        output = result.stdout.strip()
        if not output:
            return []
        return output.splitlines()
    except subprocess.SubprocessError:
        return []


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


def _check_same_commit(
    rule: CrossRefRule,
    trigger_file: str,
    then_files: list[str],
    repo_path: Path,
) -> RuleResult:
    """Check if trigger file and then_also files were modified in the same commit."""
    trigger_commit = _get_last_commit_hash(trigger_file, repo_path)

    if trigger_commit is None:
        return RuleResult(
            rule_name=rule.name,
            passed=True,
            severity=rule.severity,
            trigger_file=trigger_file,
            details=f"'{trigger_file}' has no git history — skipping rule.",
        )

    commit_files = _get_files_in_commit(trigger_commit, repo_path)
    missing: list[str] = []
    for tf in then_files:
        if tf not in commit_files:
            missing.append(tf)

    if missing:
        missing_str = ", ".join(missing)
        return RuleResult(
            rule_name=rule.name,
            passed=False,
            severity=rule.severity,
            trigger_file=trigger_file,
            details=(
                f"'{trigger_file}' was last modified in commit {trigger_commit[:8]}, "
                f"but these files were not in that commit: {missing_str}"
            ),
            missing_files=missing,
        )

    return RuleResult(
        rule_name=rule.name,
        passed=True,
        severity=rule.severity,
        trigger_file=trigger_file,
        details=(
            f"'{trigger_file}' and all linked files were modified in the same commit."
        ),
    )


def _check_within_n_commits(
    rule: CrossRefRule,
    trigger_file: str,
    then_files: list[str],
    repo_path: Path,
    n: int,
) -> RuleResult:
    """Check if then_also files were modified within N commits of the trigger file."""
    trigger_commits = _get_recent_commit_hashes(trigger_file, repo_path, count=1)

    if not trigger_commits:
        return RuleResult(
            rule_name=rule.name,
            passed=True,
            severity=rule.severity,
            trigger_file=trigger_file,
            details=f"'{trigger_file}' has no git history — skipping rule.",
        )

    # Collect all files modified in the last N commits of the trigger file
    trigger_recent = _get_recent_commit_hashes(trigger_file, repo_path, count=n)
    all_files_in_window: set[str] = set()
    for commit_hash in trigger_recent:
        all_files_in_window.update(_get_files_in_commit(commit_hash, repo_path))

    # Also check the N most recent repo-wide commits after the trigger's last commit
    try:
        result = subprocess.run(
            ["git", "log", f"-{n}", "--format=%H"],
            capture_output=True,
            text=True,
            cwd=str(repo_path),
            check=False,
        )
        recent_repo_commits = result.stdout.strip().splitlines() if result.stdout.strip() else []
    except subprocess.SubprocessError:
        recent_repo_commits = []

    for commit_hash in recent_repo_commits:
        all_files_in_window.update(_get_files_in_commit(commit_hash, repo_path))

    missing: list[str] = []
    for tf in then_files:
        # Check if the file was modified within the window
        tf_commits = _get_recent_commit_hashes(tf, repo_path, count=n)
        if not tf_commits:
            missing.append(tf)
            continue

        # Check if any of the then_file's recent commits overlap with the window
        tf_recent_files_touched = False
        for tc in tf_commits:
            if tc in trigger_recent or tc in recent_repo_commits:
                tf_recent_files_touched = True
                break

        if not tf_recent_files_touched:
            # Fall back: check commit distance
            try:
                result = subprocess.run(
                    [
                        "git", "rev-list", "--count",
                        f"{tf_commits[0]}..{trigger_commits[0]}",
                    ],
                    capture_output=True,
                    text=True,
                    cwd=str(repo_path),
                    check=False,
                )
                distance_str = result.stdout.strip()
                if distance_str:
                    distance = int(distance_str)
                    if distance > n:
                        missing.append(tf)
            except (subprocess.SubprocessError, ValueError):
                missing.append(tf)

    if missing:
        missing_str = ", ".join(missing)
        return RuleResult(
            rule_name=rule.name,
            passed=False,
            severity=rule.severity,
            trigger_file=trigger_file,
            details=(
                f"'{trigger_file}' was recently modified, but these files "
                f"were not updated within {n} commits: {missing_str}"
            ),
            missing_files=missing,
        )

    return RuleResult(
        rule_name=rule.name,
        passed=True,
        severity=rule.severity,
        trigger_file=trigger_file,
        details=(
            f"'{trigger_file}' and all linked files are in sync "
            f"(within {n} commit window)."
        ),
    )


def check_rules(
    config: FreshstateConfig,
    repo_path: str | Path,
) -> list[RuleResult]:
    """Evaluate all cross-reference rules in the config.

    Args:
        config: Parsed freshstate configuration.
        repo_path: Path to the git repository root.

    Returns:
        List of RuleResult for each rule evaluated.
    """
    repo_path = Path(repo_path)
    results: list[RuleResult] = []

    for rule in config.cross_ref_rules:
        # Resolve trigger files
        if _is_glob(rule.when):
            trigger_files = _resolve_glob(rule.when, repo_path)
        else:
            trigger_files = [rule.when]

        # Resolve then_also files
        then_files: list[str] = []
        for pattern in rule.then_also:
            if _is_glob(pattern):
                then_files.extend(_resolve_glob(pattern, repo_path))
            else:
                then_files.append(pattern)

        for trigger_file in trigger_files:
            if rule.within == "same_commit":
                result = _check_same_commit(rule, trigger_file, then_files, repo_path)
            else:
                n = rule.commit_window
                if n is None:
                    continue  # Unreachable for valid config, but defensive
                result = _check_within_n_commits(
                    rule, trigger_file, then_files, repo_path, n
                )
            results.append(result)

    return results
