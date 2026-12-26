"""A Core-authenticated, stateful Streamable HTTP entrance."""

from __future__ import annotations

import json
from copy import deepcopy
from math import isfinite

from jsonschema.exceptions import ValidationError
from mcp import types
from mcp.server.apps import EXTENSION_ID
from mcp.server.auth.provider import AccessToken
from mcp.server.auth.settings import AuthSettings
from mcp.shared.exceptions import MCPError
from toolframe_sdk import (
    AuthorizationSpec,
    Plugin,
    PluginDefinition,
    PluginError,
    RuntimeContext,
    validate,
)
from toolframe_sdk.http import HttpServer
from toolframe_sdk.mcp import (
    McpPromptData,
    McpToolResult,
    PromptMessage,
    validate_content,
)

from .catalog import Catalog
from .changes import MAX_SESSIONS, CatalogServer, ListChanges


def _json(value):
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"), allow_nan=False)


def _error(code, message):
    return types.CallToolResult(
        content=[types.TextContent(text=_json({"code": code, "message": message}))],
        is_error=True,
    )


def tool_result(data, value):
    """Only explicitly opted-in descriptors interpret the reserved result fields."""
    try:
        if data.get("result_format") == "mcp":
            result = McpToolResult.model_validate(value)
            validate(data.get("output_schema", {}), result.structured_content)
            return types.CallToolResult(
                content=[types.TextContent(text=result.text)],
                structured_content=result.structured_content,
                meta=result.component,
            )
        if data.get("output_schema"):
            validate(data["output_schema"], value)
    except ValidationError, ValueError, TypeError:
        return _error(
            "invalid_output", "Tool result does not match its declared schema"
        )
    if value is None:
        return _error("internal_error", "Tool result serialization failed")
    return types.CallToolResult(
        content=[
            types.TextContent(text=value if isinstance(value, str) else _json(value))
        ],
        structured_content=value if isinstance(value, dict) else None,
    )


