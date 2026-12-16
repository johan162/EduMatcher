"""Check setup prerequisites without installing packages or running later checks."""

import os
from pathlib import Path
import subprocess

import pytest


@pytest.mark.parametrize(
    ("python_version", "missing_tool", "expected", "status"),
    [
        ("3.13", "", "Python 3.14 or newer is required", 1),
        ("", "", "Python 3.14 or newer is required", 1),
        ("3.14", "expect", "expect is required to continue", 1),
        ("3.14", "zstd", "zstd is required to continue", 1),
        ("3.14", "", "✅ zstd is available", 0),
        ("3.15", "", "✅ zstd is available", 0),
    ],
)
def test_release_prerequisites(
    tmp_path: Path,
    python_version: str,
    missing_tool: str,
    expected: str,
    status: int,
) -> None:
    source = (
        Path(__file__).resolve().parents[1] / "scripts/verify_setup.sh"
    ).read_text()
    script = tmp_path / "verify_setup.sh"
    # Fake an Ubuntu host so the result does not depend on the real /etc/os-release.
    os_release = tmp_path / "os-release"
    os_release.write_text("ID=ubuntu\n")
    script.write_text(
        source.split("# Ensure Poetry is available.", 1)[0].replace(
            "/etc/os-release", str(os_release)
        )
    )
    tools = tmp_path / "bin"
    tools.mkdir()
    for name, body in {
        "uname": "echo Linux",
        "expect": "exit 0",
        "zstd": "exit 0",
    }.items():
        if name != missing_tool:
            executable = tools / name
            executable.write_text(f"#!/bin/bash\n{body}\n")
            executable.chmod(0o755)
    if python_version:
        # Mock both the version predicate and the human-readable version output.
        executable = tools / "python3"
        executable.write_text(
            "#!/bin/bash\n"
            f'if [[ "$1" == "--version" ]]; then echo "Python {python_version}"; '
            f"else exit {int(python_version == '3.13')}; fi\n"
        )
        executable.chmod(0o755)
    result = subprocess.run(
        ["/bin/bash", str(script), "--non-interactive"],
        env={**os.environ, "PATH": str(tools)},
        capture_output=True,
        text=True,
        timeout=10,
    )
    assert result.returncode == status, result.stdout + result.stderr
    assert expected in result.stdout


@pytest.mark.parametrize(
    ("kernel", "distro", "mode", "expected_calls", "status"),
    [
        ("Darwin", "", "accept", ["install gnupg"], 0),
        (
            "Linux",
            "ubuntu",
            "accept",
            ["apt update -y", "apt upgrade -y", "apt install -y gnupg"],
            0,
        ),
        ("Linux", "fedora", "accept", ["dnf install -y gnupg2"], 0),
        ("Linux", "fedora", "yes", ["dnf install -y gnupg2"], 0),
        ("Linux", "ubuntu", "non-interactive", [], 1),
        ("Linux", "ubuntu", "decline", [], 1),
        ("Darwin", "", "missing-brew", [], 1),
        ("Linux", "arch", "yes", [], 1),
        ("Linux", "ubuntu", "installed", [], 0),
        (
            "Linux",
            "ubuntu",
            "install-fails",
            ["apt update -y", "apt upgrade -y", "apt install -y gnupg"],
            7,
        ),
        (
            "Linux",
            "ubuntu",
            "still-missing",
            ["apt update -y", "apt upgrade -y", "apt install -y gnupg"],
            1,
        ),
    ],
)
def test_gpg_prerequisite(
    tmp_path: Path,
    kernel: str,
    distro: str,
    mode: str,
    expected_calls: list[str],
    status: int,
) -> None:
    source = (
        Path(__file__).resolve().parents[1] / "scripts/verify_setup.sh"
    ).read_text()
    os_release = tmp_path / "os-release"
    os_release.write_text(f"ID={distro}\n")
    # Keep argument parsing and helpers, but run only the GPG prerequisite check.
    helpers = source.split('echo "=== EduMatcher', 1)[0]
    success_message = 'echo "✅ gpg is available"'
    check, _ = source.split("# Ensure gpg is available", 1)[1].split(success_message, 1)
    script = tmp_path / "verify_setup.sh"
    script.write_text(
        helpers.replace("/etc/os-release", str(os_release))
        + "# Ensure gpg is available"
        + check
        + success_message
        + "\n"
    )
    tools = tmp_path / "bin"
    tools.mkdir()
    install_log = tmp_path / "install.log"
    gpg = tools / "gpg"
    installer = (
        'printf "%s\\n" "$*" >> "$INSTALL_LOG"\n'
        'if [[ "$*" == *install* ]]; then\n'
        '    if [[ "$INSTALL_MODE" == "install-fails" ]]; then exit 7; fi\n'
        '    if [[ "$INSTALL_MODE" != "still-missing" ]]; then\n'
        '        printf "#!/bin/bash\\nexit 0\\n" > "$GPG_STUB"\n'
        '        /bin/chmod +x "$GPG_STUB"\n'
        "    fi\n"
        "fi\n"
    )
    bodies = {"uname": f"echo {kernel}", "sudo": installer}
    if mode != "missing-brew":
        bodies["brew"] = installer
    if mode == "installed":
        bodies["gpg"] = "exit 0"
    for name, body in bodies.items():
        executable = tools / name
        executable.write_text(f"#!/bin/bash\n{body}\n")
        executable.chmod(0o755)
    args = {"yes": ["--yes"], "non-interactive": ["--non-interactive"]}.get(mode, [])
    result = subprocess.run(
        ["/bin/bash", str(script), *args],
        input="n\n" if mode == "decline" else "y\n",
        env={
            **os.environ,
            "PATH": str(tools),
            "INSTALL_LOG": str(install_log),
            "INSTALL_MODE": mode,
            "GPG_STUB": str(gpg),
        },
        capture_output=True,
        text=True,
        timeout=10,
    )
    assert result.returncode == status, result.stdout + result.stderr
    calls = install_log.read_text().splitlines() if install_log.exists() else []
    assert calls == expected_calls
    if status == 0:
        assert "✅ gpg is available" in result.stdout
    elif mode == "non-interactive":
        assert "Re-run without --non-interactive" in result.stdout
    elif mode == "still-missing":
        assert "gpg is still not available" in result.stdout
    elif mode == "missing-brew":
        assert "Homebrew not found" in result.stdout
