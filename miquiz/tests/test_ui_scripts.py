"""``_theme.js`` (no flash before paint) and ``app.js`` (Display menu), run in
node against a tiny fake DOM (tests/js). Skipped where node is missing."""

from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path
from typing import Any

import pytest

ROOT = Path(__file__).resolve().parents[1]
THEME_JS = ROOT / "src" / "miquiz" / "templates" / "_theme.js"
APP_JS = ROOT / "src" / "miquiz" / "static" / "js" / "app.js"
DRIVER = ROOT / "tests" / "js" / "run_scripts.mjs"
NODE = shutil.which("node")
SIZES = ["XS", "S", "M", "L", "XL", "XXL", "XXXL"]
THEMES = ["system", "light", "dark"]

pytestmark = pytest.mark.skipif(NODE is None, reason="node is not installed")


def run(scenario: dict[str, Any]) -> dict[str, Any]:
    assert NODE is not None
    done = subprocess.run(
        [NODE, str(DRIVER), str(THEME_JS), str(APP_JS)],
        input=json.dumps(scenario),
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
    )
    assert done.returncode == 0, done.stderr
    result: dict[str, Any] = json.loads(done.stdout)
    assert result["errors"] == [], result["errors"]
    return result


def theme_only(**scenario: Any) -> dict[str, Any]:
    out = run({"app": False, **scenario})
    after: dict[str, Any] = out["afterTheme"]
    return after


# --- _theme.js ---------------------------------------------------------------------------


def test_defaults_without_any_saved_choice() -> None:
    after = theme_only()
    assert after["attrs"] == {"data-theme": "system", "data-font-size": "XS"}
    assert "js" in after["classes"]


def test_browser_storage_is_used_when_the_server_said_nothing() -> None:
    after = theme_only(storage={"miquiz-theme": "dark", "miquiz-font-size": "XXXL"})
    assert after["attrs"] == {"data-theme": "dark", "data-font-size": "XXXL"}


def test_server_choice_wins_and_is_copied_to_storage() -> None:
    out = run(
        {
            "app": False,
            "html": {"data-theme": "light", "data-font-size": "L"},
            "storage": {"miquiz-theme": "dark", "miquiz-font-size": "XS"},
        }
    )
    assert out["afterTheme"]["attrs"] == {"data-theme": "light", "data-font-size": "L"}
    assert out["final"]["stored"] == {"miquiz-theme": "light", "miquiz-font-size": "L"}


def test_each_choice_is_resolved_on_its_own() -> None:
    after = theme_only(
        html={"data-font-size": "XL"},
        storage={"miquiz-theme": "dark", "miquiz-font-size": "XS"},
    )
    assert after["attrs"] == {"data-font-size": "XL", "data-theme": "dark"}


@pytest.mark.parametrize("theme", THEMES)
@pytest.mark.parametrize("size", SIZES)
def test_every_valid_pair_round_trips(theme: str, size: str) -> None:
    after = theme_only(storage={"miquiz-theme": theme, "miquiz-font-size": size})
    assert after["attrs"] == {"data-theme": theme, "data-font-size": size}


@pytest.mark.parametrize(
    "bad",
    ["", "neon", "xl", "XXXXL", "<script>", "dark; x", "constructor", "__proto__"],
)
def test_unknown_stored_values_are_ignored(bad: str) -> None:
    after = theme_only(storage={"miquiz-theme": bad, "miquiz-font-size": bad})
    assert after["attrs"] == {"data-theme": "system", "data-font-size": "XS"}


def test_unknown_server_values_are_ignored_too() -> None:
    after = theme_only(html={"data-theme": "neon", "data-font-size": "huge"})
    assert after["attrs"] == {"data-theme": "system", "data-font-size": "XS"}


def test_blocked_storage_does_not_break_the_page() -> None:
    # Private mode / blocked cookies: reading localStorage throws.
    after = theme_only(storageThrows=True, html={"data-font-size": "L"})
    assert after["attrs"] == {"data-theme": "system", "data-font-size": "L"}
    assert "js" in after["classes"]


def test_the_script_is_plain_es5_without_dependencies() -> None:
    text = THEME_JS.read_text(encoding="utf-8")
    for forbidden in (
        "=>",
        "let ",
        "const ",
        "`",
        "import ",
        "fetch(",
        "document.write",
    ):
        assert forbidden not in text, forbidden


# --- app.js: the Display form ---------------------------------------------------------------

RADIOS = {"theme": THEMES, "font_size": SIZES}


