#!/usr/bin/env bash
# Run the publish workflow in verify-only mode on a branch (no tag): the
# gates plus the Docker container and installer smoke tests, publishing
# nothing. Then watch the run and exit with its result.
#
#   scripts/ci-verify.sh [--branch NAME] [--no-wait]
#
# The run tests the branch as it is on GitHub, so push first. Needs gh,
# signed in (gh auth login).
set -euo pipefail

WORKFLOW="publish-miquiz-image.yml"
branch=$(git symbolic-ref --short HEAD 2>/dev/null || echo develop)
wait=true

while (($#)); do
	case $1 in
	--branch) branch=${2:?--branch needs a name}; shift 2 ;;
	--no-wait) wait=false; shift ;;
	--help | -h) sed -n '2,9p' "$0" | sed 's/^# \{0,1\}//'; exit 0 ;;
	*) echo "Unknown option: $1 (see --help)" >&2; exit 1 ;;
	esac
done

if ! command -v gh >/dev/null 2>&1 || ! gh auth status >/dev/null 2>&1; then
	echo "✗ gh is missing or not signed in (gh auth login)" >&2
	exit 1
fi

# Warn when GitHub has something other than the local commit.
git fetch --quiet origin "$branch" 2>/dev/null || true
local_sha=$(git rev-parse -q --verify "$branch" 2>/dev/null || echo "")
remote_sha=$(git rev-parse -q --verify "origin/$branch" 2>/dev/null || echo "")
if [[ -z $remote_sha ]]; then
	echo "✗ origin has no branch '$branch'; push it first" >&2
	exit 1
elif [[ -n $local_sha && $local_sha != "$remote_sha" ]]; then
	echo "⚠ local $branch differs from origin/$branch; the run tests origin/$branch (${remote_sha:0:9})"
fi

last_run() {
	gh run list --workflow "$WORKFLOW" --branch "$branch" --event workflow_dispatch \
		--limit 1 --json databaseId --jq '.[0].databaseId // 0'
}

before=$(last_run)
gh workflow run "$WORKFLOW" --ref "$branch"
echo "✓ Started a verify-only run of $WORKFLOW on $branch (publishes nothing)"

# gh workflow run does not print the run id; wait for the new run to appear.
run_id=$before
for _ in $(seq 30); do
	run_id=$(last_run)
	[[ $run_id != "$before" ]] && break
	sleep 2
done
if [[ $run_id == "$before" ]]; then
	echo "✗ The run did not appear; check: gh run list --workflow $WORKFLOW" >&2
	exit 1
fi
echo "  $(gh run view "$run_id" --json url --jq .url)"

if [[ $wait == false ]]; then
	echo "  Follow it with: gh run watch $run_id --exit-status"
	exit 0
fi
if gh run watch "$run_id" --exit-status; then
	echo "✓ Verify passed on $branch"
else
	echo "✗ Verify failed. Logs: gh run view $run_id --log-failed" >&2
	exit 1
fi
