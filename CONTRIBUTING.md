# Contributing

Thanks for considering a contribution. This is a prototype — APIs are unstable, the test surface is partial, and large refactors are still likely. Bug reports and small focused PRs are most useful right now.

## Development setup

```bash
git clone git@github.com:Saharsh1005/chompute-workspaces.git
cd chompute-workspaces
uv venv && source .venv/bin/activate
uv pip install -e ".[dev]"
pre-commit install
```

Verify everything works:

```bash
ruff check .
ruff format --check .
pytest
```

## Branching

- Never commit to `main` directly.
- Branch names: `<user>/<feat|fix|docs|chore>/<short-desc>`, kebab-case, 2–5 words.
- Branch from the latest `main`: `git checkout main && git pull && git checkout -b ...`.

## Commits

Format:

```
<type>(<scope>): <description>

<optional 2-4 line body>
```

- Title: lowercase, imperative, under ~70 chars.
- Types: `feat`, `fix`, `refactor`, `docs`, `test`, `chore`, `perf`, `ci`.
- Scope: subsystem touched (`cli`, `api`, `node`, `mcp`, `docs`). Optional.
- Body: only when the diff doesn't speak for itself. Architecture notes go in the PR description.

## Pull requests

- Title: lowercase, conventional-commit style. Include `#patch`, `#minor`, or `#major` for the version bump intent.
- Description: linked issue, 2–5 bullet summary, test checkboxes, before/after where relevant.
- Update branch via GitHub's **"Update branch"** (merge), not rebase.
- Address review comments inline with new commits — don't force-push.

## Code style

- Ruff handles formatting and linting. CI will fail on violations.
- Type hints required on public APIs; `mypy --strict` is the target.
- Docstrings exist for callers: params, return, one sentence of context. Don't narrate the implementation.
- Inline comments explain **why**, not **what**. If the code needs prose to explain what it does, refactor it.

## Tests

- New behavior needs a test. Bug fixes need a regression test.
- Mark slow tests with `@pytest.mark.slow`; end-to-end tests with `@pytest.mark.e2e`.
- Don't mock what you can run cheaply. Real sqlite, real subprocesses, real loopback HTTP.

## Architecture changes

Open an issue first, label it `architecture`. Sketch the alternatives, name the tradeoff. Avoid landing speculative abstractions — start with the simplest thing that ships the feature.

## Releasing

Maintainers cut releases. Versioning is semver pre-1.0 — minor bumps may break APIs until V1.
