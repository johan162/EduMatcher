"""scripts/mkrelease.sh: version ordering, its guards, and a real tag-and-push
into a scratch repository with a bare "origin" (no GitHub involved)."""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts" / "mkrelease.sh"
GIT = shutil.which("git")

pytestmark = pytest.mark.skipif(GIT is None, reason="git not installed")


def lib(call: str, stdin: str = "") -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["bash", "-c", f'MKRELEASE_LIB=1 source "$1"; {call}', "bash", str(SCRIPT)],
        input=stdin,
        capture_output=True,
        text=True,
        check=False,
    )


@pytest.mark.parametrize(
    ("higher", "lower"),
    [
        ("0.1.1", "0.1.0"),
        ("0.2.0", "0.1.9"),
        ("0.10.0", "0.9.0"),  # numeric, not text
        ("1.0.0", "0.99.99"),
        ("0.2.0", "0.2.0-rc3"),  # a final release beats its candidates
        ("0.2.0-rc2", "0.2.0-rc1"),
        ("0.2.0-rc10", "0.2.0-rc9"),
        ("0.2.0-rc1", "0.1.5"),
    ],
)
def test_version_order(higher: str, lower: str) -> None:
    assert lib(f"version_gt {higher} {lower}").returncode == 0
    assert lib(f"version_gt {lower} {higher}").returncode == 1
    assert lib(f"version_gt {higher} {higher}").returncode == 1


def test_the_highest_tag_ignores_other_tags() -> None:
    tags = "v0.88.0\nmiquiz-v0.1.0-rc1\nmiquiz-v0.1.0\nmiquiz-v0.1.1\nmiquiz-vbad\n"
    assert lib("highest_tag_version", tags).stdout == "0.1.1"
    assert lib("highest_tag_version", "v1.0.0\n").stdout == ""


def git(cwd: Path, *args: str) -> str:
    assert GIT is not None
    done = subprocess.run(
        [GIT, *args],
        cwd=cwd,
        capture_output=True,
        text=True,
        check=True,
        env={
            "GIT_AUTHOR_NAME": "t",
            "GIT_AUTHOR_EMAIL": "t@example.com",
            "GIT_COMMITTER_NAME": "t",
            "GIT_COMMITTER_EMAIL": "t@example.com",
            "HOME": str(cwd),
            "PATH": "/usr/bin:/bin",
        },
    )
    return done.stdout.strip()


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    """A clone of a bare origin with develop and main, holding a miquiz/ like
    the real one (just the files the script reads), released up to 0.1.0."""
    origin = tmp_path / "origin.git"
    git(tmp_path, "init", "--bare", "-b", "develop", str(origin))
    work = tmp_path / "work"
    git(tmp_path, "clone", str(origin), str(work))
    miquiz = work / "miquiz"
    (miquiz / "deploy").mkdir(parents=True)
    (miquiz / "scripts").mkdir()
    for name in ("install.sh", "miquiz.sh"):
        (miquiz / "deploy" / name).write_text("#!/bin/sh\n")
        (miquiz / "deploy" / name).chmod(0o755)
    shutil.copy2(SCRIPT, miquiz / "scripts" / "mkrelease.sh")
    (miquiz / "pyproject.toml").write_text('[project]\nversion = "0.1.0"\n')
    git(work, "checkout", "-b", "develop")
    git(work, "add", ".")
    git(work, "commit", "-m", "start")
    git(work, "tag", "-a", "miquiz-v0.1.0", "-m", "0.1.0")
    git(work, "branch", "main")
    git(work, "push", "-u", "origin", "develop", "main", "miquiz-v0.1.0")
    return work


def release(work: Path, *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [
            "bash",
            str(work / "miquiz" / "scripts" / "mkrelease.sh"),
            "--skip-checks",
            *args,
        ],
        cwd=work,
        capture_output=True,
        text=True,
        env={
            "HOME": str(work),
            "PATH": "/usr/bin:/bin",
            "GIT_COMMITTER_NAME": "t",
            "GIT_COMMITTER_EMAIL": "t@example.com",
        },
        check=False,
    )


def bump(work: Path, version: str) -> None:
    (work / "miquiz" / "pyproject.toml").write_text(
        f'[project]\nversion = "{version}"\n'
    )
    git(work, "commit", "-am", f"version {version}")


def test_a_release_tags_develop_and_pushes_only_the_tag(repo: Path) -> None:
    bump(repo, "0.2.0")
    git(repo, "push")
    main_before = git(repo, "rev-parse", "origin/main")
    dry = release(repo, "--dry-run")
    assert dry.returncode == 0, dry.stdout + dry.stderr
    assert "can be released" in dry.stdout
    assert git(repo, "tag", "-l", "miquiz-v0.2.0") == ""  # a dry run changes nothing

    done = release(repo, "--no-wait")
    assert done.returncode == 0, done.stdout + done.stderr
    head = git(repo, "rev-parse", "HEAD")
    remote = git(repo, "ls-remote", "--tags", "origin", "refs/tags/miquiz-v0.2.0^{}")
    assert remote.split()[0] == head  # the pushed tag points at develop's commit
    assert git(repo, "rev-parse", "origin/main") == main_before  # main untouched
    assert "0.2.0 released" in done.stdout and ":latest" in done.stdout
    assert "uv tool install edumatcher-miquiz " in done.stdout


def test_a_release_candidate_does_not_promise_latest(repo: Path) -> None:
    bump(repo, "0.2.0-rc1")
    git(repo, "push")
    done = release(repo, "--no-wait")
    assert done.returncode == 0, done.stdout + done.stderr
    assert "latest is not moved" in done.stdout
    assert "--version 0.2.0-rc1" in done.stdout
    assert "uv tool install edumatcher-miquiz==0.2.0-rc1" in done.stdout


@pytest.mark.parametrize(
    ("setup", "message"),
    [
        ("same-version", "Tag miquiz-v0.1.0 does not exist locally"),
        ("lower-version", "is higher than the latest release tag (0.1.0)"),
        ("bad-version", "is X.Y.Z or X.Y.Z-rcN"),
        ("unpushed", "in step with origin/develop"),
        ("dirty", "no uncommitted changes"),
        ("wrong-branch", "On branch develop"),
    ],
)
def test_a_guard_stops_the_release(repo: Path, setup: str, message: str) -> None:
    if setup == "lower-version":
        bump(repo, "0.0.9")
        git(repo, "push")
    elif setup == "bad-version":
        bump(repo, "0.2")
        git(repo, "push")
    elif setup == "unpushed":
        bump(repo, "0.2.0")
    elif setup == "dirty":
        bump(repo, "0.2.0")
        git(repo, "push")
        (repo / "miquiz" / "new.txt").write_text("x")
    elif setup == "wrong-branch":
        bump(repo, "0.2.0")
        git(repo, "push")
        git(repo, "checkout", "-q", "main")
    for args in (("--dry-run",), ("--no-wait",)):
        done = release(repo, *args)
        assert done.returncode == 1, (setup, args)
        assert message in done.stdout + done.stderr, (setup, args)
    tags = git(repo, "ls-remote", "--tags", "--refs", "origin")
    assert tags.count("miquiz-v") == 1  # still only 0.1.0
