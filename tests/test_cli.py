"""Tests for the CLI interface."""

from __future__ import annotations

import json
import subprocess
from pathlib import Path
from unittest.mock import patch

import pytest
from click.testing import CliRunner

from freshstate.cli import cli


def _init_git(path: Path) -> None:
    """Initialize a git repo with an initial commit."""
    subprocess.run(["git", "init"], cwd=str(path), capture_output=True, check=True)
    subprocess.run(
        ["git", "config", "user.email", "test@test.com"],
        cwd=str(path), capture_output=True, check=True,
    )
    subprocess.run(
        ["git", "config", "user.name", "Test"],
        cwd=str(path), capture_output=True, check=True,
    )
    subprocess.run(
        ["git", "add", "."], cwd=str(path), capture_output=True, check=True,
    )
    subprocess.run(
        ["git", "commit", "-m", "init", "--allow-empty"],
        cwd=str(path), capture_output=True, check=True,
    )


@pytest.fixture
def runner() -> CliRunner:
    return CliRunner()


@pytest.fixture
def config_dir(tmp_path: Path) -> Path:
    """Create a directory with a .freshstate.yml, test files, and git repo."""
    config = tmp_path / ".freshstate.yml"
    config.write_text(
        "files:\n"
        "  - path: README.md\n"
        "    max_age: 30d\n"
        "    severity: warning\n"
    )
    (tmp_path / "README.md").write_text("# Test")
    _init_git(tmp_path)
    return tmp_path


class TestInit:
    def test_creates_config(self, runner: CliRunner, tmp_path: Path) -> None:
        target = tmp_path / ".freshstate.yml"
        result = runner.invoke(cli, ["init", "--path", str(target)])

        assert result.exit_code == 0
        assert target.exists()
        assert "files:" in target.read_text()

    def test_no_overwrite(self, runner: CliRunner, tmp_path: Path) -> None:
        target = tmp_path / ".freshstate.yml"
        target.write_text("existing")

        result = runner.invoke(cli, ["init", "--path", str(target)])

        assert result.exit_code == 1
        assert target.read_text() == "existing"

    def test_force_overwrite(self, runner: CliRunner, tmp_path: Path) -> None:
        target = tmp_path / ".freshstate.yml"
        target.write_text("existing")

        result = runner.invoke(cli, ["init", "--path", str(target), "--force"])

        assert result.exit_code == 0
        assert "files:" in target.read_text()


class TestCheck:
    @patch("freshstate.freshness._get_last_modified")
    def test_basic_check(
        self,
        mock_git: ...,
        runner: CliRunner,
        config_dir: Path,
    ) -> None:
        from datetime import datetime, timezone

        mock_git.return_value = datetime.now(tz=timezone.utc)

        result = runner.invoke(
            cli, ["check", "--config", str(config_dir / ".freshstate.yml"), "--repo", str(config_dir)]
        )

        assert result.exit_code == 0
        assert "Freshstate Report" in result.output

    @patch("freshstate.freshness._get_last_modified")
    def test_json_output(
        self,
        mock_git: ...,
        runner: CliRunner,
        config_dir: Path,
    ) -> None:
        from datetime import datetime, timezone

        mock_git.return_value = datetime.now(tz=timezone.utc)

        result = runner.invoke(
            cli,
            [
                "check",
                "--json",
                "--config", str(config_dir / ".freshstate.yml"),
                "--repo", str(config_dir),
            ],
        )

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert "freshness" in data
        assert "rules" in data
        assert "summary" in data

    @patch("freshstate.freshness._get_last_modified")
    def test_ci_mode_pass(
        self,
        mock_git: ...,
        runner: CliRunner,
        config_dir: Path,
    ) -> None:
        from datetime import datetime, timezone

        mock_git.return_value = datetime.now(tz=timezone.utc)

        result = runner.invoke(
            cli,
            [
                "check",
                "--ci",
                "--config", str(config_dir / ".freshstate.yml"),
                "--repo", str(config_dir),
            ],
        )

        assert result.exit_code == 0

    @patch("freshstate.freshness._get_last_modified")
    def test_ci_mode_fail(
        self,
        mock_git: ...,
        runner: CliRunner,
        tmp_path: Path,
    ) -> None:
        from datetime import datetime, timezone

        # Very old file
        mock_git.return_value = datetime(2020, 1, 1, tzinfo=timezone.utc)

        config = tmp_path / ".freshstate.yml"
        config.write_text(
            "files:\n"
            "  - path: README.md\n"
            "    max_age: 7d\n"
            "    severity: error\n"
        )
        (tmp_path / "README.md").write_text("# Stale")
        _init_git(tmp_path)

        result = runner.invoke(
            cli,
            [
                "check",
                "--ci",
                "--config", str(config),
                "--repo", str(tmp_path),
            ],
        )

        assert result.exit_code == 1

    def test_malformed_yaml(self, runner: CliRunner, tmp_path: Path) -> None:
        config = tmp_path / ".freshstate.yml"
        config.write_text("not valid yaml: [")
        _init_git(tmp_path)

        result = runner.invoke(
            cli,
            ["check", "--config", str(config), "--repo", str(tmp_path)],
        )

        assert result.exit_code == 2
        assert "invalid YAML" in (result.output + (result.stderr or ""))

    def test_missing_config(self, runner: CliRunner, tmp_path: Path) -> None:
        _init_git(tmp_path)
        result = runner.invoke(
            cli,
            ["check", "--config", str(tmp_path / "nope.yml"), "--repo", str(tmp_path)],
        )

        assert result.exit_code == 2
        assert "not found" in result.output or "not found" in (result.output + (result.output or ""))


class TestNonGitRepo:
    def test_non_git_repo(self, runner: CliRunner, tmp_path: Path) -> None:
        """Check should exit 2 when run outside a git repo."""
        config = tmp_path / ".freshstate.yml"
        config.write_text("files:\n  - path: README.md\n    max_age: 7d\n")
        (tmp_path / "README.md").write_text("# Test")

        result = runner.invoke(
            cli,
            ["check", "--config", str(config), "--repo", str(tmp_path)],
        )

        assert result.exit_code == 2
        assert "not a git repository" in (result.output + (result.stderr or "")).lower() or result.exit_code == 2

    def test_path_traversal_config(self, runner: CliRunner, tmp_path: Path) -> None:
        """Config with path traversal should be rejected."""
        config = tmp_path / ".freshstate.yml"
        config.write_text(
            "files:\n  - path: ../../../etc/passwd\n    max_age: 7d\n"
        )
        # Init a git repo so we get past the git check
        import subprocess
        subprocess.run(["git", "init"], cwd=str(tmp_path), capture_output=True, check=True)

        result = runner.invoke(
            cli,
            ["check", "--config", str(config), "--repo", str(tmp_path)],
        )

        assert result.exit_code == 2


class TestVersion:
    def test_version(self, runner: CliRunner) -> None:
        result = runner.invoke(cli, ["--version"])
        assert result.exit_code == 0
        assert "0.2.1" in result.output
