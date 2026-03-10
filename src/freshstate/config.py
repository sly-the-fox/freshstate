"""Configuration parser for .freshstate.yml files."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import timedelta
from pathlib import Path
from typing import Any

import yaml


_DURATION_PATTERN = re.compile(r"^(\d+)\s*(h|d|w)$")


def parse_duration(value: str) -> timedelta:
    """Parse a human-readable duration string into a timedelta.

    Supported formats:
        - "Nh" — hours
        - "Nd" — days
        - "Nw" — weeks

    Raises:
        ValueError: If the format is not recognized.
    """
    match = _DURATION_PATTERN.match(value.strip().lower())
    if not match:
        raise ValueError(
            f"Invalid duration '{value}'. Expected format: Nh, Nd, or Nw "
            f"(e.g. '24h', '7d', '2w')."
        )
    amount = int(match.group(1))
    unit = match.group(2)
    if unit == "h":
        return timedelta(hours=amount)
    elif unit == "d":
        return timedelta(days=amount)
    elif unit == "w":
        return timedelta(weeks=amount)
    # Unreachable due to regex, but satisfies type checkers.
    raise ValueError(f"Unknown duration unit: {unit}")  # pragma: no cover


@dataclass(frozen=True)
class FileRule:
    """A freshness rule for one or more files."""

    path: str
    max_age: timedelta
    severity: str = "warning"

    def __post_init__(self) -> None:
        valid = {"info", "warning", "error", "critical"}
        if self.severity not in valid:
            raise ValueError(
                f"Invalid severity '{self.severity}'. Must be one of {valid}."
            )


@dataclass(frozen=True)
class CrossRefRule:
    """A cross-reference rule linking related files."""

    name: str
    when: str
    then_also: list[str]
    within: str  # "same_commit" or "N_commits" (e.g. "3_commits")
    severity: str = "warning"

    def __post_init__(self) -> None:
        valid = {"info", "warning", "error", "critical"}
        if self.severity not in valid:
            raise ValueError(
                f"Invalid severity '{self.severity}'. Must be one of {valid}."
            )
        if self.within != "same_commit" and not re.match(
            r"^\d+_commits$", self.within
        ):
            raise ValueError(
                f"Invalid 'within' value '{self.within}'. "
                f"Expected 'same_commit' or 'N_commits' (e.g. '3_commits')."
            )
        if self.commit_window is not None and self.commit_window > 1000:
            raise ValueError(
                f"'within' value {self.commit_window} exceeds maximum of 1000 commits."
            )

    @property
    def commit_window(self) -> int | None:
        """Return the commit window size, or None for same_commit."""
        if self.within == "same_commit":
            return None
        return int(self.within.split("_")[0])


@dataclass(frozen=True)
class OwnershipDecl:
    """An ownership declaration for a set of files."""

    files: list[str]
    owner: str
    checklist: list[str] = field(default_factory=list)


@dataclass
class FreshstateConfig:
    """Parsed .freshstate.yml configuration."""

    file_rules: list[FileRule] = field(default_factory=list)
    cross_ref_rules: list[CrossRefRule] = field(default_factory=list)
    ownership_decls: list[OwnershipDecl] = field(default_factory=list)


def _validate_path(path: str) -> None:
    """Reject paths that attempt directory traversal."""
    if ".." in path:
        raise ValueError(f"Path '{path}' contains '..'. Paths must stay within repo root.")


def _parse_file_rules(raw: list[dict[str, Any]]) -> list[FileRule]:
    rules: list[FileRule] = []
    for entry in raw:
        path = entry.get("path")
        if not path:
            raise ValueError("Each file rule must have a 'path' field.")
        _validate_path(path)
        max_age_str = entry.get("max_age")
        if not max_age_str:
            raise ValueError(f"File rule for '{path}' must have a 'max_age' field.")
        max_age = parse_duration(max_age_str)
        severity = entry.get("severity", "warning")
        rules.append(FileRule(path=path, max_age=max_age, severity=severity))
    return rules


def _parse_cross_ref_rules(raw: list[dict[str, Any]]) -> list[CrossRefRule]:
    rules: list[CrossRefRule] = []
    for entry in raw:
        name = entry.get("name")
        if not name:
            raise ValueError("Each cross-ref rule must have a 'name' field.")
        when = entry.get("when")
        if not when:
            raise ValueError(f"Cross-ref rule '{name}' must have a 'when' field.")
        _validate_path(when)
        then_also = entry.get("then_also")
        if not then_also:
            raise ValueError(f"Cross-ref rule '{name}' must have a 'then_also' field.")
        if isinstance(then_also, str):
            then_also = [then_also]
        for ta in then_also:
            _validate_path(ta)
        within = entry.get("within", "same_commit")
        severity = entry.get("severity", "warning")
        rules.append(
            CrossRefRule(
                name=name,
                when=when,
                then_also=then_also,
                within=within,
                severity=severity,
            )
        )
    return rules


def _parse_ownership_decls(raw: list[dict[str, Any]]) -> list[OwnershipDecl]:
    decls: list[OwnershipDecl] = []
    for entry in raw:
        files = entry.get("files")
        if not files:
            raise ValueError("Each ownership declaration must have a 'files' field.")
        if isinstance(files, str):
            files = [files]
        for f in files:
            _validate_path(f)
        owner = entry.get("owner")
        if not owner:
            raise ValueError("Each ownership declaration must have an 'owner' field.")
        checklist = entry.get("checklist", [])
        if isinstance(checklist, str):
            checklist = [checklist]
        decls.append(OwnershipDecl(files=files, owner=owner, checklist=checklist))
    return decls


def load_config(config_path: str | Path) -> FreshstateConfig:
    """Load and parse a .freshstate.yml configuration file.

    Args:
        config_path: Path to the YAML configuration file.

    Returns:
        Parsed FreshstateConfig.

    Raises:
        FileNotFoundError: If the config file doesn't exist.
        ValueError: If the config is malformed.
    """
    config_path = Path(config_path)
    if not config_path.exists():
        raise FileNotFoundError(f"Config file not found: {config_path}")

    with open(config_path) as f:
        raw = yaml.safe_load(f)

    if not isinstance(raw, dict):
        raise ValueError(
            f"Config file must be a YAML mapping, got {type(raw).__name__}."
        )

    config = FreshstateConfig()

    if "files" in raw:
        if not isinstance(raw["files"], list):
            raise ValueError("'files' must be a list.")
        config.file_rules = _parse_file_rules(raw["files"])

    if "rules" in raw:
        if not isinstance(raw["rules"], list):
            raise ValueError("'rules' must be a list.")
        config.cross_ref_rules = _parse_cross_ref_rules(raw["rules"])

    if "owners" in raw:
        if not isinstance(raw["owners"], list):
            raise ValueError("'owners' must be a list.")
        config.ownership_decls = _parse_ownership_decls(raw["owners"])

    return config
