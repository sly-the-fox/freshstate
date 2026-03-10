# Contributing to freshstate

Thank you for your interest in contributing.

## Getting Started

```bash
git clone https://github.com/sly-the-fox/freshstate.git
cd freshstate
pip install -e ".[dev]"
```

## Development

```bash
# Run tests
pytest -v

# Run tests with coverage
pytest --cov=freshstate -v

# Test MCP server (requires mcp extra)
pip install -e ".[mcp,dev]"
pytest tests/test_mcp_server.py -v
```

## Pull Requests

1. Fork the repo and create a branch from `main`
2. Add tests for new functionality
3. Ensure `pytest` passes
4. Submit a PR with a clear description

## Issues

Use the issue templates for bug reports and feature requests. For questions, start a discussion.

## Code Style

- Target Python 3.12+
- Keep functions focused and well-named
- Add docstrings to public APIs
