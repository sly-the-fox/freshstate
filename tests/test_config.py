"""Tests for config parsing."""

from __future__ import annotations

import textwrap
from datetime import timedelta
from pathlib import Path

import pytest

from freshstate.config import (
    CrossRefRule,
    FileRule,
    FreshstateConfig,
    OwnershipDecl,
    load_config,
    parse_duration,
)


# --- Duration parsing ---


class TestParseDuration:
    def test_hours(self) -> None:
        assert parse_duration("24h") == timedelta(hours=24)

    def test_days(self) -> None:
        assert parse_duration("7d") == timedelta(days=7)

    def test_weeks(self) -> None:
        assert parse_duration("2w") == timedelta(weeks=2)

    def test_whitespace(self) -> None:
        assert parse_duration("  30d  ") == timedelta(days=30)

    def test_case_insensitive(self) -> None:
        assert parse_duration("12H") == timedelta(hours=12)

    def test_invalid_unit(self) -> None:
        with pytest.raises(ValueError, match="Invalid duration"):
            parse_duration("5m")

    def test_no_number(self) -> None:
        with pytest.raises(ValueError, match="Invalid duration"):
            parse_duration("d")

    def test_empty(self) -> None:
        with pytest.raises(ValueError, match="Invalid duration"):
            parse_duration("")

    def test_negative_not_supported(self) -> None:
        with pytest.raises(ValueError, match="Invalid duration"):
            parse_duration("-3d")


# --- FileRule validation ---


class TestFileRule:
    def test_valid_rule(self) -> None:
        rule = FileRule(path="README.md", max_age=timedelta(days=7), severity="warning")
        assert rule.path == "README.md"
        assert rule.severity == "warning"

    def test_default_severity(self) -> None:
        rule = FileRule(path="README.md", max_age=timedelta(days=7))
        assert rule.severity == "warning"

    def test_invalid_severity(self) -> None:
        with pytest.raises(ValueError, match="Invalid severity"):
            FileRule(path="README.md", max_age=timedelta(days=7), severity="fatal")


# --- CrossRefRule validation ---


class TestCrossRefRule:
    def test_same_commit(self) -> None:
        rule = CrossRefRule(
            name="test", when="a.md", then_also=["b.md"], within="same_commit"
        )
        assert rule.commit_window is None

    def test_n_commits(self) -> None:
        rule = CrossRefRule(
            name="test", when="a.md", then_also=["b.md"], within="3_commits"
        )
        assert rule.commit_window == 3

    def test_invalid_within(self) -> None:
        with pytest.raises(ValueError, match="Invalid 'within'"):
            CrossRefRule(
                name="test", when="a.md", then_also=["b.md"], within="yesterday"
            )

    def test_invalid_severity(self) -> None:
        with pytest.raises(ValueError, match="Invalid severity"):
            CrossRefRule(
                name="test",
                when="a.md",
                then_also=["b.md"],
                within="same_commit",
                severity="blocker",
            )


# --- Config loading ---


