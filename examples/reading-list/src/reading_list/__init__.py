"""Independent, read-only MCP Apps example with fixed sample data."""

from toolframe_sdk import (
    AuthorizationSpec,
    MethodSpec,
    Plugin,
    PluginDefinition,
    Resource,
    ScopeSpec,
    ServiceSpec,
)
from toolframe_sdk.mcp import APP_MIME_TYPE

BOOKS = [
    {"title": "The Glass Orchard", "author": "Avery Wu", "minutes": 8},
    {"title": "Letters from Europa", "author": "June Okafor", "minutes": 14},
    {"title": "A Field Guide to Fog", "author": "Elio Ruiz", "minutes": 6},
]
SERVICE = "reading-list.books"
READ = ("reading-list.read",)
UI = "ui://reading-list/list.html"
ARGUMENTS = [{"name": "topic", "description": "Theme for discussion", "required": True}]


class ReadingList(Plugin):
    async def invoke(self, service, method, params):
        if method == "summary":
            return f"{len(BOOKS)} stories"
        if method == "discuss":
            return [
                {
                    "role": "user",
                    "text": f"Connect {BOOKS[0]['title']} to {params['topic']}.",
                }
            ]
        return {
            "text": "Your reading list\n"
            + "\n".join(
                f"{i}. {book['title']} by {book['author']} ({book['minutes']} min)"
                for i, book in enumerate(BOOKS, 1)
            ),
            "structuredContent": {"books": BOOKS},
            "_meta": {
                "palette": ["orchard", "europa", "fog"],
                "testMarker": "COMPONENT_ONLY_9B72",
            },
        }


def resource(identifier, name, mime, **source):
    return Resource(
        id=identifier,
        kind="mcp.resource",
        required_scopes=READ,
        data={
            "name": name,
            "description": "Reading list " + name,
            "mime_type": mime,
            "uri": "reading://list/" + name,
            **source,
        },
    )


def prompt(identifier, **source):
    return Resource(
        id=identifier,
        kind="mcp.prompt",
        required_scopes=READ,
        data={
            "name": identifier,
            "description": "Discuss the reading list",
            "arguments": ARGUMENTS,
            **source,
        },
    )


plugin = PluginDefinition(
    id="reading-list",
    factory="reading_list:ReadingList",
    authorization=AuthorizationSpec(
        scopes={
            "reading-list.read": ScopeSpec(title="Read stories"),
            "reading-list.preview": ScopeSpec(title="Use the reading list preview"),
        }
    ),
    services={
        SERVICE: ServiceSpec(
            methods={
                name: MethodSpec(
                    audience="business", required_scopes=READ, read_only=True
                )
                for name in ("list", "summary", "discuss")
            }
        )
    },
    resources=(
        Resource(
            id="list",
            kind="mcp.tool",
            title="Reading list",
            data={
                "service": SERVICE,
                "method": "list",
                "description": "List three short stories and reading times.",
                "input_schema": {"type": "object", "additionalProperties": False},
                "output_schema": {
                    "type": "object",
                    "required": ["books"],
                    "properties": {
                        "books": {"type": "array", "items": {"type": "object"}}
                    },
                },
                "ui_uri": UI,
                "result_format": "mcp",
            },
        ),
        Resource(
            id="view",
            kind="mcp.resource",
            required_scopes=("reading-list.preview",),
            data={
                "uri": UI,
                "name": "preview",
                "description": "Interactive reading list",
                "mime_type": APP_MIME_TYPE,
                "path": "list.html",
            },
        ),
        resource("guide", "guide", "text/plain", path="guide.txt"),
        resource(
            "sample",
            "sample",
            "application/octet-stream",
            path="sample.bin",
            encoding="base64",
        ),
        resource("summary", "summary", "text/plain", service=SERVICE, method="summary"),
        prompt(
            "explore",
            messages=[{"role": "user", "text": "Suggest a reading order for {topic}."}],
        ),
        prompt("discuss", service=SERVICE, method="discuss"),
    ),
)
