#!/usr/bin/env bash
# Release script for miquiz: tag the version in miquiz/pyproject.toml as
# miquiz-v<version> and push the tag, which starts
# .github/workflows/publish-miquiz-image.yml (verify → amd64/arm64 build →
# manifest on GHCR). Mirrors ../../scripts/mkrelease.sh in shape, with the
# differences miquiz needs:
#
#   - The tag is miquiz-v<version>, never vX.Y.Z, and no GitHub release is
#     made: a release would run publish-to-pypi.yml and publish-images.yml
#     for EduMatcher (design §12.4).
#   - Nothing is merged into main. main is EduMatcher's release branch; the
#     tag goes on the current develop commit, which must be pushed.
#   - The version is taken as written in pyproject.toml ("0.2.0" or
#     "0.2.0-rc1"): the workflow compares the tag with that exact string.
#
# Usage: miquiz/scripts/mkrelease.sh [--dry-run] [--skip-checks] [--no-wait] [--help]
#
# Bump the version first (edit miquiz/pyproject.toml, commit, push), then:
#   miquiz/scripts/mkrelease.sh --dry-run
#   miquiz/scripts/mkrelease.sh

# check_condition takes shell code to eval, so it is single-quoted on purpose.
# shellcheck disable=SC2016
set -euo pipefail

GREEN='\033[0;32m'
RED='\033[0;31m'
YELLOW='\033[1;33m'
BLUE='\033[0;34m'
NC='\033[0m'

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
MIQUIZ_DIR="$(cd "$SCRIPT_DIR/.." && pwd)"
PROGRAMNAME_PRETTY="miquiz"
WORKFLOW="publish-miquiz-image.yml"
IMAGE="ghcr.io/johan162/miquiz"
INSTALL_URL="https://raw.githubusercontent.com/johan162/EduMatcher/HEAD/miquiz/deploy/install.sh"
VERSION_RE='^[0-9]+\.[0-9]+\.[0-9]+(-rc[1-9][0-9]*)?$'

# =====================================
# Output helpers
# =====================================
print_step_colored() { echo -e "${BLUE}==> ${1}${NC}"; }
print_sub_step() { echo -e "${BLUE}  ->${NC} ${1}"; }
print_success() { echo -e "${GREEN}✓${NC} ${1}"; }
print_success_colored() { echo -e "${GREEN}✓ ${1}${NC}"; }
print_error() { echo -e "${RED}✗${NC} ${1}" >&2; }
print_error_colored() { echo -e "${RED}❌ ${1}${NC}" >&2; }
print_warning_colored() { echo -e "${YELLOW}⚠ ${1}${NC}"; }

# =====================================
# Versions
# =====================================
# The version as written in pyproject.toml.
project_version() {
	sed -n 's/^version = "\([^"]*\)"$/\1/p' "$MIQUIZ_DIR/pyproject.toml" | head -n 1
}

# Sort key for X.Y.Z or X.Y.Z-rcN: a final release sorts after its
# release candidates (0.2.0-rc3 < 0.2.0 < 0.2.1).
version_key() {
	local v=$1 core rc=999999
	core=${v%%-rc*}
	[[ $v == *-rc* ]] && rc=${v##*-rc}
	IFS=. read -r major minor patch <<<"$core"
	printf '%06d%06d%06d%06d\n' "$major" "$minor" "$patch" "$rc"
}

# True when version $1 is higher than version $2.
version_gt() {
	[[ $(version_key "$1") > $(version_key "$2") ]]
}

# The highest miquiz-v* version among tag names on stdin; nothing if none.
highest_tag_version() {
	local tag v best=""
	while IFS= read -r tag; do
		v=${tag#miquiz-v}
		[[ $tag == miquiz-v* && $v =~ $VERSION_RE ]] || continue
		if [[ -z $best ]] || version_gt "$v" "$best"; then
			best=$v
		fi
	done
	printf '%s' "$best"
}

# =====================================
# Help
# =====================================
show_help() {
	cat <<EOF
🚀 ${PROGRAMNAME_PRETTY} Release Script

DESCRIPTION:
    Tags the version in miquiz/pyproject.toml as miquiz-v<version> on the
    current develop commit and pushes the tag. The tag starts the GitHub
    workflow ${WORKFLOW}, which runs the gates and the container smoke
    tests with Docker, builds amd64 and arm64 images and publishes them to
    ${IMAGE}. A final version (X.Y.Z) also moves X.Y and latest, so the
    one-command installer picks it up; a release candidate (X.Y.Z-rcN) gets
    only its own tag. Then it uploads the smoke-tested wheel and sdist to
    PyPI (a release candidate as a pre-release).

USAGE:
    $0 [options]

OPTIONS:
    --dry-run       Check everything and show what would be done; change nothing
    --skip-checks   Do not run 'make lint' and 'make test' locally (CI runs them anyway)
    --no-wait       Do not watch the publish workflow after pushing the tag
    --help, -h      Show this help message and exit

BEFORE RUNNING:
    1. Set the new version in miquiz/pyproject.toml, e.g. version = "0.2.0"
    2. Commit it on develop and push

QUALITY GATES:
    ✓ On develop, miquiz/ clean, and in step with origin/develop
    ✓ Version X.Y.Z or X.Y.Z-rcN, higher than every existing miquiz-v* tag
    ✓ The tag does not exist locally or on origin
    ✓ The installer files the release must carry (deploy/install.sh, deploy/miquiz.sh)
    ✓ make lint and make test (unless --skip-checks)

REQUIREMENTS:
    git, poetry (miquiz/.venv), make; gh (authenticated) to watch the workflow

For more information, see miquiz/docs/development.md (Releasing).
EOF
}

# =====================================
# Arguments
# =====================================
DRY_RUN=false
SKIP_CHECKS=false
WAIT=true

parse_args() {
	for arg in "$@"; do
		case $arg in
		--help | -h) show_help; exit 0 ;;
		--dry-run) DRY_RUN=true ;;
		--skip-checks) SKIP_CHECKS=true ;;
		--no-wait) WAIT=false ;;
		*)
			print_error_colored "Unknown option: $arg"
			echo "Usage: $0 [--dry-run] [--skip-checks] [--no-wait] [--help]"
			exit 1
			;;
		esac
	done
}

