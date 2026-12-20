"""Static rules for the templates and assets (design §5.4, §13, workplan MQ5).

These need no server. They keep the CSP honest (no inline styles, no inline
scripts but the hashed theme script), keep the app offline-capable (no
external URLs), keep text size working (rem-only sizing), and compute the
WCAG contrast of the colour tokens in both themes.
"""

from __future__ import annotations

import hashlib
import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src" / "miquiz"
STATIC = SRC / "static"
TEMPLATES = SRC / "templates"
THEME = (STATIC / "css" / "theme.css").read_text(encoding="utf-8")
PRINT = (STATIC / "css" / "print.css").read_text(encoding="utf-8")
SIZES = {
    "XS": "1",
    "S": "1.15",
    "M": "1.25",
    "L": "1.4",
    "XL": "1.55",
    "XXL": "1.85",
    "XXXL": "2.1",
}


def template_files() -> list[Path]:
    return sorted(p for p in TEMPLATES.rglob("*") if p.is_file())


def static_files() -> list[Path]:
    return sorted(p for p in STATIC.rglob("*") if p.is_file())


# --- the files exist and are what they claim -------------------------------------


def test_expected_assets_exist() -> None:
    for name in ("css/theme.css", "css/print.css", "js/app.js", "js/htmx.min.js"):
        assert (STATIC / name).is_file(), name
    for name in ("base.html", "error.html", "login.html", "password.html", "_theme.js"):
        assert (TEMPLATES / name).is_file(), name


def test_vendored_htmx_matches_its_record() -> None:
    record = (ROOT / "VENDORED.md").read_text(encoding="utf-8")
    data = (STATIC / "js" / "htmx.min.js").read_bytes()
    assert hashlib.sha256(data).hexdigest() in record
    version = re.search(r'version:"(\d+\.\d+\.\d+)"', data.decode("utf-8"))
    assert version is not None
    assert f"**{version[1]}**" in record  # the recorded version is the real one
    for needed in ("0BSD", "registry.npmjs.org", "sha512-"):
        assert needed in record


# --- offline and CSP rules -----------------------------------------------------------

EXTERNAL = re.compile(r"(?:https?:)?//(?!www\.w3\.org/)[a-z0-9.-]+\.[a-z]{2,}", re.I)


@pytest.mark.parametrize(
    "path", template_files() + static_files(), ids=lambda p: p.name
)
def test_no_external_urls(path: Path) -> None:
    text = path.read_text(encoding="utf-8")
    assert EXTERNAL.search(text) is None, f"{path.name}: external URL"
    assert "@import" not in text and "url(http" not in text


@pytest.mark.parametrize("path", template_files(), ids=lambda p: p.name)
def test_templates_have_no_inline_styles_or_handlers(path: Path) -> None:
    text = path.read_text(encoding="utf-8")
    assert not re.search(r"\sstyle\s*=", text), "style= attribute (the CSP forbids it)"
    assert not re.search(r"\son[a-z]+\s*=", text, re.I), "inline event handler"
    assert "javascript:" not in text.lower()
    assert "<style" not in text.lower()


def test_the_only_inline_script_is_the_theme_include() -> None:
    inline = []
    for path in template_files():
        for tag in re.findall(r"<script\b[^>]*>", path.read_text(encoding="utf-8")):
            if "src=" not in tag:
                inline.append((path.name, tag))
    assert inline == [("base.html", "<script>")]
    base = (TEMPLATES / "base.html").read_text(encoding="utf-8")
    assert '<script>{% include "_theme.js" %}</script>' in base


def test_every_script_tag_loads_from_this_site() -> None:
    for path in template_files():
        for src in re.findall(
            r'<script[^>]*\ssrc="([^"]+)"', path.read_text(encoding="utf-8")
        ):
            assert src.startswith("/static/js/"), (path.name, src)


# --- sizing: everything scales with the text size ------------------------------------

DECLARATION = re.compile(r"([a-z-]+)\s*:\s*([^;{}]+);")
PX = re.compile(r"(\d*\.?\d+)px\b")


