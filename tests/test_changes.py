"""Exercise handshake-era change notifications over standalone GET SSE streams."""

import asyncio
import json
from contextlib import asynccontextmanager, suppress
from unittest.mock import AsyncMock

import httpx
import pytest
from test_catalog import owned
from test_http import context, headers, initialize, rpc
from toolframe_sdk import PluginError

from toolframe_mcp.plugin import McpProvider

TOOLS = "notifications/tools/list_changed"
RESOURCES = "notifications/resources/list_changed"
PROMPTS = "notifications/prompts/list_changed"


def selection(description="One note"):
    return [
        owned("get"),
        owned(
            "item",
            "mcp.resource_template",
            name="item",
            description=description,
            uri_template="notes://items/{id}",
            mime_type="text/plain",
            service="books.data",
            method="get",
        ),
        owned(
            "ask",
            "mcp.prompt",
            name="ask",
            description="Review",
            arguments=[],
            messages=[{"role": "user", "text": "Review"}],
        ),
    ]


@pytest.fixture
async def host():
    runtime = context(2)
    grants = {"reader": [], "hidden": []}

    async def verify(reference, *, epoch):
        if reference not in grants:
            raise PluginError("invalid_credentials", "Revoked")
        return {
            "issuer": "core",
            "principal": {"credential_id": reference, "scopes": []},
            "resources": grants[reference],
        }

    runtime.mcp_access = AsyncMock(side_effect=verify)
    provider = McpProvider(runtime)
    await provider.prepare([], "initial")
    await provider.commit("initial")
    await provider.activate()
    try:
        async with httpx.AsyncClient(
            base_url=provider.server.url, trust_env=False, timeout=4
        ) as client:
            yield client, provider, grants
    finally:
        await provider.dispose()


@asynccontextmanager
async def listen(client, auth):
    queue = asyncio.Queue()
    async with client.stream("GET", "/mcp", headers=auth, timeout=None) as stream:
        assert stream.status_code == 200
        assert stream.headers["content-type"].startswith("text/event-stream")

        async def collect():
            async for line in stream.aiter_lines():
                if line.startswith("data: ") and line[6:]:
                    await queue.put(json.loads(line[6:]))

        task = asyncio.create_task(collect())
        try:
            yield queue
        finally:
            task.cancel()
            with suppress(asyncio.CancelledError):
                await task


async def next_change(queue):
    event = await asyncio.wait_for(queue.get(), 2)
    assert set(event) <= {"jsonrpc", "method", "params"}
    assert not event.get("params")
    return event["method"]


async def publish(provider, grants, epoch, items):
    grants["reader"] = [item.key for item in items]
    await provider.prepare(items, epoch)
    await provider.commit(epoch)
    await provider.published(epoch)


async def test_handshake_advertises_only_the_supported_changes(host):
    client, provider, _ = host
    result = await rpc(
        client,
        headers("reader"),
        "initialize",
        {
            "protocolVersion": "2025-11-25",
            "capabilities": {},
            "clientInfo": {"name": "test", "version": "1"},
        },
    )
    caps = result["result"]["capabilities"]
    for group in ["tools", "resources", "prompts"]:
        assert caps[group]["listChanged"] is True
    assert not caps["resources"]["subscribe"]
    assert "completions" not in caps
    assert (await provider.health())["mcp_list_changed"] is True


async def test_visible_changes_only_after_publication_in_the_same_session(host):
    client, provider, grants = host
    reader, hidden = (
        await initialize(client, "reader"),
        await initialize(client, "hidden"),
    )
    async with listen(client, reader) as seen, listen(client, hidden) as forbidden:
        items = selection()
        grants["reader"] = [item.key for item in items]
        await provider.prepare(items, "abort")
        await provider.abort("abort")
        with pytest.raises(PluginError):
            await provider.prepare([items[0], items[0]], "bad")
        await provider.prepare(items, "add")
        await provider.commit("add")
        await asyncio.sleep(0.08)
        assert seen.empty() and forbidden.empty()
        await provider.published("add")
        assert {await next_change(seen) for _ in range(3)} == {
            TOOLS,
            RESOURCES,
            PROMPTS,
        }
        assert (await rpc(client, reader, "tools/list"))["result"]["tools"][0][
            "name"
        ] == "books__get"
        await publish(provider, grants, "unchanged", selection())
        await publish(provider, grants, "updated", selection("New title"))
        assert await next_change(seen) == RESOURCES
        templates = (await rpc(client, reader, "resources/templates/list"))["result"][
            "resourceTemplates"
        ]
        assert templates[0]["description"] == "New title"
        await publish(provider, grants, "disable", [])
        assert {await next_change(seen) for _ in range(3)} == {
            TOOLS,
            RESOURCES,
            PROMPTS,
        }
        assert not (await rpc(client, reader, "prompts/list"))["result"]["prompts"]
        await asyncio.sleep(0.08)
        assert forbidden.empty() and seen.empty()


