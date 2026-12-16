"""The handbook build kit (docs-build/): the book stays in step with the site,
links between guides resolve, and the kit is self-contained.

The full build (pandoc, xelatex, Chrome) runs in miquiz-docs.yml and with
``make docs-all``; these checks need none of those tools.
"""

from __future__ import annotations

import importlib.util
import os
import shutil
import re
import subprocess
import sys
import tomllib
import zipfile
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest

ROOT = Path(__file__).resolve().parents[1]
KIT = ROOT / "docs-build"
DOCS = ROOT / "docs"
VARIANTS = ("a4", "b5", "dark_a4", "dark_b5")


def load_assemble() -> ModuleType:
    spec = importlib.util.spec_from_file_location("assemble", KIT / "assemble.py")
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


assemble: Any = load_assemble()


def manifest() -> dict[str, Any]:
    return tomllib.loads((KIT / "book.toml").read_text(encoding="utf-8"))


def book_guides() -> list[str]:
    return [name for part in manifest()["parts"] for name in part["files"]]


def test_the_book_has_every_guide_once() -> None:
    guides = sorted(p.name for p in DOCS.glob("*.md") if p.name != "index.md")
    assert sorted(book_guides()) == guides
    assert len(book_guides()) == len(set(book_guides()))


def test_the_site_nav_has_the_same_guides() -> None:
    text = (ROOT / "mkdocs.yml").read_text(encoding="utf-8")
    nav = re.findall(r"^  - [^:]+: (\S+\.md)$", text, re.M)
    assert nav[0] == "index.md"
    assert sorted(nav[1:]) == sorted(book_guides())


def test_the_book_assembles(tmp_path: Path) -> None:
    out = tmp_path / "book.md"
    done = subprocess.run(
        [sys.executable, str(KIT / "assemble.py"), "--out", str(out), "--no-images"],
        capture_output=True,
        text=True,
        check=False,
    )
    assert done.returncode == 0, done.stderr
    text = out.read_text(encoding="utf-8")
    parts = re.findall(r"^# (.+) \{\.part\}$", text, re.M)
    assert parts == [p["title"] for p in manifest()["parts"]]
    # Inside the book no link points at a guide file any more.
    assert not re.search(r"\]\([a-z-]+\.md", text)
    assert "](images/admin-home-light.jpg)" in text
    assert ".webp)" not in text


