"""The one-line installer (deploy/install.sh) and the control script
(deploy/miquiz.sh), without a container runtime. The end-to-end run is
``make installer-test`` (scripts/installer-smoke.sh), also in the publish
workflow. Every shell script in the project must pass shellcheck."""

from __future__ import annotations

import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
INSTALL = ROOT / "deploy" / "install.sh"
CONTROL = ROOT / "deploy" / "miquiz.sh"
SCRIPTS = [
    INSTALL,
    CONTROL,
    ROOT / "scripts" / "container-smoke.sh",
    ROOT / "scripts" / "installer-smoke.sh",
    ROOT / "scripts" / "mkrelease.sh",
    ROOT / "scripts" / "mkbump.sh",
    ROOT / "scripts" / "ci-verify.sh",
    ROOT / "scripts" / "wheel-smoke.sh",
    ROOT / "docs-build" / "cover" / "render-cover.sh",
]
SHELLCHECK = shutil.which("shellcheck", path=str(Path(sys.executable).parent)) or (
    shutil.which("shellcheck")
)


def bash(script: str, *args: str, stdin: str = "") -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["bash", "-c", script, "bash", *args],
        input=stdin,
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
    )


def pick(path: Path, tags: list[str]) -> str:
    done = bash(
        'MIQUIZ_LIB=1 source "$1" && pick_latest', str(path), stdin="\n".join(tags)
    )
    assert done.returncode == 0, done.stderr
    return done.stdout.strip()


@pytest.mark.skipif(SHELLCHECK is None, reason="shellcheck not installed")
@pytest.mark.parametrize("script", SCRIPTS, ids=lambda p: p.name)
def test_shellcheck_is_clean(script: Path) -> None:
    assert SHELLCHECK is not None
    done = subprocess.run(
        [SHELLCHECK, "-x", str(script)],
        capture_output=True,
        text=True,
        check=False,
    )
    assert done.returncode == 0, done.stdout


@pytest.mark.parametrize("script", SCRIPTS, ids=lambda p: p.name)
def test_scripts_are_executable_and_strict(script: Path) -> None:
    assert script.stat().st_mode & 0o111
    text = script.read_text(encoding="utf-8")
    assert text.startswith("#!/usr/bin/env bash")
    assert "set -euo pipefail" in text


@pytest.mark.parametrize("script", [INSTALL, CONTROL], ids=lambda p: p.name)
@pytest.mark.parametrize(
    ("tags", "latest"),
    [
        (["miquiz-v1.0.0", "miquiz-v1.2.0", "miquiz-v1.1.5"], "1.2.0"),
        (["miquiz-v1.9.0", "miquiz-v1.10.0"], "1.10.0"),  # numeric, not text
        (["miquiz-v2.0.0-rc1", "miquiz-v1.4.2"], "1.4.2"),  # no pre-releases
        (["v9.0.0", "miquiz-v0.3.0", "something-else"], "0.3.0"),  # EduMatcher tags
        (["miquiz-v0.1.0-rc1"], ""),  # nothing final yet
        ([], ""),
    ],
)
def test_the_latest_final_release_is_picked(
    script: Path, tags: list[str], latest: str
) -> None:
    assert pick(script, tags) == latest


def test_both_scripts_pick_the_same_way() -> None:
    def body(path: Path) -> str:
        found = re.search(
            r"^pick_latest\(\) \{\n(.*?)^\}",
            path.read_text(encoding="utf-8"),
            re.M | re.S,
        )
        assert found
        return found.group(1)

    assert body(INSTALL) == body(CONTROL)


def test_install_help_and_bad_options() -> None:
    assert bash('"$1" --help', str(INSTALL)).returncode == 0
    unknown = bash('"$1" --frobnicate', str(INSTALL))
    assert unknown.returncode == 2 and "unknown option: --frobnicate" in unknown.stderr
    port = bash('"$1" --port 99999', str(INSTALL))
    assert port.returncode == 1 and "--port must be 1-65535" in port.stderr


def test_install_refuses_a_missing_runtime(tmp_path: Path) -> None:
    bash_path = shutil.which("bash")
    assert bash_path is not None
    done = subprocess.run(
        [bash_path, str(INSTALL), "--engine", "docker", "--dir", str(tmp_path / "x")],
        capture_output=True,
        text=True,
        env={"PATH": "/nonexistent", "HOME": str(tmp_path)},
        check=False,
    )
    assert done.returncode == 1 and "docker was not found" in done.stderr


def test_control_script_needs_its_settings(tmp_path: Path) -> None:
    copy = tmp_path / "miquiz.sh"
    copy.write_text(CONTROL.read_text(encoding="utf-8"), encoding="utf-8")
    copy.chmod(0o755)
    done = bash('"$1" status', str(copy))
    assert done.returncode == 1 and "miquiz.env is missing" in done.stderr
    assert bash('"$1" --help', str(copy)).returncode == 0
    assert bash('"$1" nonsense', str(copy)).returncode == 2


def test_the_control_script_runs_the_hardened_container() -> None:
    text = CONTROL.read_text(encoding="utf-8")
    run = text.split("run_container() {", 1)[1].split("\n}", 1)[0]
    for flag in (
        "--read-only",
        "--tmpfs /tmp",
        "--cap-drop ALL",
        "--security-opt no-new-privileges",
        '-v "$DATA:/data:Z"',
        "--stop-timeout 15",
        '--health-cmd "python -m miquiz.healthcheck"',
    ):
        assert flag in run, flag


def test_the_installer_takes_the_control_script_from_the_release_tag() -> None:
    text = INSTALL.read_text(encoding="utf-8")
    assert (
        "githubusercontent.com/johan162/EduMatcher/HEAD/miquiz/deploy/install.sh"
        in text
    )
    assert "/main/" not in text
    assert "local ref=${MIQUIZ_REF:-miquiz-v$version}" in text
    assert '"$RAW_BASE/$ref/miquiz/deploy/miquiz.sh"' in text


def test_published_install_lines_carry_no_version() -> None:
    docs = [ROOT / "README.md", *sorted((ROOT / "docs").glob("*.md"))]
    lines = [
        line
        for doc in docs
        for line in doc.read_text(encoding="utf-8").splitlines()
        if "raw.githubusercontent.com" in line
    ]
    assert lines, "the docs show the one-line install"
    for line in lines:
        # HEAD is the repository's default branch (develop). Not main: that is
        # EduMatcher's release branch and need not carry miquiz.
        assert "/HEAD/miquiz/" in line, line
        assert not re.search(r"miquiz-v\d", line), line
