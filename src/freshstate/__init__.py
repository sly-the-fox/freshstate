"""Freshstate — Keep your AI workspace docs fresh.

Track document freshness, enforce cross-file consistency,
and prevent stale docs in AI-assisted codebases.
"""

__version__ = "0.2.1"

from freshstate.config import FreshstateConfig, FileRule, CrossRefRule, OwnershipDecl
from freshstate.freshness import check_freshness, FreshnessResult
from freshstate.rules import check_rules, RuleResult

__all__ = [
    "__version__",
    "FreshstateConfig",
    "FileRule",
    "CrossRefRule",
    "OwnershipDecl",
    "check_freshness",
    "FreshnessResult",
    "check_rules",
    "RuleResult",
]
