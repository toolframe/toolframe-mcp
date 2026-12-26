"""Real HTTP handshakes, credential isolation and idle expiry."""

import asyncio
import json
from unittest.mock import AsyncMock

import httpx
import pytest
from test_catalog import owned, ui
from toolframe_sdk import PluginError, RuntimeContext

from toolframe_mcp.plugin import McpProvider, plugin

URI = "ui://books/index.html"


def context(timeout=30):
    return RuntimeContext(
        None, plugin_id="mcp", generation="g", config={"session_idle_timeout": timeout}
    )


@pytest.mark.parametrize("value", [0, -2, True, None, float("nan"), float("inf"), "1"])
async def test_invalid_timeout(value):
    with pytest.raises(PluginError, match="finite"):
        await McpProvider(context(value)).activate()


@pytest.fixture
def provider():
    return McpProvider(context(0.55))


@pytest.fixture
async def gateway(provider):
    selected = [
        owned("list", ui_uri=URI, result_format="mcp"),
        ui(),
        owned(
            "ask",
            "mcp.prompt",
            name="ask",
            description="Review",
            arguments=[{"name": "topic", "required": True, "description": "Topic"}],
            messages=[{"role": "user", "text": "Review {topic}"}],
        ),
        owned(
            "image",
            "mcp.resource",
            name="image",
            description="Cover",
            uri="books://items/image",
            mime_type="application/octet-stream",
            encoding="base64",
            path="cover.bin",
        ),
    ]
    grants = {"a": [i.key for i in selected], "b": []}

    async def verify(token, *, epoch):
        if token not in grants:
            raise PluginError("forbidden", "No live request")
        return {
            "principal": {"credential_id": token, "scopes": []},
            "issuer": "core",
            "resources": grants[token],
        }

    async def call(key, method, payload, *, epoch, access_context):
        assert epoch == provider.active.epoch and access_context == "a"
        if key.endswith("/ask"):
            return [{"role": "user", "text": "Review " + payload["topic"]}]
        if key.endswith(("/view", "-view")):
            return "<main>Books</main>"
        if key.endswith("/image"):
            return "AP8="
        return {
            "text": "Books",
            "structuredContent": {"books": []},
            "_meta": {"marker": "ONLY_HERE"},
        }

    runtime = provider.context
    runtime.mcp_access = AsyncMock(side_effect=verify)
    runtime.resource_call = AsyncMock(side_effect=call)
    await provider.prepare(selected, "test")
    await provider.commit("test")
    await provider.activate()
    try:
        async with httpx.AsyncClient(
            base_url=provider.server.url, trust_env=False
        ) as client:
            yield client, grants, runtime
    finally:
        await provider.dispose()


def headers(identity):
    return {
        "Authorization": "Bearer " + identity,
        "Accept": "application/json, text/event-stream",
    }


async def rpc(client, auth, method, params=None, status=200):
    response = await client.post(
        "/mcp",
        headers=auth,
        json={"jsonrpc": "2.0", "method": method, "id": 1, "params": params or {}},
    )
    assert response.status_code == status
    if status != 200:
        return None
    if method == "initialize":
        auth.update(
            {
                "Mcp-Session-Id": response.headers["mcp-session-id"],
                "MCP-Protocol-Version": "2025-11-25",
            }
        )
        r = await client.post(
            "/mcp",
            headers=auth,
            json={"jsonrpc": "2.0", "method": "notifications/initialized"},
        )
        assert r.status_code == 202
    return next(
        json.loads(line[6:])
        for line in response.text.splitlines()
        if line.startswith("data: ")
    )


async def initialize(client, identity):
    auth = headers(identity)
    result = await rpc(
        client,
        auth,
        "initialize",
        {
            "protocolVersion": "2025-11-25",
            "capabilities": {},
            "clientInfo": {"name": "test", "version": "1"},
        },
    )
    caps = result["result"]["capabilities"]
    assert all(group in caps for group in ("resources", "prompts", "tools"))
    assert not caps["resources"]["subscribe"] and "completions" not in caps
    return auth


