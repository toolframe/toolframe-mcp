"""Exercise the installed entry point and its SDK contracts outside the checkout."""

import asyncio
import base64
import importlib
import importlib.metadata
import json
import sys
import tomllib
from pathlib import Path

from toolframe_sdk import RuntimeContext
from toolframe_sdk.worker import Worker


async def check_provider(definition):
    from toolframe_mcp.plugin import McpProvider

    assert definition.kind == "provider" and definition.provider_kind == "mcp"
    assert definition.factory == "toolframe_mcp.plugin:McpProvider"
    provider = McpProvider(RuntimeContext(None, plugin_id="mcp", generation="check"))
    try:
        await provider.activate()
        health = await provider.health()
        assert health["runtime"] == "ready" and health["mcp_contract"] == 1
        assert health["http_url"].startswith("http://127.0.0.1:")
    finally:
        await provider.dispose()


def check_example(entrypoint, root):
    assets = Worker(entrypoint).describe()["mcp_assets"]
    assert assets.keys() == {"view", "guide", "sample"}
    source = root / "src/reading_list"
    assert assets["guide"] == (source / "guide.txt").read_text()
    assert (
        base64.b64decode(assets["sample"], validate=True)
        == (source / "sample.bin").read_bytes()
    )
    html = assets["view"]
    assert "<script>" in html and "<!-- app -->" not in html
    assert len(html.encode()) <= 256 * 1024


def main():
    root, artifact = map(Path, sys.argv[1:])
    project = tomllib.loads((root / "pyproject.toml").read_text())["project"]
    dist = importlib.metadata.distribution(project["name"])
    assert dist.version == project["version"]
    direct = json.loads(dist.read_text("direct_url.json"))
    assert Path.from_uri(direct["url"]).samefile(artifact)
    (entry,) = dist.entry_points.select(group="toolframe.plugins")
    assert {entry.name: entry.value} == project["entry-points"]["toolframe.plugins"]
    plugin = entry.load()
    assert plugin.id == entry.name
    module = importlib.import_module(entry.module)
    assert Path(module.__file__).resolve().is_relative_to(Path(sys.prefix).resolve())
    if entry.name == "mcp":
        asyncio.run(check_provider(plugin))
    else:
        assert entry.name == "reading-list"
        check_example(entry.value, root)
    print(
        f"Installed {artifact.name}, plugin {entry.name}, SDK {importlib.metadata.version('toolframe-sdk')}"
    )


if __name__ == "__main__":
    main()