def test_radios_start_in_line_with_the_page() -> None:
    out = run(
        {
            "storage": {"miquiz-theme": "dark", "miquiz-font-size": "XL"},
            "radios": RADIOS,
        }
    )
    assert sorted(out["afterLoad"]["checked"]) == ["font_size=XL", "theme=dark"]


def test_radios_show_the_defaults_when_nothing_was_saved() -> None:
    out = run({"radios": RADIOS})
    assert sorted(out["afterLoad"]["checked"]) == ["font_size=XS", "theme=system"]


def test_choosing_a_size_applies_and_stores_it_at_once() -> None:
    out = run({"radios": RADIOS, "steps": [{"pick": ["font_size", "XXL"]}]})
    assert out["final"]["attrs"]["data-font-size"] == "XXL"
    assert ["miquiz-font-size", "XXL"] in out["final"]["writes"]


def test_choosing_a_theme_applies_and_stores_it() -> None:
    out = run({"radios": RADIOS, "steps": [{"pick": ["theme", "dark"]}]})
    assert out["final"]["attrs"]["data-theme"] == "dark"
    assert out["final"]["stored"]["miquiz-theme"] == "dark"


def test_the_two_choices_do_not_disturb_each_other() -> None:
    out = run(
        {
            "radios": RADIOS,
            "steps": [{"pick": ["theme", "light"]}, {"pick": ["font_size", "XL"]}],
        }
    )
    assert out["final"]["attrs"]["data-theme"] == "light"
    assert out["final"]["attrs"]["data-font-size"] == "XL"


def test_a_radio_outside_the_display_form_is_ignored() -> None:
    out = run({"radios": RADIOS, "steps": [{"stray": True}]})
    assert out["final"]["attrs"]["data-theme"] == "system"
    assert out["final"]["writes"] == []


@pytest.mark.parametrize(
    "forged",
    [
        ["theme", "neon"],
        ["font_size", "xl"],
        ["font_size", "<img src=x>"],
        ["other", "dark"],
    ],
)
def test_forged_radio_values_are_not_applied(forged: list[str]) -> None:
    out = run({"radios": RADIOS, "steps": [{"forge": forged}]})
    assert out["final"]["attrs"] == {"data-theme": "system", "data-font-size": "XS"}
    assert out["final"]["writes"] == []


def test_blocked_storage_still_changes_the_page() -> None:
    out = run(
        {
            "radios": RADIOS,
            "storageThrows": True,
            "steps": [{"pick": ["font_size", "L"]}],
        }
    )
    assert out["final"]["attrs"]["data-font-size"] == "L"


# --- app.js: menus ------------------------------------------------------------------------------------

MENUS = [{"open": False}, {"open": False}]


def test_opening_one_menu_closes_the_other() -> None:
    out = run({"menus": MENUS, "steps": [{"toggle": 0}, {"toggle": 1}]})
    assert out["final"]["open"] == [False, True]


def test_escape_closes_open_menus_and_returns_focus() -> None:
    out = run(
        {"menus": [{"open": True}, {"open": False}], "steps": [{"key": "Escape"}]}
    )
    assert out["final"]["open"] == [False, False]
    assert out["final"]["focused"] == [True, False]


def test_other_keys_leave_menus_alone() -> None:
    out = run({"menus": [{"open": True}], "steps": [{"key": "a"}, {"key": "Tab"}]})
    assert out["final"]["open"] == [True]


def test_clicking_outside_closes_a_menu_but_inside_does_not() -> None:
    inside = run({"menus": [{"open": True}], "steps": [{"click": "summary"}]})
    assert inside["final"]["open"] == [True]
    outside = run({"menus": [{"open": True}], "steps": [{"click": "outside"}]})
    assert outside["final"]["open"] == [False]


def test_bank_passphrase_tracks_the_selected_answer_file() -> None:
    out = run(
        {
            "bankUpload": True,
            "steps": [
                {"answerFile": "answers.GPG"},
                {"passphrase": "secret"},
                {"answerFile": "answers.json"},
                {"answerFile": "answers.gpg"},
            ],
        }
    )
    assert out["bankStates"] == [
        {"hidden": True, "required": False, "value": ""},
        {"hidden": False, "required": True, "value": ""},
        {"hidden": True, "required": False, "value": ""},
        {"hidden": False, "required": True, "value": ""},
    ]


def test_app_js_is_plain_and_has_no_network_or_eval() -> None:
    text = APP_JS.read_text(encoding="utf-8")
    for forbidden in (
        "eval(",
        "new Function",
        "fetch(",
        "XMLHttpRequest",
        "innerHTML",
        "document.write",
    ):
        assert forbidden not in text, forbidden
    assert text.lstrip().startswith(("(function", '"use strict"', "//"))
