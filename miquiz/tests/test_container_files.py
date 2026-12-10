"""Static checks of the container files (design §12.3, workplan MQ15).

The image itself is exercised by ``make container-test``. These checks are
fast and need no container runtime: they keep the files from drifting from
the design rules that matter most for security.
"""

from __future__ import annotations

import fnmatch
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CONTAINERFILE = (ROOT / "Containerfile").read_text(encoding="utf-8")
COMPOSE = (ROOT / "compose.yaml").read_text(encoding="utf-8")
COMPOSE_BUILD = (ROOT / "compose.build.yaml").read_text(encoding="utf-8")
SMOKE = ROOT / "scripts" / "container-smoke.sh"


def ignore_rules() -> list[str]:
    text = (ROOT / ".containerignore").read_text(encoding="utf-8")
    return [
        ln.strip() for ln in text.splitlines() if ln.strip() and not ln.startswith("#")
    ]


def sent_to_build(path: str) -> bool:
    """Evaluate the ignore file the way Docker/Podman do: last match wins."""
    included = True
    for rule in ignore_rules():
        negate = rule.startswith("!")
        pattern = rule[1:] if negate else rule
        pattern = pattern.rstrip("/")
        candidates = [path] + [path[: m.start()] for m in re.finditer("/", path)]
        hit = any(
            fnmatch.fnmatch(c, pattern)
            or fnmatch.fnmatch(c, pattern.removeprefix("**/"))
            or fnmatch.fnmatch(c.split("/")[-1], pattern.removeprefix("**/"))
            for c in candidates
        )
        if hit:
            included = negate
    return included


def test_docker_and_podman_read_the_same_ignore_file() -> None:
    # Podman reads .containerignore, Docker only .dockerignore.
    assert (ROOT / ".dockerignore").read_text() == (
        ROOT / ".containerignore"
    ).read_text()


def test_build_context_is_a_whitelist() -> None:
    for wanted in ("pyproject.toml", "poetry.lock", "README.md", "src/miquiz/app.py"):
        assert sent_to_build(wanted), wanted
    for secret in (
        "answers.json",
        "src/miquiz/answers.json",
        "tests/fixtures/bank/answers.json",
        "miquiz-data/miquiz.db",
        "miquiz-data/secret.key",
        "src/miquiz/x.db",
        "claim-codes.csv",
        ".venv/bin/python",
        "tests/test_app.py",
        ".smoke/data/miquiz.db",
    ):
        assert not sent_to_build(secret), secret


def test_image_runs_as_10001_from_slim_python() -> None:
    assert re.findall(r"^FROM (\S+)", CONTAINERFILE, re.M) == [
        "docker.io/library/python:3.14-slim",
        "docker.io/library/python:3.14-slim",
    ]
    assert "USER 10001:10001" in CONTAINERFILE
    assert "--uid 10001" in CONTAINERFILE and "--gid 10001" in CONTAINERFILE
    assert 'CMD ["miquiz-srv", "--init-if-missing"]' in CONTAINERFILE
    assert "VOLUME /data" in CONTAINERFILE and "EXPOSE 8700" in CONTAINERFILE
    for env in (
        "MIQUIZ_DATA_DIR=/data",
        "MIQUIZ_BIND=0.0.0.0",
        "PYTHONDONTWRITEBYTECODE=1",
    ):
        assert env in CONTAINERFILE


def test_runtime_installs_only_locked_hashed_packages_and_the_wheel() -> None:
    runtime = CONTAINERFILE.split("AS runtime", 1)[1]
    assert "--require-hashes" in runtime
    assert "--no-deps" in runtime and "--compile" in runtime
    assert "poetry" not in runtime.lower().replace("poetry.lock", "")


def test_oci_labels_take_the_version_from_a_build_arg() -> None:
    for label in ("title", "version", "revision", "source"):
        assert f"org.opencontainers.image.{label}=" in CONTAINERFILE
    assert 'org.opencontainers.image.version="${VERSION}"' in CONTAINERFILE


def test_compose_pulls_the_published_image_with_the_hardening() -> None:
    assert "image: ghcr.io/johan162/miquiz:${MIQUIZ_TAG:-latest}" in COMPOSE
    assert "build:" not in COMPOSE
    for line in (
        "${MIQUIZ_DATA:-./miquiz-data}:/data:Z",
        "read_only: true",
        "tmpfs: [/tmp]",
        "cap_drop: [ALL]",
        "no-new-privileges:true",
        "restart: unless-stopped",
        "stop_grace_period: 15s",
    ):
        assert line in COMPOSE, line


def test_every_health_check_runs_the_module() -> None:
    # One command everywhere, with no spaces inside an argument to be split
    # (see miquiz.healthcheck); it also bypasses proxies.
    assert 'test: ["CMD", "python", "-m", "miquiz.healthcheck"]' in COMPOSE
    assert 'CMD ["python", "-m", "miquiz.healthcheck"]' in CONTAINERFILE
    assert 'HEALTH_CMD="python -m miquiz.healthcheck"' in SMOKE.read_text(
        encoding="utf-8"
    )
    for text in (COMPOSE, CONTAINERFILE):
        assert 'python", "-c' not in text


def test_compose_build_override_builds_locally() -> None:
    assert "build:" in COMPOSE_BUILD and "Containerfile" in COMPOSE_BUILD
    assert "ghcr.io" not in COMPOSE_BUILD  # a local build never takes the GHCR name


def test_smoke_script_is_executable_and_strict() -> None:
    assert SMOKE.stat().st_mode & 0o111
    text = SMOKE.read_text(encoding="utf-8")
    assert text.startswith("#!/usr/bin/env bash")
    assert "set -euo pipefail" in text
