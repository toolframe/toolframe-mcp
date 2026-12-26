"""Exercise publication gates without contacting GitHub or PyPI."""

import hashlib
import io
import json
import subprocess
from unittest.mock import Mock

import check_release
import pytest

VERSION = "0.1.0"
TAG = f"refs/tags/v{VERSION}"
SHA = "4" * 40
WHEEL = f"toolframe_mcp-{VERSION}-py3-none-any.whl"
SDIST = f"toolframe_mcp-{VERSION}.tar.gz"
HASHES = {name: hashlib.sha256(name.encode()).hexdigest() for name in (WHEEL, SDIST)}


@pytest.mark.parametrize("ref", ["refs/heads/main", "refs/tags/0.1.0", TAG + ".1"])
def test_tag_must_equal_the_project_version(ref):
    with pytest.raises(ValueError, match="Publication requires"):
        check_release.check_tag(VERSION, ref, SHA)


def test_tag_resolves_to_the_dispatched_commit_on_main(monkeypatch):
    resolve = Mock(side_effect=[SHA, SHA])
    ancestor = Mock()
    monkeypatch.setattr(subprocess, "check_output", resolve)
    monkeypatch.setattr(subprocess, "run", ancestor)
    check_release.check_tag(VERSION, TAG, SHA)
    assert [call.args[0][-1] for call in resolve.call_args_list] == [
        "HEAD^{commit}",
        TAG + "^{commit}",
    ]
    ancestor.assert_called_once_with(
        ["git", "merge-base", "--is-ancestor", SHA, "refs/remotes/origin/main"],
        check=True,
    )


def test_moved_tag_or_commit_outside_main_fails(monkeypatch):
    monkeypatch.setattr(subprocess, "check_output", Mock(side_effect=[SHA, "9" * 40]))
    with pytest.raises(ValueError, match="does not point to"):
        check_release.check_tag(VERSION, TAG, SHA)

    monkeypatch.setattr(subprocess, "check_output", Mock(return_value=SHA))
    failure = subprocess.CalledProcessError(1, "git merge-base")
    monkeypatch.setattr(subprocess, "run", Mock(side_effect=failure))
    with pytest.raises(subprocess.CalledProcessError):
        check_release.check_tag(VERSION, TAG, SHA)


@pytest.fixture
def release(monkeypatch):
    files = [
        {
            "filename": name,
            "url": f"https://files.pythonhosted.org/packages/{name}",
            "packagetype": kind,
            "digests": {"sha256": HASHES[name]},
            "yanked": False,
        }
        for name, kind in [(WHEEL, "bdist_wheel"), (SDIST, "sdist")]
    ]
    info = {"name": "toolframe-mcp", "version": VERSION}
    metadata = {"info": info, "urls": files}

    def open_file(url, timeout):
        if url == f"https://pypi.org/pypi/toolframe-mcp/{VERSION}/json":
            return io.BytesIO(json.dumps(metadata).encode())
        return io.BytesIO(url.rsplit("/", 1)[-1].encode())

    monkeypatch.setattr(check_release.urllib.request, "urlopen", open_file)
    return metadata


def test_both_public_files_match_after_indexing(release, monkeypatch):
    delayed = release["urls"].pop()
    wait = Mock(side_effect=lambda seconds: release["urls"].append(delayed))
    monkeypatch.setattr(check_release.time, "sleep", wait)
    check_release.verify_publication(VERSION, HASHES)
    wait.assert_called_once()


@pytest.mark.parametrize(
    "changes",
    [
        {"filename": SDIST},
        {"yanked": True},
        {"packagetype": "sdist"},
        {"url": f"https://untrusted.example/{WHEEL}"},
        {"digests": {"sha256": "0" * 64}},
    ],
)
def test_reject_unexpected_public_files(release, changes):
    release["urls"][0].update(changes)
    with pytest.raises(ValueError, match="PyPI"):
        check_release.verify_publication(VERSION, HASHES)


def test_check_downloaded_bytes_even_when_pypi_agrees_with_ci(release):
    expected = {**HASHES, SDIST: "0" * 64}
    release["urls"][1]["digests"]["sha256"] = expected[SDIST]
    with pytest.raises(ValueError, match="download differs"):
        check_release.verify_publication(VERSION, expected)


def test_reject_example_in_publication():
    with pytest.raises(ValueError, match="only the validated provider"):
        check_release.verify_publication(VERSION, {**HASHES, "reading_list.whl": ""})
