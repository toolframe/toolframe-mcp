# Switch an existing app from FastMCP to Toolframe MCP

Use this procedure when the app already has `[plugins.fastmcp]`, including
apps created from an Entry Register template that selects FastMCP. Existing
apps keep that choice until an operator changes the configuration. The
destination is the same public `/mcp` endpoint. Each restart interrupts
requests and requires clients to initialize new sessions.

Rehearse on an isolated copy first. Allow a maintenance window for worker
preparation, checks and a possible restore. Pause writes and credential
changes until you accept the new deployment. A snapshot restore loses changes
made after the snapshot, including revocations. If writes must continue,
arrange a consistent recovery and reconciliation plan before proceeding.

## 1. Record the current deployment

Use absolute paths. Set `APP` to the existing home, `PREVIOUS` to its Core
virtual environment, `OLD_WHEELS` to its original wheel directory, `WHEELS`
to a separate directory for the new builds, `NEXT` to a new virtual
environment and `BACKUP` to a new private directory outside the app. Use the
same user, runtime settings, service environment and home throughout. Run
checks from a second terminal while Core is serving.

```sh
"$PREVIOUS/bin/toolframe-core" --home "$APP" status --json
"$PREVIOUS/bin/toolframe-core" --home "$APP" plugin status fastmcp --json --check
shasum -a 256 "$OLD_WHEELS"/*.whl
```

Keep the output private. Record the application ID, origin, enabled plugins,
current candidates and artifact hashes in `toolframe.lock`, active MCP
provider, dependency graph, bindings, required capabilities, access mode and
auth provider. Inspect the service environment, plugin overrides and FastMCP
dotenv settings. Record the effective idle timeout. Preserve the previous
environment, original wheels, external secrets and startup options.

Initialize a client, list tools and compare a known read with the Dashboard.
For Entry Register use `entry-register__list_entries` with `{}`. Save expected
names, schemas, results and denial behavior with a permitted key and a key
without read access. Keep bearer values out of transcripts. Check public
access only on a disposable deployment configured for it.

Stop Core gracefully with Ctrl+C in the serving terminal and wait for the
workers to exit. Back up all state together. The following commands assume
a local filesystem and a home with all four entries.

```sh
umask 077
mkdir "$BACKUP"
cp -Rp "$APP/toolframe.toml" "$APP/toolframe.lock" "$APP/.toolframe" "$APP/data" "$BACKUP/"
```

Capture any external database, object store or credential store at the same
recovery point using its own backup mechanism. Restrict access to all copies.
Keep the original paths for restoration. Worker environments can contain
absolute paths.

## 2. Check Core with FastMCP still selected

Use Python 3.14. The example starts from published Core 0.9.1, Toolframe SDK
0.4.3 and `toolframe-fastmcp` 0.3.2. The destination uses the **local Core
0.9.1 build with MCP presentation contract 1**, Toolframe SDK 0.4.4 and
`toolframe-mcp` 0.1.0 with `mcp==2.2.0`. Verify the local Core wheel against
its build manifest. The published Core wheel has the same version and lacks
that contract. Keep one matching SDK wheel in the new wheel directory. Retain
the original business wheels and their hashes.

```sh
shasum -a 256 "$WHEELS"/*.whl
uv venv --python 3.14 "$NEXT"
uv pip install --python "$NEXT" "$WHEELS"/toolframe_core-0.9.1-*.whl "$WHEELS"/toolframe_sdk-0.4.4-*.whl
TOOLFRAME_WHEELHOUSE="$WHEELS" "$NEXT/bin/toolframe-core" --home "$APP" serve
```

Leave the original plugin configuration in place. Check the old provider
and repeat the client and Dashboard checks. Resolve any discrepancy before
changing providers. Do not enable plugins using the new declarations yet.

```sh
"$NEXT/bin/toolframe-core" --home "$APP" status --json
"$NEXT/bin/toolframe-core" --home "$APP" plugin status fastmcp --json --check
```

## 3. Switch providers while stopped

Stop Core again. Edit `toolframe.toml` manually. Replace only the old provider
tables. For example, the following app has a 300-second idle timeout.

