"""pm-setup builds the company database when it is missing (WP-REL13).

The container's entrypoint runs pm-setup on every start, so this is the one
place that builds ``<DATA_DIR>/companies.db`` for a pipx setup and the
container alike, whatever the configuration. pm-setup imports
``edumatcher.config`` only after it has created the data directory, so these
tests start a fresh interpreter.
"""

from __future__ import annotations

import os
import sqlite3
import subprocess
import sys
from contextlib import closing
from pathlib import Path

import pytest

from edumatcher.compdb import store as compdb


def _pm_setup(
    tmp_path: Path, data_dir: Path, *args: str
) -> subprocess.CompletedProcess[str]:
    env = {k: v for k, v in os.environ.items() if k != "EDUMATCHER_DATA_DIR"}
    env["EDUMATCHER_DATA_DIR"] = str(data_dir)
    return subprocess.run(
        [
            sys.executable,
            "-c",
            "import sys; from edumatcher.setup_cmd import main; "
            "sys.argv = ['pm-setup', *sys.argv[1:]]; main()",
            *args,
        ],
        cwd=tmp_path,
        env=env,
        capture_output=True,
        text=True,
        timeout=180,
        check=False,
    )


def _symbols(db: Path) -> set[str]:
    with closing(sqlite3.connect(db)) as conn:
        return {row[0] for row in conn.execute("SELECT symbol FROM companies")}


@pytest.mark.parametrize(
    "args",
    [
        ("--config", "s300-sim"),
        ("--config", "s1-basic"),
        ("--no-config",),  # the container's path for a configuration of your own
    ],
)
def test_every_setup_builds_the_company_database(
    tmp_path: Path, args: tuple[str, ...]
) -> None:
    data_dir = tmp_path / "fresh"

    result = _pm_setup(tmp_path, data_dir, *args)

    assert result.returncode == 0, result.stderr
    assert _symbols(data_dir / "companies.db") == {
        r["symbol"] for r in compdb.load_seed()
    }
    assert "Company database built" in result.stdout


def test_every_bundled_example_symbol_has_a_profile() -> None:
    """Building the database for every configuration is useful only if the
    bundled examples' symbols are in it."""
    from edumatcher.config_deploy import compile_config
    from edumatcher.examples import resolve_example

    seeded = {r["symbol"] for r in compdb.load_seed()}
    examples = ("s1-basic", "s3-basic", "s10-basic", "s30-basic", "s150-basic")
    for name in (*examples, "s300-load", "s300-sim"):
        symbols = set(compile_config(resolve_example(name)).engine.symbols)
        assert symbols <= seeded, (name, sorted(symbols - seeded)[:5])


def test_an_existing_company_database_is_kept(tmp_path: Path) -> None:
    """Companies added by hand survive a re-run, --force included: --force
    replaces the engine configuration, not the company database."""
    data_dir = tmp_path / "sim"
    data_dir.mkdir()
    compdb.build(
        data_dir / "companies.db",
        [r for r in compdb.load_seed() if r["symbol"] == "AAPL"],
    )

    result = _pm_setup(tmp_path, data_dir, "--config", "s300-sim", "--force")

    assert result.returncode == 0, result.stderr
    assert _symbols(data_dir / "companies.db") == {"AAPL"}
    assert "Company database kept" in result.stdout


def test_a_kept_configuration_still_gets_a_missing_database(tmp_path: Path) -> None:
    """A sim deployed before pm-setup built the database gets it on a re-run."""
    data_dir = tmp_path / "sim"
    first = _pm_setup(tmp_path, data_dir, "--config", "s300-sim")
    assert first.returncode == 0, first.stderr
    (data_dir / "companies.db").unlink()

    result = _pm_setup(tmp_path, data_dir, "--config", "s300-sim")

    assert result.returncode == 0, result.stderr
    assert "Config already deployed (kept)" in result.stdout
    assert (data_dir / "companies.db").is_file()
