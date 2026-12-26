# Toolframe MCP

Expose a Toolframe application's authorized tools, resources, prompts and MCP
Apps at its existing `/mcp` URL. The `mcp` plugin runs the
[official Python SDK server](https://github.com/modelcontextprotocol/python-sdk/blob/v2.2.0/docs/advanced/low-level-server.md)
in a Toolframe worker. Core controls the public listener and access policy.

## Start with a new app

Use Python 3.14, a Core build with MCP presentation contract 1 and the matching
Toolframe SDK 0.4.4 wheel. Set `WHEELS` to the absolute directory containing
those wheels. Build this provider from the repository root.

```sh
uv build --no-sources --wheel --out-dir "$WHEELS"
```

Start Core with `TOOLFRAME_WHEELHOUSE="$WHEELS"`. In a second terminal set
`APP` to the app home. With the matching Core environment active and no other
MCP provider enabled, run the following commands.

```sh
toolframe-core --home "$APP" plugin add "$WHEELS/toolframe_mcp-0.1.0-py3-none-any.whl" --enable
toolframe-core --home "$APP" plugin status mcp --json --check
```

Connect a Streamable HTTP client to the origin printed by Core plus `/mcp`.
Use an MCP bearer credential for a protected app. List tools and call an
authorized operation such as `entry-register__list_entries`. Empty lists are
valid. See [Switch an existing app](docs/migration.md) for FastMCP deployments
and [Reading list](examples/reading-list/README.md) for a runnable MCP App.

## What clients can use

| Operation | Contract |
| --- | --- |
| `tools/list` and `tools/call` | Existing `mcp.tool` names, schemas, defaults, JSON results and errors. An explicit `result_format="mcp"` separates text, public structured data and component metadata. |
| `resources/list` and `resources/read` | Named URIs backed by packaged text, binary assets or a read-only business method. A packaged `ui://` resource belongs to one tool in the same plugin. |
| `resources/templates/list` | Discover URI templates separately. Read an expanded URI with `resources/read` to call a read-only business method. |
| `prompts/list` and `prompts/get` | Named prompts with declared string arguments, static messages or a read-only business method. |

Follow `nextCursor` until absent. Each page contains up to 100 visible items.
Restart listing when the catalog or your grants change. Resource
subscriptions and completions are unsupported.

For a template such as `notes://items/{id}`, send `notes://items/A%201` to
`resources/read`. The declared method receives `{"id": "A 1"}`. The response
retains the concrete URI and declared MIME type. Use one variable per path
segment with percent-encoded UTF-8 values. The server never fetches the URI.
An app with no visible templates returns an empty `resourceTemplates` list.

An Apps host can read `_meta.ui.resourceUri` and display the packaged HTML.
To request a border and background for one view, set `"prefersBorder": True`
in the `ui://` resource’s `Resource.data`. Both `resources/list` and
`resources/read` return `_meta.ui.prefersBorder` for each view. Omitting the
key or setting it to `False` sends an explicit `false`. The host decides the
final appearance.

A text client receives the tool's text. Component metadata goes to clients
and must contain no secrets. Existing business dictionaries retain all keys.

## Follow catalog changes

Use a matching Core and SDK build with live MCP catalog support. With the
[Streamable HTTP handshake](https://modelcontextprotocol.io/specification/2025-11-25/basic/transports),
send `initialize` and `notifications/initialized`. Check `listChanged` in
the tools, resources and prompts capabilities. Keep one `GET /mcp` open with
`Accept: text/event-stream`, the returned `Mcp-Session-Id`, the negotiated
`MCP-Protocol-Version` and the same bearer credential when protected.
Keep sending requests by POST on that session.

| Event | Restart these lists from the first page |
| --- | --- |
| `notifications/tools/list_changed` | `tools/list` |
| `notifications/resources/list_changed` | `resources/list` and `resources/templates/list` |
| `notifications/prompts/list_changed` | `prompts/list` |

Core checks each request and rechecks the GET credential before a change
is sent. Only visible descriptor changes trigger events. A successful
installation, reload, disable or enable can change several lists. Updates
that only stage a candidate, failed reloads and content-only edits produce
no event. Clients can read current content directly.

Events are best-effort hints and can coalesce. After a GET disconnect,
reopen the stream on the same valid session and refresh all lists. There
is no event replay. Start a new session after a 404, expiry, identity
change, Core restart or provider replacement. Obtain a valid credential
after a 401. A lost response can leave a write outcome unknown. Check the
outcome before retrying. An explicit session DELETE releases its stream.

The SDK's 2026-07-28 protocol uses `subscriptions/listen` for change
delivery. This provider advertises change events only for handshake
sessions. Clients using the newer protocol should refresh lists explicitly.

The idle timeout defaults to 1800 seconds. Set a positive finite
`session_idle_timeout` in `[plugins.mcp.config]` or use the overriding
`TOOLFRAME_PLUGIN__MCP__SESSION_IDLE_TIMEOUT`. The provider does not read
`FASTMCP_*` settings.

## Development

Use a local SDK wheel while developing against unpublished contracts.

```sh
uv venv --python 3.14
uv pip install --python .venv -e . --group dev "$WHEELS"/toolframe_sdk-0.4.4-*.whl
.venv/bin/ruff check src tests
.venv/bin/ruff format --check src tests
.venv/bin/python -m pytest -q
```

The provider pins `mcp==2.2.0` and has no FastMCP dependency. The tests
exercise a live private HTTP listener, catalog publication and client sessions.
The example host separately exercises Core's public URL.
