"""Keep the launcher companion specific to Intel macOS in both package and lock."""

import tomllib
from importlib.metadata import requires

import pytest
from check_artifacts import ROOT
from packaging.markers import Marker
from packaging.requirements import Requirement


@pytest.mark.parametrize(
    "system,platform,machine,uses_companion",
    [
        ("Darwin", "darwin", "x86_64", True),
        ("Darwin", "darwin", "arm64", False),
        ("Linux", "linux", "x86_64", False),
        ("Linux", "linux", "aarch64", False),
        ("Windows", "win32", "AMD64", False),
    ],
)
def test_intel_companion(system, platform, machine, uses_companion):
    env = {
        "platform_system": system,
        "sys_platform": platform,
        "platform_machine": machine,
    }
    pins = [
        str(req.specifier)
        for req in map(Requirement, requires("toolframe-mcp"))
        if req.name == "cryptography" and (not req.marker or req.marker.evaluate(env))
    ]
    assert pins == (["==50.0.2"] if uses_companion else [])

    lock = tomllib.loads((ROOT / "uv.lock").read_text())
    (version,) = [
        package["version"]
        for package in lock["package"]
        if package["name"] == "cryptography"
        and (
            "resolution-markers" not in package
            or any(Marker(m).evaluate(env) for m in package["resolution-markers"])
        )
    ]
    assert (version == "50.0.2") is uses_companion
