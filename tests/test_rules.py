"""Tests for the cross-reference rule engine."""

from __future__ import annotations

from pathlib import Path
from unittest.mock import patch

import pytest

from freshstate.config import CrossRefRule, FreshstateConfig
from freshstate.rules import RuleResult, check_rules


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    """Create a minimal repo directory with test files."""
    (tmp_path / "README.md").write_text("# Hello")
    (tmp_path / "CHANGELOG.md").write_text("# Changes")
    (tmp_path / "API.md").write_text("# API")
    return tmp_path


class TestCheckRulesSameCommit:
    @patch("freshstate.rules._get_files_in_commit")
    @patch("freshstate.rules._get_last_commit_hash")
    def test_pass_same_commit(
        self,
        mock_hash: ...,
        mock_files: ...,
        repo: Path,
    ) -> None:
        mock_hash.return_value = "abc123"
        mock_files.return_value = ["README.md", "CHANGELOG.md"]

        config = FreshstateConfig(
            cross_ref_rules=[
                CrossRefRule(
                    name="readme-changelog",
                    when="README.md",
                    then_also=["CHANGELOG.md"],
                    within="same_commit",
                )
            ]
        )
        results = check_rules(config, repo)

        assert len(results) == 1
        assert results[0].passed is True
        assert results[0].rule_name == "readme-changelog"

    @patch("freshstate.rules._get_files_in_commit")
    @patch("freshstate.rules._get_last_commit_hash")
    def test_fail_different_commit(
        self,
        mock_hash: ...,
        mock_files: ...,
        repo: Path,
    ) -> None:
        mock_hash.return_value = "abc123"
        mock_files.return_value = ["README.md"]  # CHANGELOG.md not in same commit

        config = FreshstateConfig(
            cross_ref_rules=[
                CrossRefRule(
                    name="readme-changelog",
                    when="README.md",
                    then_also=["CHANGELOG.md"],
                    within="same_commit",
                    severity="error",
                )
            ]
        )
        results = check_rules(config, repo)

        assert len(results) == 1
        assert results[0].passed is False
        assert results[0].severity == "error"
        assert "CHANGELOG.md" in results[0].missing_files

    @patch("freshstate.rules._get_last_commit_hash")
    def test_no_git_history(self, mock_hash: ..., repo: Path) -> None:
        mock_hash.return_value = None

        config = FreshstateConfig(
            cross_ref_rules=[
                CrossRefRule(
                    name="test",
                    when="README.md",
                    then_also=["CHANGELOG.md"],
                    within="same_commit",
                )
            ]
        )
        results = check_rules(config, repo)

        assert len(results) == 1
        assert results[0].passed is True
        assert "no git history" in results[0].details


class TestCheckRulesNCommits:
    @patch("freshstate.rules.subprocess")
    @patch("freshstate.rules._get_files_in_commit")
    @patch("freshstate.rules._get_recent_commit_hashes")
    def test_pass_within_window(
        self,
        mock_recent: ...,
        mock_files: ...,
        mock_subprocess: ...,
        repo: Path,
    ) -> None:
        # Trigger file has commits
        mock_recent.side_effect = lambda f, r, count: {
            ("README.md", repo, 1): ["aaa111"],
            ("README.md", repo, 3): ["aaa111", "bbb222", "ccc333"],
            ("CHANGELOG.md", repo, 3): ["bbb222"],
        }.get((f, r, count), [])

        mock_files.return_value = ["README.md", "CHANGELOG.md"]

        # Mock subprocess for recent repo commits
        mock_result = type("Result", (), {"stdout": "aaa111\nbbb222\nccc333", "returncode": 0})()
        mock_subprocess.run.return_value = mock_result
        mock_subprocess.SubprocessError = Exception

        config = FreshstateConfig(
            cross_ref_rules=[
                CrossRefRule(
                    name="readme-changelog",
                    when="README.md",
                    then_also=["CHANGELOG.md"],
                    within="3_commits",
                )
            ]
        )
        results = check_rules(config, repo)

        assert len(results) == 1
        assert results[0].passed is True

    @patch("freshstate.rules._get_last_commit_hash")
    def test_skip_no_history(self, mock_hash: ..., repo: Path) -> None:
        mock_hash.return_value = None

        config = FreshstateConfig(
            cross_ref_rules=[
                CrossRefRule(
                    name="test",
                    when="README.md",
                    then_also=["CHANGELOG.md"],
                    within="3_commits",
                )
            ]
        )

        with patch("freshstate.rules._get_recent_commit_hashes", return_value=[]):
            results = check_rules(config, repo)

        assert len(results) == 1
        assert results[0].passed is True


class TestCheckRulesGlob:
    @patch("freshstate.rules._get_files_in_commit")
    @patch("freshstate.rules._get_last_commit_hash")
    def test_glob_in_when(
        self,
        mock_hash: ...,
        mock_files: ...,
        repo: Path,
    ) -> None:
        """Glob trigger files should expand to match real files."""
        mock_hash.return_value = "abc123"
        mock_files.return_value = ["README.md", "API.md"]

        # Create a glob pattern that matches README.md and API.md
        config = FreshstateConfig(
            cross_ref_rules=[
                CrossRefRule(
                    name="all-md-sync",
                    when="*.md",
                    then_also=["API.md"],
                    within="same_commit",
                )
            ]
        )
        results = check_rules(config, repo)

        # Should have results for each matching file
        assert len(results) >= 1
        trigger_files = {r.trigger_file for r in results}
        assert "README.md" in trigger_files or "CHANGELOG.md" in trigger_files

    @patch("freshstate.rules._get_last_commit_hash")
    def test_nonexistent_then_also(self, mock_hash: ..., repo: Path) -> None:
        """then_also file that was never tracked should fail."""
        mock_hash.return_value = "abc123"

        with patch("freshstate.rules._get_files_in_commit", return_value=["README.md"]):
            config = FreshstateConfig(
                cross_ref_rules=[
                    CrossRefRule(
                        name="ghost-sync",
                        when="README.md",
                        then_also=["never-existed.md"],
                        within="same_commit",
                    )
                ]
            )
            results = check_rules(config, repo)

        assert len(results) == 1
        assert results[0].passed is False
        assert "never-existed.md" in results[0].missing_files


class TestCheckRulesMultiple:
    @patch("freshstate.rules._get_files_in_commit")
    @patch("freshstate.rules._get_last_commit_hash")
    def test_multiple_then_also(
        self,
        mock_hash: ...,
        mock_files: ...,
        repo: Path,
    ) -> None:
        mock_hash.return_value = "abc123"
        mock_files.return_value = ["README.md", "CHANGELOG.md"]  # API.md missing

        config = FreshstateConfig(
            cross_ref_rules=[
                CrossRefRule(
                    name="full-sync",
                    when="README.md",
                    then_also=["CHANGELOG.md", "API.md"],
                    within="same_commit",
                )
            ]
        )
        results = check_rules(config, repo)

        assert len(results) == 1
        assert results[0].passed is False
        assert "API.md" in results[0].missing_files
        assert "CHANGELOG.md" not in results[0].missing_files
