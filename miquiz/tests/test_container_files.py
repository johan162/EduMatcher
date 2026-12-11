"""Static checks of the container files (design §12.3, workplan MQ15).

The image itself is exercised by ``make container-test``. These checks are
fast and need no container runtime: they keep the files from drifting from
the design rules that matter most for security.
"""

from __future__ import annotations

import fnmatch
import re
from pathlib import Path

import pytest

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


# --- the GHCR publish workflow (MQ16) ----------------------------------------------------------

WORKFLOW = ROOT.parent / ".github" / "workflows" / "publish-miquiz-image.yml"
needs_repo = pytest.mark.skipif(
    not WORKFLOW.exists(), reason="outside the EduMatcher repository"
)


@needs_repo
def test_publish_runs_on_its_own_tags_never_on_releases() -> None:
    text = WORKFLOW.read_text(encoding="utf-8")
    assert 'tags: ["miquiz-v*"]' in text and "workflow_dispatch:" in text
    code = [ln for ln in text.splitlines() if not ln.lstrip().startswith("#")]
    assert not any("release:" in ln for ln in code)  # releases are EduMatcher's


@needs_repo
def test_publish_verifies_before_it_pushes() -> None:
    text = WORKFLOW.read_text(encoding="utf-8")
    assert "make container-test ENGINE=docker BUILD_CA=" in text
    assert "differs from pyproject.toml version" in text
    build = text.split("\n  build:", 1)[1].split("\n  merge:", 1)[0]
    assert "needs: verify" in build and "file: miquiz/Containerfile" in build
    assert "ubuntu-24.04-arm" in build and "push-by-digest=true" in build


@needs_repo
def test_latest_moves_only_for_a_final_version() -> None:
    text = WORKFLOW.read_text(encoding="utf-8")
    assert r"^miquiz-v[0-9]+\.[0-9]+\.[0-9]+$" in text
    merge = text.split("\n  merge:", 1)[1]
    assert 'if [[ "$IS_FINAL" == "true" ]]; then' in merge
    assert ':latest"' in merge.split('if [[ "$IS_FINAL"', 1)[1].split("fi", 1)[0]
    assert "-ne 2" in merge  # exactly two digests


@needs_repo
def test_a_verify_only_run_never_publishes() -> None:
    text = WORKFLOW.read_text(encoding="utf-8")
    dispatch = text.split("workflow_dispatch:", 1)[1].split("\npermissions:", 1)[0]
    assert "verify_only:" in dispatch and "type: boolean" in dispatch
    assert "required: false" in dispatch  # no tag: verify the chosen branch
    verify = text.split("\n  verify:", 1)[1].split("\n  build:", 1)[0]
    assert 'echo "publish=$PUBLISH"' in verify
    build = text.split("\n  build:", 1)[1].split("\n  merge:", 1)[0]
    merge = text.split("\n  merge:", 1)[1]
    gate = "if: needs.verify.outputs.publish == 'true'"
    assert gate in build and gate in merge


@needs_repo
@pytest.mark.parametrize("name", ["publish-miquiz-image.yml", "miquiz-ci.yml"])
def test_the_type_checking_jobs_install_the_docs_group(name: str) -> None:
    # docs-build/assemble.py imports Pillow, which only the optional docs
    # group installs; without it mypy fails with import-not-found.
    text = (WORKFLOW.parent / name).read_text(encoding="utf-8")
    assert "mypy src tests docs-build" in text
    syncs = [ln.strip() for ln in text.splitlines() if "poetry sync" in ln]
    assert syncs and all("--with docs" in ln for ln in syncs), syncs


@needs_repo
def test_pypi_gets_the_smoke_tested_files_after_the_image() -> None:
    text = WORKFLOW.read_text(encoding="utf-8")
    verify = text.split("\n  verify:", 1)[1].split("\n  build:", 1)[0]
    assert "make wheel-test" in verify  # also in a verify-only run
    assert "path: miquiz/dist/pypi/" in verify  # the tested files are the ones uploaded
    pypi = text.split("\n  pypi:", 1)[1]
    assert "needs: [verify, merge]" in pypi  # only once the image is out
    assert "if: needs.verify.outputs.publish == 'true'" in pypi
    # The same credential as EduMatcher's publish-to-pypi.yml.
    assert "password: ${{ secrets.PYPI_API_TOKEN }}" in pypi
    assert "id-token" not in pypi  # no trusted publishing
    assert "pypa/gh-action-pypi-publish@release/v1" in pypi
    assert "skip-existing: true" in pypi  # a re-run of a release must not fail
    assert "poetry build" not in pypi and "make dist" not in pypi  # no rebuild
