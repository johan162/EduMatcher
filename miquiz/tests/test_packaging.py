"""The wheel carries the package data (design §3, §14).

The container installs only the wheel (design §12.3), so a schema, template
or static file missing from it would break the image but no other test.
The templates and static files, htmx included, are listed in ``ASSETS``.
"""

from __future__ import annotations

import re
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
    [path] = list(out.glob("edumatcher_miquiz-*.whl"))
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


def test_the_distribution_is_edumatcher_miquiz(wheel: zipfile.ZipFile) -> None:
    # PyPI refused "miquiz" as too similar to an existing project. Only the
    # distribution is renamed: the import package and the commands are not.
    [metadata] = [n for n in wheel.namelist() if n.endswith(".dist-info/METADATA")]
    assert "\nName: edumatcher-miquiz\n" in wheel.read(metadata).decode()
    [entry_points] = [n for n in wheel.namelist() if n.endswith("entry_points.txt")]
    scripts = wheel.read(entry_points).decode()
    assert "miquiz-srv=miquiz.cli:srv_main" in scripts.replace(" ", "")
    assert "miquiz-admin=miquiz.cli:admin_main" in scripts.replace(" ", "")


def test_install_commands_use_the_distribution_name() -> None:
    # `pipx install miquiz` would fetch someone else's project, or nothing.
    bare = re.compile(
        r"(uv tool (install|upgrade|uninstall)|pipx? (install|upgrade|uninstall))\s+miquiz\b"
    )
    files = [PROJECT / "README.md", PROJECT / "scripts" / "mkrelease.sh"]
    files += sorted((PROJECT / "docs").glob("*.md"))
    found = [
        f"{path.name}: {line.strip()}"
        for path in files
        for line in path.read_text(encoding="utf-8").splitlines()
        if bare.search(line)
    ]
    assert not found, found
