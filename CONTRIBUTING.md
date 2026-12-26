# Contributing to Toolframe MCP

Use Python 3.14.7 and uv 0.12.8. On [Intel macOS](docs/releasing.md#intel-macos),
run the package check with the launcher companion wheel. On other platforms,
run the provider tests from the repository root.

```sh
uv sync --locked --no-sources --python 3.14.7
uv run --locked --no-sources python -m pytest -q
```

The HTTP tests start private loopback listeners on dynamically assigned ports.
They need no running Toolframe application. For a complete package check,
install Node.js 24.22.1 with Corepack, then run the same validation as
[CI](.github/workflows/ci.yml).

```sh
corepack enable pnpm
bash scripts/validate.sh build/validated
```

Choose a new output directory for each run. The `validate (ubuntu-24.04)` check
tests the installed wheel, starts the provider from each archive and verifies
the Reading List example. The output separates the provider archives in `dist/`
from the example wheel in `example/`. See [Releasing toolframe-mcp](docs/releasing.md)
for commit-pinned rebuilds and publication.

## Branches and commits

Use `feat/`, `fix/`, `chore/` or `release/`, followed by lowercase ASCII letters
and digits separated by single hyphens. Release branches may also contain dots
between alphanumeric characters, as in `release/v0.1.0`. The default branch is
`main`.

Write the PR title and each commit as a Conventional Commit. For example,
`test(mcp): check session expiry` works on `chore/session-tests`.
[cchk.toml](cchk.toml) lists the allowed types.

## Local checks

Install [prek](https://prek.j178.dev/) hooks in the checkout where you work.

```sh
uvx prek==0.5.5 install --allow-missing-config
uvx prek==0.5.5 run --all-files
```

The hooks check the current branch, Python lint and formatting, and the commit
message. They leave files unchanged. The [Quality workflow](.github/workflows/quality.yml)
checks the PR source branch, title and incoming commits. It checks the branch and
new commits again on pushes to `main`. Its check names are
`branch-policy`, `code-quality` and `commit-policy`.
