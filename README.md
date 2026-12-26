<p align="center">
<picture>
  <source media="(prefers-color-scheme: dark)" srcset="https://raw.githubusercontent.com/toolframe/toolframe-mcp/main/docs/assets/readme-banner-dark.png">
  <source media="(prefers-color-scheme: light)" srcset="https://raw.githubusercontent.com/toolframe/toolframe-mcp/main/docs/assets/readme-banner-light.png">
  <img src="https://raw.githubusercontent.com/toolframe/toolframe-mcp/main/docs/assets/readme-banner-light.png" alt="Toolframe MCP — Core checks a reading list request at /mcp and returns text with an optional app view." width="720">
</picture>
</p>

# Toolframe MCP

Serve a Toolframe app's tools, resources, prompts and MCP Apps at `/mcp` over
Streamable HTTP. Core checks access on each request. The `mcp` plugin runs the
[official Python SDK server](https://github.com/modelcontextprotocol/python-sdk/blob/v2.2.0/docs/advanced/low-level-server.md)
in a worker.

[Toolframe Docs](https://toolframe.github.io/toolframe-docs/) · [Examples and guides on GitHub](https://github.com/toolframe/toolframe-mcp#readme)

## Quick start

Use [uv](https://docs.astral.sh/uv/getting-started/installation/) to start a
local app with [Toolframe Core](https://github.com/toolframe/toolframe-core#readme)
0.10.0, Python 3.14 and Toolframe SDK 0.4.4.

```sh
uv tool install 'toolframe==0.10.0'
toolframe --home ./mcp-app init
toolframe --home ./mcp-app serve
```

In a second terminal, enter the app directory and install the provider.
Enable only one MCP provider per app. For an app that already uses FastMCP,
follow the [migration guide](docs/migration.md).

```sh
cd mcp-app
toolframe plugin add --enable \
  'pypi:toolframe-mcp==0.1.0'
toolframe plugin status mcp --check
toolframe mcp list --json
toolframe mcp resource list --json
toolframe mcp prompt list --json
```

The lists are empty until a plugin publishes items you can access. After
installing the [Reading list example](examples/reading-list/README.md),
run these commands from the app directory to list the tool and get three
stories with their reading times.

```sh
toolframe mcp list --json
printf '%s\n' '{}' |
  toolframe mcp call \
    reading-list__list --stdin --json
```

By default, clients can connect to `http://127.0.0.1:9876/mcp` without a
key. For a protected app, supply a bearer key to the client or set
`TOOLFRAME_MCP_KEY` for the CLI process. See
[Core's MCP access guide](https://github.com/toolframe/toolframe-core/blob/main/docs/mcp-authentication.md).

## What clients can use

- **Tools.** `tools/list` and `tools/call` preserve `mcp.tool` names, schemas,
  defaults, JSON results and errors. Set `result_format="mcp"` to separate
  text, public structured data and component metadata.
- **Resources.** `resources/list` and `resources/read` expose named URIs backed
  by packaged text, binary assets or a read-only business method. A packaged
  `ui://` resource belongs to one tool in the same plugin.
- **URI templates.** Discover templates with `resources/templates/list`.
  Pass an expanded URI to `resources/read` to call a read-only business method.
- **Prompts.** `prompts/list` and `prompts/get` expose named prompts with
  declared string arguments. Messages can be static or come from a read-only
  business method.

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

For clients that use the
[Streamable HTTP handshake](https://modelcontextprotocol.io/specification/2025-11-25/basic/transports),
send `initialize` and `notifications/initialized`. Check `listChanged` in
the tools, resources and prompts capabilities. Keep one `GET /mcp` open with
`Accept: text/event-stream`, the returned `Mcp-Session-Id`, the negotiated
`MCP-Protocol-Version` and the same bearer credential when protected.
Keep sending requests by POST on that session.

When a notification arrives, refresh the affected lists from the first page.

- After `notifications/tools/list_changed`, call `tools/list`.
- After `notifications/resources/list_changed`, call both `resources/list`
  and `resources/templates/list`.
- After `notifications/prompts/list_changed`, call `prompts/list`.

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

Run the checks from the repository root with Python 3.14 and uv.

```sh
uv venv --python 3.14
uv pip install --python .venv \
  --no-sources -e . --group dev
.venv/bin/ruff check src tests
.venv/bin/ruff format --check src tests
.venv/bin/python -m pytest -q
```

The provider pins `mcp==2.2.0` and has no FastMCP dependency. The tests
exercise a live private HTTP listener, catalog publication and client sessions.
The example host separately exercises Core's public URL.

## License

[Apache 2.0](LICENSE), with [NOTICE](NOTICE).
