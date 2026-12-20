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
        ("300", "s300-sim-300"),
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


@pytest.mark.parametrize("traders", ["125", "50", "301", "350", "500", "600", "abc"])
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
    assert r.stderr.rstrip().endswith("use 100, 150, 200, 250 or 300")
    assert f"EDUMATCHER_SIM_TRADERS={traders}" in r.stderr


def test_other_examples_ignore_the_count(tmp_path: Path) -> None:
    r = _run(
        "sim_config", tmp_path, EM_CONFIG="s10-basic", EDUMATCHER_SIM_TRADERS="300"
    )
    assert (r.returncode, r.stdout.strip()) == (0, "s10-basic")


@pytest.mark.parametrize("traders", ["301", "500"])
def test_direct_example_names_cannot_bypass_the_cap(
    tmp_path: Path, traders: str
) -> None:
    config = f"s300-sim-{traders}"
    r = _run("sim_config", tmp_path, EM_CONFIG=config)
    assert r.returncode != 0
    assert config in r.stderr


@pytest.mark.parametrize(
    ("stamp", "new", "refused"),
    [
        ("s300-sim", "s300-sim-300", False),
        ("s300-sim-300", "s300-sim", True),
        ("s300-sim-300", "s300-sim-150", True),
        ("s300-sim-300", "s300-sim-300", False),
        ("s300-sim-150", "s300-sim-300", False),
        ("s300-sim-500", "s300-sim-300", True),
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


_STUBS = "pm-setup() { :; }; pm-config-deploy() { :; }; pm-compdb-cli() { :; }"


@pytest.mark.parametrize(
    ("config", "traders", "count", "warned"),
    [
        ("s300-sim-300", "", "300", False),
        ("s300-sim-300", "500", "300", True),
        ("s300-sim", "", "100", False),
        ("s300-sim", "250", "250", False),
    ],
)
def test_the_swarm_count_follows_the_deployed_example(
    tmp_path: Path, config: str, traders: str, count: str, warned: bool
) -> None:
    r = _run(
        f'{_STUBS}; setup_data_dir; echo "count=$EDUMATCHER_SIM_TRADERS"',
        tmp_path,
        EM_CONFIG=config,
        EDUMATCHER_SIM_TRADERS=traders,
    )
    assert r.returncode == 0, r.stderr
    assert f"count={count}" in r.stdout
    assert ("ignored" in r.stdout) is warned


def test_other_examples_leave_the_count_alone(tmp_path: Path) -> None:
    r = _run(
        f'{_STUBS}; setup_data_dir; echo "count=${{EDUMATCHER_SIM_TRADERS-unset}}"',
        tmp_path,
        EM_CONFIG="s10-basic",
    )
    assert r.returncode == 0, r.stderr
    assert "count=unset" in r.stdout


def test_largest_count_is_remembered_across_own_config(tmp_path: Path) -> None:
    def start(**env: str) -> subprocess.CompletedProcess[str]:
        return _run(f"{_STUBS}; setup_data_dir", tmp_path, EM_CONFIG="s300-sim", **env)

    assert start(EDUMATCHER_SIM_TRADERS="250").returncode == 0
    assert start(EM_CONFIG_FILE="/config/engine_config.yaml").returncode == 0
    assert not (tmp_path / ".container-config").exists()
    r = start(EDUMATCHER_SIM_TRADERS="100")
    assert r.returncode != 0
    assert "250" in r.stderr and "uninstall --data" in r.stderr
    assert start(EDUMATCHER_SIM_TRADERS="300").returncode == 0
    assert (tmp_path / ".container-sim-traders").read_text().strip() == "300"


# --- WP-TS02: EM_SPEED scales the bundled simulation's breaker timers --------

_RECORDING = 'pm-setup() { echo "pm-setup $*"; }; pm-config-deploy() { echo "pm-config-deploy $*"; }; pm-compdb-cli() { :; }'  # fmt: skip


def _start(data: Path, **env: str) -> subprocess.CompletedProcess[str]:
    return _run(f"{_RECORDING}; setup_data_dir", data, **env)


@pytest.mark.parametrize(
    ("config", "speed", "scale"),
    [
        ("s300-sim", "24", "24"),
        ("s300-sim-300", "24", "24"),
        ("s300-sim", "024", "24"),
        ("s300-sim", "1", ""),
        ("s300-sim", "", ""),
        ("s300-sim", "1.5", ""),
        ("s10-basic", "24", ""),
    ],
)
def test_the_time_scale_of_an_example(
    tmp_path: Path, config: str, speed: str, scale: str
) -> None:
    r = _run(f"time_scale_of {config}", tmp_path, EM_SPEED=speed)
    assert (r.returncode, r.stdout.strip()) == (0, scale)
    assert ("whole number" in r.stderr) is (speed == "1.5")


def test_the_sim_is_deployed_scaled(tmp_path: Path) -> None:
    r = _start(tmp_path, EM_CONFIG="s300-sim", EM_SPEED="24")
    assert r.returncode == 0, r.stderr
    assert "pm-setup --config s300-sim --time-scale 24" in r.stdout
    assert (tmp_path / ".container-time-scale").read_text().strip() == "24"
    assert "divided by 24" in r.stdout


def test_a_changed_speed_redeploys(tmp_path: Path) -> None:
    """An installed artifact compiled for another speed would keep the old
    durations: a new EM_SPEED redeploys, the same one keeps it."""
    assert _start(tmp_path, EM_CONFIG="s300-sim", EM_SPEED="24").returncode == 0
    (tmp_path / "ref_data").mkdir()
    (tmp_path / "ref_data" / "engine_config.json").write_text("{}")
    same = _start(tmp_path, EM_CONFIG="s300-sim", EM_SPEED="24")
    assert "--force" not in same.stdout
    for speed, args in (("12", "--force --time-scale 12"), ("1", "--force")):
        r = _start(tmp_path, EM_CONFIG="s300-sim", EM_SPEED=speed)
        assert r.returncode == 0, r.stderr
        assert f"pm-setup --config s300-sim {args}\n" in r.stdout
        assert "time scale changed" in r.stdout


def test_other_configurations_are_not_scaled(tmp_path: Path) -> None:
    r = _start(tmp_path, EM_CONFIG="s10-basic", EM_SPEED="24")
    assert "pm-setup --config s10-basic\n" in r.stdout
    assert "wall-clock time" in r.stdout
    own = _start(tmp_path, EM_CONFIG_FILE="/config/engine_config.yaml", EM_SPEED="24")
    assert "pm-config-deploy /config/engine_config.yaml\n" in own.stdout
    assert "set time_scale in it" in own.stdout
    assert not (tmp_path / ".container-time-scale").exists()
