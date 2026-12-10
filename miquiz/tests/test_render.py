"""The safe Markdown subset for bank texts (design §4.4)."""

from __future__ import annotations

import json
import re
from pathlib import Path

import pytest
from markupsafe import Markup

from miquiz.render import render_inline, render_markdown
from tests.conftest import SyntheticBank

REAL_QUESTIONS = (
    Path(__file__).resolve().parents[2]
    / "docs-exchange-intro"
    / "knowledge-check"
    / "question-bank"
    / "questions.json"
)


def test_returns_markup_with_text_escaped_first() -> None:
    html = render_markdown('S&P 500 <b>"up"</b>')
    assert isinstance(html, Markup)
    assert html == "<p>S&amp;P 500 &lt;b&gt;&#34;up&#34;&lt;/b&gt;</p>"
    # Markup is not escaped again when placed into a template.
    assert Markup("<div>{}</div>").format(html) == f"<div>{html}</div>"


def test_inline_code_strong_and_emphasis() -> None:
    assert render_inline("An `IOC` order is *not* kept, **never**") == (
        "An <code>IOC</code> order is <em>not</em> kept, <strong>never</strong>"
    )


def test_nothing_is_processed_inside_inline_code() -> None:
    letters = {"KC-01-01-2": "B"}
    assert render_inline("`a*b*c {KC-01-01-2} <x>` *y*", letters) == (
        "<code>a*b*c {KC-01-01-2} &lt;x&gt;</code> <em>y</em>"
    )


@pytest.mark.parametrize(
    "text",
    [
        "2 * 3 * 4 = 24",
        "PRE_OPEN to CLOSED_STATE",
        "a lone * star",
        "an unclosed `backtick",
        "**",
        "$1,000 and 20% of it",
    ],
)
def test_plain_text_that_only_looks_like_markdown_is_kept(text: str) -> None:
    assert render_inline(text) == text


def test_placeholders_become_letters_and_unknown_ones_stay_visible() -> None:
    letters = {"KC-01-01-2": "B", "KC-01-01-4": "D"}
    text = "Compare {KC-01-01-2} with {KC-01-01-4}, not {KC-01-01-9} or {x}."
    assert render_inline(text, letters) == (
        "Compare B with D, not {KC-01-01-9} or {x}."
    )
    assert render_inline("{KC-01-01-2}") == "{KC-01-01-2}"  # no mapping given


def test_letters_are_escaped_too() -> None:
    assert render_inline("{KC-01-01-2}", {"KC-01-01-2": "<b>"}) == "&lt;b&gt;"


def test_paragraphs_and_line_breaks() -> None:
    assert render_markdown("one\ntwo\n\n\nthree") == (
        "<p>one<br>\ntwo</p>\n<p>three</p>"
    )
    assert render_markdown("") == ""
    assert render_markdown("  \n\n ") == ""


def test_inline_rendering_has_no_blocks() -> None:
    assert render_inline("one\ntwo\n\n- three") == "one<br>\ntwo<br>\n<br>\n- three"


def test_conventions_box_renders_as_a_list(bank: SyntheticBank) -> None:
    html = render_markdown(bank.questions["conventions"]["implied-spread"])
    assert html == (
        "<ul>\n"
        "<li>Synthetic convention: spread price S = Near leg − Far leg.</li>\n"
        "<li>Buying one spread = buying the near leg and selling the far leg.</li>\n"
        "</ul>"
    )


@pytest.mark.skipif(not REAL_QUESTIONS.exists(), reason="outside EduMatcher (D1)")
def test_real_conventions_text_renders_as_a_list() -> None:
    real = json.loads(REAL_QUESTIONS.read_text(encoding="utf-8"))
    html = render_markdown(real["conventions"]["implied-spread"])
    assert html.startswith("<ul>\n<li>Spread price S = Near month − Far month")
    assert html.count("<li>") == 4 and html.endswith("</li>\n</ul>")
    assert "$0.01 tick" in html


