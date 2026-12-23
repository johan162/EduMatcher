"""L049 (WP-REL32): an explicit EDUMATCHER_DATA_DIR is never replaced.

The data directory is resolved when ``edumatcher.config`` is imported, so
these run the commands in a process of their own, from a working directory
that holds a ``./data`` the old fallback would have taken.
"""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path


def _run(cwd: Path, data_dir: Path, *argv: str) -> subprocess.CompletedProcess[str]:
    env = {**os.environ, "EDUMATCHER_DATA_DIR": str(data_dir)}
    env.pop("EDUMATCHER_CONFIG", None)
    return subprocess.run(
        [str(Path(sys.executable).parent / argv[0]), *argv[1:]],
        cwd=cwd,
        env=env,
        capture_output=True,
        text=True,
        timeout=120,
        check=False,
    )


def test_config_deploy_writes_into_the_directory_named(tmp_path: Path) -> None:
    """The L049 repro: the artifact went to ./data/ref_data. (Fails today.)"""
    (tmp_path / "data").mkdir()
    wanted = tmp_path / "new"

    done = _run(tmp_path, wanted, "pm-config-deploy", "--example", "s300-sim")

    assert done.returncode == 0, done.stderr
    assert (wanted / "ref_data" / "engine_config.json").is_file()
    assert list((tmp_path / "data").iterdir()) == []


def test_a_reading_command_names_the_missing_directory(tmp_path: Path) -> None:
    """pm-stats-cli fails on the directory named, and says how to create it.
    (Fails today: it reads ./data instead.)"""
    (tmp_path / "data").mkdir()
    wanted = tmp_path / "new"

    done = _run(tmp_path, wanted, "pm-stats-cli", "symbols")

    assert done.returncode != 0
    assert f"EDUMATCHER_DATA_DIR={wanted} does not exist; run pm-setup first" in (
        done.stderr
    )
    assert f"Statistics DB not found: {wanted / 'stats.db'}" in done.stderr
    assert not wanted.exists()
