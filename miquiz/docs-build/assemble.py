#!/usr/bin/env python3
"""Assemble the miquiz handbook from book.toml into one Markdown file.

    assemble.py --out BUILD/book.md [--images BUILD/images | --no-images]
    assemble.py --meta title|subtitle|author
    assemble.py --sources         (every input file, for make dependencies)
    assemble.py --source docs/student-guide.md --out BUILD/student.md

What it does to the guides in ../docs/, in manifest order:

- Inserts one ``# Title {.part}`` heading per part (parts.lua makes it a
  LaTeX \\part).
- Rewrites links between guides into links inside the book: ``x.md#anchor``
  becomes ``#anchor`` and ``x.md`` becomes the guide's first heading. A link
  to an anchor that no heading in the target defines is an error, so a
  broken cross-reference never reaches a PDF.
- Points every ``images/NAME.webp`` at ``images/NAME.jpg`` and converts the
  screenshot with Pillow, because xelatex cannot read WebP. JPEG, not PNG:
  the screenshots are already lossy, and PNG would double the PDF's size.
  Every EPUB reader takes JPEG. ``--no-images`` skips the conversion.

Anchors are made the way pandoc and MkDocs both make them, so the same
fragment works on the web site, in the PDF and in the EPUB.
"""

from __future__ import annotations

import argparse
import re
import sys
import tomllib
from pathlib import Path
from typing import Any

KIT = Path(__file__).resolve().parent
DOCS = KIT.parent / "docs"
MANIFEST = KIT / "book.toml"

LINK = re.compile(r"(!?\[[^\]]*\]\()([^)\s]+)(\))")
FENCE = re.compile(r"^(```|~~~)")
HEADING = re.compile(r"^(#{1,6})\s+(.+?)\s*(\{[^}]*\})?\s*$")


class AssemblyError(Exception):
    """The book cannot be assembled; the message says where and why."""


def load_manifest(path: Path = MANIFEST) -> dict[str, Any]:
    return tomllib.loads(path.read_text(encoding="utf-8"))


def slug(text: str) -> str:
    """The heading id pandoc and Python-Markdown's toc both produce."""
    text = re.sub(r"`([^`]*)`", r"\1", text)  # code spans keep their text
    text = re.sub(r"\[([^\]]*)\]\([^)]*\)", r"\1", text)  # links keep their label
    text = re.sub(r"[*_]", "", text).strip().lower()
    text = re.sub(r"[^\w\- ]", "", text)
    return re.sub(r"\s+", "-", text)


def headings(text: str) -> list[str]:
    """Heading ids of a Markdown text, fenced code skipped."""
    out: list[str] = []
    fenced = False
    for line in text.splitlines():
        if FENCE.match(line):
            fenced = not fenced
            continue
        if not fenced and (m := HEADING.match(line)):
            attrs = m.group(3) or ""
            explicit = re.search(r"#([\w-]+)", attrs)
            out.append(explicit.group(1) if explicit else slug(m.group(2)))
    return out


def sources(manifest: dict[str, Any]) -> list[tuple[str | None, Path]]:
    """(part title or None, file) in book order."""
    out: list[tuple[str | None, Path]] = []
    front: list[str] = manifest.get("frontmatter", {}).get("files", [])
    for name in front:
        out.append((None, KIT / name))
    parts: list[dict[str, Any]] = manifest.get("parts", [])
    for part in parts:
        files: list[str] = part["files"]
        for i, name in enumerate(files):
            out.append((str(part["title"]) if i == 0 else None, DOCS / name))
    missing = [str(p) for _, p in out if not p.is_file()]
    if missing:
        raise AssemblyError(f"no such file(s): {', '.join(missing)}")
    return out


