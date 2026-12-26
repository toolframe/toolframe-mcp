"""Verify the provider archives and emit hashes for the release job."""

import hashlib
import json
import os
import re
import sys
import tarfile
import tomllib
import zipfile
from email.parser import BytesParser
from pathlib import Path
from urllib.parse import unquote, urljoin, urlsplit

from packaging.requirements import Requirement
from readme_renderer.markdown import render

ROOT = Path(__file__).resolve().parents[1]
REPOSITORY = "https://github.com/toolframe/toolframe-mcp"


def check_readme(source, description):
    """Compare rendered PyPI HTML, allowing only repository link expansion."""

    def github_link(match):
        target = match[1]
        url = urlsplit(target)
        if url.scheme or target.startswith(("#", "/", "?")):
            return match[0]
        path = (ROOT / unquote(url.path)).resolve()
        assert path.is_relative_to(ROOT) and path.is_file(), target
        return f'href="{urljoin(REPOSITORY + "/blob/main/", target)}"'

    original = render(source)
    assert original, "Could not render README.md"
    expected = re.sub(r'\bhref="([^"]+)"', github_link, original)
    assert render(description) == expected, "Unexpected PyPI description or links"


def check_metadata(data, project):
    metadata = BytesParser().parsebytes(data)
    assert metadata["Name"] == project["name"] == "toolframe-mcp"
    assert metadata["Version"] == project["version"]
    assert metadata["Requires-Python"] == project["requires-python"]
    assert metadata["Description-Content-Type"] == "text/markdown"
    check_readme(
        (ROOT / "README.md").read_text(encoding="utf-8"),
        metadata.get_payload(decode=True).decode("utf-8"),
    )
    assert metadata["License-Expression"] == "Apache-2.0"
    assert set(metadata.get_all("License-File")) == {"LICENSE", "NOTICE"}
    assert metadata["Author-email"] == "byfb <62798989+byfb@users.noreply.github.com>"
    assert set(metadata.get_all("Project-URL")) == {
        f"Homepage, {REPOSITORY}",
        f"Repository, {REPOSITORY}",
        f"Documentation, {REPOSITORY}#readme",
        f"Issues, {REPOSITORY}/issues",
    }
    requires = {Requirement(value) for value in metadata.get_all("Requires-Dist")}
    assert requires == {Requirement(value) for value in project["dependencies"]}
    assert all(req.url is None for req in requires)


def check_archives(directory):
    project = tomllib.loads((ROOT / "pyproject.toml").read_text())["project"]
    stem = f"toolframe_mcp-{project['version']}"
    wheel = directory / f"{stem}-py3-none-any.whl"
    source = directory / f"{stem}.tar.gz"
    assert set(directory.iterdir()) == {wheel, source}
    assert not wheel.is_symlink() and not source.is_symlink()
    files = {
        path.relative_to(ROOT / "src").as_posix(): path.read_bytes()
        for path in (ROOT / "src/toolframe_mcp").glob("*.py")
    }
    with zipfile.ZipFile(wheel) as archive:
        info = f"{stem}.dist-info"
        check_metadata(archive.read(f"{info}/METADATA"), project)
        assert {
            n for n in archive.namelist() if not n.startswith(f"{info}/")
        } == files.keys()
        for name, data in files.items():
            assert archive.read(name) == data, name
        for name in ("LICENSE", "NOTICE"):
            assert archive.read(f"{info}/licenses/{name}") == (ROOT / name).read_bytes()

    with tarfile.open(source) as archive:

        def read(name):
            return archive.extractfile(f"{stem}/{name}").read()

        check_metadata(read("PKG-INFO"), project)
        contents = {f"src/{name}": data for name, data in files.items()}
        for path in (ROOT / "tests").glob("test_*.py"):
            contents[f"tests/{path.name}"] = path.read_bytes()
        for name in ("LICENSE", "NOTICE", "README.md", "pyproject.toml", ".gitignore"):
            contents[name] = (ROOT / name).read_bytes()
        assert all(member.isfile() for member in archive)
        assert sorted(archive.getnames()) == sorted(
            f"{stem}/{name}" for name in [*contents, "PKG-INFO"]
        )
        for name, data in contents.items():
            assert read(name) == data, name
    return {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in (wheel, source)}


if __name__ == "__main__":
    hashes = json.dumps(check_archives(Path(sys.argv[1])))
    print(hashes)
    if output := os.getenv("GITHUB_OUTPUT"):
        with open(output, "a") as stream:
            print(f"distribution-sha256={hashes}", file=stream)
