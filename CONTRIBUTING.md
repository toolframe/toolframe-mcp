# Contributing to Toolframe MCP

Use Python 3.14.7 and uv 0.12.8. Run the provider tests from the repository root.

```sh
uv venv --python 3.14.7
uv pip install --python .venv --no-sources -e . --group dev
.venv/bin/python -m pytest -q
```

The HTTP tests start private loopback listeners on dynamically assigned ports.
They need no running Toolframe application.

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
new commits again on pushes to `main`. Its required check names are
`branch-policy`, `code-quality` and `commit-policy`.
