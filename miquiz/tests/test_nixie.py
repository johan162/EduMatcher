"""Dashboard figures as nixie tubes (design §13)."""

from __future__ import annotations

import re

import pytest

from miquiz import nixie, settings
from miquiz.db import Connection, transaction
from tests.htmltree import parse
from tests.test_register_web import settings_form
from tests.webhelpers import Web


def lit(markup: str) -> list[str]:
    """The cathode that glows in each tube, left to right."""
    return re.findall(r'<use href="#nx-(\w+)" class="nx-core"/>', markup)


@pytest.mark.parametrize(
    ("value", "glyphs", "dots", "unit"),
    [
        (0, ["0"], 0, None),
        (1234567890, list("1234567890"), 0, None),
        ("75.0 %", ["7", "5", "0", "pc"], 1, None),
        ("–", ["minus"], 0, None),
        ("25 min", ["2", "5"], 0, "min"),
    ],
)
def test_each_character_gets_its_tube(
    value: object, glyphs: list[str], dots: int, unit: str | None
) -> None:
    out = str(nixie.display(value))
    assert lit(out) == glyphs
    assert out.count('class="nx-dot"') == dots
    assert re.findall(r'class="nx-unit"[^>]*>([^<]*)<', out) == ([unit] if unit else [])
    # Screen readers and paper get the figure as text; the picture is hidden.
    assert 'aria-hidden="true"' in out
    assert f'<span class="visually-hidden nixie-text">{value}</span>' in out


def test_every_numeral_tube_holds_all_ten_cathodes() -> None:
    assert sorted(nixie.STACK) == sorted(nixie.CATHODES) == list("0123456789")
    for digit in nixie.STACK:
        out = str(nixie.display(digit))
        unlit = "".join(re.findall(r'<g class="nx-unlit[^"]*">(.*?)</g>', out))
        shown = re.findall(r"#nx-(\d)", unlit)
        assert sorted([*shown, digit]) == list("0123456789")


def test_every_shape_used_is_in_the_sprite() -> None:
    sprite = str(nixie.sprite())
    ids = re.findall(r'id="([\w-]+)"', sprite)
    assert len(ids) == len(set(ids))
    drawn = sprite + str(nixie.display("0123456789.%–"))
    used = set(re.findall(r"(?:href=\"|url\()#([\w-]+)", drawn))
    assert used <= set(ids)
    assert "style=" not in drawn  # the CSP forbids it


def test_outside_text_is_escaped() -> None:
    out = str(nixie.display("1 <script>"))
    assert "<script" not in out


def test_the_setting_switches_dashboard_and_statistics(
    web: Web, db: Connection
) -> None:
    pages = ("/admin", "/admin/statistics")
    for url in pages:
        assert "nx-tube" not in web.get(url).text
    web.post_follow("/admin/settings", settings_form(figure_style="nixie"))
    assert settings.get(db, "figure_style") == "nixie"
    for url in pages:
        text = web.get(url).text
        assert text.count('id="nx-back"') == 1
        assert "nx-tube" in text
        assert parse(text).find("ul", class_="figures-nixie")
    # Reports are for paper.
    assert "nx-tube" not in web.get("/admin/reports/print").text
    chosen = web.page("/admin/settings").find("input", value="nixie")
    assert "checked" in chosen.attrs


def test_an_unknown_figure_style_is_refused(web: Web, db: Connection) -> None:
    response = web.post("/admin/settings", settings_form(figure_style="vfd"))
    assert response.status_code == 400
    assert "nixie tubes" in response.text
    with transaction(db):
        assert not settings.is_set(db, "figure_style")
