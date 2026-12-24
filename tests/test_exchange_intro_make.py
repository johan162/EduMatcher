"""Dependency checks for the Exchange Intro book build."""

import os
import subprocess
from pathlib import Path

import pytest

BOOK = Path(__file__).resolve().parents[1] / "docs-exchange-intro"


@pytest.mark.parametrize("goal", ["epub-docs", "epub", "pdf"])
def test_book_waits_for_cover_and_rebuilds_when_it_changes(
    tmp_path: Path, goal: str
) -> None:
    cover = tmp_path / "cover.png"
    epub = tmp_path / "book.epub"
    pdf = tmp_path / "book.pdf"
    output = pdf if goal == "pdf" else epub
    css = tmp_path / "epub.css"
    css.touch()
    overrides = tmp_path / "overrides.mk"
    overrides.write_text(
        "$(EPUB_COVER):\n"
        "\t@sleep 0.2; echo cover > $@\n"
        "$(EXCHANGE_INTRO_EPUB):\n"
        "\t@cat $(EPUB_COVER) > $@\n"
        "$(EXCHANGE_INTRO_A4_PDF):\n"
        "\t@cat $(EPUB_COVER) > $@\n"
        "cover:\n"
        "\t@:\n",
        encoding="utf-8",
    )
    command = [
        "make",
        "-j4",
        "-f",
        "Makefile",
        "-f",
        str(overrides),
        f"EPUB_COVER={cover}",
        f"EXCHANGE_INTRO_EPUB={epub}",
        f"EXCHANGE_INTRO_A4_PDF={pdf}",
        f"EXCHANGE_INTRO_A4_TEMPLATE={css}",
        f"EXCHANGE_INTRO_LUA_FILTER={css}",
        f"BACK_COVER_PNG={css}",
        f"BACK_COVER_TEX={css}",
        f"EPUB_CSS={css}",
        "EPUB_DEPS=",
        "EXCHANGE_INTRO_MD_SOURCES=",
        "EXCHANGE_INTRO_PDF_DEPS=",
        "EXCHANGE_INTRO_PDF_MD_SOURCES=",
        f"NODE_MODULES_PATH={tmp_path}",
        f"DIST_DIR={tmp_path}",
        "epub-docs" if goal == "epub-docs" else str(output),
    ]

    subprocess.run(command, cwd=BOOK, check=True, capture_output=True, text=True)
    assert cover.is_file()
    assert output.is_file()

    output.write_text("stale\n", encoding="utf-8")
    cover.unlink()
    subprocess.run(command, cwd=BOOK, check=True, capture_output=True, text=True)
    assert output.read_text(encoding="utf-8") == "cover\n"

    cover.write_text("updated\n", encoding="utf-8")
    older = cover.stat().st_mtime_ns - 1_000_000_000
    os.utime(output, ns=(older, older))
    subprocess.run(command, cwd=BOOK, check=True, capture_output=True, text=True)
    assert output.read_text(encoding="utf-8") == "updated\n"
