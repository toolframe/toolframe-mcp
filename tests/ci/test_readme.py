"""Check the build hook against the links PyPI renders from our Markdown."""

import re
import tomllib

import pytest
from check_artifacts import ROOT, check_readme

SOURCE = """\
[Guide](./docs/migration.md#switch) and [license](LICENSE).
[Heading](#quick-start) [external](https://example.com/doc#part) [email](mailto:user@example.com)
![Local](docs/banner.png) ![Remote](https://example.com/banner.png)
<img src="https://raw.githubusercontent.com/toolframe/toolframe-mcp/main/banner.png">
"""
BASE = "https://github.com/toolframe/toolframe-mcp/blob/main/"
EXPECTED = SOURCE.replace("./docs/migration.md", BASE + "docs/migration.md").replace(
    "(LICENSE)", f"({BASE}LICENSE)"
)


def test_only_inline_repository_links_change():
    config = tomllib.loads((ROOT / "pyproject.toml").read_text())
    hook = config["tool"]["hatch"]["metadata"]["hooks"]["fancy-pypi-readme"]
    (rule,) = hook["substitutions"]
    description = re.sub(rule["pattern"], rule["replacement"], SOURCE)
    assert description == EXPECTED
    check_readme(SOURCE, description)


@pytest.mark.parametrize(
    "description",
    [
        SOURCE,
        EXPECTED.replace("#switch", ""),
        EXPECTED.replace("https://example.com/doc", BASE + "doc"),
        EXPECTED.replace("docs/banner.png", BASE + "docs/banner.png"),
    ],
)
def test_reject_unresolved_links_or_other_rendering_changes(description):
    with pytest.raises(AssertionError, match="PyPI description"):
        check_readme(SOURCE, description)