class TestLoadConfig:
    def test_full_config(self, tmp_path: Path) -> None:
        config_file = tmp_path / ".freshstate.yml"
        config_file.write_text(textwrap.dedent("""\
            files:
              - path: README.md
                max_age: 30d
                severity: warning
              - path: "docs/*.md"
                max_age: 7d
                severity: error

            rules:
              - name: readme-changelog
                when: README.md
                then_also:
                  - CHANGELOG.md
                within: same_commit
                severity: warning

            owners:
              - files:
                  - "docs/*.md"
                owner: docs-team
                checklist:
                  - "Updated TOC"
        """))

        config = load_config(config_file)

        assert len(config.file_rules) == 2
        assert config.file_rules[0].path == "README.md"
        assert config.file_rules[0].max_age == timedelta(days=30)
        assert config.file_rules[1].severity == "error"

        assert len(config.cross_ref_rules) == 1
        assert config.cross_ref_rules[0].name == "readme-changelog"
        assert config.cross_ref_rules[0].then_also == ["CHANGELOG.md"]

        assert len(config.ownership_decls) == 1
        assert config.ownership_decls[0].owner == "docs-team"

    def test_minimal_config(self, tmp_path: Path) -> None:
        config_file = tmp_path / ".freshstate.yml"
        config_file.write_text("files:\n  - path: README.md\n    max_age: 7d\n")

        config = load_config(config_file)
        assert len(config.file_rules) == 1
        assert config.cross_ref_rules == []
        assert config.ownership_decls == []

    def test_empty_config(self, tmp_path: Path) -> None:
        config_file = tmp_path / ".freshstate.yml"
        config_file.write_text("{}")

        config = load_config(config_file)
        assert config.file_rules == []

    def test_missing_file(self, tmp_path: Path) -> None:
        with pytest.raises(FileNotFoundError):
            load_config(tmp_path / "nonexistent.yml")

    def test_invalid_yaml_type(self, tmp_path: Path) -> None:
        config_file = tmp_path / ".freshstate.yml"
        config_file.write_text("- just a list")

        with pytest.raises(ValueError, match="must be a YAML mapping"):
            load_config(config_file)

    def test_missing_path(self, tmp_path: Path) -> None:
        config_file = tmp_path / ".freshstate.yml"
        config_file.write_text("files:\n  - max_age: 7d\n")

        with pytest.raises(ValueError, match="must have a 'path'"):
            load_config(config_file)

    def test_missing_max_age(self, tmp_path: Path) -> None:
        config_file = tmp_path / ".freshstate.yml"
        config_file.write_text("files:\n  - path: README.md\n")

        with pytest.raises(ValueError, match="must have a 'max_age'"):
            load_config(config_file)

    def test_then_also_as_string(self, tmp_path: Path) -> None:
        config_file = tmp_path / ".freshstate.yml"
        config_file.write_text(textwrap.dedent("""\
            rules:
              - name: test
                when: a.md
                then_also: b.md
                within: same_commit
        """))

        config = load_config(config_file)
        assert config.cross_ref_rules[0].then_also == ["b.md"]

    def test_owner_files_as_string(self, tmp_path: Path) -> None:
        config_file = tmp_path / ".freshstate.yml"
        config_file.write_text(textwrap.dedent("""\
            owners:
              - files: "*.md"
                owner: team
        """))

        config = load_config(config_file)
        assert config.ownership_decls[0].files == ["*.md"]

    def test_default_severity(self, tmp_path: Path) -> None:
        config_file = tmp_path / ".freshstate.yml"
        config_file.write_text("files:\n  - path: README.md\n    max_age: 7d\n")

        config = load_config(config_file)
        assert config.file_rules[0].severity == "warning"

    def test_path_traversal_rejected(self, tmp_path: Path) -> None:
        config_file = tmp_path / ".freshstate.yml"
        config_file.write_text(
            "files:\n  - path: ../../../etc/passwd\n    max_age: 7d\n"
        )
        with pytest.raises(ValueError, match="contains '..'"):
            load_config(config_file)

    def test_path_traversal_in_when(self, tmp_path: Path) -> None:
        config_file = tmp_path / ".freshstate.yml"
        config_file.write_text(textwrap.dedent("""\
            rules:
              - name: evil
                when: ../../../etc/shadow
                then_also: README.md
                within: same_commit
        """))
        with pytest.raises(ValueError, match="contains '..'"):
            load_config(config_file)

    def test_path_traversal_in_then_also(self, tmp_path: Path) -> None:
        config_file = tmp_path / ".freshstate.yml"
        config_file.write_text(textwrap.dedent("""\
            rules:
              - name: evil
                when: README.md
                then_also:
                  - ../../../etc/passwd
                within: same_commit
        """))
        with pytest.raises(ValueError, match="contains '..'"):
            load_config(config_file)

    def test_path_traversal_in_owners(self, tmp_path: Path) -> None:
        config_file = tmp_path / ".freshstate.yml"
        config_file.write_text(textwrap.dedent("""\
            owners:
              - files:
                  - ../../secret.md
                owner: attacker
        """))
        with pytest.raises(ValueError, match="contains '..'"):
            load_config(config_file)


class TestMaxCommitsLimit:
    def test_max_n_commits_limit(self) -> None:
        with pytest.raises(ValueError, match="exceeds maximum of 1000"):
            CrossRefRule(
                name="test",
                when="a.md",
                then_also=["b.md"],
                within="5000_commits",
            )

    def test_within_1000_allowed(self) -> None:
        rule = CrossRefRule(
            name="test", when="a.md", then_also=["b.md"], within="1000_commits"
        )
        assert rule.commit_window == 1000
