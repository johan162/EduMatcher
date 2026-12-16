"""scripts/mkbump.sh: set, commit and push a new version, in a scratch
repository with a bare "origin" and a stand-in for poetry."""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
GIT = shutil.which("git")

pytestmark = pytest.mark.skipif(GIT is None, reason="git not installed")

# Stands in for poetry: `version X` rewrites pyproject.toml as poetry does,
# `install` succeeds unless FAIL_INSTALL is set. No `sed -i`: GNU and BSD (macOS)
# sed disagree about its argument.
FAKE_POETRY = """#!/bin/sh
case "$1" in
version)
    new=$(sed "s/^version = .*/version = \\"$2\\"/" pyproject.toml) &&
        printf '%s\\n' "$new" >pyproject.toml ;;
install) [ -z "$FAIL_INSTALL" ] ;;
*) exit 2 ;;
esac
"""


def env(work: Path, **extra: str) -> dict[str, str]:
    return {
        "HOME": str(work),
        "PATH": "/usr/bin:/bin",
        "POETRY": str(work / "fake-poetry"),
        "GIT_AUTHOR_NAME": "t",
        "GIT_AUTHOR_EMAIL": "t@example.com",
        "GIT_COMMITTER_NAME": "t",
        "GIT_COMMITTER_EMAIL": "t@example.com",
        **extra,
    }


def git(work: Path, *args: str) -> str:
    assert GIT is not None
    return subprocess.run(
        [GIT, *args],
        cwd=work,
        capture_output=True,
        text=True,
        check=True,
        env=env(work),
    ).stdout.strip()


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    origin = tmp_path / "origin.git"
    work = tmp_path / "work"
    work.mkdir()
    git(tmp_path, "init", "--bare", "-b", "develop", str(origin))
    git(tmp_path, "clone", str(origin), str(work))
    scripts = work / "miquiz" / "scripts"
    scripts.mkdir(parents=True)
    for name in ("mkbump.sh", "mkrelease.sh"):
        shutil.copy2(ROOT / "scripts" / name, scripts / name)
    (work / "miquiz" / "pyproject.toml").write_text('[project]\nversion = "0.1.1"\n')
    (work / "fake-poetry").write_text(FAKE_POETRY)
    (work / "fake-poetry").chmod(0o755)
    (work / ".gitignore").write_text("fake-poetry\n")
    git(work, "checkout", "-q", "-b", "develop")
    git(work, "add", ".")
    git(work, "commit", "-qm", "start")
    git(work, "tag", "-a", "miquiz-v0.1.1", "-m", "0.1.1")
    git(work, "push", "-q", "-u", "origin", "develop", "miquiz-v0.1.1")
    return work


def bump(work: Path, *args: str, **extra: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["bash", str(work / "miquiz" / "scripts" / "mkbump.sh"), *args],
        cwd=work,
        capture_output=True,
        text=True,
        env=env(work, **extra),
        check=False,
    )


def version_in(work: Path) -> str:
    return (work / "miquiz" / "pyproject.toml").read_text()


def test_a_bump_sets_commits_and_pushes(repo: Path) -> None:
    dry = bump(repo, "0.2.0", "--dry-run")
    assert dry.returncode == 0, dry.stdout + dry.stderr
    assert '"0.1.1"' in version_in(repo)  # a dry run changes nothing
    assert git(repo, "log", "-1", "--format=%s") == "start"

    done = bump(repo, "0.2.0")
    assert done.returncode == 0, done.stdout + done.stderr
    assert 'version = "0.2.0"' in version_in(repo)
    assert git(repo, "log", "-1", "--format=%s") == "chore(miquiz): version 0.2.0"
    assert (
        git(repo, "show", "--name-only", "--format=", "HEAD") == "miquiz/pyproject.toml"
    )
    assert git(repo, "rev-parse", "origin/develop") == git(repo, "rev-parse", "HEAD")
    assert git(repo, "tag", "-l", "miquiz-v0.2.0") == ""  # tagging is mkrelease's job
    assert "mkrelease.sh" in done.stdout