async def test_unauthorized_requests_and_key_swap(gateway):
    client, grants, runtime = gateway
    assert plugin.id == plugin.provider_kind == "mcp"
    for auth in ({}, headers("forged")):
        await rpc(client, auth, "tools/list", status=401)
    a = await initialize(client, "a")
    b = await initialize(client, "b")
    await rpc(client, a | headers("b"), "resources/list", status=404)
    for name in ["tools", "resources", "prompts"]:
        assert (await rpc(client, b, name + "/list"))["result"][name] == []
    assert "error" in await rpc(client, b, "resources/read", {"uri": URI})
    assert "error" in await rpc(
        client, b, "prompts/get", {"name": "ask", "arguments": {"topic": "x"}}
    )
    assert (await rpc(client, b, "tools/call", {"name": "books__list"}))["result"][
        "isError"
    ]
    runtime.resource_call.assert_not_called()
    del grants["a"]
    for method in ("GET", "POST", "DELETE"):
        assert (await client.request(method, "/mcp", headers=a)).status_code == 401


async def test_all_six_operations_and_metadata(gateway, caplog):
    client, _, runtime = gateway
    auth = await initialize(client, "a")
    tool = (await rpc(client, auth, "tools/list"))["result"]["tools"][0]
    assert tool["_meta"]["ui"]["resourceUri"] == URI
    result = (await rpc(client, auth, "tools/call", {"name": tool["name"]}))["result"]
    assert result.pop("_meta") == {"marker": "ONLY_HERE"}
    assert "ONLY_HERE" not in json.dumps(result) + caplog.text
    listed = (await rpc(client, auth, "resources/list"))["result"]["resources"]
    assert listed[0]["mimeType"] == "text/html;profile=mcp-app"
    for item, field in zip(listed, ("text", "blob"), strict=True):
        contents = (await rpc(client, auth, "resources/read", {"uri": item["uri"]}))[
            "result"
        ]["contents"]
        assert field in contents[0]
    assert (await rpc(client, auth, "prompts/list"))["result"]["prompts"][0][
        "arguments"
    ][0]["required"]
    assert "error" in await rpc(client, auth, "prompts/get", {"name": "ask"})
    reply = await rpc(
        client, auth, "prompts/get", {"name": "ask", "arguments": {"topic": "time"}}
    )
    assert reply["result"]["messages"][0]["content"]["text"] == "Review time"
    assert runtime.resource_call.await_count == 4


async def test_each_app_keeps_its_border_preference_across_reload(gateway, provider):
    client, grants, _ = gateway
    for epoch, framed in [("first", True), ("second", False)]:
        selected = []
        expected = {}
        for name, settings, border in [
            ("plain", {"prefersBorder": False}, False),
            ("detail", {"prefersBorder": framed}, framed),
            ("default", {}, False),
        ]:
            uri = f"ui://books/{name}.html"
            data = ui().resource.data | {"uri": uri, "name": name} | settings
            selected.append(owned(name, ui_uri=uri, result_format="mcp"))
            selected.append(owned(f"{name}-view", "mcp.resource", **data))
            expected[uri] = border
        grants["a"] = [item.key for item in selected]
        await provider.prepare(selected, epoch)
        await provider.commit(epoch)
        auth = await initialize(client, "a")
        tools = (await rpc(client, auth, "tools/list"))["result"]["tools"]
        assert [tool["_meta"]["ui"] for tool in tools] == [
            {"resourceUri": uri} for uri in expected
        ]
        call = await rpc(client, auth, "tools/call", {"name": "books__detail"})
        assert call["result"]["content"][0]["text"] == "Books"
        listed = (await rpc(client, auth, "resources/list"))["result"]["resources"]
        assert [item["uri"] for item in listed] == list(expected)
        for item in listed:
            uri = item["uri"]
            read = await rpc(client, auth, "resources/read", {"uri": uri})
            (content,) = read["result"]["contents"]
            assert content["text"] == "<main>Books</main>"
            assert content["_meta"] == item["_meta"]
            metadata = item["_meta"]["ui"]
            assert metadata["prefersBorder"] is expected[uri]
            assert metadata["csp"] == {"connectDomains": [], "resourceDomains": []}


async def test_idle_timeout_preserves_inflight_requests_and_delete(gateway):
    client, _, runtime = gateway
    auth = await initialize(client, "a")

    async def slow(*args, **kwargs):
        await asyncio.sleep(0.85)
        return {"text": "Done", "structuredContent": {}, "_meta": {}}

    runtime.resource_call.side_effect = slow
    assert "result" in await rpc(client, auth, "tools/call", {"name": "books__list"})
    assert "result" in await rpc(client, auth, "tools/list")
    await asyncio.sleep(0.9)
    await rpc(client, auth, "tools/list", status=404)
    second = await initialize(client, "a")
    assert second != auth
    assert (await client.delete("/mcp", headers=second)).status_code == 200
    await rpc(client, second, "tools/list", status=404)


