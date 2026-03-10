# Changelog

## [0.2.1] — 2026-03-09

### Security
- Symlink loop protection in glob resolution
- MCP path traversal validation in check_rule and init handlers

### Fixed
- Malformed YAML config now shows clean error instead of traceback
- Version CLI output now correctly reports current version

## [0.2.0] — 2026-03-09

### Added
- MCP server with 4 tools: freshstate_check, freshstate_check_file, freshstate_check_rule, freshstate_init
- `freshstate-mcp` entry point for MCP stdio transport
- Optional `mcp` dependency group (`pip install freshstate[mcp]`)

### Security
- Path traversal prevention in all config path fields
- DoS protection: N_commits capped at 1000
- Non-git repo detection with clear error message (exit code 2)

### Fixed
- Glob `**` patterns now work correctly (switched from fnmatch to PurePosixPath.match)
- Replaced bare assertion with defensive guard in rule engine

### Changed
- Removed unused `gitpython` dependency (uses subprocess directly)

## [0.1.0] - 2026-03-09

### Added
- `.freshstate.yml` configuration file format with three sections: `files`, `rules`, `owners`
- Git-based freshness detection using commit timestamps
- Cross-reference rule engine with `same_commit` and `N_commits` windows
- Ownership declarations with checklists
- CLI with `freshstate check` and `freshstate init` commands
- Text reporter with color-coded output
- JSON reporter for machine-readable output
- CI reporter with GitHub Actions annotations and exit codes
- Glob pattern support for file paths
- Duration parsing (hours, days, weeks)
