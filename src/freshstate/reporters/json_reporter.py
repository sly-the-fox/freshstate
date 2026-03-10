"""Machine-readable JSON reporter."""

from __future__ import annotations

import json
from typing import Any

from freshstate.freshness import FreshnessResult
from freshstate.rules import RuleResult


def _serialize_freshness(result: FreshnessResult) -> dict[str, Any]:
    """Serialize a FreshnessResult to a JSON-compatible dict."""
    return {
        "file_path": result.file_path,
        "last_modified": (
            result.last_modified.isoformat() if result.last_modified else None
        ),
        "age_days": round(result.age_days, 2) if result.age_days is not None else None,
        "max_age_days": round(result.max_age_days, 2),
        "is_stale": result.is_stale,
        "severity": result.severity,
        "exists": result.exists,
        "tracked": result.tracked,
    }


def _serialize_rule(result: RuleResult) -> dict[str, Any]:
    """Serialize a RuleResult to a JSON-compatible dict."""
    data: dict[str, Any] = {
        "rule_name": result.rule_name,
        "passed": result.passed,
        "severity": result.severity,
        "trigger_file": result.trigger_file,
        "details": result.details,
    }
    if result.missing_files:
        data["missing_files"] = result.missing_files
    return data


def format_json_report(
    freshness_results: list[FreshnessResult],
    rule_results: list[RuleResult],
) -> str:
    """Format results as a JSON string.

    Args:
        freshness_results: Results from freshness checks.
        rule_results: Results from cross-reference rule checks.

    Returns:
        Pretty-printed JSON string.
    """
    report: dict[str, Any] = {
        "freshness": [_serialize_freshness(r) for r in freshness_results],
        "rules": [_serialize_rule(r) for r in rule_results],
        "summary": {
            "files_checked": len(freshness_results),
            "stale_count": sum(1 for r in freshness_results if r.is_stale),
            "rules_checked": len(rule_results),
            "rules_violated": sum(1 for r in rule_results if not r.passed),
        },
    }
    return json.dumps(report, indent=2)
