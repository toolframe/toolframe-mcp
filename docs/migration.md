# Switch an existing app from FastMCP to Toolframe MCP

Upgrading Core leaves FastMCP in place. Keep it for tools, or switch to the
`mcp` plugin for resources, prompts and MCP Apps. Both providers use the
same public `/mcp` URL. Enable only one at a time. Clients must initialize a
new session after each restart.

This walkthrough keeps the original app home and the published Entry Register
0.4.2 plugin. The business package, records and tool name stay the same.

| Checkpoint | Core | Core's Toolframe SDK | Active provider |
| --- | --- | --- | --- |
| Existing app | 0.9.1 | 0.4.3 | `toolframe-fastmcp==0.3.2` |
| Core upgrade | 0.10.0 | 0.4.4 | `toolframe-fastmcp==0.3.2` |
| Optional switch | 0.10.0 | 0.4.4 | `toolframe-mcp==0.1.0` |

## 1. Prepare a separate Core environment

Rehearse on an isolated deployment first. Use uv and Python 3.14. Keep the
original installation, service account, startup options and secret sources
available for rollback. Use one terminal for the server and one for checks.
Set the same absolute paths in both.

| Variable | Path |
| --- | --- |
| `APP` | Existing application home |
| `PREVIOUS` | Environment for the 0.9.1 command |
| `NEXT` | New virtual environment outside the app home |
| `RECOVERY` | Unused directory name beside the app home |

Choose **one** setup below. Install once, then set `OLD` and `NEW` in both
terminals to the executables for your platform.

### Intel macOS

Use two native launchers in separate, new directories outside `APP`. The
launcher verifies the Intel `cryptography` wheel and makes it available to
the MCP client and plugin workers. Use it for `serve` as well as the client.
Skip the direct Core installation below, which can trigger a source build.

```sh
uv venv --python 3.14 "$PREVIOUS"
uv pip install --python "$PREVIOUS" 'toolframe==0.9.1'
uv venv --python 3.14 "$NEXT"
uv pip install --python "$NEXT" 'toolframe==0.10.0'
OLD="$PREVIOUS/bin/toolframe"
NEW="$NEXT/bin/toolframe"
```

Keep an existing app's `toolframe.lock` and `.toolframe/` intact for the
upgrade and rollback. Before creating a fresh 0.9.1 demo or rebuilding its
FastMCP worker, check `rustc --version` and `cargo --version`. FastMCP can
select `aiofile` 3.14.0, which requires `caio` 1.0.0. That release has no
Intel Mac wheel, so building it from source requires Rust and Cargo.

### Other platforms

Keep the original Core environment. **Only for a fresh rehearsal**, create
`PREVIOUS` at an unused path first.

```sh
uv venv --python 3.14 "$PREVIOUS"
uv pip install --python "$PREVIOUS" 'toolframe-core==0.9.1' 'toolframe-sdk==0.4.3'
```

Install the new host and its MCP client from PyPI. If the original service
uses a native launcher, set `OLD` to its existing executable instead.

```sh
uv venv --python 3.14 "$NEXT"
uv pip install --python "$NEXT" 'toolframe-core[mcp]==0.10.0' 'toolframe-sdk==0.4.4'
OLD="$PREVIOUS/bin/toolframe-core"
NEW="$NEXT/bin/toolframe-core"
```

### Check both versions

Expect 0.9.1 and 0.10.0, respectively. Core installs the new provider in a
separate worker with the Python MCP SDK 2.2.0 when you select it in step 4.

```sh
"$OLD" --version
"$NEW" --version
```

### Optional clean rehearsal

Skip this section for an existing app. For a fresh demo, choose an unused
`APP` path and set `PORT` to a free loopback port.

```sh
"$OLD" --home "$APP" init --template entry-register --host 127.0.0.1 --port "$PORT"
"$OLD" --home "$APP" serve
```

The recipe resolves compatible releases. Check `toolframe.toml` for
`pypi:toolframe-demo-entry-register==0.4.2` and `pypi:toolframe-fastmcp==0.3.2`.
Open the Dashboard at the origin printed by Core and add **Sample A** with
value **12**.