def test_a_list_between_paragraphs() -> None:
    assert render_markdown("Before:\n- *a*\n- b\nAfter.") == (
        "<p>Before:</p>\n<ul>\n<li><em>a</em></li>\n<li>b</li>\n</ul>\n<p>After.</p>"
    )


def test_table_scenario(bank: SyntheticBank) -> None:
    [scenario] = [
        q["scenario"]
        for q in bank.questions["questions"]
        if q["scenario"] and "| Side |" in q["scenario"]
    ]
    assert render_markdown(scenario) == (
        "<p>Scenario: the book holds these resting orders.</p>\n"
        "<table>\n"
        "<thead><tr><th>Side</th><th>Price</th><th>Quantity</th></tr></thead>\n"
        "<tbody>\n"
        "<tr><td>Bid</td><td>100.00</td><td>5</td></tr>\n"
        "<tr><td>Ask</td><td>100.02</td><td>3</td></tr>\n"
        "</tbody>\n"
        "</table>"
    )


def test_table_rows_are_padded_or_cut_to_the_header_and_cells_rendered() -> None:
    text = "| A | *B* |\n|:--|--:|\n| `x` |\n| 1 | 2 | 3 |"
    assert render_markdown(text) == (
        "<table>\n"
        "<thead><tr><th>A</th><th><em>B</em></th></tr></thead>\n"
        "<tbody>\n"
        "<tr><td><code>x</code></td><td></td></tr>\n"
        "<tr><td>1</td><td>2</td></tr>\n"
        "</tbody>\n"
        "</table>"
    )


def test_a_header_without_body_rows() -> None:
    assert render_markdown("| A |\n|---|") == (
        "<table>\n<thead><tr><th>A</th></tr></thead>\n</table>"
    )


def test_a_pipe_without_a_separator_row_is_text() -> None:
    text = 'delimited by a literal pipe character "|"\n| not | a table |'
    assert render_markdown(text) == (
        "<p>delimited by a literal pipe character &#34;|&#34;<br>\n"
        "| not | a table |</p>"
    )


PAYLOADS = [
    "<script>alert(1)</script>",
    '<img src=x onerror="alert(1)">',
    "[click](javascript:alert(1))",
    '<a href="javascript:alert(1)">click</a>',
    "**<svg onload=alert(1)>**",
    "`<script>alert(1)</script>`",
    "| <b onmouseover=alert(1)> |\n|---|\n| <script>x</script> |",
    "- <iframe src=javascript:alert(1)>",
    "![x](javascript:alert(1))",
]


ALLOWED_TAGS = {
    "p", "br", "ul", "li", "code", "strong", "em",
    "table", "thead", "tbody", "tr", "th", "td",
}  # fmt: skip
TAG = re.compile(r"<\s*/?\s*([^\s>/]+)([^>]*)>")


def assert_inert(html: str, payload: str) -> None:
    """Only the subset's own tags, none with attributes; the payload shows as text."""
    for name, attributes in TAG.findall(html):
        assert name in ALLOWED_TAGS and attributes == "", html
    if "<" in payload:
        assert "&lt;" in html


@pytest.mark.parametrize("payload", PAYLOADS)
def test_xss_in_statement_scenario_and_note(bank: SyntheticBank, payload: str) -> None:
    question = next(q for q in bank.questions["questions"] if q["scenario"])
    qid = question["id"]
    statement = f"{payload} {question['statements'][0]['text']}"
    scenario = f"{question['scenario']}\n\n{payload}"
    note = f"Compare {{{qid}-2}} with {payload}"
    letters = {f"{qid}-2": "B"}
    for html in (
        render_inline(statement),
        render_markdown(statement),
        render_markdown(scenario),
        render_markdown(note, letters),
    ):
        assert_inert(html, payload)
    assert render_markdown(note, letters).startswith("<p>Compare B with ")


def test_no_links_or_images_are_produced() -> None:
    html = render_markdown("[click](https://example.org) ![x](y.png) <https://e.org>")
    assert html == (
        "<p>[click](https://example.org) ![x](y.png) &lt;https://e.org&gt;</p>"
    )
