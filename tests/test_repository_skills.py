"""Verify that contributor checklists can be followed from a plain checkout."""

import re
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


def test_contributor_checklists_are_included_and_indexed():
    """Match the contributor guide's linked skills to actual, readable checklists.

    Returns:
        None. Fails for a missing checklist, an unlisted skill, or an entry
        without its name, usage description or instructions.
    """
    guide = (ROOT / "DEVELOPMENT.md").read_text(encoding="utf-8")
    index = guide.split("## Contributor review checklists\n", 1)[1].split("\n## ", 1)[0]
    listed = set(re.findall(r"\]\((skills/[\w-]+/SKILL\.md)\)", index))
    included = {p.relative_to(ROOT).as_posix() for p in (ROOT / "skills").glob("*/SKILL.md")}
    assert included, "No repository checklists found"
    assert listed == included, f"Missing files: {listed - included}; missing links: {included - listed}"
    for relative_path in sorted(included):
        path = ROOT / relative_path
        opening, metadata, body = path.read_text(encoding="utf-8").split("---\n", 2)
        assert not opening and body.strip(), f"{relative_path}: missing frontmatter or instructions"
        assert f"name: {path.parent.name}" in metadata.splitlines(), relative_path
        assert re.search(r"^description:[ \t]+\S", metadata, re.MULTILINE), relative_path
