# Reading list

This standalone business plugin serves three fictional stories. Its tool
returns a readable list, a `books` array and component-only cover styles.
Selecting a story sends one text update to the host's model context. The
plugin exposes no write operation.

## Install the example

Start a disposable app on `127.0.0.1` with
[Toolframe MCP](../../README.md) 0.1.0 and Core 0.10.0. If the app uses
FastMCP, [switch providers](../../docs/migration.md) first.

This example ships as source in this repository. From `examples/reading-list`,
use pnpm 11, Python 3.14 and uv. Set `APP` to the absolute app home.
The commands default to the native launcher. If you followed the migration
guide, set `TF="$NEW"` in the same shell before running them.

```sh
TF=${TF:-toolframe}
pnpm install --frozen-lockfile
pnpm build
OUT=$(mktemp -d "$PWD/build/wheels.XXXXXXXX")
uv build --python 3.14 --wheel --out-dir "$OUT"
"$TF" --home "$APP" plugin add "$OUT"/*.whl --enable
"$TF" --home "$APP" plugin status reading-list --check
```

The build bundles the Apps SDK and the component into one UTF-8 file.
The wheel includes that file, a text guide and a four-byte binary sample.
The worker checks the packaged assets before publication.

| Grant | Available operations |
| --- | --- |
| `reading-list.read` | Read `reading://list/guide`, `reading://list/sample` and `reading://list/summary`. Get `explore` or `discuss` with a `topic` string. |
| Both `reading-list.read` and `reading-list.preview` | Also call `reading-list__list` with `{}` and read `ui://reading-list/list.html`. |

For protected MCP, issue a disposable key with both grants after enabling
the plugin. Supply it as `TOOLFRAME_MCP_KEY` for the CLI and as `MCP_BEARER`
for the browser host. Inject it only into the relevant process. Leave both
variables unset for public MCP.

```sh
"$TF" --home "$APP" mcp resource read reading://list/summary --json
printf '%s\n' '{"topic":"water"}' | "$TF" --home "$APP" mcp prompt get discuss --stdin --json
printf '%s\n' '{}' | "$TF" --home "$APP" mcp call reading-list__list --stdin --json
```

Expect `3 stories`, a prompt about water and a list of three books.

The [plugin definition](src/reading_list/__init__.py) shows static and dynamic
sources. The [view](view.js) and [browser host](host.mjs) use the MCP Apps
SDK. A host without context updates can still display the list.

## Exercise the browser host

Export `MCP_URL` with the running app's loopback origin plus `/mcp`, for example
`http://127.0.0.1:9876/mcp`. The host uses the credential only for the MCP
connection. The resize checks run headlessly in Playwright's full Chromium
browser by default. Install it and the video encoder with
`pnpm exec playwright install chromium`. To use an installed Chrome, set
`CHROME_CHANNEL=chrome` and keep Playwright's video encoder available.

```sh
pnpm test:host
```

The test host obtains the descriptor, resource and result through Streamable
HTTP. It passes the result via `AppBridge` to an opaque-origin iframe with
only `allow-scripts`. The fixture CSP allows embedded scripts and styles.
The host blocks external requests and exposes only text context updates.
Use this harness with the trusted sample in an isolated app.

The host saves wide and narrow screenshots, a recording, a text rendering
and an event trace in `build/host/` or `CAPTURE_DIR`. It checks that the
selected row updates model context once, the frame resizes, and neither a
network request nor another tool call follows the selection. This tests the
included host. Other clients choose whether to render Apps.

## Remove the example

```sh
"$TF" --home "$APP" plugin disable reading-list --json
"$TF" --home "$APP" plugin remove reading-list --json
```

Refresh the tool, resource and prompt lists to confirm the example is gone.
Revoke any disposable key and clear it from the client environment.
