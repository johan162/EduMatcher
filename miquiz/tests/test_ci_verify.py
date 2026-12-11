"""scripts/ci-verify.sh: starts a verify-only run of the publish workflow
(no tag) and watches it, against a stand-in for gh and a scratch repository."""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
GIT = shutil.which("git")

pytestmark = pytest.mark.skipif(GIT is None, reason="git not installed")

# Logs every call. `run list` gives run 100 until `workflow run` has been
# called, then 101. `run watch` exits with $WATCH_RC.
FAKE_GH = """#!/bin/sh
echo "$*" >> "$GH_LOG"
case "$1 $2" in
"auth status") exit 0 ;;
"workflow run") touch "$GH_STARTED" ;;
"run list") if [ -e "$GH_STARTED" ]; then echo 101; else echo 100; fi ;;
"run view") echo "https://github.example/runs/$3" ;;
"run watch") exit "${WATCH_RC:-0}" ;;
*) exit 2 ;;
esac
"""


def git(cwd: Path, *args: str) -> None:
    assert GIT is not None
    subprocess.run(
        [GIT, *args],
        cwd=cwd,
        capture_output=True,
        check=True,
        env={
            "HOME": str(cwd),
            "PATH": "/usr/bin:/bin",
            "GIT_AUTHOR_NAME": "t",
            "GIT_AUTHOR_EMAIL": "t@example.com",
            "GIT_COMMITTER_NAME": "t",
            "GIT_COMMITTER_EMAIL": "t@example.com",
        },
    )


@pytest.fixture
def work(tmp_path: Path) -> Path:
    origin, work = tmp_path / "origin.git", tmp_path / "work"
    git(tmp_path, "init", "--bare", "-b", "develop", str(origin))
    git(tmp_path, "clone", str(origin), str(work))
    git(work, "checkout", "-q", "-b", "develop")
    git(work, "commit", "-q", "--allow-empty", "-m", "start")
    git(work, "push", "-q", "-u", "origin", "develop")
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    (bin_dir / "gh").write_text(FAKE_GH)
    (bin_dir / "gh").chmod(0o755)
    return work


def verify(work: Path, *args: str, **extra: str) -> subprocess.CompletedProcess[str]:
    tmp = work.parent
    return subprocess.run(
        ["bash", str(ROOT / "scripts" / "ci-verify.sh"), *args],
        cwd=work,
        capture_output=True,
        text=True,
        check=False,
        env={
            "HOME": str(tmp),
            "PATH": f"{tmp / 'bin'}:/usr/bin:/bin",
            "GH_LOG": str(tmp / "gh.log"),
            "GH_STARTED": str(tmp / "started"),
            **extra,
        },
    )


def gh_calls(work: Path) -> str:
    return (work.parent / "gh.log").read_text()


def test_it_starts_a_tagless_run_on_the_branch_and_watches_it(work: Path) -> None:
    done = verify(work)
    assert done.returncode == 0, done.stdout + done.stderr
    calls = gh_calls(work)
    assert "workflow run publish-miquiz-image.yml --ref develop" in calls
    assert "--field" not in calls and "tag" not in calls  # no tag: verify only
    assert "run watch 101 --exit-status" in calls  # the new run, not run 100
    assert "Verify passed on develop" in done.stdout


def test_a_failed_run_fails_and_points_at_the_logs(work: Path) -> None:
    done = verify(work, WATCH_RC="1")
    assert done.returncode == 1
    assert "gh run view 101 --log-failed" in done.stderr


def test_no_wait_only_starts_it(work: Path) -> None:
    done = verify(work, "--no-wait")
    assert done.returncode == 0, done.stderr
    assert "run watch" not in gh_calls(work)
    assert "gh run watch 101" in done.stdout


def test_a_branch_missing_on_origin_is_refused(work: Path) -> None:
    done = verify(work, "--branch", "nowhere")
    assert done.returncode == 1
    assert "origin has no branch 'nowhere'" in done.stderr
    assert "workflow run" not in gh_calls(work)


def test_unpushed_commits_are_warned_about(work: Path) -> None:
    git(work, "commit", "-q", "--allow-empty", "-m", "local only")
    done = verify(work, "--no-wait")
    assert done.returncode == 0, done.stderr
    assert "local develop differs from origin/develop" in done.stdout
