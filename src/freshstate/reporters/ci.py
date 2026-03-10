"""CI integration: GitHub Actions annotations and exit code logic."""

from __future__ import annotations

from freshstate.freshness import FreshnessResult
from freshstate.rules import RuleResult


_GH_SEVERITY_MAP: dict[str, str] = {
    "info": "notice",
    "warning": "warning",
    "error": "error",
    "critical": "error",
}


def format_ci_annotations(
    freshness_results: list[FreshnessResult],
    rule_results: list[RuleResult],
) -> str:
    """Format results as GitHub Actions workflow annotations.

    Uses the `::warning::` / `::error::` / `::notice::` format that GitHub
    Actions parses into inline PR annotations.

    Args:
        freshness_results: Results from freshness checks.
        rule_results: Results from cross-reference rule checks.

    Returns:
        Multi-line string of GitHub Actions annotations.
    """
    lines: list[str] = []

    for result in freshness_results:
        if not result.is_stale:
            continue

        level = _GH_SEVERITY_MAP.get(result.severity, "warning")

        if not result.exists:
            msg = f"File not found: {result.file_path}"
        elif result.age_days is not None:
            msg = (
                f"Stale document: {result.file_path} "
                f"(age: {result.age_days:.1f}d, max: {result.max_age_days:.0f}d)"
            )
        else:
            msg = f"Stale document: {result.file_path} (unknown age)"

        lines.append(f"::{level} file={result.file_path}::{msg}")

    for result in rule_results:
        if result.passed:
            continue

        level = _GH_SEVERITY_MAP.get(result.severity, "warning")
        msg = f"Rule '{result.rule_name}' violated: {result.details}"
        lines.append(f"::{level} file={result.trigger_file}::{msg}")

    return "\n".join(lines)


def get_exit_code(
    freshness_results: list[FreshnessResult],
    rule_results: list[RuleResult],
) -> int:
    """Determine the CI exit code based on results.

    Returns 1 if any result has severity "error" or "critical" and is
    stale/violated. Returns 0 otherwise.

    Args:
        freshness_results: Results from freshness checks.
        rule_results: Results from cross-reference rule checks.

    Returns:
        0 for success, 1 for failure.
    """
    blocking_severities = {"error", "critical"}

    for result in freshness_results:
        if result.is_stale and result.severity in blocking_severities:
            return 1

    for result in rule_results:
        if not result.passed and result.severity in blocking_severities:
            return 1

    return 0