To rehearse protected MCP on this demo, first enable the key provider.

```sh
"$OLD" --home "$APP" plugin add 'pypi:toolframe-mcp-auth==0.3.2' --enable
```

On the Dashboard's **MCP keys** page, create two short-lived keys. Under
**Business permissions**, select only `entry-register.read` for one key and
only `entry-register.write` for the other. Choose **Generate key** and save
each key securely when shown. MCP stays public until you open **MCP access
policy**, select **protected** and choose **Save MCP access policy**.
Revoke both keys when the rehearsal ends.

For scripted setup, send JSON POST requests to
`/_toolframe/v1/mcp-auth/{action}` with the management token as the bearer
credential. Keep request headers and the `create` response out of logs.

| Action | JSON body and result |
| --- | --- |
| `create` | Send `label`, a `scopes` array and a future `expires_at` in Unix seconds for each key. Store the one-time `token` securely and keep `key.id` for revocation. |
| `catalog` | Send `{}` and read `revision`. |
| `policy` | Send `mode` set to `"protected"` and `expected_revision` set to that revision. |
| `revoke` | After rehearsal, send each key's `id` to revoke it. |

## 2. Record the baseline and back up the stopped app

Pause writes, configuration changes and credential changes. With Core 0.9.1
running, wait for the workers to start and check readiness.

```sh
"$OLD" --home "$APP" status --check --json
"$OLD" --home "$APP" plugin status fastmcp --check --json
"$OLD" --home "$APP" plugin status entry-register --check --json
```

Record the application ID, origin, bindings, required capabilities, MCP
access mode and auth provider. Save each active plugin's `artifact_hash`
from `plugins.<id>.current_candidate` in `toolframe.lock`. Record the effective
FastMCP idle timeout, including service and dotenv overrides. Keep these
records private.

### Check management and MCP access separately

Management commands use local control or the app's management token.
An MCP key grants no management access. A management token or Dashboard
sign-in cannot authenticate a protected MCP client. Protecting MCP leaves
Dashboard and public HTTP access policies unchanged.

- **Public MCP** is the recipe default. Leave `TOOLFRAME_MCP_KEY` unset.
  Public mode ignores bearer grants. Keep the existing policy during the move.
- **Protected MCP** requires a valid bearer credential on every request.
  Inject an existing key with `entry-register.read` into
  `TOOLFRAME_MCP_KEY` for the client process only. Keep keys out of command
  arguments, transcripts and logs.

Use the **0.10.0 client** even while 0.9.1 serves the app. It opens a fresh
Streamable HTTP connection to the running app for each command. Core 0.9.1
has no `mcp` subcommand.

```sh
"$NEW" --home "$APP" mcp list --json
"$NEW" --home "$APP" mcp describe entry-register__list_entries --json
printf '%s\n' '{}' | "$NEW" --home "$APP" mcp call entry-register__list_entries --stdin --json
```

Record the tool name, schema, default limit of 50 and result. Match a known
row to the Dashboard. Record the displayed total separately because the
Dashboard can include more rows than the MCP result.

In protected mode, repeat with the restricted key. The list must omit the tool
and the call must return `mcp_tool_unavailable`. Without a key, listing must
fail with `mcp_authentication` (HTTP 401).

### Back up the entire home

Stop Core with Ctrl+C and wait for the workers to exit. Keep clients
disconnected except for verification. For a regular local directory, run
these commands from outside `APP`. Stop if the backup fails.

```sh
umask 077
mkdir "$RECOVERY" && cp -Rp "$APP" "$RECOVERY/original"
```

Check that the copy includes `toolframe.toml`, `toolframe.lock`, `.toolframe/`
and `data/`. Protect the backup as a secret. Snapshot external databases,
object stores, linked data and credential stores at the same recovery point.
Keep the freeze until verification finishes. A restore can lose later writes
and undo revocations.

## 3. Upgrade Core with FastMCP still enabled

Keep `toolframe.toml` unchanged. Start the new Core against the original home.

