# Changelog

All notable changes to this project are documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

### Added
- Initial repo scaffold: README, license, CI, project structure
- Documentation skeletons: architecture, MCP tools, Claude Code integration
- Control plane: workspace lifecycle API + `chompute` CLI (`auth`, `workspace`, `inspect`)
- Node registry, registration/heartbeat routes, internal status reporting
- Minimal stdio MCP server with `shell.exec` + `filesystem.*` tools
- `chompute-node` agent that reconciles workspace state with the API
- API WebSocket proxy at `/v1/workspaces/{name}/mcp` bridging to per-workspace MCP subprocesses
- `chompute mcp connect <name>` — stdio↔WSS bridge for Claude Code
- `chompute mcp-config <name> --client claude-code` — writes Claude Code MCP server entry

[Unreleased]: https://github.com/Saharsh1005/chompute-workspaces/compare/HEAD...HEAD
