"""Freshstate MCP Server — expose freshness checks as MCP tools.

Allows AI agents to check document freshness, cross-reference rules,
and manage freshstate configurations via the MCP protocol.

Usage:
    freshstate-mcp          # stdio transport (default)
    pip install freshstate[mcp]  # install with MCP dependencies
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from mcp.server import Server
from mcp.server.stdio import stdio_server
from mcp.types import TextContent, Tool

from freshstate.config import load_config, parse_duration, FileRule, CrossRefRule, FreshstateConfig, _validate_path
from freshstate.freshness import check_freshness, FreshnessResult
from freshstate.reporters.json_reporter import format_json_report
from freshstate.rules import check_rules

server = Server("freshstate")

_DEFAULT_CONFIG = ".freshstate.yml"

_STARTER_CONFIG = """\
# .freshstate.yml — Freshstate configuration
# Docs: https://github.com/sly-the-fox/freshstate

files:
  - path: README.md
    max_age: 30d
    severity: warning

  - path: CHANGELOG.md
    max_age: 30d
    severity: info
"""


def _build_check_schema() -> dict[str, Any]:
    return {
        "type": "object",
        "properties": {
            "config_path": {
                "type": "string",
                "description": f"Path to config file (default: {_DEFAULT_CONFIG})",
            },
            "repo_path": {
                "type": "string",
                "description": "Path to git repository root (default: current directory)",
            },
        },
    }


def _build_check_file_schema() -> dict[str, Any]:
    return {
        "type": "object",
        "properties": {
            "file_path": {
                "type": "string",
                "description": "Path to the file to check (relative to repo root)",
            },
            "max_age": {
                "type": "string",
                "description": "Maximum age threshold (e.g. '7d', '24h', '2w')",
            },
            "repo_path": {
                "type": "string",
                "description": "Path to git repository root (default: current directory)",
            },
        },
        "required": ["file_path", "max_age"],
    }


def _build_check_rule_schema() -> dict[str, Any]:
    return {
        "type": "object",
        "properties": {
            "trigger_file": {
                "type": "string",
                "description": "File whose modification triggers the rule",
            },
            "then_also": {
                "type": "array",
                "items": {"type": "string"},
                "description": "Files that should also be updated",
            },
            "within": {
                "type": "string",
                "description": "'same_commit' or 'N_commits' (e.g. '3_commits')",
            },
            "repo_path": {
                "type": "string",
                "description": "Path to git repository root (default: current directory)",
            },
        },
        "required": ["trigger_file", "then_also", "within"],
    }


def _build_init_schema() -> dict[str, Any]:
    return {
        "type": "object",
        "properties": {
            "path": {
                "type": "string",
                "description": f"Output path for config file (default: {_DEFAULT_CONFIG})",
            },
        },
    }


@server.list_tools()
async def list_tools() -> list[Tool]:
    return [
        Tool(
            name="freshstate_check",
            description=(
                "Run all freshness and cross-reference checks. "
                "Returns a JSON report with stale files and violated rules."
            ),
            inputSchema=_build_check_schema(),
        ),
        Tool(
            name="freshstate_check_file",
            description=(
                "Check a single file's freshness against a max age threshold. "
                "Returns staleness status, age in days, and last modified date."
            ),
            inputSchema=_build_check_file_schema(),
        ),
        Tool(
            name="freshstate_check_rule",
            description=(
                "Check a single cross-reference rule. "
                "Verifies that when a trigger file changes, linked files are also updated."
            ),
            inputSchema=_build_check_rule_schema(),
        ),
        Tool(
            name="freshstate_init",
            description="Create a starter .freshstate.yml configuration file.",
            inputSchema=_build_init_schema(),
        ),
    ]


@server.call_tool()
async def call_tool(name: str, arguments: dict) -> list[TextContent]:
    try:
        if name == "freshstate_check":
            return _handle_check(arguments)
        elif name == "freshstate_check_file":
            return _handle_check_file(arguments)
        elif name == "freshstate_check_rule":
            return _handle_check_rule(arguments)
        elif name == "freshstate_init":
            return _handle_init(arguments)
        else:
            return [TextContent(type="text", text=f"Unknown tool: {name}")]
    except Exception as exc:
        return [TextContent(type="text", text=f"Error: {exc}")]


def _handle_check(arguments: dict) -> list[TextContent]:
    repo_path = Path(arguments.get("repo_path", ".")).resolve()
    config_path = arguments.get("config_path", _DEFAULT_CONFIG)

    cfg_path = Path(config_path)
    if not cfg_path.is_absolute():
        cfg_path = repo_path / cfg_path

    config = load_config(cfg_path)
    freshness_results = check_freshness(config, repo_path)
    rule_results = check_rules(config, repo_path)

    report = format_json_report(freshness_results, rule_results)
    return [TextContent(type="text", text=report)]


def _handle_check_file(arguments: dict) -> list[TextContent]:
    file_path = arguments["file_path"]
    max_age_str = arguments["max_age"]
    repo_path = Path(arguments.get("repo_path", ".")).resolve()

    max_age = parse_duration(max_age_str)

    config = FreshstateConfig(
        file_rules=[FileRule(path=file_path, max_age=max_age)]
    )
    results = check_freshness(config, repo_path)

    if not results:
        data = {"file_path": file_path, "error": "File not found or no match"}
    else:
        r = results[0]
        data = {
            "file_path": r.file_path,
            "is_stale": r.is_stale,
            "age_days": round(r.age_days, 2) if r.age_days is not None else None,
            "last_modified": r.last_modified.isoformat() if r.last_modified else None,
            "exists": r.exists,
            "tracked": r.tracked,
        }

    return [TextContent(type="text", text=json.dumps(data, indent=2))]


def _handle_check_rule(arguments: dict) -> list[TextContent]:
    trigger_file = arguments["trigger_file"]
    then_also = arguments["then_also"]
    within = arguments["within"]
    repo_path = Path(arguments.get("repo_path", ".")).resolve()

    _validate_path(trigger_file)
    for entry in then_also:
        _validate_path(entry)

    rule = CrossRefRule(
        name="ad_hoc_check",
        when=trigger_file,
        then_also=then_also,
        within=within,
    )
    config = FreshstateConfig(cross_ref_rules=[rule])
    results = check_rules(config, repo_path)

    if not results:
        data = {"passed": True, "details": "No results (trigger file may not exist)"}
    else:
        r = results[0]
        data = {
            "passed": r.passed,
            "details": r.details,
            "missing_files": r.missing_files,
        }

    return [TextContent(type="text", text=json.dumps(data, indent=2))]


def _handle_init(arguments: dict) -> list[TextContent]:
    output_path = Path(arguments.get("path", _DEFAULT_CONFIG))

    _validate_path(str(output_path))

    if output_path.exists():
        return [TextContent(
            type="text",
            text=json.dumps({"created": False, "error": f"File already exists: {output_path}"}),
        )]

    output_path.write_text(_STARTER_CONFIG)
    return [TextContent(
        type="text",
        text=json.dumps({"created": True, "path": str(output_path)}),
    )]


async def _run() -> None:
    async with stdio_server() as (read_stream, write_stream):
        await server.run(read_stream, write_stream, server.create_initialization_options())


def main() -> None:
    import asyncio
    asyncio.run(_run())


if __name__ == "__main__":
    main()