def test_every_text_size_has_a_rule_with_the_agreed_factor() -> None:
    for label, factor in SIZES.items():
        rule = re.search(r':root\[data-font-size="%s"\]\s*\{([^}]*)\}' % label, THEME)
        assert rule is not None, label
        assert re.fullmatch(
            rf"\s*--font-scale:\s*{re.escape(factor)};\s*", rule[1]
        ), label
    assert re.search(
        r"html\s*\{[^}]*font-size:\s*calc\(100%\s*\*\s*var\(--font-scale", THEME
    )


def test_theme_css_sizes_in_rem_not_pixels() -> None:
    offenders = []
    for prop, value in DECLARATION.findall(THEME):
        for number in PX.findall(value):
            hairline = prop.startswith(("border", "outline", "box-shadow"))
            if not hairline or float(number) > 2:
                offenders.append(f"{prop}: {value.strip()}")
    assert offenders == [], "only 1-2 px hairlines may use px"
    assert not re.search(r"@media[^{]*px", THEME), "media queries use em"
    assert not re.search(r"\bzoom\s*:", THEME), "text size scales the root, not zoom"


def test_print_stylesheet_resets_the_scale_and_the_theme() -> None:
    assert re.search(r"--font-scale:\s*1\s*!important", PRINT)
    assert re.search(r"color-scheme:\s*light\s*!important", PRINT)
    assert "@page" in PRINT and "A4" in PRINT
    assert ".no-print" in PRINT


def test_reduced_motion_turns_animation_off() -> None:
    block = re.search(
        r"@media \(prefers-reduced-motion: reduce\)\s*\{(.*?)\n\}", THEME, re.S
    )
    assert block is not None
    assert "animation: none" in block[1] and "transition: none" in block[1]


def test_keyboard_focus_is_visible() -> None:
    assert ":focus-visible" in THEME
    assert re.search(r":focus-visible\s*\{[^}]*outline:", THEME)


# --- contrast ---------------------------------------------------------------------------

TOKEN = re.compile(
    r"--([a-z0-9-]+):\s*light-dark\(\s*(#[0-9a-fA-F]{6})\s*,\s*(#[0-9a-fA-F]{6})\s*\)\s*;"
)
TOKENS = {name: (light, dark) for name, light, dark in TOKEN.findall(THEME)}


def luminance(color: str) -> float:
    channels = [int(color[i : i + 2], 16) / 255 for i in (1, 3, 5)]
    r, g, b = (
        c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4 for c in channels
    )
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def ratio(a: str, b: str) -> float:
    hi, lo = sorted((luminance(a), luminance(b)), reverse=True)
    return (hi + 0.05) / (lo + 0.05)


TEXT_PAIRS = [
    ("text", "bg"),
    ("text", "surface"),
    ("text", "surface-2"),
    ("text-muted", "bg"),
    ("text-muted", "surface"),
    ("text-muted", "surface-2"),
    ("accent", "bg"),
    ("accent", "surface"),
    ("accent", "surface-2"),
    ("accent-fg", "accent"),
    ("ok", "ok-bg"),
    ("warn", "warn-bg"),
    ("bad", "bad-bg"),
    ("info", "info-bg"),
    ("ok", "surface"),
    ("warn", "surface"),
    ("bad", "surface"),
]
CONTROL_PAIRS = [
    ("border-strong", "surface"),
    ("border-strong", "bg"),
    ("accent", "surface"),
]


def test_the_tokens_are_defined() -> None:
    names = {n for pair in TEXT_PAIRS + CONTROL_PAIRS for n in pair}
    assert names <= set(TOKENS), names - set(TOKENS)


@pytest.mark.parametrize("theme", [0, 1], ids=["light", "dark"])
@pytest.mark.parametrize(("fg", "bg"), TEXT_PAIRS)
def test_text_contrast_is_at_least_4_5(theme: int, fg: str, bg: str) -> None:
    assert ratio(TOKENS[fg][theme], TOKENS[bg][theme]) >= 4.5


@pytest.mark.parametrize("theme", [0, 1], ids=["light", "dark"])
@pytest.mark.parametrize(("fg", "bg"), CONTROL_PAIRS)
def test_control_boundaries_are_at_least_3(theme: int, fg: str, bg: str) -> None:
    assert ratio(TOKENS[fg][theme], TOKENS[bg][theme]) >= 3.0