class McpProvider(Plugin):
    def __init__(self, context: RuntimeContext):
        super().__init__(context)
        self.active = Catalog.compile(None, [])
        self.staged: dict[str, Catalog] = {}
        self.server = None
        self.changes = None

    async def activate(self):
        timeout = self.context.config.get("session_idle_timeout", 1800)
        if (
            isinstance(timeout, bool)
            or not isinstance(timeout, (int, float))
            or not isfinite(timeout)
            or timeout <= 0
        ):
            raise PluginError(
                "invalid_config", "Expected a positive, finite session idle timeout"
            )
        self.changes = ListChanges(self, timeout)
        server = CatalogServer(
            "Toolframe",
            version="0.1.0",
            on_list_tools=self.list_tools,
            on_call_tool=self.call_tool,
            on_list_resources=self.list_resources,
            on_list_resource_templates=self.list_resource_templates,
            on_read_resource=self.read_resource,
            on_list_prompts=self.list_prompts,
            on_get_prompt=self.get_prompt,
        )
        server.add_notification_handler(
            "notifications/initialized",
            types.NotificationParams,
            self.changes.initialized,
        )
        server.extensions[EXTENSION_ID] = {}
        # The SDK owns the HTTP lifecycle and credential-bound sessions. This
        # private listener neither issues tokens nor publishes OAuth endpoints.
        app = server.streamable_http_app(
            auth=AuthSettings(issuer_url="http://127.0.0.1", resource_server_url=None),
            token_verifier=self,
            session_idle_timeout=timeout,
            max_sessions=MAX_SESSIONS,
        )
        self.server = HttpServer(self.changes.wrap(app))
        await self.server.start()

    async def verify_token(self, token):
        try:
            return await self.resolve_token(token, self.active.epoch)
        except PluginError:
            return None

    async def resolve_token(self, token, epoch):
        decision = await self.context.mcp_access(token, epoch=epoch)
        actor = decision["principal"]
        identity = actor.get("credential_id") or "public"
        return AccessToken(
            token=token,
            client_id=identity,
            subject=identity,
            scopes=list(actor["scopes"]),
            claims={
                "iss": decision["issuer"],
                "expires_at": actor.get("expires_at"),
                "epoch": epoch,
                "resources": decision["resources"],
            },
        )

    async def health(self):
        return {
            "runtime": "ready",
            "mcp_contract": 1,
            "mcp_resource_templates": True,
            "mcp_list_changed": True,
            "business": "not_provided",
            "http_url": self.server.url if self.server else None,
            "epoch": self.active.epoch,
        }

    async def dispose(self):
        try:
            if self.changes:
                await self.changes.close()
            if self.server:
                await self.server.close()
        finally:
            await super().dispose()

    async def prepare(self, resources, epoch):
        self.staged.pop(epoch, None)
        try:
            self.staged[epoch] = Catalog.compile(epoch, resources)
        except ValueError, TypeError, KeyError:
            raise PluginError("invalid_resource", "Invalid MCP descriptor") from None
        return {"epoch": epoch}

    async def commit(self, epoch):
        if epoch not in self.staged:
            raise PluginError("unknown_epoch", "Unknown staged catalog")
        self.active = self.staged.pop(epoch)
        return {"epoch": epoch}

    async def published(self, epoch):
        if self.changes:
            self.changes.published(epoch)
        return {"epoch": epoch}

    async def abort(self, epoch):
        self.staged.pop(epoch, None)
        return {"epoch": epoch}

    def _access(self, ctx):
        # Read the actual HTTP message, never the session's first request or
        # client-controlled JSON-RPC metadata.
        token = ctx.request.user.access_token
        if token.claims["epoch"] != self.active.epoch:
            raise MCPError(types.INVALID_REQUEST, "Catalog changed, reconnect")
        return token.token, frozenset(token.claims["resources"])

    async def list_tools(self, ctx, params):
        tools, cursor = self.active.page(
            self.active.tools, self._access(ctx)[1], params
        )
        return types.ListToolsResult(tools=tools, next_cursor=cursor)

    async def list_resources(self, ctx, params):
        resources, cursor = self.active.page(
            self.active.resources, self._access(ctx)[1], params
        )
        return types.ListResourcesResult(resources=resources, next_cursor=cursor)

    async def list_resource_templates(self, ctx, params):
        templates, cursor = self.active.page(
            self.active.templates, self._access(ctx)[1], params
        )
        return types.ListResourceTemplatesResult(
            resource_templates=templates, next_cursor=cursor
        )

    async def list_prompts(self, ctx, params):
        prompts, cursor = self.active.page(
            self.active.prompts, self._access(ctx)[1], params
        )
        return types.ListPromptsResult(prompts=prompts, next_cursor=cursor)

    async def _invoke(self, entry, reference, arguments):
        return await self.context.resource_call(
            entry.owned.key,
            entry.owned.resource.data.get("method"),
            arguments,
            epoch=self.active.epoch,
            access_context=reference,
        )

    async def call_tool(self, ctx, params):
        reference, allowed = self._access(ctx)
        entry = self.active.tools.get(params.name)
        if not entry or entry.owned.key not in allowed:
            return types.CallToolResult(
                content=[types.TextContent(text=f"Unknown tool: '{params.name}'")],
                is_error=True,
            )
        arguments = dict(params.arguments or {})
        schema = entry.descriptor.input_schema
        try:
            for key, prop in schema.get("properties", {}).items():
                if (
                    key not in arguments
                    and isinstance(prop, dict)
                    and "default" in prop
                ):
                    arguments[key] = deepcopy(prop["default"])
            validate(schema, arguments)
        except (ValidationError, TypeError, ValueError) as error:
            return _error("invalid_input", str(error))
        try:
            value = await self._invoke(entry, reference, arguments)
            return tool_result(entry.owned.resource.data, value)
        except PluginError as error:
            if entry.owned.resource.data.get("result_format") == "mcp":
                return _error(error.code, "Tool execution failed")
            return _error(error.code, error.message)
        except Exception:  # noqa: BLE001 - keep implementation details off the wire
            return _error("internal_error", "Tool execution failed")

    async def read_resource(self, ctx, params):
        reference, allowed = self._access(ctx)
        entry = self.active.lookup(params.uri, allowed)
        if not entry:
            raise MCPError(-32002, "Resource not found")
        resource = entry.descriptor
        encoding = entry.owned.resource.data.get("encoding", "text")
        # Core rebinds the concrete URI after checking the live grant and target.
        arguments = (
            {"uri": params.uri} if isinstance(resource, types.ResourceTemplate) else {}
        )
        try:
            value = validate_content(
                await self._invoke(entry, reference, arguments), encoding
            )
        except PluginError:
            raise MCPError(-32002, "Resource unavailable") from None
        fields = {
            "uri": params.uri,
            "mime_type": resource.mime_type,
            "meta": resource.meta,
        }
        content = (
            types.BlobResourceContents(blob=value, **fields)
            if encoding == "base64"
            else types.TextResourceContents(text=value, **fields)
        )
        return types.ReadResourceResult(contents=[content])

    async def get_prompt(self, ctx, params):
        reference, allowed = self._access(ctx)
        entry = self.active.prompts.get(params.name)
        if not entry or entry.owned.key not in allowed:
            raise MCPError(types.INVALID_PARAMS, "Prompt not found")
        arguments = params.arguments or {}
        try:
            McpPromptData.model_validate(entry.owned.resource.data).bind(arguments)
            values = await self._invoke(entry, reference, arguments)
            if not isinstance(values, list) or not values:
                raise ValueError
            messages = [PromptMessage.model_validate(item) for item in values]
        except PluginError, ValueError, TypeError:
            raise MCPError(
                types.INVALID_PARAMS, "Invalid prompt arguments or response"
            ) from None
        return types.GetPromptResult(
            description=entry.descriptor.description,
            messages=[
                types.PromptMessage(
                    role=item.role, content=types.TextContent(text=item.text)
                )
                for item in messages
            ],
        )


plugin = PluginDefinition(
    id="mcp",
    kind="provider",
    provider_kind="mcp",
    factory="toolframe_mcp.plugin:McpProvider",
    authorization=AuthorizationSpec(),
    config_schema={
        "type": "object",
        "properties": {
            "session_idle_timeout": {
                "type": "number",
                "exclusiveMinimum": 0,
                "x-toolframe-env": True,
                "description": "Idle session timeout in seconds (default 1800).",
            }
        },
        "additionalProperties": False,
    },
)
