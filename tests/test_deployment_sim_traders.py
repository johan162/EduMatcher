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
        timeout=60,
    )


@pytest.mark.parametrize(
    ("args", "message"),
    [
        (("--sim", "--num-traders125"), "Unknown option: --num-traders125"),
        (("--sim", "--num-traders301"), "Unknown option: --num-traders301"),
        (("--sim", "--num-traders500"), "Unknown option: --num-traders500"),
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
        assert "--num-traders300" in result.stderr
        assert "--num-traders500" not in result.stderr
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
    podman = bin_dir / "podman"
    podman.write_text("#!/bin/sh\nexit 1\n")
    podman.chmod(0o755)
    compose = bin_dir / "podman-compose"
    compose.write_text(
        '#!/bin/sh\nprintf "%s\\n" "$*" >> "$COMPOSE_LOG"\n'
        '[ "$1" = -f ] && [ "$2" = compose.ai-sim.yaml ] && '
        '{ [ "$3" = pull ] || [ "$3" = ps ]; }\n'
    )
    compose.chmod(0o755)
    return {
        "PATH": f"{bin_dir}:/usr/bin:/bin",
        "FIXTURES": str(CURL),
        "COMPOSE_LOG": str(tmp_path / "compose.log"),
    }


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
    assert Path(install_tools["COMPOSE_LOG"]).read_text().splitlines() == [
        "-f compose.ai-sim.yaml pull",
        "-f compose.ai-sim.yaml pull",
    ]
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
        ("EM_STACK=sim\n", "s300-sim-500", "300", "uninstall --data"),
        ("EM_STACK=sim\n", "s300-sim", "125", "100, 150"),
        ("EM_STACK=sim\n", "s300-sim", "301", "250 or 300"),
        ("EM_STACK=sim\n", "s300-sim", "500", "250 or 300"),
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


def _write_own_config(directory: Path) -> Path:
    """A main file with block- and flow-style includes in a subdirectory."""
    (directory / "ai-traders").mkdir(parents=True)
    (directory / "engine_base.yaml").write_text("symbols: {}\n")
    (directory / "ai-traders" / "AI001-050.yaml").write_text("participants: []\n")
    (directory / "market_sim.yaml").write_text("version: 1\n")
    main = directory / "engine_config.yaml"
    main.write_text(
        "# own\ninclude:\n  - engine_base.yaml\n  - 'ai-traders/AI001-050.yaml'\n"
    )
    return main


def test_config_copies_included_files(install_dir: Path, tmp_path: Path) -> None:
    (install_dir / ".env").write_text("EM_STACK=sim\nEM_NUM_TRADERS=100\n")
    main = _write_own_config(tmp_path / "my-sim")

    result = _run(install_dir / "edumatcher.sh", "config", str(main))

    assert result.returncode == 0, result.stderr
    config = install_dir / "config"
    assert (config / "engine_config.yaml").read_text() == main.read_text()
    assert (config / "engine_base.yaml").read_text() == "symbols: {}\n"
    assert (config / "ai-traders" / "AI001-050.yaml").is_file()
    assert (config / "market_sim.yaml").is_file()


def test_config_copies_flow_style_includes(install_dir: Path, tmp_path: Path) -> None:
    (install_dir / ".env").write_text("EM_STACK=sim\n")
    main = _write_own_config(tmp_path / "my-sim")
    main.write_text('include: [engine_base.yaml, "ai-traders/AI001-050.yaml"]\n')

    result = _run(install_dir / "edumatcher.sh", "config", str(main))

    assert result.returncode == 0, result.stderr
    assert (install_dir / "config" / "ai-traders" / "AI001-050.yaml").is_file()


@pytest.mark.parametrize(
    ("entry", "message"),
    [("../outside.yaml", "relative path"), ("missing.yaml", "not found")],
)
def test_config_refuses_bad_includes(
    install_dir: Path, tmp_path: Path, entry: str, message: str
) -> None:
    env = "EM_STACK=sim\n"
    (install_dir / ".env").write_text(env)
    (tmp_path / "outside.yaml").write_text("symbols: {}\n")
    main = _write_own_config(tmp_path / "my-sim")
    main.write_text(f"include:\n  - {entry}\n")

    result = _run(install_dir / "edumatcher.sh", "config", str(main))

    assert result.returncode != 0
    assert message in result.stderr
    assert (install_dir / ".env").read_text() == env


def test_own_config_resets_the_trader_count(install_dir: Path, tmp_path: Path) -> None:
    (install_dir / ".env").write_text("EM_STACK=sim\nEM_NUM_TRADERS=300\n")
    main = _write_own_config(tmp_path / "my-sim")

    result = _run(install_dir / "edumatcher.sh", "config", str(main))

    assert result.returncode == 0, result.stderr
    env = (install_dir / ".env").read_text().splitlines()
    assert "EM_NUM_TRADERS=100" in env
    assert "EM_CONFIG_FILE=/config/engine_config.yaml" in env
    assert "100 AI traders" in result.stdout


@pytest.mark.parametrize(
    ("stamp", "option", "refused"),
    [
        ("s300-sim-300", "--num-traders100", True),
        ("s300-sim-300", "--num-traders150", True),
        ("s300-sim-300", "--num-traders300", False),
        ("s300-sim", "--num-traders300", False),
        ("s300-sim-500", "--num-traders300", True),
    ],
)
def test_reinstall_refuses_to_shrink(
    install_dir: Path,
    install_tools: dict[str, str],
    stamp: str,
    option: str,
    refused: bool,
) -> None:
    env = "EM_STACK=sim\nEM_NUM_TRADERS=300\n"
    (install_dir / ".env").write_text(env)
    (install_dir / "data").mkdir()
    (install_dir / "data" / ".container-config").write_text(stamp + "\n")

    result = _run(
        CURL / "install.sh",
        "--sim",
        "--no-start",
        "--version",
        "0.99.0",
        option,
        INSTALL_DIR=str(install_dir),
        **install_tools,
    )

    if refused:
        assert result.returncode != 0
        assert "uninstall --data" in result.stderr
        assert (install_dir / ".env").read_text() == env
    else:
        assert result.returncode == 0, result.stdout + result.stderr


def test_traders_remembers_the_largest_count_without_a_stamp(
    install_dir: Path,
) -> None:
    original = "EM_STACK=sim\nEM_NUM_TRADERS=300\n"
    (install_dir / ".env").write_text(original)
    (install_dir / "data").mkdir()
    (install_dir / "data" / ".container-sim-traders").write_text("300\n")

    result = _run(install_dir / "edumatcher.sh", "traders", "150")

    assert result.returncode != 0
    assert "uninstall --data" in result.stderr
    assert (install_dir / ".env").read_text() == original


def test_reinstall_remembers_the_largest_count_without_a_stamp(
    install_dir: Path, install_tools: dict[str, str]
) -> None:
    (install_dir / ".env").write_text("EM_STACK=sim\n")
    (install_dir / "data").mkdir()
    (install_dir / "data" / ".container-sim-traders").write_text("300\n")

    result = _run(
        CURL / "install.sh",
        "--sim",
        "--no-start",
        "--version",
        "0.99.0",
        "--num-traders100",
        INSTALL_DIR=str(install_dir),
        **install_tools,
    )

    assert result.returncode != 0
    assert "uninstall --data" in result.stderr
