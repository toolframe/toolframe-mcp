import json
from hashlib import sha256
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from mcp import types
from mcp.server.apps import APP_MIME_TYPE
from mcp.shared.exceptions import MCPError
from toolframe_sdk import OwnedResource, PluginError, Resource, RuntimeContext

from toolframe_mcp.catalog import Catalog
from toolframe_mcp.plugin import McpProvider, tool_result


def owned(identifier, kind="mcp.tool", *, owner="books", **data):
    if kind == "mcp.tool":
        data = {"service": "books.data", "method": "list", **data}
    return OwnedResource(
        owner=owner,
        generation="g",
        resource=Resource(id=identifier, kind=kind, title="Books", data=data),
    )


def ui(owner="books"):
    return owned(
        "view",
        "mcp.resource",
        owner=owner,
        uri="ui://books/index.html",
        name="view",
        description="Preview",
        mime_type=APP_MIME_TYPE,
        path="index.html",
    )


def test_preserves_name_hash_schema_and_legacy_descriptor():
    owner = "x" * 64
    identifier = "a" * 64
    full = owner + "__" + identifier
    item = owned(identifier, owner=owner, output_schema={"type": "array"})
    (entry,) = Catalog.compile("e", [item]).tools.values()
    assert entry.descriptor.model_dump(by_alias=True, exclude_none=True) == {
        "name": full[:115] + "_" + sha256(full.encode()).hexdigest()[:12],
        "title": "Books",
        "description": "Books",
        "inputSchema": {"type": "object"},
        "_meta": {"fastmcp": {"tags": []}},
    }
    assert len(entry.descriptor.name) == 128


@pytest.mark.parametrize(
    "value, expected",
    [
        ("text", "text"),
        (25, "25"),
        (True, "true"),
        ([2, "測試"], '[2,"測試"]'),
        ({"a": 1}, '{"a":1}'),
    ],
)
def test_legacy_results(value, expected):
    result = tool_result({}, value)
    assert result.content[0].text == expected
    assert result.structured_content == (value if isinstance(value, dict) else None)
    assert not result.is_error and not result.meta


def test_component_contract_is_opt_in_and_safe_on_schema_failure():
    value = {
        "text": "A story",
        "structuredContent": {"count": 1},
        "_meta": {"key": "MARKER"},
    }
    legacy = tool_result({}, value)
    assert (
        legacy.structured_content == value
        and json.loads(legacy.content[0].text) == value
    )
    schema = {
        "result_format": "mcp",
        "output_schema": {"type": "object", "required": ["count"]},
    }
    result = tool_result(schema, value)
    assert result.meta == {"key": "MARKER"}
    assert result.content[0].text == "A story" and result.structured_content == {
        "count": 1
    }
    for invalid in (
        value | {"structuredContent": {}},
        value | {"text": None},
        {"_meta": {"id": "MARKER"}},
    ):
        error = tool_result(schema, invalid)
        assert error.is_error and "MARKER" not in error.model_dump_json()
    assert tool_result({}, None).is_error
    assert tool_result({"output_schema": {"type": "object"}}, 3).is_error


def test_cursor_is_scoped_to_visible_page_and_epoch():
    selected = [owned("entry" + str(i)) for i in range(103)]
    catalog = Catalog.compile("one", selected)
    allowed = {item.key for item in selected}
    page, cursor = catalog.page(catalog.tools, allowed, None)
    assert len(page) == 100 and cursor
    params = types.PaginatedRequestParams(cursor=cursor)
    rest, last = catalog.page(catalog.tools, allowed, params)
    assert len(rest) == 3 and not last
    assert catalog.page(catalog.tools, set(), None) == ([], None)
    for current, grants in [
        (catalog, set()),
        (Catalog.compile("two", selected), allowed),
    ]:
        with pytest.raises(MCPError):
            current.page(current.tools, grants, params)


async def test_publication_is_atomic_and_owner_scoped():
    provider = McpProvider(RuntimeContext(None, plugin_id="mcp", generation="g"))
    item = owned("list", ui_uri="ui://books/index.html", result_format="mcp")
    assert (await provider.health())["mcp_contract"] == 1
    await provider.prepare([item, ui()], "one")
    assert not provider.active.tools
    await provider.commit("one")
    item.resource.data["method"] = "forged"
    assert provider.active.tools["books__list"].owned.resource.data["method"] == "list"
    for invalid in (
        [item, ui("other")],
        [item, item],
        [ui(), ui("other")],
        [owned("bad", owner="BAD")],
    ):
        await provider.prepare([], "bad")
        with pytest.raises(PluginError):
            await provider.prepare(invalid, "bad")
        with pytest.raises(PluginError):
            await provider.commit("bad")
        assert provider.active.epoch == "one"
    await provider.prepare([], "two")
    await provider.abort("two")
    with pytest.raises(PluginError):
        await provider.commit("two")
    assert provider.active.resources
    await provider.prepare([], "three")
    await provider.commit("three")
    assert not provider.active.tools and not provider.active.resources


async def test_model_arguments_are_checked_and_defaults_are_copied():
    context = RuntimeContext(None, plugin_id="mcp", generation="g")
    context.resource_call = AsyncMock(return_value={"ok": True})
    provider = McpProvider(context)
    item = owned(
        "list",
        input_schema={
            "type": "object",
            "properties": {"limit": {"type": "integer", "minimum": 1, "default": 4}},
            "additionalProperties": False,
        },
    )
    await provider.prepare([item], "e")
    await provider.commit("e")
    token = SimpleNamespace(
        token="active", claims={"resources": [item.key], "epoch": "e"}
    )
    ctx = SimpleNamespace(
        request=SimpleNamespace(user=SimpleNamespace(access_token=token))
    )
    params = types.CallToolRequestParams(name="books__list", arguments={})
    assert (await provider.call_tool(ctx, params)).structured_content == {"ok": True}
    context.resource_call.assert_awaited_once_with(
        item.key, "list", {"limit": 4}, epoch="e", access_context="active"
    )
    assert params.arguments == {}
    failure = await provider.call_tool(
        ctx, params.model_copy(update={"arguments": {"limit": 0}})
    )
    assert failure.is_error and "invalid_input" in failure.content[0].text
    token.claims["resources"] = []
    assert (await provider.call_tool(ctx, params)).is_error
    assert context.resource_call.await_count == 1
    token.claims["epoch"] = "old"
    with pytest.raises(MCPError):
        await provider.call_tool(ctx, params)
