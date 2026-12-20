"""The docs (README.md and docs/*.md, workplan MQ14) have no broken links:
every relative link and image exists, and every #anchor names a heading."""

from __future__ import annotations

import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
DOCS = [ROOT / "README.md", *sorted((ROOT / "docs").glob("*.md"))]
LINK = re.compile(r"!?\[[^\]]*\]\(([^)\s]+)\)")
FENCE = re.compile(r"^```.*?^```", re.S | re.M)


def anchors(path: Path) -> set[str]:
    """GitHub's heading slugs: lower case, punctuation dropped, spaces to -."""
    text = FENCE.sub("", path.read_text(encoding="utf-8"))
    out: set[str] = set()
    for heading in re.findall(r"^#{1,6} (.+)$", text, re.M):
        slug = re.sub(r"[^\w\- ]", "", heading.strip().lower()).replace(" ", "-")
        out.add(slug)
    return out


def links(path: Path) -> list[str]:
    return LINK.findall(FENCE.sub("", path.read_text(encoding="utf-8")))


@pytest.mark.parametrize("doc", DOCS, ids=lambda p: p.name)
def test_relative_links_and_anchors_resolve(doc: Path) -> None:
    broken: list[str] = []
    for target in links(doc):
        if re.match(r"^[a-z]+:", target):
            continue  # http(s), mailto: not checked offline
        if target.startswith("downloads/"):
            continue  # the built books, copied there by make docs-html
        file_part, _, anchor = target.partition("#")
        dest = (doc.parent / file_part).resolve() if file_part else doc
        if not dest.exists():
            broken.append(target)
        elif anchor and dest.suffix == ".md" and anchor not in anchors(dest):
            broken.append(target)
    assert broken == []


def test_every_image_in_docs_is_used() -> None:
    used = {Path(t).name for d in DOCS for t in links(d) if "images/" in t}
    present = {p.name for p in (ROOT / "docs" / "images").iterdir()}
    assert present - used == set()
    assert used - present == set()


def test_the_guides_show_both_themes() -> None:
    for name in ("admin-guide.md", "student-guide.md"):
        shown = [t for t in links(ROOT / "docs" / name) if "images/" in t]
        light = {t.replace("-light.", ".") for t in shown if "-light." in t}
        dark = {t.replace("-dark.", ".") for t in shown if "-dark." in t}
        assert light and light == dark, name
