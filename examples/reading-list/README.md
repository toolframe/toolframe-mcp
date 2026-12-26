# Reading list

This standalone business plugin serves three fictional stories. Its tool
returns a readable list, a `books` array and component-only cover styles.
Selecting a story sends one text update to the host's model context. The
plugin exposes no write operation.

## Install the example

Use the [provider setup](../../README.md) on a disposable loopback app.
From this directory, set `WHEELS` to the same absolute wheel directory
and `APP` to the app home. Use pnpm 11 and Python 3.14.

```sh
pnpm install --frozen-lockfile
pnpm build
uv build --wheel --out-dir "$WHEELS"
toolframe-core --home "$APP" plugin add "$WHEELS/toolframe_example_reading_list-0.1.0-py3-none-any.whl" --enable
```

The build bundles the Apps SDK and the component into one UTF-8 file.
The wheel includes that file, a text guide and a four-byte binary sample.
The worker checks the packaged assets before publication.

| Grant | Available operations |
| --- | --- |
| `reading-list.read` | Read `reading://list/guide`, `reading://list/sample` and `reading://list/summary`. Get `explore` or `discuss` with a `topic` string. |
| Both `reading-list.read` and `reading-list.preview` | Also call `reading-list__list` with `{}` and read `ui://reading-list/list.html`. |

The [plugin definition](src/reading_list/__init__.py) shows static and dynamic
sources. The [view](view.js) uses the
[MCP Apps SDK](https://modelcontextprotocol.io/extensions/apps/build).
A host without context updates can still display the list.

## Exercise the browser host

Set `MCP_URL` to the running app's loopback endpoint. On protected apps,
supply `MCP_BEARER` through your environment using a disposable key with both
grants. The host uses the credential only for the MCP connection. Install
Playwright's Chromium and recording support with `pnpm exec playwright install chromium`
or use an installed Chrome channel with Playwright's video encoder available.

```sh
MCP_URL=http://127.0.0.1:19467/mcp CHROME_CHANNEL=chrome pnpm test:host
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