def over(top: str, bottom: str, alpha: float) -> str:
    """``top`` at opacity ``alpha`` painted over ``bottom``."""
    mixed = (
        round(
            alpha * int(top[i : i + 2], 16) + (1 - alpha) * int(bottom[i : i + 2], 16)
        )
        for i in (1, 3, 5)
    )
    return "#" + "".join(f"{c:02x}" for c in mixed)


@pytest.mark.parametrize("theme", [0, 1], ids=["light", "dark"])
@pytest.mark.parametrize("behind", ["bg", "surface", "surface-2", "accent"])
def test_text_on_the_glass_menus_is_readable_over_the_page(
    theme: int, behind: str
) -> None:
    """Even over a block of solid accent (a primary button), the worst case."""
    tint = re.search(r"--glass-tint:\s*(\d+)%;", THEME)
    assert tint is not None
    glass = over(TOKENS["glass"][theme], TOKENS[behind][theme], int(tint[1]) / 100)
    for fg in ("text", "glass-muted"):
        assert ratio(TOKENS[fg][theme], glass) >= 4.5, (fg, behind)


def test_the_glass_menus_have_solid_fallbacks() -> None:
    assert "@media (prefers-reduced-transparency: reduce)" in THEME
    assert "@supports not ((backdrop-filter:" in THEME
    assert 'url("#glass-lens")' in THEME
    base = (TEMPLATES / "base.html").read_text(encoding="utf-8")
    assert 'id="glass-lens"' in base and "/static/glass-map.svg" in base
    assert (STATIC / "glass-map.svg").is_file()


def test_the_contrast_helper_matches_known_values() -> None:
    assert ratio("#000000", "#ffffff") == pytest.approx(21.0)
    assert ratio("#777777", "#ffffff") == pytest.approx(4.48, abs=0.01)


# --- the component sheet ---------------------------------------------------------------------

CLASS_ATTR = re.compile(r'class="([^"]+)"')


# Classes that are hooks, not styling: app.js looks for display-form, and the
# two menu names identify the menus for tests and for later CSS. Every other
# class must have a rule, so a typo in a template cannot go unnoticed.
HOOK_CLASSES = {"display-form", "display-menu", "user-menu"}
JINJA = re.compile(r"\{\{.*?\}\}|\{%.*?%\}", re.S)


def styled_classes() -> set[str]:
    return set(re.findall(r"\.([A-Za-z][\w-]*)", THEME))


def used_classes(text: str) -> set[str]:
    text = JINJA.sub(" ", text)
    return {c for group in CLASS_ATTR.findall(text) for c in group.split()}


def test_every_class_in_the_component_sheet_is_styled() -> None:
    sheet = (ROOT / "tests" / "fixtures" / "ui" / "components.html").read_text(
        encoding="utf-8"
    )
    used = used_classes(sheet)
    assert used, "the sheet uses no classes"
    assert used - HOOK_CLASSES <= styled_classes(), sorted(
        used - HOOK_CLASSES - styled_classes()
    )


@pytest.mark.parametrize("path", template_files(), ids=lambda p: p.name)
def test_every_class_in_a_template_is_styled(path: Path) -> None:
    used = used_classes(path.read_text(encoding="utf-8"))
    unstyled = used - HOOK_CLASSES - styled_classes()
    assert not unstyled, sorted(unstyled)


def test_hook_classes_are_really_used() -> None:
    base = (TEMPLATES / "base.html").read_text(encoding="utf-8")
    app_js = (STATIC / "js" / "app.js").read_text(encoding="utf-8")
    for hook in HOOK_CLASSES:
        assert hook in base, hook
    assert "display-form" in app_js


def test_components_named_in_the_design_exist() -> None:
    styled = set(re.findall(r"\.([A-Za-z][\w-]*)", THEME))
    for needed in (
        "card",
        "table-wrap",
        "button",
        "button-primary",
        "button-danger",
        "badge",
        "badge-ok",
        "badge-warn",
        "badge-bad",
        "tiles",
        "tile",
        "alert",
        "alert-info",
        "alert-ok",
        "alert-warn",
        "alert-bad",
        "empty-state",
        "progress",
        "htmx-indicator",
        "skip-link",
        "eyebrow",
        "reading",
    ):
        assert needed in styled, needed
