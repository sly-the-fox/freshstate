"""Human-readable text reporter with color-coded output."""

from __future__ import annotations

import click

from freshstate.freshness import FreshnessResult
from freshstate.rules import RuleResult


_SEVERITY_COLORS: dict[str, str] = {
    "info": "blue",
    "warning": "yellow",
    "error": "red",
    "critical": "red",
}

_SEVERITY_ICONS: dict[str, str] = {
    "info": "i",
    "warning": "!",
    "error": "x",
    "critical": "X",
}

_STATUS_FRESH = click.style("FRESH", fg="green", bold=True)
_STATUS_UNTRACKED = click.style("UNTRACKED", fg="blue")
_STATUS_MISSING = click.style("MISSING", fg="red", bold=True)


def _format_age(result: FreshnessResult) -> str:
    """Format age as a human-readable string."""
    if result.age is None:
        return "unknown"
    days = result.age.total_seconds() / 86400
    if days < 1:
        hours = result.age.total_seconds() / 3600
        return f"{hours:.1f}h"
    return f"{days:.1f}d"


def _format_max_age(result: FreshnessResult) -> str:
    """Format max_age as a human-readable string."""
    days = result.max_age_days
    if days < 1:
        hours = result.max_age.total_seconds() / 3600
        return f"{hours:.0f}h"
    return f"{days:.0f}d"


def format_text_report(
    freshness_results: list[FreshnessResult],
    rule_results: list[RuleResult],
) -> str:
    """Format freshness and rule results as a human-readable text report.

    Args:
        freshness_results: Results from freshness checks.
        rule_results: Results from cross-reference rule checks.

    Returns:
        Formatted report string with ANSI colors.
    """
    lines: list[str] = []

    # Header
    lines.append(click.style("Freshstate Report", bold=True))
    lines.append("=" * 40)

    # Freshness section
    if freshness_results:
        lines.append("")
        lines.append(click.style("File Freshness", bold=True, underline=True))
        lines.append("")

        for result in freshness_results:
            if not result.exists:
                status = _STATUS_MISSING
                detail = "file not found"
            elif not result.tracked:
                status = _STATUS_UNTRACKED
                detail = "not in git history"
            elif result.is_stale:
                color = _SEVERITY_COLORS.get(result.severity, "yellow")
                icon = _SEVERITY_ICONS.get(result.severity, "!")
                status = click.style(
                    f"STALE [{icon}]", fg=color, bold=True
                )
                detail = f"age: {_format_age(result)} (max: {_format_max_age(result)})"
            else:
                status = _STATUS_FRESH
                detail = f"age: {_format_age(result)} (max: {_format_max_age(result)})"

            lines.append(f"  {status}  {result.file_path} — {detail}")

    # Rules section
    if rule_results:
        lines.append("")
        lines.append(click.style("Cross-Reference Rules", bold=True, underline=True))
        lines.append("")

        for result in rule_results:
            if result.passed:
                icon = click.style("PASS", fg="green", bold=True)
            else:
                color = _SEVERITY_COLORS.get(result.severity, "yellow")
                icon = click.style("FAIL", fg=color, bold=True)

            lines.append(f"  {icon}  {result.rule_name}")
            lines.append(f"         {result.details}")

    # Summary
    lines.append("")
    lines.append("-" * 40)

    stale_count = sum(1 for r in freshness_results if r.is_stale)
    rule_fail_count = sum(1 for r in rule_results if not r.passed)

    summary_parts: list[str] = []
    if freshness_results:
        summary_parts.append(f"{len(freshness_results)} files checked")
        if stale_count > 0:
            summary_parts.append(click.style(f"{stale_count} stale", fg="red"))
        else:
            summary_parts.append(click.style("0 stale", fg="green"))
    if rule_results:
        if rule_fail_count > 0:
            summary_parts.append(
                click.style(f"{rule_fail_count} rules violated", fg="red")
            )
        else:
            summary_parts.append(
                click.style("0 rules violated", fg="green")
            )

    lines.append(", ".join(summary_parts))

    return "\n".join(lines)
