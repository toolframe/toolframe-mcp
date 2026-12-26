# Releasing toolframe-mcp

The PyPI project is `toolframe-mcp`. Publish the required Toolframe SDK on
PyPI before updating the lockfile or validating a release. The provider
version in [pyproject.toml](../pyproject.toml) determines the Git tag and both
archive names.

## Validate a revision

Use a clean checkout with Python 3.14.7, uv 0.12.8, Node.js 24.22.1 and
Corepack. [Reading List](../examples/reading-list/package.json) pins pnpm.
Run from the repository root with a new output directory.

```sh
corepack enable pnpm
bash scripts/validate.sh build/validated
```

[CI](../.github/workflows/ci.yml) runs this check on pull requests and pushes
to `main`. It checks Ruff, exports PyPI dependencies from `uv.lock` and builds
the provider twice with [pinned build dependencies](../scripts/build-constraints.txt).
Each build makes the wheel from its sdist. Both builds must produce identical
bytes. The check starts the installed provider in separate wheel and sdist
environments, runs pytest against the installed wheel and validates the package
metadata, source files, Apache license, notice and Twine rendering.

Keep links to repository files relative in `README.md`. The Hatch metadata
hook expands inline links to GitHub's `blob/main/` URLs for PyPI. The check
renders both archive descriptions with `readme-renderer` and compares them
to the original Markdown, allowing only those link changes. The sdist keeps
the original README.

| Output | Use |
| --- | --- |
| `build/validated/dist/` | Provider wheel and sdist for PyPI |
| `build/validated/example/` | Reading List wheel for Core and Testkit acceptance |

The SDK worker loads the installed example's HTML, guide and binary sample.
The [browser host](../examples/reading-list/README.md#exercise-the-browser-host)
is a separate end-to-end check with a running Core application. Ordinary CI
keeps all files on the runner.

### Intel macOS

The Intel macOS launcher supplies a verified `cryptography` 50.0.2 wheel
for the provider worker. Only Darwin x86_64 requires this version. Without
the pin, the resolver can prefer a newer PyPI source archive over the
launcher's wheel.

For local validation, follow Core's [companion guide](https://github.com/toolframe/toolframe-core/blob/main/docs/intel-companion.md#fetch-and-verify)
and point `TOOLFRAME_WHEELHOUSE` at the directory containing the verified
wheel. The check requires a binary and verifies its [SHA-256](../scripts/intel-companion.txt)
in addition to the PyPI hashes in `uv.lock`.

```sh
export TOOLFRAME_WHEELHOUSE=/path/to/intel-companion
arch -x86_64 /bin/bash scripts/validate.sh build/validated-intel
```

This command also works under Rosetta on Apple Silicon. When Core changes
the companion, update the provider's platform pin, lockfile and wheel hash
together.

## Rebuild the example for a consumer

Pin the full MCP Git commit in the consumer. In a checkout of that commit,
run the following commands to build only the example.

```sh
corepack enable pnpm
revision=$(git rev-parse HEAD)
bash scripts/build_reading_list.sh "$revision" build/example
```

The script extracts the example and Python build constraints from that commit,
installs from the frozen pnpm lock, bundles the App and compares the wheel's
HTML to the build. It prints the source commit and wheel SHA-256. Record both
with the consumer test results. The example is a test fixture and stays out of
the provider archives and PyPI.

## Configure Trusted Publishing

Configure the `pypi` environment in `toolframe/toolframe-mcp` to allow
deployments only from tags matching `v*`.
Register a [PyPI Trusted Publisher](https://docs.pypi.org/trusted-publishers/using-a-publisher/)
for `toolframe-mcp`, using a pending publisher for the first release.

| Setting | Value |
| --- | --- |
| Owner | `toolframe` |
| Repository | `toolframe-mcp` |
| Workflow filename | `publish.yml` |
| Environment | `pypi` |

Only the publishing job receives `id-token: write`. No API token is needed.

## Publish and verify

1. Bring the release PR up to date with `main`. Merge it only after CI and
   [Quality](../.github/workflows/quality.yml) pass on the PR.
2. Confirm that CI and Quality also pass on the resulting `main` commit.
   Record its full SHA and check `project.version` in that commit's `pyproject.toml`.
3. Create and push the exact tag `v<project.version>` on that commit. Verify
   that the remote tag resolves to the recorded SHA. Pushing a tag alone
   never publishes.
4. Manually dispatch [Publish Python distribution](../.github/workflows/publish.yml)
   at the verified tag. For example, run `gh workflow run publish.yml --ref v0.1.0`
   from this repository for version `0.1.0`.
5. The workflow checks the tag against the version and dispatched SHA, verifies
   that the commit is reachable from `origin/main` and reruns CI. If the `pypi`
   environment has required reviewers, obtain their approval after validation.
   The publish job automatically compares the wheel and sdist filenames and
   SHA-256 hashes with the validation results from the same run and attempt,
   then uploads both files to PyPI only if they match.
6. Confirm that `verify-publication` passes. It checks the exact PyPI release,
   downloads both public files and compares their bytes with the validated hashes.

If a check fails after an upload, inspect the files already on PyPI before
retrying. Published files cannot be replaced under the same filename.
