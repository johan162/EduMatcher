# docs-build: the miquiz handbook build kit

Everything needed to turn the guides in `../docs/` into a book, in one
directory that depends on nothing outside `miquiz/`. The same Markdown is
the web site (MkDocs, `../mkdocs.yml`).

| Output | Target | File |
|---|---|---|
| PDF, A4 light (duplex print) | `make docs-pdf` | `dist/docs/miquiz-handbook_a4-<version>.pdf` |
| PDF, A4 dark (screen) | ″ | `…_dark_a4-<version>.pdf` |
| PDF, B5 light | ″ | `…_b5-<version>.pdf` |
| PDF, B5 dark (tablet) | ″ | `…_dark_b5-<version>.pdf` |
| The four PDFs, zipped | `make docs-bundle` | `dist/docs/miquiz-handbook-bundle-<version>.zip` |
| EPUB 3 | `make docs-epub` | `dist/docs/miquiz-handbook-<version>.epub` |
| Student handout PDF | `make student-handout` | `dist/docs/miquiz-student-handout-a4-<version>.pdf` |
| Student handout EPUB | `make student-handout` | `dist/docs/miquiz-student-handout-<version>.epub` |
| Web site | `make docs-html` | `site/`, with the books under `downloads/` |
| All of it | `make docs-all` | |

`make docs-serve` serves the site with live reload; `make docs-clean`
removes all output. Run from `miquiz/`.

## Requirements

- `poetry install --with docs` (MkDocs, Material for MkDocs, Pillow).
- pandoc 3.8 or newer.
- xelatex with TeX Live's `latex`, `latex-recommended`, `latex-extra`,
  `pictures`, `plain-generic` and `fonts-recommended` collections (Debian and
  Ubuntu name the packages `texlive-<collection>`), and the DejaVu fonts.
- Chrome or Chromium, for the cover (`CHROME=` picks a binary).

`.github/workflows/miquiz-docs.yml` installs exactly these on a clean
runner, so it is also the reference for a new machine.

## Pipeline

```text
book.toml ─► assemble.py ─► .build-docs/book.md + images/*.jpg
                              │
             ┌────────────────┴───────────────┐
             ▼                                ▼
  pandoc → LaTeX (Lua filters)       pandoc → EPUB 3 (Lua filters,
  latex-table-rules.awk              epub.css, embedded Montserrat,
  templates/<variant>.tex.in         cover) → epub_a11y.py
  xelatex × 2
             ▼                                ▼
  dist/docs/*.pdf                    dist/docs/*.epub

cover/cover-template.html ─► render-cover.sh (headless Chrome) ─► cover.png ─► cover.jpg
```

## What is here

| Path | Purpose |
|---|---|
| `book.toml` | Title, subtitle, author, and the parts with their guides, in order. A test keeps it in step with `../docs/`. |
| `front/` | Book-only front matter (not on the web site). |
| `assemble.py` | Joins the guides and inserts the part headings. It turns links between guides into links inside the book (and fails on a broken one), and converts the WebP screenshots to JPEG, which xelatex can read. |
| `templates/` | The four LaTeX templates. `@@…@@` placeholders are filled by the Makefile. |
| `filters/` | pandoc Lua filters: `parts.lua` (part headings), `pagebreaks.lua` (`<!-- pagebreak:a4 -->` etc.), `admonitions.lua` (`!!! note` boxes). |
| `latex-tables.tex`, `latex-table-rules.awk` | Booktabs table rules for the PDFs. |
| `epub.css.in`, `epub_a11y.py` | EPUB styling, and schema.org accessibility metadata. |
| `cover/` | The cover: an HTML template with inline SVG artwork, the renderer, and the vendored Montserrat font (SIL Open Font License, `cover/fonts/OFL.txt`), also used for headings in the PDFs and EPUB. |

## Origin

The pipeline follows the EduMatcher documentation build (`../../docs/build/`):
manifest, pandoc with the same Lua filters, the same four templates, xelatex
twice, and the EPUB accessibility patch. Everything here is an own copy,
adapted:

- **Templates:** the miquiz colours and font, and unnumbered sections (the
  guides number their own steps). Pandoc's real `\pandocbounded`, so
  screenshots scale to their column. A check-mark glyph fallback. A broken
  duplicate `\titleformat` in the dark B5 template is removed.
- **Not used:** the Mermaid filter and the shell-output expansion, because the
  guides have no diagrams and no generated command output.
- **Cover:** rendered at an exact size, so no ImageMagick trimming is needed.
  It loads no web fonts.

## Writing for both the site and the book

- Start every guide with one `# Title`: it becomes a chapter.
- Link to another guide as `other.md` or `other.md#heading-id`. MkDocs
  checks the site, and `assemble.py` and `tests/test_docs.py` check the book.
- Put screenshots in `../docs/images/` as WebP. The book converts them.
- To add a guide, add it to `book.toml` and to `nav` in `../mkdocs.yml`.
