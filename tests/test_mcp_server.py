"""Tests for the MCP server."""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import patch

import pytest

from freshstate.mcp_server import call_tool, list_tools


@pytest.fixture
def git_repo(tmp_path: Path) -> Path:
    """Create a minimal git repo with test files and a config."""
    import subprocess

    subprocess.run(["git", "init"], cwd=str(tmp_path), capture_output=True, check=True)
    subprocess.run(
        ["git", "config", "user.email", "test@test.com"],
        cwd=str(tmp_path), capture_output=True, check=True,
    )
    subprocess.run(
        ["git", "config", "user.name", "Test"],
        cwd=str(tmp_path), capture_output=True, check=True,
    )

    (tmp_path / "README.md").write_text("# Hello")
    config = tmp_path / ".freshstate.yml"
    config.write_text(
        "files:\n  - path: README.md\n    max_age: 30d\n    severity: warning\n"
    )

    subprocess.run(
        ["git", "add", "."], cwd=str(tmp_path), capture_output=True, check=True
    )
    subprocess.run(
        ["git", "commit", "-m", "init"],
        cwd=str(tmp_path), capture_output=True, check=True,
    )

    return tmp_path


class TestListTools:
    @pytest.mark.asyncio
    async def test_returns_four_tools(self) -> None:
        tools = await list_tools()
        assert len(tools) == 4
        names = {t.name for t in tools}
        assert names == {
            "freshstate_check",
            "freshstate_check_file",
            "freshstate_check_rule",
            "freshstate_init",
        }

    @pytest.mark.asyncio
    async def test_tools_have_schemas(self) -> None:
        tools = await list_tools()
        for tool in tools:
            assert "type" in tool.inputSchema
            assert tool.inputSchema["type"] == "object"


class TestCallToolCheck:
    @pytest.mark.asyncio
    @patch("freshstate.freshness._get_last_modified")
    async def test_check_returns_json(self, mock_git: ..., git_repo: Path) -> None:
        mock_git.return_value = datetime.now(tz=timezone.utc)

        result = await call_tool("freshstate_check", {"repo_path": str(git_repo)})

        assert len(result) == 1
        data = json.loads(result[0].text)
        assert "freshness" in data
        assert "rules" in data
        assert "summary" in data

    @pytest.mark.asyncio
    @patch("freshstate.freshness._get_last_modified")
    async def test_check_file(self, mock_git: ..., git_repo: Path) -> None:
        mock_git.return_value = datetime.now(tz=timezone.utc)

        result = await call_tool(
            "freshstate_check_file",
            {"file_path": "README.md", "max_age": "7d", "repo_path": str(git_repo)},
        )

        assert len(result) == 1
        data = json.loads(result[0].text)
        assert data["file_path"] == "README.md"
        assert "is_stale" in data


class TestCallToolInit:
    @pytest.mark.asyncio
    async def test_init_creates_config(self, tmp_path: Path) -> None:
        target = tmp_path / "new-config.yml"
        result = await call_tool("freshstate_init", {"path": str(target)})

        data = json.loads(result[0].text)
        assert data["created"] is True
        assert target.exists()

    @pytest.mark.asyncio
    async def test_init_no_overwrite(self, tmp_path: Path) -> None:
        target = tmp_path / "existing.yml"
        target.write_text("existing content")

        result = await call_tool("freshstate_init", {"path": str(target)})

        data = json.loads(result[0].text)
        assert data["created"] is False
        assert target.read_text() == "existing content"


class TestCallToolCheckRule:
    @pytest.mark.asyncio
    @patch("freshstate.rules._get_files_in_commit")
    @patch("freshstate.rules._get_last_commit_hash")
    async def test_check_rule(
        self, mock_hash: ..., mock_files: ..., git_repo: Path
    ) -> None:
        mock_hash.return_value = "abc123"
        mock_files.return_value = ["README.md"]

        result = await call_tool(
            "freshstate_check_rule",
            {
                "trigger_file": "README.md",
                "then_also": ["CHANGELOG.md"],
                "within": "same_commit",
                "repo_path": str(git_repo),
            },
        )

        data = json.loads(result[0].text)
        assert "passed" in data
        assert data["passed"] is False
        assert "CHANGELOG.md" in data["missing_files"]


class TestCallToolUnknown:
    @pytest.mark.asyncio
    async def test_unknown_tool(self) -> None:
        result = await call_tool("nonexistent_tool", {})
        assert "Unknown tool" in result[0].text


class TestPathTraversal:
    @pytest.mark.asyncio
    async def test_check_rule_rejects_trigger_traversal(self, git_repo: Path) -> None:
        result = await call_tool(
            "freshstate_check_rule",
            {
                "trigger_file": "../../../etc/passwd",
                "then_also": ["README.md"],
                "within": "same_commit",
                "repo_path": str(git_repo),
            },
        )
        assert "Error" in result[0].text

    @pytest.mark.asyncio
    async def test_check_rule_rejects_then_also_traversal(self, git_repo: Path) -> None:
        result = await call_tool(
            "freshstate_check_rule",
            {
                "trigger_file": "README.md",
                "then_also": ["../../../etc/shadow"],
                "within": "same_commit",
                "repo_path": str(git_repo),
            },
        )
        assert "Error" in result[0].text

    @pytest.mark.asyncio
    async def test_init_rejects_path_traversal(self, tmp_path: Path) -> None:
        result = await call_tool(
            "freshstate_init",
            {"path": str(tmp_path / ".." / ".." / "evil.yml")},
        )
        assert "Error" in result[0].text


class TestCallToolErrors:
    @pytest.mark.asyncio
    async def test_check_missing_config(self, tmp_path: Path) -> None:
        result = await call_tool(
            "freshstate_check",
            {"repo_path": str(tmp_path), "config_path": "nonexistent.yml"},
        )
        assert "Error" in result[0].text

    @pytest.mark.asyncio
    async def test_check_file_invalid_duration(self, tmp_path: Path) -> None:
        result = await call_tool(
            "freshstate_check_file",
            {"file_path": "README.md", "max_age": "invalid"},
        )
        assert "Error" in result[0].text
