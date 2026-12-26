"""Run the PR checks with the same commit-check policy as the Quality job."""

import os
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
TITLE = "feat(mcp): publish authorized templates, App preferences and catalog changes"


@pytest.mark.parametrize(
    "title,number,valid",
    [
        (TITLE, 1, False),
        (TITLE[:-1], 1, True),
        (TITLE[:-1], 12, False),
        (TITLE.replace("App", "UI")[:-1], 12, True),
        ("fix(mcp): handle `tools/list` and $(exit 1) literally", 123, True),
    ],
)
def test_default_squash_subject(tmp_path, title, number, valid):
    workflow = (ROOT / ".github/workflows/quality.yml").read_text()
    assert "PR_NUMBER: ${{ github.event.pull_request.number }}" in workflow
    start = workflow.index('if [[ "$GITHUB_EVENT_NAME" == pull_request ]]; then')
    end = workflow.index("fi\n", start) + 2
    result = subprocess.run(
        ["bash", "-eo", "pipefail", "-c", workflow[start:end]],
        cwd=ROOT,
        env={
            **os.environ,
            "GITHUB_EVENT_NAME": "pull_request",
            "PR_TITLE": title,
            "PR_NUMBER": str(number),
            "RUNNER_TEMP": str(tmp_path),
        },
        check=False,
        capture_output=True,
        text=True,
    )
    output = result.stdout + result.stderr
    assert (tmp_path / "title").read_text() == f"{title}\n"
    assert (tmp_path / "squash-subject").read_text() == f"{title} (#{number})\n"
    assert (result.returncode == 0) is valid, output
    if not valid:
        assert "CC004" in output
