"""Compile a complete, immutable selection before publishing it to HTTP handlers."""

from __future__ import annotations

import re
from collections import defaultdict
from collections.abc import Mapping
from dataclasses import dataclass
from hashlib import sha256
from types import MappingProxyType

from mcp import types
from mcp.server.apps import APP_MIME_TYPE
from mcp.shared.exceptions import MCPError
from toolframe_sdk import OwnedResource, PluginError, digest
from toolframe_sdk.mcp import bind_template, check_links, check_template_conflicts

PAGE_SIZE = 100


@dataclass(frozen=True)
class Entry:
    owned: OwnedResource
    descriptor: types.Tool | types.Resource | types.ResourceTemplate | types.Prompt
    signature: str


@dataclass(frozen=True)
class Catalog:
    epoch: str | None
    tools: Mapping[str, Entry]
    resources: Mapping[str, Entry]
    templates: Mapping[str, Entry]
    prompts: Mapping[str, Entry]

    @classmethod
    def compile(cls, epoch, resources):
        tools, assets, templates, prompts = {}, {}, {}, {}
        by_owner = defaultdict(list)
        seen = set()
        for item in resources:
            owned = item.model_copy(deep=True)
            resource = owned.resource
            if not re.fullmatch(r"[a-z][a-z0-9-]{0,63}", owned.owner):
                raise PluginError("invalid_owner", "Invalid resource owner")
            if owned.key in seen:
                raise PluginError("duplicate_resource", "Duplicate owned resource")
            seen.add(owned.key)
            by_owner[owned.owner].append(resource)
            data = resource.data
            if resource.kind == "mcp.tool":
                group = tools
                name = f"{owned.owner}__{resource.id}"
                if len(name) > 128:
                    name = f"{name[:115]}_{sha256(name.encode()).hexdigest()[:12]}"
                output = data.get("output_schema")
                # Preserve the legacy wire descriptor, including its empty tag list.
                meta = {"fastmcp": {"tags": []}}
                if uri := data.get("ui_uri"):
                    meta["ui"] = {"resourceUri": uri}
                if not all(
                    isinstance(data.get(k), str) and data[k]
                    for k in ("service", "method")
                ):
                    raise PluginError(
                        "invalid_resource", "Expected tool service and method"
                    )
                descriptor = types.Tool(
                    name=name,
                    title=resource.title,
                    description=data.get("description", resource.title),
                    input_schema=data.get("input_schema", {"type": "object"}),
                    output_schema=output
                    if isinstance(output, dict) and output.get("type") == "object"
                    else None,
                    meta=meta,
                )
            elif resource.kind == "mcp.resource":
                group = assets
                name = data["uri"]
                meta = None
                if name.startswith("ui://"):
                    if data["mime_type"] != APP_MIME_TYPE:
                        raise PluginError(
                            "invalid_resource", "Invalid MCP App MIME type"
                        )
                    meta = {
                        "ui": {
                            "prefersBorder": data.get("prefersBorder", False),
                            "csp": {"connectDomains": [], "resourceDomains": []},
                        }
                    }
                descriptor = types.Resource(
                    uri=name,
                    name=data["name"],
                    title=resource.title or None,
                    description=data["description"],
                    mime_type=data["mime_type"],
                    meta=meta,
                )
            elif resource.kind == "mcp.resource_template":
                group = templates
                name = data["uri_template"]
                descriptor = types.ResourceTemplate(
                    uri_template=name,
                    name=data["name"],
                    title=resource.title or None,
                    description=data["description"],
                    mime_type=data["mime_type"],
                )
            elif resource.kind == "mcp.prompt":
                group = prompts
                name = data["name"]
                descriptor = types.Prompt(
                    name=name,
                    title=resource.title or None,
                    description=data["description"],
                    arguments=[
                        types.PromptArgument(**arg) for arg in data["arguments"]
                    ],
                )
            else:
                raise PluginError(
                    "unsupported_resource", "Only MCP presentations are supported"
                )
            if name in group:
                raise PluginError("duplicate_name", f"Duplicate MCP identifier: {name}")
            wire = descriptor.model_dump(mode="json", by_alias=True, exclude_none=True)
            group[name] = Entry(owned, descriptor, digest(wire))
        for group in by_owner.values():
            check_links(group)
        check_template_conflicts(assets, templates)
        return cls(
            epoch,
            MappingProxyType(tools),
            MappingProxyType(assets),
            MappingProxyType(templates),
            MappingProxyType(prompts),
        )

    def lookup(self, uri, allowed):
        if entry := self.resources.get(uri):
            return entry if entry.owned.key in allowed else None
        for pattern, entry in self.templates.items():
            if entry.owned.key in allowed and bind_template(pattern, uri) is not None:
                return entry
        return None

    def visible(self, allowed):
        """Compare wire descriptors, excluding generation, epoch and backend content."""
        keys = frozenset(allowed)

        def descriptors(group):
            return [item.signature for item in group.values() if item.owned.key in keys]

        return (
            digest(descriptors(self.tools)),
            digest([descriptors(self.resources), descriptors(self.templates)]),
            digest(descriptors(self.prompts)),
        )

    def page(self, entries, allowed, params):
        visible = [entry for entry in entries.values() if entry.owned.key in allowed]
        cursor = params.cursor if params else None
        prefix = digest([self.epoch, [entry.owned.key for entry in visible]])[:24]
        start = 0
        if cursor is not None:
            token, _, offset = cursor.partition(":")
            if token != prefix or not re.fullmatch("[1-9][0-9]{0,8}", offset):
                raise MCPError(types.INVALID_PARAMS, "Invalid catalog cursor")
            start = int(offset)
            if start >= len(visible) or start % PAGE_SIZE:
                raise MCPError(types.INVALID_PARAMS, "Invalid catalog cursor")
        end = start + PAGE_SIZE
        return (
            [entry.descriptor for entry in visible[start:end]],
            f"{prefix}:{end}" if end < len(visible) else None,
        )