def rewrite_links(
    text: str, source: Path, ids_of: dict[Path, list[str]], images: list[str]
) -> str:
    def one(m: re.Match[str]) -> str:
        head, target, tail = m.groups()
        if re.match(r"^[a-z][a-z0-9+.-]*:", target) or target.startswith("#"):
            if target.startswith("#") and target[1:] not in ids_of[source]:
                raise AssemblyError(f"{source.name}: no heading for {target}")
            return m.group(0)
        file_part, _, anchor = target.partition("#")
        dest = (source.parent / file_part).resolve()
        if file_part.startswith("images/"):
            name = Path(file_part).with_suffix(".jpg").name
            images.append(Path(file_part).name)
            return f"{head}images/{name}{tail}"
        if dest.suffix == ".md":
            if dest not in ids_of:
                raise AssemblyError(
                    f"{source.name}: links to {target}, which is not in the book"
                )
            wanted = anchor or ids_of[dest][0]
            if wanted not in ids_of[dest]:
                raise AssemblyError(f"{source.name}: no heading for {target}")
            return f"{head}#{wanted}{tail}"
        raise AssemblyError(f"{source.name}: cannot place link {target}")

    def outside_code(line: str) -> str:
        # Inline code spans show link syntax as text; leave them as written.
        pieces = re.split(r"(`[^`]*`)", line)
        return "".join(p if p.startswith("`") else LINK.sub(one, p) for p in pieces)

    out: list[str] = []
    fenced = False
    for line in text.splitlines():
        if FENCE.match(line):
            fenced = not fenced
        out.append(line if fenced else outside_code(line))
    return "\n".join(out)


def assemble(manifest: dict[str, Any]) -> tuple[str, list[str]]:
    """The book's Markdown and the image files it uses."""
    files = sources(manifest)
    texts = {path: path.read_text(encoding="utf-8") for _, path in files}
    ids_of = {path: headings(text) for path, text in texts.items()}
    for path, ids in ids_of.items():
        if not ids or not texts[path].lstrip().startswith("# "):
            raise AssemblyError(f"{path.name}: must start with a '# Title' heading")
    images: list[str] = []
    chunks: list[str] = []
    for part, path in files:
        if part is not None:
            chunks.append(f"# {part} {{.part}}")
        chunks.append(rewrite_links(texts[path], path, ids_of, images).rstrip())
    return "\n\n".join(chunks) + "\n", sorted(set(images))


def convert_images(names: list[str], out_dir: Path) -> None:
    from PIL import Image  # the docs dependency group; only needed here

    out_dir.mkdir(parents=True, exist_ok=True)
    for name in names:
        src = DOCS / "images" / name
        if not src.is_file():
            raise AssemblyError(f"missing image {src}")
        dest = out_dir / Path(name).with_suffix(".jpg").name
        if not dest.exists() or dest.stat().st_mtime < src.stat().st_mtime:
            with Image.open(src) as image:
                image.convert("RGB").save(dest, "JPEG", quality=90, optimize=True)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=(__doc__ or "").split("\n\n")[0])
    parser.add_argument("--out", type=Path, help="write the book's Markdown here")
    parser.add_argument("--images", type=Path, help="write JPEG screenshots here")
    parser.add_argument(
        "--cover",
        nargs=2,
        type=Path,
        metavar=("PNG", "JPG"),
        help="only convert the rendered cover to JPEG",
    )
    parser.add_argument("--no-images", action="store_true")
    parser.add_argument(
        "--source",
        type=Path,
        help="assemble one standalone guide instead of the full handbook",
    )
    parser.add_argument("--meta", help="print one top-level manifest key")
    parser.add_argument("--sources", action="store_true", help="print input files")
    args = parser.parse_args(argv)
    if args.cover:
        from PIL import Image

        with Image.open(args.cover[0]) as image:
            image.convert("RGB").save(args.cover[1], "JPEG", quality=92, optimize=True)
        return 0
    manifest = load_manifest()
    try:
        if args.meta:
            print(manifest[args.meta])
            return 0
        if args.sources:
            files = [p for _, p in sources(manifest)]
            text, images = assemble(manifest)
            print("\n".join([str(MANIFEST), *map(str, files)]))
            print("\n".join(str(DOCS / "images" / n) for n in images))
            return 0
        if args.out is None:
            parser.error("--out is required")
        if args.source is not None:
            source = args.source.resolve()
            if not source.is_file():
                raise AssemblyError(f"no such file: {source}")
            text = source.read_text(encoding="utf-8")
            if not text.lstrip().startswith("# "):
                raise AssemblyError(
                    f"{source.name}: must start with a '# Title' heading"
                )
            ids = {source: headings(text)}
            standalone_images: list[str] = []
            text = rewrite_links(text, source, ids, standalone_images)
            args.out.parent.mkdir(parents=True, exist_ok=True)
            args.out.write_text(text.rstrip() + "\n", encoding="utf-8")
            if not args.no_images:
                convert_images(
                    sorted(set(standalone_images)),
                    args.images or args.out.parent / "images",
                )
            return 0
        text, images = assemble(manifest)
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(text, encoding="utf-8")
        if not args.no_images:
            convert_images(images, args.images or args.out.parent / "images")
    except AssemblyError as exc:
        print(f"assemble.py: error: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