```sh
"$NEW" --home "$APP" serve
```

In the second terminal, run the checks below and repeat the MCP and Dashboard
checks from step 2.

```sh
"$NEW" --home "$APP" status --check --json
"$NEW" --home "$APP" plugin status fastmcp --check --json
"$NEW" --home "$APP" context --tool entry-register__list_entries --json
```

Expect `presentations.mcp.plugin_id` to be `fastmcp`. The management
`context` shows the published tool and its required scopes. Check each
client's effective grants with `mcp list`. Retained workers may still use
their locked SDK 0.4.3. Compare the business artifact hashes and records
before proceeding. If a check fails, restore the backup in step 5. If the
checks pass and you are keeping FastMCP, resume writes and finish here.

## 4. Switch the provider while stopped

Stop Core again. In `toolframe.toml`, replace the entire `[plugins.fastmcp]`
section and any `[plugins.fastmcp.config]` table with the following provider.
Include the config table only if you want a custom timeout. This example
preserves 300 seconds.

```toml
[plugins.mcp]
source = "pypi:toolframe-mcp==0.1.0"
enabled = true

[plugins.mcp.config]
session_idle_timeout = 300
```

- The plugin IDs differ. `plugin update --source` cannot rename a plugin.
  In `required_capabilities`, change any explicit `"plugin:fastmcp"` to
  `"plugin:mcp"`. Leave `"entry-register/mcp.tool/list_entries"` unchanged.
  Review bindings, dependencies and scripts that select the old ID. Keep
  FastMCP if a dependency requires it.
- Replace `TOOLFRAME_PLUGIN__FASTMCP__SESSION_IDLE_TIMEOUT` with
  `TOOLFRAME_PLUGIN__MCP__SESSION_IDLE_TIMEOUT` in the service environment.
  It overrides TOML. If the old value came from
  `FASTMCP_HTTP_SESSION_IDLE_TIMEOUT`, copy the effective seconds into TOML.
  Toolframe MCP ignores `FASTMCP_*` settings and defaults to 1800 seconds.
- Preserve `[application]`, `[mcp_access]`, the auth provider, grants, storage,
  gateway, business sources and resource keys. Leave `toolframe.lock` and
  worker environments to Core.

Start Core, then run the status commands in the second terminal.

```sh
"$NEW" --home "$APP" serve
```

```sh
"$NEW" --home "$APP" status --check --json
"$NEW" --home "$APP" plugin status mcp --check --json
"$NEW" --home "$APP" plugin status entry-register --check --json
```

Require a ready app with the original ID and `presentations.mcp.plugin_id`
set to `mcp`. Status may still list an inactive `fastmcp` record. Repeat the
MCP and Dashboard checks from step 2 at the original URL with fresh sessions.
Compare business hashes, records, totals, schemas, results and access decisions.
Entry Register still publishes just its existing tool. Resume writes only
after these checks pass.

On a disposable rehearsal app, you can now try the
[reading list](../examples/reading-list/README.md). Set `TF="$NEW"` for its
commands. Remove the example and revoke its test keys afterward. Withdraw
any declarations that require the new provider before returning to FastMCP.

## 5. Restore Core 0.9.1 and FastMCP

If a checkpoint fails, keep writes paused and stop Core. Confirm the backup
is complete and `$RECOVERY/switched` does not exist. Move the stopped home
aside and restore the complete copy at its original path. Worker environments
may contain absolute paths.

```sh
umask 077
mv "$APP" "$RECOVERY/switched" && cp -Rp "$RECOVERY/original" "$APP"
```

After a successful copy, restore matching external state and the previous
service environment, including the old timeout overrides. Remove the new MCP
override. Reconcile any writes and credential changes since the snapshot,
especially revocations, before reopening access.

```sh
"$OLD" --home "$APP" serve
```

Repeat the readiness, MCP and Dashboard checks in step 2 with fresh sessions.
Confirm the app ID, FastMCP selection, grants, business hashes and records
before resuming writes. Keep the stopped copy private until recovery is
confirmed.