# Execute a command, or show it in dry-run mode.
run_command() {
	local cmd="$1" description="${2:-}"
	if [[ $DRY_RUN == true ]]; then
		echo -e "${YELLOW}[DRY-RUN]${NC} Would execute: ${cmd}"
	else
		print_sub_step "$description"
		echo "Executing: $cmd"
		if eval "$cmd"; then
			print_success "$description completed!"
		else
			print_error_colored "$description failed! Aborting."
			exit 1
		fi
	fi
}

# Check a condition. Unlike a plain skip, a dry run evaluates it too and
# reports the result, so a dry run tells you whether the release would go
# through; only a real run stops on a failed check.
FAILED_CHECKS=0
check_condition() {
	local condition="$1" message="$2"
	if eval "$condition"; then
		print_success "$message"
	elif [[ $DRY_RUN == true ]]; then
		print_error "$message  [would stop this run]"
		FAILED_CHECKS=$((FAILED_CHECKS + 1))
	else
		print_error_colored "$message: check failed. Aborting."
		exit 1
	fi
}

main() {
	parse_args "$@"
	cd "$MIQUIZ_DIR"

	VERSION=$(project_version)
	TAG="miquiz-v${VERSION}"
	FINAL=false
	[[ $VERSION =~ ^[0-9]+\.[0-9]+\.[0-9]+$ ]] && FINAL=true

	if [[ $DRY_RUN == true ]]; then
		print_warning_colored "🔍 DRY RUN MODE - nothing will be changed"
	fi
	echo "🚀 ${PROGRAMNAME_PRETTY} release ${TAG}"

	# =====================================
	# PHASE 1: PRE-RELEASE VALIDATION
	# =====================================
	print_step_colored ""
	print_step_colored "🔍 PHASE 1: PRE-RELEASE VALIDATION"
	print_step_colored ""

	check_condition '[[ $VERSION =~ $VERSION_RE ]]' \
		"Version '${VERSION}' in pyproject.toml is X.Y.Z or X.Y.Z-rcN"
	check_condition '[[ $(git symbolic-ref --short HEAD 2>/dev/null) == develop ]]' \
		"On branch develop"
	check_condition '[[ -z $(git status --porcelain -- . ../.github/workflows/publish-miquiz-image.yml) ]]' \
		"miquiz/ and its publish workflow have no uncommitted changes"
	if [[ $DRY_RUN == false ]]; then
		git fetch --quiet origin develop --tags
	fi
	check_condition '[[ $(git rev-parse HEAD) == $(git rev-parse "@{u}" 2>/dev/null) ]]' \
		"develop is in step with origin/develop (the tagged commit is on GitHub)"
	check_condition '! git rev-parse -q --verify "refs/tags/$TAG" >/dev/null' \
		"Tag ${TAG} does not exist locally"
	check_condition '[[ -z $(git ls-remote --tags origin "refs/tags/$TAG" 2>/dev/null) ]]' \
		"Tag ${TAG} does not exist on origin"

	LATEST=$(git tag -l 'miquiz-v*' | highest_tag_version)
	if [[ -n $LATEST ]]; then
		check_condition 'version_gt "$VERSION" "$LATEST"' \
			"${VERSION} is higher than the latest release tag (${LATEST})"
	fi
	check_condition '[[ -x deploy/install.sh && -x deploy/miquiz.sh ]]' \
		"The release carries the installer (deploy/install.sh, deploy/miquiz.sh)"

	# =====================================
	# PHASE 2: QUALITY GATES
	# =====================================
	print_step_colored ""
	print_step_colored "🧪 PHASE 2: QUALITY GATES"
	print_step_colored ""
	if [[ $SKIP_CHECKS == true ]]; then
		print_warning_colored "Skipped (--skip-checks); the publish workflow runs them before pushing an image"
	else
		run_command "make lint" "Formatting, lint and types"
		run_command "make test" "Test suite with coverage"
	fi

	if [[ $DRY_RUN == true && $FAILED_CHECKS -gt 0 ]]; then
		echo ""
		print_error_colored "${FAILED_CHECKS} check(s) would stop this release (see ✗ above)"
		exit 1
	fi

	# =====================================
	# PHASE 3: TAG AND PUSH
	# =====================================
	print_step_colored ""
	print_step_colored "🎯 PHASE 3: TAG AND PUSH"
	print_step_colored ""
	COMMIT=$(git rev-parse HEAD)
	run_command "git tag -a \"$TAG\" -m \"miquiz $VERSION

Release date: $(date +%Y-%m-%d)
Commit: ${COMMIT:0:12} (develop)
Image: ${IMAGE}:${VERSION}\"" "Creating annotated tag ${TAG}"
	run_command "git push origin \"refs/tags/$TAG\"" "Pushing ${TAG} (starts ${WORKFLOW})"

	# =====================================
	# PHASE 4: WAIT FOR THE PUBLISH WORKFLOW
	# =====================================
	print_step_colored ""
	print_step_colored "⌛ PHASE 4: WAIT FOR THE PUBLISH WORKFLOW"
	print_step_colored ""
	if [[ $DRY_RUN == true ]]; then
		echo -e "${YELLOW}[DRY-RUN]${NC} Would watch the ${WORKFLOW} run for ${TAG}"
	elif [[ $WAIT == false ]]; then
		print_warning_colored "Not waiting (--no-wait): gh run list --workflow ${WORKFLOW}"
	elif ! command -v gh >/dev/null 2>&1 || ! gh auth status >/dev/null 2>&1; then
		print_warning_colored "gh is missing or not signed in; follow the run on GitHub (Actions → Publish miquiz image to GHCR)"
	else
		# Match the run by the tag it was started for, not "the latest run".
		local run_id="" _
		for _ in $(seq 1 60); do
			run_id=$(gh run list --workflow "$WORKFLOW" --limit 20 --json databaseId,headBranch \
				--jq "[.[] | select(.headBranch == \"$TAG\")] | .[0].databaseId" 2>/dev/null || true)
			[[ -n $run_id && $run_id != null ]] && break
			printf "."
			sleep 5
		done
		echo ""
		if [[ -z $run_id || $run_id == null ]]; then
			print_error "No ${WORKFLOW} run appeared for ${TAG}. Check: gh run list --workflow ${WORKFLOW}"
			exit 1
		fi
		print_sub_step "Watching run ${run_id}"
		if gh run watch "$run_id" --exit-status; then
			print_success "${WORKFLOW} succeeded"
		else
			print_error "${WORKFLOW} failed. Logs: gh run view ${run_id} --log-failed"
			echo "Nothing was pushed if 'verify' failed. Fix it, then move the tag:"
			echo "  git tag -d ${TAG} && git push origin :refs/tags/${TAG}"
			echo "  (commit the fix, push develop, run this script again)"
			exit 1
		fi
	fi

	# =====================================
	# PHASE 5: SUMMARY
	# =====================================
	print_step_colored ""
	print_step_colored "✅ PHASE 5: SUMMARY"
	print_step_colored ""
	if [[ $DRY_RUN == true ]]; then
		print_success_colored "All checks pass: ${TAG} can be released. Run without --dry-run."
		exit 0
	fi
	print_success_colored "🎉 ${PROGRAMNAME_PRETTY} ${VERSION} released"
	echo ""
	echo "   Tag:     ${TAG} on develop @ ${COMMIT:0:12}"
	if [[ $FINAL == true ]]; then
		echo "   Image:   ${IMAGE}:${VERSION}, :${VERSION%.*} and :latest"
		echo "   Install: curl -fsSL ${INSTALL_URL} | bash     (reports 'latest release: ${VERSION}')"
		echo "   Upgrade: ~/.miquiz/miquiz.sh upgrade"
		echo "   PyPI:    uv tool install edumatcher-miquiz     (upgrade: uv tool upgrade edumatcher-miquiz)"
	else
		echo "   Image:   ${IMAGE}:${VERSION} (a release candidate: latest is not moved)"
		echo "   Install: curl -fsSL ${INSTALL_URL} | bash -s -- --version ${VERSION}"
		echo "   PyPI:    uv tool install edumatcher-miquiz==${VERSION}     (a pre-release)"
	fi
	echo ""
}

# Tests source this file with MKRELEASE_LIB=1 to call the functions alone.
if [[ -z ${MKRELEASE_LIB:-} ]]; then
	main "$@"
fi