def test_the_student_handout_assembles(tmp_path: Path) -> None:
    out = tmp_path / "student-guide.md"
    done = subprocess.run(
        [
            sys.executable,
            str(KIT / "assemble.py"),
            "--source",
            str(DOCS / "student-guide.md"),
            "--out",
            str(out),
            "--no-images",
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    assert done.returncode == 0, done.stderr
    text = out.read_text(encoding="utf-8")
    assert text.startswith("# Student guide\n")
    assert "](images/login-light.jpg)" in text
    assert ".webp)" not in text


def test_links_between_guides_become_anchors() -> None:
    src = DOCS / "install.md"
    ops = DOCS / "operations.md"
    ids = {src: ["installing-miquiz", "x"], ops: ["running-miquiz", "restore"]}
    images: list[str] = []
    text = "[a](operations.md#restore) [b](operations.md) ![c](images/p.webp) [d](#x)"
    out = assemble.rewrite_links(text, src, ids, images)
    assert out == "[a](#restore) [b](#running-miquiz) ![c](images/p.jpg) [d](#x)"
    assert images == ["p.webp"]
    shown = "Write `[a](nowhere.md)` to link."
    assert assemble.rewrite_links(shown, src, ids, []) == shown


@pytest.mark.parametrize(
    ("text", "why"),
    [
        ("[a](operations.md#missing)", "no heading for operations.md#missing"),
        ("[a](#missing)", "no heading for #missing"),
        ("[a](../README.md)", "not in the book"),
        ("[a](notes.txt)", "cannot place link"),
    ],
)
def test_a_broken_link_stops_the_build(text: str, why: str) -> None:
    src, ops = DOCS / "install.md", DOCS / "operations.md"
    ids = {src: ["installing-miquiz"], ops: ["running-miquiz"]}
    with pytest.raises(assemble.AssemblyError, match=re.escape(why)):
        assemble.rewrite_links(text, src, ids, [])


def test_code_blocks_are_left_alone() -> None:
    src = DOCS / "install.md"
    text = "```\n[a](nowhere.md#x)\n```\n"
    assert assemble.rewrite_links(text, src, {src: ["t"]}, []) == text.rstrip("\n")


def test_slugs_match_pandoc_and_mkdocs() -> None:
    assert assemble.slug("Deploy from GHCR (container)") == "deploy-from-ghcr-container"
    assert assemble.slug("HTTP on a LAN, or HTTPS behind Caddy") == (
        "http-on-a-lan-or-https-behind-caddy"
    )
    assert assemble.slug("The `miquiz` image") == "the-miquiz-image"


@pytest.mark.parametrize("variant", VARIANTS)
def test_templates_are_complete_and_own(variant: str) -> None:
    text = (KIT / "templates" / f"{variant}.tex.in").read_text(encoding="utf-8")
    assert text.count("%%__BOOK_CONTENT__%%") == 1
    for placeholder in ("@@BOOK_TITLE@@", "@@VERSION@@", "@@AUTHOR@@", "@@FONT_DIR@@"):
        assert placeholder in text, placeholder
    assert "assets/cover.jpg" in text
    assert "\\newcommand*\\pandocbounded" in text  # images scale to their column
    assert text.count("\\titleformat{\\chapter}") == 1
    assert "EduMatcher" not in text.replace("johan162/EduMatcher", "")


def test_the_kit_never_reaches_outside_miquiz() -> None:
    makefile = (ROOT / "Makefile").read_text(encoding="utf-8")
    docs_part = makefile.split("# --- the handbook", 1)[1]
    # No path into the rest of the repository (the build dir's own
    # `ln -s ../images` is local).
    assert not re.search(r"\.\./(\.\.|docs|scripts|build-tools)\b", docs_part)
    cover = (KIT / "cover" / "cover-template.html").read_text(encoding="utf-8")
    assert not re.search(r"(src|href)=\"https?://", cover)
    assert "@import" not in cover and "googleapis" not in cover
    fonts = {p.name for p in (KIT / "cover" / "fonts").iterdir()}
    assert "OFL.txt" in fonts  # the font's licence travels with it
    assert {"Montserrat-SemiBold.otf", "Montserrat-Black.otf"} <= fonts


def test_the_site_loads_nothing_from_the_internet() -> None:
    text = (ROOT / "mkdocs.yml").read_text(encoding="utf-8")
    assert "font: false" in text
    assert "extra_javascript" not in text


def test_every_source_file_is_in_git() -> None:
    """A file that exists only on the developer's disk builds locally and
    fails in CI. That happened: the repository's `cover/` ignore rule (meant
    for coverage output) swallowed docs-build/cover/."""
    git = shutil.which("git")
    inside = git and subprocess.run(
        [git, "rev-parse", "--is-inside-work-tree"],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=False,
    )
    if not git or not inside or inside.returncode != 0:
        pytest.skip("not a git checkout")
    roots = ["docs-build", "deploy", "docs", "scripts", "src"]
    ignored = subprocess.run(
        [git, "ls-files", "--others", "--ignored", "--exclude-standard", *roots],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=True,
    ).stdout.split()
    generated = ("docs/downloads/", "__pycache__/", ".pyc")
    assert [p for p in ignored if not any(g in p for g in generated)] == []


# Every LaTeX package the templates load, by TeX Live collection (from
# texlive.tlpdb). CI installs the Ubuntu package of each collection; a package
# added to a template must be added here, which shows whether CI needs another.
LATEX_COLLECTIONS = {
    "texlive-latex-base": {
        "graphicx",
        "calc",
        "amsmath",
        "amssymb",
        "longtable",
        "array",
        "fancyhdr",
        "hyperref",
        "colortbl",
        "geometry",
    },
    "texlive-latex-recommended": {
        "fontspec",
        "xcolor",
        "booktabs",
        "fancyvrb",
        "eso-pic",
        "parskip",
        "setspace",
        "etoolbox",
    },
    "texlive-latex-extra": {
        "titlesec",
        "tcolorbox",
        "shorttoc",
        "xurl",
        "newunicodechar",
    },
    "texlive-plain-generic": {"soul"},
}


def test_ci_installs_every_latex_package_the_templates_load() -> None:
    sources = [*(KIT / "templates").glob("*.tex.in"), KIT / "latex-tables.tex"]
    used: set[str] = set()
    for path in sources:
        for group in re.findall(
            r"\\usepackage(?:\[[^\]]*\])?\{([^}]+)\}", path.read_text(encoding="utf-8")
        ):
            used.update(name.strip() for name in group.split(","))
    known = {name for names in LATEX_COLLECTIONS.values() for name in names}
    assert used - known == set(), "map the new package to its TeX Live collection"
    workflow = ROOT.parent / ".github" / "workflows" / "miquiz-docs.yml"
    if not workflow.exists():
        pytest.skip("outside the EduMatcher repository")
    apt = workflow.read_text(encoding="utf-8")
    for package in LATEX_COLLECTIONS:
        assert package in apt, package
    assert "texlive-pictures" in apt  # pgf, which tcolorbox loads


def test_the_epub_gets_a_real_date() -> None:
    # epubcheck rejects an empty dc:date, which is what pandoc writes when the
    # date it is given is not a date (the version "v0.1.1" once was).
    makefile = (ROOT / "Makefile").read_text(encoding="utf-8")
    epub_rule = makefile.split("$(BOOK_EPUB):", 1)[1].split("\n\n", 1)[0]
    assert '--metadata date="$(shell date -u +%Y-%m-%d)"' in epub_rule
    assert 'date="v$(VERSION)' not in epub_rule


@pytest.mark.parametrize("invalid", ["", "miquiz-handbook.epub", "miquiz-student.epub"])
def test_ci_checks_each_epub_and_stops_on_failure(tmp_path: Path, invalid: str) -> None:
    workflow = ROOT.parent / ".github" / "workflows" / "miquiz-docs.yml"
    if not workflow.exists():
        pytest.skip("outside the EduMatcher repository")
    text = workflow.read_text(encoding="utf-8")
    match = re.search(
        r"      - name: Check the EPUBs\n        run: \|\n((?:          .*\n)+)",
        text,
    )
    assert match is not None
    script = "\n".join(line[10:] for line in match.group(1).splitlines())
    books = tmp_path / "dist" / "docs"
    books.mkdir(parents=True)
    names = ["miquiz-handbook.epub", "miquiz-student.epub"]
    for name in names:
        (books / name).touch()
    checker = tmp_path / "epubcheck"
    checker.write_text(
        '#!/bin/sh\n[ "$#" -eq 1 ] || exit 2\n'
        'echo "$1" >> "$CHECKED"\n[ "${1##*/}" != "$INVALID" ]\n',
        encoding="utf-8",
    )
    checker.chmod(0o755)
    checked = tmp_path / "checked"
    done = subprocess.run(
        ["bash", "-e", "-o", "pipefail", "-c", script],
        cwd=tmp_path,
        env={
            **os.environ,
            "PATH": f"{tmp_path}:{os.environ['PATH']}",
            "CHECKED": str(checked),
            "INVALID": invalid,
        },
        capture_output=True,
        text=True,
        check=False,
    )
    expected = names[: names.index(invalid) + 1] if invalid else names
    assert checked.read_text().splitlines() == [f"dist/docs/{n}" for n in expected]
    assert (done.returncode == 0) == (invalid == "")


def test_the_student_handout_targets_both_formats() -> None:
    makefile = (ROOT / "Makefile").read_text(encoding="utf-8")
    assert re.search(
        r"^student-handout:.*\bSTUDENT_PDF\b.*\bSTUDENT_EPUB\b", makefile, re.M
    )
    assert "miquiz-student-handout-a4-$(VERSION).pdf" in makefile
    assert "miquiz-student-handout-$(VERSION).epub" in makefile
    cover = (KIT / "cover" / "cover-template.html").read_text(encoding="utf-8")
    assert "@@EDITION@@" in cover
    assert "@@EYEBROW@@" in cover
    assert "@@TITLE_SUFFIX@@" in cover
    assert "white-space: nowrap;" in cover
    assert "font-size: 18.9mm;" in cover
    assert "@@EYEBROW@@" in cover
    assert "@@TITLE_SUFFIX@@" in cover


@pytest.mark.skipif(
    shutil.which("make") is None or shutil.which("zip") is None,
    reason="make or zip not installed",
)
def test_the_bundle_zips_the_four_pdfs(tmp_path: Path) -> None:
    version = tomllib.loads((ROOT / "pyproject.toml").read_text())["project"]["version"]
    variants = ["a4", "b5", "dark_a4", "dark_b5"]
    pdfs = [f"miquiz-handbook_{v}-{version}.pdf" for v in variants]
    for name in pdfs:
        (tmp_path / name).write_bytes(b"%PDF-1.5 " + name.encode())
    # -o: take the stand-in PDFs as up to date instead of rebuilding them.
    keep = [arg for name in pdfs for arg in ("-o", str(tmp_path / name))]
    done = subprocess.run(
        ["make", "--no-print-directory", "docs-bundle", f"DOCS_DIST={tmp_path}", *keep],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=False,
    )
    assert done.returncode == 0, done.stdout + done.stderr
    bundle = tmp_path / f"miquiz-handbook-bundle-{version}.zip"
    with zipfile.ZipFile(bundle) as archive:
        assert sorted(archive.namelist()) == sorted(pdfs)  # flat, no directories
        assert archive.read(pdfs[0]).startswith(b"%PDF")
    makefile = (ROOT / "Makefile").read_text(encoding="utf-8")
    assert re.search(r"^docs-all:.*\bdocs-bundle\b", makefile, re.M)