async def test_resource_cursor_and_direct_reads_follow_current_grants(
    gateway, monkeypatch
):
    client, grants, runtime = gateway
    monkeypatch.setattr("toolframe_mcp.catalog.PAGE_SIZE", 1)
    auth = await initialize(client, "a")
    first = (await rpc(client, auth, "resources/list"))["result"]
    assert [r["uri"] for r in first["resources"]] == [URI]
    params = {"cursor": first["nextCursor"]}
    last = (await rpc(client, auth, "resources/list", params))["result"]
    assert [r["uri"] for r in last["resources"]] == ["books://items/image"]
    assert "nextCursor" not in last

    grants["a"] = [key for key in grants["a"] if key.endswith("/image")]
    assert "error" in await rpc(client, auth, "resources/list", params)
    assert "error" in await rpc(client, auth, "resources/read", {"uri": URI})
    assert not (await rpc(client, auth, "prompts/list"))["result"]["prompts"]
    assert not (await rpc(client, auth, "tools/list"))["result"]["tools"]
    runtime.resource_call.assert_not_called()
    assert (await rpc(client, auth, "resources/list"))["result"] == last


async def test_invalid_dynamic_content_does_not_disclose_component_data(gateway):
    client, _, runtime = gateway
    auth = await initialize(client, "a")
    runtime.resource_call.side_effect = None
    runtime.resource_call.return_value = {"_meta": {"diagnostic": "COMPONENT_ONLY"}}
    for method, params in (
        ("tools/call", {"name": "books__list"}),
        ("resources/read", {"uri": "books://items/image"}),
        ("prompts/get", {"name": "ask", "arguments": {"topic": "novels"}}),
    ):
        response = await rpc(client, auth, method, params)
        assert "COMPONENT_ONLY" not in json.dumps(response)
        assert "error" in response or response["result"]["isError"]


async def test_templates_are_separate_paginated_and_scoped(
    gateway, provider, monkeypatch
):
    client, grants, runtime = gateway
    auth = await initialize(client, "a")
    empty = (await rpc(client, auth, "resources/templates/list"))["result"]
    assert empty["resourceTemplates"] == []
    selected = [
        owned(
            name,
            "mcp.resource_template",
            name=name,
            uri_template=f"notes://{name}/{{id}}",
            description="One note",
            mime_type="text/plain",
            service="books.data",
            method="get",
        )
        for name in ("first", "second")
    ]
    grants["a"] = [item.key for item in selected]
    await provider.prepare(selected, "changed")
    await provider.commit("changed")
    monkeypatch.setattr("toolframe_mcp.catalog.PAGE_SIZE", 1)
    auth = await initialize(client, "a")
    assert not (await rpc(client, auth, "resources/list"))["result"]["resources"]
    first = (await rpc(client, auth, "resources/templates/list"))["result"]
    assert first["resourceTemplates"][0]["uriTemplate"] == "notes://first/{id}"
    assert first["resourceTemplates"][0]["mimeType"] == "text/plain"
    cursor = {"cursor": first["nextCursor"]}
    second = (await rpc(client, auth, "resources/templates/list", cursor))["result"]
    assert second["resourceTemplates"][0]["uriTemplate"] == "notes://second/{id}"
    assert "nextCursor" not in second
    uri = "notes://first/%E7%AD%86%20note"
    runtime.resource_call.side_effect = None
    runtime.resource_call.return_value = "Note"
    read = await rpc(client, auth, "resources/read", {"uri": uri})
    assert read["result"]["contents"] == [
        {"uri": uri, "mimeType": "text/plain", "text": "Note"}
    ]
    runtime.resource_call.assert_awaited_once_with(
        selected[0].key, "get", {"uri": uri}, epoch="changed", access_context="a"
    )
    for invalid in [
        "notes://first/%2F",
        "notes://first/..",
        "notes://first/x?q=1",
        "notes://first/%FF",
    ]:
        assert "error" in await rpc(client, auth, "resources/read", {"uri": invalid})
    grants["a"] = []
    assert "error" in await rpc(client, auth, "resources/templates/list", cursor)
    assert not (await rpc(client, auth, "resources/templates/list"))["result"][
        "resourceTemplates"
    ]
    assert "error" in await rpc(client, auth, "resources/read", {"uri": uri})
    assert runtime.resource_call.await_count == 1
