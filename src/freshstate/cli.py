"""Click-based CLI for freshstate."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import click
import yaml

from freshstate import __version__
from freshstate.config import load_config
from freshstate.freshness import check_freshness
from freshstate.reporters.ci import format_ci_annotations, get_exit_code
from freshstate.reporters.json_reporter import format_json_report
from freshstate.reporters.text import format_text_report
from freshstate.rules import check_rules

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

# rules:
#   - name: readme-changelog-sync
#     when: README.md
#     then_also:
#       - CHANGELOG.md
#     within: 3_commits
#     severity: warning

# owners:
#   - files:
#       - "docs/*.md"
#     owner: docs-team
#     checklist:
#       - "Updated table of contents"
#       - "Checked for broken links"
"""


@click.group()
@click.version_option(version=__version__)
def cli() -> None:
    """Freshstate — Keep your AI workspace docs fresh.

    Track document freshness, enforce cross-file consistency,
    and prevent stale docs in AI-assisted codebases.
    """


@cli.command()
@click.option(
    "--config",
    "-c",
    "config_path",
    default=_DEFAULT_CONFIG,
    help=f"Path to config file (default: {_DEFAULT_CONFIG})",
    type=click.Path(),
)
@click.option(
    "--ci",
    "ci_mode",
    is_flag=True,
    default=False,
    help="CI mode: exit code 1 on error/critical findings, GitHub annotations output",
)
@click.option(
    "--json",
    "json_mode",
    is_flag=True,
    default=False,
    help="Output results as JSON",
)
@click.option(
    "--repo",
    "repo_path",
    default=".",
    help="Path to git repository root (default: current directory)",
    type=click.Path(exists=True),
)
def check(
    config_path: str,
    ci_mode: bool,
    json_mode: bool,
    repo_path: str,
) -> None:
    """Run freshness checks and cross-reference rules."""
    # Resolve paths
    repo = Path(repo_path).resolve()

    # Validate git repository
    git_check = subprocess.run(
        ["git", "rev-parse", "--git-dir"],
        cwd=str(repo),
        capture_output=True,
        check=False,
    )
    if git_check.returncode != 0:
        click.echo(
            click.style(f"Error: {repo} is not a git repository.", fg="red"),
            err=True,
        )
        sys.exit(2)

    cfg_path = Path(config_path)
    if not cfg_path.is_absolute():
        cfg_path = repo / cfg_path

    # Load config
    try:
        config = load_config(cfg_path)
    except FileNotFoundError:
        click.echo(
            click.style(
                f"Config file not found: {cfg_path}\n"
                f"Run 'freshstate init' to create one.",
                fg="red",
            ),
            err=True,
        )
        sys.exit(2)
    except ValueError as exc:
        click.echo(
            click.style(f"Config error: {exc}", fg="red"),
            err=True,
        )
        sys.exit(2)
    except yaml.YAMLError as exc:
        click.echo(
            click.style(f"Config error: invalid YAML — {exc}", fg="red"),
            err=True,
        )
        sys.exit(2)

    # Run checks
    freshness_results = check_freshness(config, repo)
    rule_results = check_rules(config, repo)

    # Output
    if json_mode:
        click.echo(format_json_report(freshness_results, rule_results))
    elif ci_mode:
        annotations = format_ci_annotations(freshness_results, rule_results)
        if annotations:
            click.echo(annotations)
        # Also print summary to stderr
        stale = sum(1 for r in freshness_results if r.is_stale)
        violated = sum(1 for r in rule_results if not r.passed)
        click.echo(
            f"freshstate: {len(freshness_results)} files checked, "
            f"{stale} stale, {violated} rules violated",
            err=True,
        )
    else:
        click.echo(format_text_report(freshness_results, rule_results))

    # Exit code
    if ci_mode:
        sys.exit(get_exit_code(freshness_results, rule_results))


@cli.command()
@click.option(
    "--path",
    "output_path",
    default=_DEFAULT_CONFIG,
    help=f"Output path (default: {_DEFAULT_CONFIG})",
    type=click.Path(),
)
@click.option(
    "--force",
    is_flag=True,
    default=False,
    help="Overwrite existing config file",
)
def init(output_path: str, force: bool) -> None:
    """Create a starter .freshstate.yml configuration file."""
    target = Path(output_path)

    if target.exists() and not force:
        click.echo(
            click.style(
                f"Config file already exists: {target}\n"
                f"Use --force to overwrite.",
                fg="yellow",
            ),
            err=True,
        )
        sys.exit(1)

    target.write_text(_STARTER_CONFIG)
    click.echo(
        click.style(f"Created {target}", fg="green", bold=True)
    )
    click.echo("Edit the file to configure your freshness rules, then run:")
    click.echo(f"  freshstate check")
