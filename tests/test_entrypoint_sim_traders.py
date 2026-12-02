"""Container entrypoint: the AI-trader count of the s300-sim example."""

from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

ENTRYPOINT = (
    Path(__file__).resolve().parent.parent / "deployment" / "docker" / "entrypoint.sh"
)


def _run(call: str, data: Path, **env: str) -> subprocess.CompletedProcess[str]:
    """Source the entrypoint (its main part is skipped) and run *call*."""
    script = f'source "{ENTRYPOINT}"; {call}'
    return subprocess.run(
        ["bash", "-c", script],
        capture_output=True,
        text=True,
        env={"PATH": "/usr/bin:/bin", "EDUMATCHER_DATA_DIR": str(data), **env},
    )


@pytest.mark.parametrize(
    ("traders", "config"),
    [
        ("", "s300-sim"),
        ("100", "s300-sim"),
        ("150", "s300-sim-150"),
        ("500", "s300-sim-500"),
    ],
)
def test_traders_select_the_example(tmp_path: Path, traders: str, config: str) -> None:
    r = _run(
        "sim_config",
        tmp_path,
        EM_CONFIG="s300-sim",
        EDUMATCHER_SIM_TRADERS=traders,
    )
    assert (r.returncode, r.stdout.strip()) == (0, config)


@pytest.mark.parametrize("traders", ["125", "50", "600", "abc"])
def test_an_unsupported_count_names_the_valid_ones(
    tmp_path: Path, traders: str
) -> None:
    r = _run(
        "sim_config",
        tmp_path,
        EM_CONFIG="s300-sim",
        EDUMATCHER_SIM_TRADERS=traders,
    )
    assert r.returncode != 0
    assert "100, 150, 200, 250, 300, 350, 400, 450 or 500" in r.stderr


def test_other_examples_ignore_the_count(tmp_path: Path) -> None:
    r = _run(
        "sim_config", tmp_path, EM_CONFIG="s10-basic", EDUMATCHER_SIM_TRADERS="300"
    )
    assert (r.returncode, r.stdout.strip()) == (0, "s10-basic")


@pytest.mark.parametrize(
    ("stamp", "new", "refused"),
    [
        ("s300-sim", "s300-sim-300", False),
        ("s300-sim-300", "s300-sim", True),
        ("s300-sim-300", "s300-sim-150", True),
        ("s300-sim-300", "s300-sim-300", False),
        ("s300-sim-150", "s300-sim-500", False),
        ("s10-basic", "s300-sim", False),
        ("s300-sim-300", "s10-basic", False),
    ],
)
def test_shrinking_is_refused(
    tmp_path: Path, stamp: str, new: str, refused: bool
) -> None:
    (tmp_path / ".container-config").write_text(stamp + "\n")
    r = _run(f"refuse_shrink {new}", tmp_path)
    assert (r.returncode != 0) is refused
    if refused:
        assert "uninstall --data" in r.stderr
        assert stamp in r.stderr and new in r.stderr


def test_no_stamp_never_refuses(tmp_path: Path) -> None:
    assert _run("refuse_shrink s300-sim", tmp_path).returncode == 0


@pytest.mark.parametrize(
    ("config", "builds"),
    [("s300-sim", True), ("s300-sim-300", True), ("s300-load", False)],
)
def test_company_db_is_built_for_every_sim_size(
    tmp_path: Path, config: str, builds: bool
) -> None:
    r = _run(f"wants_company_db {config}", tmp_path)
    assert (r.returncode == 0) is builds


@pytest.mark.parametrize("traders", ["", "100", "300"])
def test_own_config_runs_the_default_swarm(tmp_path: Path, traders: str) -> None:
    stubs = "pm-setup() { :; }; pm-config-deploy() { :; }"
    r = _run(
        f'{stubs}; setup_data_dir; echo "count=${{EDUMATCHER_SIM_TRADERS-unset}}"',
        tmp_path,
        EM_CONFIG="s300-sim",
        EM_CONFIG_FILE="/config/engine_config.yaml",
        EDUMATCHER_SIM_TRADERS=traders,
    )
    assert r.returncode == 0, r.stderr
    assert "count=100" in r.stdout
    assert ("ignored" in r.stdout) is (traders == "300")