```toml
[plugins.fastmcp]
source = "wheel:/absolute/path/to/old/toolframe_fastmcp-0.3.2-py3-none-any.whl"
enabled = true

[plugins.fastmcp.config]
session_idle_timeout = 300
```

Use the actual absolute path of the verified new wheel in the replacement.

```toml
[plugins.mcp]
source = "wheel:/absolute/path/to/new/toolframe_mcp-0.1.0-py3-none-any.whl"
enabled = true

[plugins.mcp.config]
session_idle_timeout = 300
```

- `fastmcp` and `mcp` are distinct plugin IDs. `plugin update --source`
  targets one ID and cannot rename it. Enable only one MCP provider.
- Update explicit dependencies, bindings, capability references and scripts
  that select the old plugin ID. Keep the provider kind `mcp`, business
  resource keys, methods and grants unchanged. If a dependency requires the
  old ID and cannot be rebound, stop here and restore the old configuration.
- Replace `TOOLFRAME_PLUGIN__FASTMCP__SESSION_IDLE_TIMEOUT` with
  `TOOLFRAME_PLUGIN__MCP__SESSION_IDLE_TIMEOUT` in the service environment.
  If the previous value came from `FASTMCP_HTTP_SESSION_IDLE_TIMEOUT`, put
  the effective value in the new TOML table. The new override takes priority
  over TOML. The default is 1800 seconds.
- Preserve `[application]`, `[mcp_access]`, the auth plugin, keys, storage,
  public origin and gateway configuration. Keep original wheel sources for
  all other plugins. Core reconciles the lock on startup. Leave recorded
  hashes, worker environments and caches under Core's control.

```sh
TOOLFRAME_WHEELHOUSE="$WHEELS" "$NEXT/bin/toolframe-core" --home "$APP" serve
```

## 4. Verify before resuming writes

```sh
"$NEXT/bin/toolframe-core" --home "$APP" status --json
"$NEXT/bin/toolframe-core" --home "$APP" plugin status mcp --json --check
```

Require a ready app with the same ID and one active MCP provider, `mcp`.
Compare the selected business artifact hashes with the saved values. Use
fresh sessions at the original URL. Compare tool names, default arguments,
results, expected errors, Dashboard records and totals. Check that the
original allowed and denied identities still behave as expected. For a
protected app, a missing credential must fail.

Only after this comparison, optionally add the
[reading-list example](../examples/reading-list/README.md) on the rehearsal
app. Use a disposable grant for its two scopes. Verify the resource reads,
prompt messages, tool result, context update and text fallback. Remove the
example before rollback or after rehearsal.

```sh
"$NEXT/bin/toolframe-core" --home "$APP" plugin disable reading-list --json
"$NEXT/bin/toolframe-core" --home "$APP" plugin remove reading-list --json
```

Refresh the client and confirm the example's tool, resources and prompts
are gone. Revoke disposable credentials. Other new declarations also require
a compatible provider. Withdraw them before returning to FastMCP.

## 5. Roll back

Roll back if readiness, authorization, tool behavior, app identity, business
hashes or data differ unexpectedly. Stop Core and keep clients disconnected.
The following restore assumes the write freeze still holds, a complete
backup, and `SAVED` set to a new private directory on the same filesystem
outside the app. Keep any additional home files with the stopped copy and
restore required deployment files alongside the four entries below.

```sh
umask 077
mv "$APP" "$SAVED"
mkdir "$APP"
cp -Rp "$BACKUP/toolframe.toml" "$BACKUP/toolframe.lock" "$BACKUP/.toolframe" "$BACKUP/data" "$APP/"
```

Restore matching external state and the original environment overrides.
Remove the new timeout override. Start the previous Core environment with
the original wheel directory.

```sh
TOOLFRAME_WHEELHOUSE="$OLD_WHEELS" "$PREVIOUS/bin/toolframe-core" --home "$APP" serve
```

Repeat the checks in step 1 with newly initialized clients. Confirm the app
ID, FastMCP selection, original grants, Dashboard data and tool results.
Resume writes only after checking any changes since the backup, especially
credential revocations. Keep the stopped copy private until recovery has been
confirmed.
