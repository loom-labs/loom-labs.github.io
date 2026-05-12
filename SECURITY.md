# Security Policy

## Supported versions

Chompute Workspaces is **pre-alpha** (`0.x`). Only the latest minor release receives security fixes.

| Version | Supported |
|---------|-----------|
| `0.1.x` | ✓         |
| `< 0.1` | ✗         |

## Reporting a vulnerability

**Please do not file public GitHub issues for security vulnerabilities.**

Use GitHub's private vulnerability reporting:

1. Go to the [Security tab](https://github.com/Saharsh1005/chompute-workspaces/security).
2. Click **Report a vulnerability** and fill in the form.

Or email the maintainer directly at the address listed on the GitHub profile.

Please include:

- A description of the vulnerability and its impact.
- Steps to reproduce (a minimal proof-of-concept where possible).
- The affected version / commit hash.
- Any mitigations you've identified.

## Response expectations

This is a solo-maintained pre-alpha project. Realistic timelines:

- **Acknowledgement:** within 7 days.
- **Initial assessment:** within 14 days.
- **Fix or mitigation:** depends on severity; coordinated disclosure preferred.

## Scope

In scope for this repo:

- The `chompute` CLI, API gateway, node agent, and MCP server in `src/chompute/`.
- Default configuration shipped in the repo.

Out of scope:

- Vulnerabilities in upstream dependencies (please report to the upstream project).
- Configuration mistakes in a user's own deployment.
- Issues that require physical access to a node or stolen credentials.