def test_without_arguments_it_prints_the_current_version(repo: Path) -> None:
    done = bump(repo)
    assert (done.returncode, done.stdout, done.stderr) == (0, "0.1.1\n", "")
    assert git(repo, "status", "--porcelain") == ""
    assert bump(repo, "--dry-run").returncode == 1  # an option still needs a version


def test_a_leading_v_is_accepted(repo: Path) -> None:
    assert bump(repo, "v0.1.2").returncode == 0
    assert 'version = "0.1.2"' in version_in(repo)


@pytest.mark.parametrize(
    ("version", "message"),
    [
        ("0.2", "is semantic versioning X.Y.Z"),
        ("0.2.0-rc1", "is semantic versioning X.Y.Z"),
        ("01.2.0", "is semantic versioning X.Y.Z"),
        ("0.2.x", "is semantic versioning X.Y.Z"),
        ("0.1.1", "is higher than the version in pyproject.toml (0.1.1)"),
        ("0.1.0", "is higher than the version in pyproject.toml (0.1.1)"),
    ],
)
def test_a_bad_or_lower_version_is_refused(
    repo: Path, version: str, message: str
) -> None:
    for args in ((version, "--dry-run"), (version,)):
        done = bump(repo, *args)
        assert done.returncode == 1, args
        assert message in done.stdout + done.stderr, args
    assert '"0.1.1"' in version_in(repo)


def test_a_version_below_a_released_tag_is_refused(repo: Path) -> None:
    git(repo, "tag", "-a", "miquiz-v0.3.0", "-m", "x")
    done = bump(repo, "0.2.0")
    assert done.returncode == 1
    assert "higher than the latest release tag (0.3.0)" in done.stdout + done.stderr


@pytest.mark.parametrize(
    ("setup", "message"),
    [
        ("dirty", "miquiz/ has no uncommitted changes"),
        ("wrong-branch", "On branch develop"),
        ("behind", "develop is not behind origin/develop"),
    ],
)
def test_the_working_copy_must_be_ready(
    repo: Path, tmp_path: Path, setup: str, message: str
) -> None:
    if setup == "dirty":
        (repo / "miquiz" / "new.txt").write_text("x")
    elif setup == "wrong-branch":
        git(repo, "checkout", "-q", "-b", "feature")
        git(repo, "push", "-q", "-u", "origin", "feature")
    elif setup == "behind":  # someone else pushed to develop meanwhile
        other = tmp_path / "other"
        git(
            tmp_path,
            "clone",
            "-q",
            "-b",
            "develop",
            str(tmp_path / "origin.git"),
            str(other),
        )
        (other / "x.txt").write_text("x")
        git(other, "add", "x.txt")
        git(other, "commit", "-qm", "theirs")
        git(other, "push", "-q")
    done = bump(repo, "0.2.0")
    assert done.returncode == 1
    assert message in done.stdout + done.stderr
    assert '"0.1.1"' in version_in(repo)


def test_a_failed_install_restores_the_version(repo: Path) -> None:
    done = bump(repo, "0.2.0", FAIL_INSTALL="1")
    assert done.returncode == 1
    assert "poetry install failed" in done.stderr
    assert '"0.1.1"' in version_in(repo)
    assert git(repo, "status", "--porcelain") == ""
    assert git(repo, "log", "-1", "--format=%s") == "start"


def test_a_rejected_push_keeps_the_commit_and_says_so(
    repo: Path, tmp_path: Path
) -> None:
    hook = tmp_path / "origin.git" / "hooks" / "pre-receive"
    hook.write_text("#!/bin/sh\necho rejected >&2\nexit 1\n")
    hook.chmod(0o755)
    done = bump(repo, "0.2.0")
    assert done.returncode == 1
    assert "git push failed" in done.stderr and "git push origin develop" in done.stdout
    assert git(repo, "log", "-1", "--format=%s") == "chore(miquiz): version 0.2.0"