async def test_revoked_get_and_reconnection_do_not_replay(host):
    client, provider, grants = host
    reader = await initialize(client, "reader")
    async with listen(client, reader) as stream:
        await publish(provider, grants, "add", selection())
        assert {await next_change(stream) for _ in range(3)} == {
            TOOLS,
            RESOURCES,
            PROMPTS,
        }
    await publish(provider, grants, "between", [])
    async with listen(client, reader) as fresh:
        assert not (await rpc(client, reader, "tools/list"))["result"]["tools"]
        await publish(provider, grants, "enable", selection())
        assert {await next_change(fresh) for _ in range(3)} == {
            TOOLS,
            RESOURCES,
            PROMPTS,
        }
        del grants["reader"]
        await provider.prepare([], "revoke")
        await provider.commit("revoke")
        await provider.published("revoke")
        await asyncio.sleep(0.15)
        assert fresh.empty()
        await rpc(client, reader, "tools/list", status=401)


async def test_slow_authorization_never_blocks_commit_or_sends_old_snapshots(host):
    client, provider, grants = host
    reader = await initialize(client, "reader")
    async with listen(client, reader) as stream:
        started, release = asyncio.Event(), asyncio.Event()
        verify = provider.context.mcp_access.side_effect

        async def blocked(token, *, epoch):
            result = await verify(token, epoch=epoch)
            if epoch == "late":
                started.set()
                await release.wait()
            return result

        provider.context.mcp_access.side_effect = blocked
        await asyncio.wait_for(publish(provider, grants, "late", selection()), 0.3)
        await asyncio.wait_for(started.wait(), 1)
        await asyncio.wait_for(publish(provider, grants, "empty", []), 0.3)
        release.set()
        await asyncio.sleep(0.12)
        assert stream.empty()
        await publish(provider, grants, "new", selection())
        assert {await next_change(stream) for _ in range(3)} == {
            TOOLS,
            RESOURCES,
            PROMPTS,
        }
    assert (await client.delete("/mcp", headers=reader)).status_code == 200
    assert not provider.changes.sessions


async def test_idle_stream_records_expire_and_open_streams_survive(host):
    client, provider, grants = host
    provider.changes.timeout = 0.1
    active = await initialize(client, "reader")
    idle = await initialize(client, "hidden")
    async with listen(client, active) as stream:
        await asyncio.sleep(0.22)
        assert idle["Mcp-Session-Id"] not in provider.changes.sessions
        assert active["Mcp-Session-Id"] in provider.changes.sessions
        await publish(provider, grants, "add", selection())
        assert {await next_change(stream) for _ in range(3)} == {
            TOOLS,
            RESOURCES,
            PROMPTS,
        }
    await asyncio.sleep(0.22)
    assert not provider.changes.sessions


async def test_only_committed_visible_descriptors_trigger_changes(host):
    client, provider, grants = host
    auth = await initialize(client, "reader")
    async with listen(client, auth) as stream:
        items = selection()
        await publish(provider, grants, "add", items)
        assert {await next_change(stream) for _ in range(3)} == {
            TOOLS,
            RESOURCES,
            PROMPTS,
        }
        changed_backend = [i.model_copy(update={"generation": "new"}) for i in items]
        changed_backend[-1].resource.data["messages"][0]["text"] = "New backend"
        await publish(provider, grants, "backend", changed_backend)
        await provider.published("add")
        await asyncio.sleep(0.1)
        assert stream.empty()
        grants["reader"] = [items[0].key]
        await provider.prepare(items, "partial")
        await provider.commit("partial")
        await provider.published("partial")
        assert {await next_change(stream) for _ in range(2)} == {RESOURCES, PROMPTS}
        items[1].resource.data["description"] = "Hidden change"
        await provider.prepare(items, "redacted")
        await provider.commit("redacted")
        await provider.published("redacted")
        await asyncio.sleep(0.12)
        assert stream.empty()


def test_modern_discovery_does_not_advertise_subscription_streams():
    from toolframe_mcp.changes import CatalogServer

    server = CatalogServer(
        "test",
        on_list_tools=AsyncMock(),
        on_list_resources=AsyncMock(),
        on_list_prompts=AsyncMock(),
    )
    caps = server.get_capabilities(protocol_version="2026-07-28")
    assert not caps.resources.subscribe
    assert not any(
        group.list_changed for group in (caps.tools, caps.resources, caps.prompts)
    )
