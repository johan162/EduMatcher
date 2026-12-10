"""Safe rendering of bank texts: a small Markdown subset (design §4.4).

Bank texts are uploaded by an admin, but they are still data: a text must
never be able to inject HTML into a student's page. So the whole text is
HTML-escaped **first**, and only then are a few Markdown rules applied to
the escaped string. Every tag in the output comes from this module, none
carries an attribute, and no rule produces a link or an image, so there is
no URL for a ``javascript:`` scheme to hide in.

Supported, and nothing else:

- ``{statement_id}`` placeholders, replaced by the letter that statement got
  in this attempt (unknown ones stay visible, so a mistake shows);
- inline code in backticks, with no further processing inside;
- ``**strong**`` and ``*emphasis*`` (``_`` is literal: the bank has names
  such as ``PRE_OPEN``);
- paragraphs split on blank lines, single newlines as ``<br>``;
- unordered lists of lines starting with ``- ``;
- pipe tables: a header row, a ``|---|`` separator row, then body rows.
  Alignment colons are accepted and ignored, because the CSP forbids
  ``style=`` attributes (design §5.4).
"""

from __future__ import annotations

import re
from collections.abc import Callable, Mapping

from markupsafe import Markup, escape

_CODE = re.compile(r"`([^`]+)`")
_STRONG = re.compile(r"\*\*(?=\S)(.+?)(?<=\S)\*\*")
_EM = re.compile(r"\*(?=[^\s*])(.+?)(?<=[^\s*])\*")
_PLACEHOLDER = re.compile(r"\{([A-Za-z0-9-]+)\}")
_SEPARATOR = re.compile(r"^\s*\|?\s*:?-+:?\s*(\|\s*:?-+:?\s*)*\|?\s*$")


def _spans(escaped: str, letters: Mapping[str, str]) -> str:
    """Strong, emphasis and placeholders in a code-free, escaped fragment."""
    text = _STRONG.sub(r"<strong>\1</strong>", escaped)
    text = _EM.sub(r"<em>\1</em>", text)

    def letter(match: re.Match[str]) -> str:
        found = letters.get(match[1])
        return str(escape(found)) if found is not None else match[0]

    return _PLACEHOLDER.sub(letter, text)


def _inline(escaped_line: str, letters: Mapping[str, str]) -> str:
    out: list[str] = []
    pos = 0
    for match in _CODE.finditer(escaped_line):
        out.append(_spans(escaped_line[pos : match.start()], letters))
        out.append(f"<code>{match[1]}</code>")
        pos = match.end()
    out.append(_spans(escaped_line[pos:], letters))
    return "".join(out)


def _escaped_lines(text: str) -> list[str]:
    normalised = text.replace("\r\n", "\n").replace("\r", "\n")
    return str(escape(normalised)).split("\n")


def _cells(line: str) -> list[str]:
    row = line.strip()
    row = row.removeprefix("|")
    row = row.removesuffix("|")
    return [cell.strip() for cell in row.split("|")]


def _is_row(line: str) -> bool:
    return line.strip().startswith("|")


def _table_starts(lines: list[str], i: int) -> bool:
    return (
        _is_row(lines[i])
        and i + 1 < len(lines)
        and _SEPARATOR.match(lines[i + 1]) is not None
        and len(_cells(lines[i])) == len(_cells(lines[i + 1]))
    )


def _table(rows: list[str], inline: Callable[[str], str]) -> str:
    header = _cells(rows[0])
    width = len(header)
    head = "".join(f"<th>{inline(cell)}</th>" for cell in header)
    out = ["<table>", f"<thead><tr>{head}</tr></thead>"]
    body = rows[2:]
    if body:
        out.append("<tbody>")
        for row in body:
            cells = (_cells(row) + [""] * width)[:width]
            out.append(
                "<tr>" + "".join(f"<td>{inline(c)}</td>" for c in cells) + "</tr>"
            )
        out.append("</tbody>")
    out.append("</table>")
    return "\n".join(out)


def render_markdown(text: str, letters: Mapping[str, str] | None = None) -> Markup:
    """Render a bank text (scenario, note, explanation) as safe block HTML.

    ``letters`` maps statement ids to the letters shown in this attempt.
    """
    found = letters or {}

    def inline(line: str) -> str:
        return _inline(line, found)

    lines = _escaped_lines(text)
    blocks: list[str] = []
    paragraph: list[str] = []

    def end_paragraph() -> None:
        if paragraph:
            blocks.append("<p>" + "<br>\n".join(map(inline, paragraph)) + "</p>")
            paragraph.clear()

    i = 0
    while i < len(lines):
        line = lines[i]
        if not line.strip():
            end_paragraph()
            i += 1
        elif _table_starts(lines, i):
            end_paragraph()
            end = i + 2
            while end < len(lines) and _is_row(lines[end]):
                end += 1
            blocks.append(_table(lines[i:end], inline))
            i = end
        elif line.startswith("- "):
            end_paragraph()
            items: list[str] = []
            while i < len(lines) and lines[i].startswith("- "):
                items.append(f"<li>{inline(lines[i][2:])}</li>")
                i += 1
            blocks.append("<ul>\n" + "\n".join(items) + "\n</ul>")
        else:
            paragraph.append(line)
            i += 1
    end_paragraph()
    return Markup("\n".join(blocks))


def render_inline(text: str, letters: Mapping[str, str] | None = None) -> Markup:
    """Render a bank text as safe inline HTML: no paragraphs, lists or tables.

    For titles and statements, which sit inside headings and ``<label>``
    elements, where block elements are not allowed.
    """
    found = letters or {}
    return Markup("<br>\n".join(_inline(line, found) for line in _escaped_lines(text)))
