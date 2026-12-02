"""Trader-count selection through the released installer and control script."""

from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path

import pytest

DEPLOYMENT = Path(__file__).resolve().parents[1] / "deployment"
CURL = DEPLOYMENT / "curl"


@pytest.fixture
def install_dir(tmp_path: Path) -> Path:
    directory = tmp_path / "install"
    directory.mkdir()
    shutil.copy(CURL / "edumatcher.sh", directory)
    return directory


def _run(script: Path, *args: str, **env: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["bash", str(script), *args],
        capture_output=True,
        text=True,
        env={"PATH": "/usr/bin:/bin", "HOME": os.environ["HOME"], **env},
        timeout=15,
    )


@pytest.mark.parametrize(
    ("args", "message"),
    [
        (("--sim", "--num-traders125"), "Unknown option: --num-traders125"),
        (("--num-traders300",), "add --sim"),
        (("--sim", "--num-traders300", "--config", "own.yaml"), "--config"),
    ],
)
def test_install_rejects_bad_trader_options(
    tmp_path: Path, args: tuple[str, ...], message: str
) -> None:
    directory = tmp_path / "install"
    result = _run(CURL / "install.sh", *args, INSTALL_DIR=str(directory))
    assert result.returncode != 0
    assert message in result.stderr
    if "125" in " ".join(args):
        assert "--num-traders100" in result.stderr
        assert "--num-traders500" in result.stderr
    assert not directory.exists()


@pytest.fixture
def install_tools(tmp_path: Path) -> dict[str, str]:
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    curl = bin_dir / "curl"
    curl.write_text(
        "#!/bin/sh\n"
        'if [ "$3" = "-o" ]; then cp "$FIXTURES/${2##*/}" "$4"; '
        'elif [ "${OLD_RELEASE:-}" = 1 ]; then echo "services: {}"; '
        'else cat "$FIXTURES/${2##*/}"; fi\n'
    )
    curl.chmod(0o755)
    docker = bin_dir / "docker"
    docker.write_text(
        '#!/bin/sh\n[ "$1" = compose ] || exit 1\n'
        '[ "$2" = version ] || { [ "$3" = compose.ai-sim.yaml ] && '
        '{ [ "$4" = pull ] || [ "$4" = ps ]; }; }\n'
    )
    docker.chmod(0o755)
    return {"PATH": f"{bin_dir}:/usr/bin:/bin", "FIXTURES": str(CURL)}


def test_no_start_install_sets_count_and_reinstall_preserves_it(
    install_dir: Path, install_tools: dict[str, str]
) -> None:
    for options in [("--num-traders300",), ()]:
        result = _run(
            CURL / "install.sh",
            "--sim",
            "--no-start",
            "--version",
            "0.99.0",
            *options,
            INSTALL_DIR=str(install_dir),
            **install_tools,
        )
        assert result.returncode == 0, result.stdout + result.stderr
        assert "300 AI traders" in result.stdout
        assert "Not starting" in result.stdout
        assert (install_dir / ".env").read_text().splitlines().count(
            "EM_NUM_TRADERS=300"
        ) == 1
    status = _run(install_dir / "edumatcher.sh", "status", **install_tools)
    assert status.returncode == 0, status.stderr
    assert "300 AI traders" in status.stdout


def test_old_release_rejects_count_even_with_new_support_files(
    tmp_path: Path, install_tools: dict[str, str]
) -> None:
    directory = tmp_path / "install"
    result = _run(
        CURL / "install.sh",
        "--sim",
        "--no-start",
        "--version",
        "0.86.2",
        "--num-traders300",
        INSTALL_DIR=str(directory),
        REPO_REF="main",
        OLD_RELEASE="1",
        **install_tools,
    )
    assert result.returncode != 0
    assert "Release v0.86.2 does not support --num-traders" in result.stderr
    assert not directory.exists()


@pytest.mark.parametrize(
    ("env", "stamp", "requested", "error"),
    [
        ("EM_STACK=sim\n", "s300-sim", "300", ""),
        ("EM_STACK=sim\n", "s300-sim-300", "300", ""),
        ("EM_STACK=sim\n", "s300-sim-300", "100", "uninstall --data"),
        ("EM_STACK=sim\n", "s300-sim", "125", "100, 150"),
        ("EM_STACK=sim\n", "s300-load", "100", ""),
        ("EM_STACK=sim\nEM_CONFIG_FILE=/config/own.yaml\n", "", "300", "own"),
        ("EM_STACK=guis\n", "", "300", "AI-sim install only"),
    ],
)
def test_traders_changes_only_the_count_when_allowed(
    install_dir: Path, env: str, stamp: str, requested: str, error: str
) -> None:
    env_file = install_dir / ".env"
    original = env + "EM_NUM_TRADERS=400\n"
    env_file.write_text(original)
    if stamp:
        data = install_dir / "data"
        data.mkdir()
        (data / ".container-config").write_text(stamp + "\n")

    control = install_dir / "edumatcher.sh"
    result = _run(control, "traders", requested)
    if error:
        assert result.returncode != 0
        assert error in result.stderr
        assert env_file.read_text() == original
        if stamp == "s300-sim-300":
            assert "300" in result.stderr and "100" in result.stderr
    else:
        assert result.returncode == 0, result.stderr
        assert "restart" in result.stdout
        assert env_file.read_text() == env + f"EM_NUM_TRADERS={requested}\n"
        urls = _run(control, "urls")
        assert urls.returncode == 0
        assert f"{requested} AI traders" in urls.stdout
