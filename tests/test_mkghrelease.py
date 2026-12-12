"""Exercise image publication without creating releases or dispatching workflows."""

import os
from pathlib import Path
import subprocess

import pytest

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "mkghrelease.sh"


def _run_images(
    tmp_path: Path,
    *,
    success_at: int = -1,
    answer: str = "",
    dispatch_failure: bool = False,
    timeout: bool = False,
    skip: bool = False,
    dry_run: bool = False,
) -> subprocess.CompletedProcess[str]:
    gh = tmp_path / "gh"
    gh.write_text(
        r"""#!/bin/bash
set -eu
printf '%s\n' "$*" >> commands.log
attempt=$(cat attempt.txt 2>/dev/null || echo 0)
case "$1 $2" in
    "workflow run")
        [[ "$*" == *"--ref v0.90.2 -f tag=v0.90.2"* ]] || exit 2
        attempt=$((attempt + 1))
        echo "$attempt" > attempt.txt
        if [[ "$TEST_DISPATCH_FAILURE" == true && "$attempt" == 1 ]]; then
            echo "dispatch unavailable" >&2
            exit 1
        fi
        ;;
    "run list")
        [[ "$*" == *"--branch v0.90.2"* ]] || exit 2
        if [[ "$*" == *"map(.databaseId)"* ]]; then
            echo '[999]'
        else
            if (( attempt > 0 )); then
                [[ "$*" == *"[999] | index("* ]] || exit 2
                [[ "$*" == *"--event workflow_dispatch"* ]] || exit 2
            else
                [[ "$*" == *"--event release"* ]] || exit 2
            fi
            echo "$((100 + attempt))"
        fi
        ;;
    "run view")
        [[ "$3" == "$((100 + attempt))" ]] || exit 2
        if [[ "$attempt" == "$TEST_SUCCESS_AT" ]]; then
            echo "completed success"
        else
            echo "completed failure"
        fi
        ;;
    *) exit 2 ;;
esac
""",
        encoding="utf-8",
    )
    gh.chmod(0o755)
    source = SCRIPT.read_text(encoding="utf-8")
    phase = 'IMAGE_WORKFLOW="' + source.split('IMAGE_WORKFLOW="', 1)[1]
    phase = phase.split("# =====================================", 1)[0]
    script = (
        "set -e\n"
        'print_error() { echo "$*" >&2; }\n'
        'print_warning() { echo "$*"; }\n'
        'print_info() { echo "$*"; }\n'
        'print_sub_step() { echo "$*"; }\n'
        'print_success() { echo "$*"; }\n'
        "sleep() { :; }\n"
        "LATEST_TAG=v0.90.2\nVERSION_NUMBER=0.90.2\n"
        "GITHUB_USER=test\nPROGRAMNAME=EduMatcher\n"
        f"IMAGE_WAIT_MINUTES={0 if timeout else 1}\n"
        f"SKIP_IMAGES={'true' if skip else 'false'}\n"
        f"DRY_RUN={'true' if dry_run else 'false'}\n"
        + phase
        + '\necho "WEBSITE_PHASE incomplete=$IMAGE_PHASE_INCOMPLETE"\n'
    )
    return subprocess.run(
        ["/bin/bash", "-c", script],
        cwd=tmp_path,
        env={
            **os.environ,
            "PATH": f"{tmp_path}{os.pathsep}{os.environ['PATH']}",
            "TEST_SUCCESS_AT": str(success_at),
            "TEST_DISPATCH_FAILURE": str(dispatch_failure).lower(),
        },
        input=answer,
        text=True,
        capture_output=True,
        timeout=10,
    )


@pytest.mark.parametrize("success_at", [0, 1, 2])
def test_images_stop_retrying_after_success(tmp_path: Path, success_at: int) -> None:
    result = _run_images(tmp_path, success_at=success_at)
    assert result.returncode == 0, result.stdout + result.stderr
    commands = (tmp_path / "commands.log").read_text()
    assert commands.count("workflow run ") == success_at
    assert "Container images published for v0.90.2" in result.stdout
    assert "WEBSITE_PHASE incomplete=false" in result.stdout


@pytest.mark.parametrize(
    ("answer", "continues"), [("yes\n", True), ("n\n", False), ("", False)]
)
def test_exhausted_retries_require_confirmation(
    tmp_path: Path, answer: str, continues: bool
) -> None:
    result = _run_images(tmp_path, answer=answer)
    commands = (tmp_path / "commands.log").read_text()
    assert commands.count("workflow run ") == 2
    assert (result.returncode == 0) is continues
    assert ("WEBSITE_PHASE incomplete=true" in result.stdout) is continues
    assert "gh workflow run publish-images.yml -f tag=v0.90.2" in result.stdout
    assert "Container images published" not in result.stdout


def test_dispatch_failure_uses_remaining_retry(tmp_path: Path) -> None:
    result = _run_images(tmp_path, success_at=2, dispatch_failure=True)
    assert result.returncode == 0, result.stdout + result.stderr
    assert "dispatch unavailable" in result.stderr
    assert "WEBSITE_PHASE incomplete=false" in result.stdout
    assert (tmp_path / "commands.log").read_text().count("workflow run ") == 2


def test_timeout_does_not_start_overlapping_build(tmp_path: Path) -> None:
    result = _run_images(tmp_path, timeout=True, answer="y\n")
    assert result.returncode == 0, result.stdout + result.stderr
    assert "not starting an overlapping build" in result.stderr
    assert "workflow run " not in (tmp_path / "commands.log").read_text()
    assert "WEBSITE_PHASE incomplete=true" in result.stdout


@pytest.mark.parametrize("skip", [False, True])
def test_dry_run_and_skip_do_not_dispatch(tmp_path: Path, skip: bool) -> None:
    result = _run_images(tmp_path, skip=skip, dry_run=not skip)
    assert result.returncode == 0, result.stdout + result.stderr
    assert not (tmp_path / "commands.log").exists()
