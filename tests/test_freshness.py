"""Tests for freshness detection."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

import pytest

from freshstate.config import FileRule, FreshstateConfig
from freshstate.freshness import FreshnessResult, check_freshness


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    """Create a minimal repo directory with test files."""
    (tmp_path / "README.md").write_text("# Hello")
    (tmp_path / "old.md").write_text("old content")
    (tmp_path / "docs").mkdir()
    (tmp_path / "docs" / "guide.md").write_text("guide")
    return tmp_path


class TestFreshnessResult:
    def test_age_days(self) -> None:
        result = FreshnessResult(
            file_path="test.md",
            last_modified=datetime(2026, 1, 1, tzinfo=timezone.utc),
            age=timedelta(days=5, hours=12),
            max_age=timedelta(days=7),
            is_stale=False,
            severity="warning",
        )
        assert result.age_days is not None
        assert abs(result.age_days - 5.5) < 0.01

    def test_age_days_none(self) -> None:
        result = FreshnessResult(
            file_path="test.md",
            last_modified=None,
            age=None,
            max_age=timedelta(days=7),
            is_stale=False,
            severity="warning",
            tracked=False,
        )
        assert result.age_days is None

    def test_max_age_days(self) -> None:
        result = FreshnessResult(
            file_path="test.md",
            last_modified=None,
            age=None,
            max_age=timedelta(hours=48),
            is_stale=False,
            severity="warning",
        )
        assert result.max_age_days == 2.0


class TestCheckFreshness:
    @patch("freshstate.freshness._get_last_modified")
    def test_fresh_file(self, mock_git: ..., repo: Path) -> None:
        now = datetime(2026, 3, 9, 12, 0, tzinfo=timezone.utc)
        mock_git.return_value = datetime(2026, 3, 5, 12, 0, tzinfo=timezone.utc)

        config = FreshstateConfig(
            file_rules=[FileRule(path="README.md", max_age=timedelta(days=7))]
        )
        results = check_freshness(config, repo, now=now)

        assert len(results) == 1
        assert results[0].is_stale is False
        assert results[0].file_path == "README.md"
        assert results[0].exists is True
        assert results[0].tracked is True

    @patch("freshstate.freshness._get_last_modified")
    def test_stale_file(self, mock_git: ..., repo: Path) -> None:
        now = datetime(2026, 3, 9, 12, 0, tzinfo=timezone.utc)
        mock_git.return_value = datetime(2026, 2, 1, 12, 0, tzinfo=timezone.utc)

        config = FreshstateConfig(
            file_rules=[
                FileRule(path="README.md", max_age=timedelta(days=7), severity="error")
            ]
        )
        results = check_freshness(config, repo, now=now)

        assert len(results) == 1
        assert results[0].is_stale is True
        assert results[0].severity == "error"

    def test_missing_file(self, repo: Path) -> None:
        config = FreshstateConfig(
            file_rules=[FileRule(path="nonexistent.md", max_age=timedelta(days=7))]
        )
        results = check_freshness(config, repo)

        assert len(results) == 1
        assert results[0].exists is False
        assert results[0].is_stale is True

    @patch("freshstate.freshness._get_last_modified")
    def test_untracked_file(self, mock_git: ..., repo: Path) -> None:
        mock_git.return_value = None

        config = FreshstateConfig(
            file_rules=[FileRule(path="README.md", max_age=timedelta(days=7))]
        )
        results = check_freshness(config, repo)

        assert len(results) == 1
        assert results[0].tracked is False
        assert results[0].is_stale is False

    @patch("freshstate.freshness._get_last_modified")
    def test_glob_pattern(self, mock_git: ..., repo: Path) -> None:
        now = datetime(2026, 3, 9, 12, 0, tzinfo=timezone.utc)
        mock_git.return_value = datetime(2026, 3, 8, 12, 0, tzinfo=timezone.utc)

        config = FreshstateConfig(
            file_rules=[FileRule(path="docs/*.md", max_age=timedelta(days=7))]
        )
        results = check_freshness(config, repo, now=now)

        assert len(results) == 1
        assert results[0].file_path == "docs/guide.md"
        assert results[0].is_stale is False

    @patch("freshstate.freshness._get_last_modified")
    def test_multiple_rules(self, mock_git: ..., repo: Path) -> None:
        now = datetime(2026, 3, 9, 12, 0, tzinfo=timezone.utc)
        mock_git.return_value = datetime(2026, 3, 1, 12, 0, tzinfo=timezone.utc)

        config = FreshstateConfig(
            file_rules=[
                FileRule(path="README.md", max_age=timedelta(days=30)),
                FileRule(path="old.md", max_age=timedelta(days=5), severity="error"),
            ]
        )
        results = check_freshness(config, repo, now=now)

        assert len(results) == 2
        assert results[0].is_stale is False  # 8 days < 30 days
        assert results[1].is_stale is True  # 8 days > 5 days

    @patch("freshstate.freshness._get_last_modified")
    def test_exactly_at_threshold(self, mock_git: ..., repo: Path) -> None:
        now = datetime(2026, 3, 9, 12, 0, tzinfo=timezone.utc)
        mock_git.return_value = datetime(2026, 3, 2, 12, 0, tzinfo=timezone.utc)

        config = FreshstateConfig(
            file_rules=[FileRule(path="README.md", max_age=timedelta(days=7))]
        )
        results = check_freshness(config, repo, now=now)

        # Exactly 7 days — not stale (we use > not >=)
        assert results[0].is_stale is False

    @patch("freshstate.freshness._get_last_modified")
    def test_file_with_spaces(self, mock_git: ..., tmp_path: Path) -> None:
        now = datetime(2026, 3, 9, 12, 0, tzinfo=timezone.utc)
        mock_git.return_value = datetime(2026, 3, 8, 12, 0, tzinfo=timezone.utc)

        spaced = tmp_path / "my docs"
        spaced.mkdir()
        (spaced / "guide.md").write_text("guide")

        config = FreshstateConfig(
            file_rules=[FileRule(path="my docs/guide.md", max_age=timedelta(days=7))]
        )
        results = check_freshness(config, tmp_path, now=now)

        assert len(results) == 1
        assert results[0].file_path == "my docs/guide.md"
        assert results[0].is_stale is False

    @patch("freshstate.freshness._get_last_modified")
    def test_recursive_glob(self, mock_git: ..., tmp_path: Path) -> None:
        now = datetime(2026, 3, 9, 12, 0, tzinfo=timezone.utc)
        mock_git.return_value = datetime(2026, 3, 8, 12, 0, tzinfo=timezone.utc)

        (tmp_path / "docs").mkdir()
        (tmp_path / "docs" / "sub").mkdir()
        (tmp_path / "docs" / "guide.md").write_text("guide")
        (tmp_path / "docs" / "sub" / "deep.md").write_text("deep")

        config = FreshstateConfig(
            file_rules=[FileRule(path="**/*.md", max_age=timedelta(days=7))]
        )
        results = check_freshness(config, tmp_path, now=now)

        found_paths = {r.file_path for r in results}
        assert "docs/guide.md" in found_paths
        assert "docs/sub/deep.md" in found_paths
