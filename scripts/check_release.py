"""Check the selected release commit or verify both files served by PyPI."""

import argparse
import hashlib
import json
import os
import subprocess
import time
import tomllib
import urllib.error
import urllib.request
from pathlib import Path
from urllib.parse import urlsplit


def check_tag(version, ref, sha):
    expected = f"refs/tags/v{version}"
    if ref != expected:
        raise ValueError(f"Publication requires {expected}, got {ref}")
    for revision in ("HEAD", ref):
        commit = subprocess.check_output(
            ["git", "rev-parse", "--verify", f"{revision}^{{commit}}"], text=True
        ).strip()
        if commit != sha:
            raise ValueError(f"{revision} does not point to {sha}")
    subprocess.run(
        ["git", "merge-base", "--is-ancestor", sha, "refs/remotes/origin/main"],
        check=True,
    )


def verify_publication(version, expected):
    names = {
        f"toolframe_mcp-{version}-py3-none-any.whl": "bdist_wheel",
        f"toolframe_mcp-{version}.tar.gz": "sdist",
    }
    if expected.keys() != names.keys():
        raise ValueError("Expected only the validated provider wheel and sdist")

    endpoint = f"https://pypi.org/pypi/toolframe-mcp/{version}/json"
    # PyPI may expose the first upload before the other archive is indexed.
    for attempt in range(6):
        try:
            with urllib.request.urlopen(endpoint, timeout=20) as response:
                release = json.load(response)
        except urllib.error.HTTPError as error:
            if error.code not in {404, 429, 500, 502, 503, 504} or attempt == 5:
                raise
        else:
            if len(release["urls"]) >= 2 or attempt == 5:
                break
        time.sleep(5)

    info = release["info"]
    if info["name"] != "toolframe-mcp" or info["version"] != version:
        raise ValueError("PyPI returned a different project or version")
    files = release["urls"]
    if sorted(item["filename"] for item in files) != sorted(names):
        raise ValueError("PyPI file list differs from the validated release")
    for item in files:
        name = item["filename"]
        url = urlsplit(item["url"])
        if (
            item["packagetype"] != names[name]
            or item["yanked"]
            or url.scheme != "https"
            or url.netloc != "files.pythonhosted.org"
            or not url.path.endswith("/" + name)
            or item["digests"]["sha256"] != expected[name]
        ):
            raise ValueError(f"Unexpected PyPI metadata for {name}")
        with urllib.request.urlopen(item["url"], timeout=30) as response:
            digest = hashlib.file_digest(response, "sha256").hexdigest()
        if digest != expected[name]:
            raise ValueError(f"PyPI download differs from the validated file: {name}")
        print(f"{digest}  {name}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("check", choices=("tag", "pypi"))
    args = parser.parse_args()
    version = tomllib.loads(Path("pyproject.toml").read_text())["project"]["version"]
    if args.check == "tag":
        check_tag(version, os.environ["GITHUB_REF"], os.environ["GITHUB_SHA"])
    else:
        verify_publication(version, json.loads(os.environ["EXPECTED_HASHES"]))
