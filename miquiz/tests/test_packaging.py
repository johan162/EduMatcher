"""The wheel carries the package data (design §3, §14).

The container installs only the wheel (design §12.3), so a schema, template
or static file missing from it would break the image but no other test.
The templates and static files, htmx included, are listed in ``ASSETS``.
"""

from __future__ import annotations

import shutil
import subprocess
import zipfile
from pathlib import Path

import pytest

PROJECT = Path(__file__).resolve().parents[1]
EXPECTED = {
    "miquiz/__init__.py",
    "miquiz/py.typed",
    "miquiz/audit.py",
    "miquiz/bank.py",
    "miquiz/render.py",
    "miquiz/schemas/questions.schema.json",
    "miquiz/schemas/answers.schema.json",
}


@pytest.fixture(scope="module")
def wheel(tmp_path_factory: pytest.TempPathFactory) -> zipfile.ZipFile:
    poetry = shutil.which("poetry")
    if poetry is None:
        pytest.skip("poetry is not on PATH")
    out = tmp_path_factory.mktemp("wheel")
    subprocess.run(
        [poetry, "build", "--format", "wheel", "--output", str(out)],
        cwd=PROJECT,
        check=True,
        capture_output=True,
    )
    [path] = list(out.glob("miquiz-*.whl"))
    return zipfile.ZipFile(path)


ASSETS = {
    "miquiz/templates/base.html",
    "miquiz/templates/error.html",
    "miquiz/templates/login.html",
    "miquiz/templates/password.html",
    "miquiz/templates/admin_home.html",
    "miquiz/templates/student_home.html",
    "miquiz/templates/_theme.js",
    "miquiz/static/css/theme.css",
    "miquiz/static/css/print.css",
    "miquiz/static/js/app.js",
    "miquiz/static/js/htmx.min.js",
    "miquiz/static/favicon.svg",
}


def test_wheel_contains_modules_and_schemas(wheel: zipfile.ZipFile) -> None:
    assert EXPECTED <= set(wheel.namelist())


def test_wheel_contains_templates_and_static_files(wheel: zipfile.ZipFile) -> None:
    missing = ASSETS - set(wheel.namelist())
    assert not missing, sorted(missing)


def test_wheel_assets_match_the_sources(wheel: zipfile.ZipFile) -> None:
    for name in sorted(ASSETS):
        source = PROJECT / "src" / name
        assert wheel.read(name) == source.read_bytes(), name


def test_wheel_schemas_match_the_sources(wheel: zipfile.ZipFile) -> None:
    for name in ("questions.schema.json", "answers.schema.json"):
        source = PROJECT / "src" / "miquiz" / "schemas" / name
        assert wheel.read(f"miquiz/schemas/{name}") == source.read_bytes()


def test_wheel_holds_no_tests_or_bank_answers(wheel: zipfile.ZipFile) -> None:
    names = wheel.namelist()
    assert not any(n.startswith("tests/") for n in names)
    assert not any(n.endswith("answers.json") for n in names)
