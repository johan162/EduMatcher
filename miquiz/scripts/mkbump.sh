#!/usr/bin/env bash
# Set a new miquiz version,the step before scripts/mkrelease.sh.
#
#   miquiz/scripts/mkbump.sh                    # print the current version
#   miquiz/scripts/mkbump.sh 0.2.3 --dry-run
#   miquiz/scripts/mkbump.sh 0.2.3
#
# Steps: poetry version X.Y.Z, check pyproject.toml, poetry install (so the
# installed version matches; a test compares the two), git add, git commit
# "chore(miquiz): version X.Y.Z", git push origin develop.
#
# It refuses, before changing anything, unless the version is strict
# semantic versioning (X.Y.Z, no leading zeros), strictly higher than both
# the version in pyproject.toml and every miquiz-v* tag, not tagged yet, and
# the working copy is on develop, clean in miquiz/, and not behind
# origin/develop. Shares its helpers with mkrelease.sh.

# check_condition takes shell code to eval, so it is single-quoted on purpose.
# shellcheck disable=SC2016
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# Version order, tag lookup, output, run_command and check_condition.
# shellcheck source-path=SCRIPTDIR source=mkrelease.sh
MKRELEASE_LIB=1 source "$SCRIPT_DIR/mkrelease.sh"

SEMVER_RE='^(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)$'
POETRY=${POETRY:-poetry} # tests replace it

show_bump_help() {
	cat <<EOF
🔖 miquiz Version Bump Script

USAGE:
    $0                      Print the current version and exit
    $0 X.Y.Z [--dry-run] [--help]

    Sets X.Y.Z in miquiz/pyproject.toml (poetry version), refreshes the
    installed package (poetry install), commits "chore(miquiz): version X.Y.Z"
    on develop and pushes it. Then release it with scripts/mkrelease.sh.

OPTIONS:
    --dry-run   Run every check and show the commands; change nothing
    --help, -h  Show this help message and exit

CHECKS:
    ✓ X.Y.Z is semantic versioning (no leading zeros, no suffix)
    ✓ Strictly higher than the version in pyproject.toml
    ✓ Strictly higher than every miquiz-v* tag, and not tagged yet
    ✓ On develop, miquiz/ clean, not behind origin/develop
EOF
}

bump_main() {
	if [[ $# -eq 0 ]]; then
		project_version
		exit 0
	fi
	local new=""
	for arg in "$@"; do
		case $arg in
		--help | -h) show_bump_help; exit 0 ;;
		--dry-run) DRY_RUN=true ;;
		-*)
			print_error_colored "Unknown option: $arg"
			echo "Usage: $0 X.Y.Z [--dry-run] [--help]"
			exit 1
			;;
		*)
			if [[ -n $new ]]; then
				print_error_colored "Give one version, not '$new' and '$arg'"
				exit 1
			fi
			new=$arg
			;;
		esac
	done
	if [[ -z $new ]]; then
		print_error_colored "Give the new version: $0 X.Y.Z [--dry-run]"
		exit 1
	fi
	new=${new#v}
	cd "$MIQUIZ_DIR"

	local current latest tag="miquiz-v$new"
	current=$(project_version)
	[[ $DRY_RUN == true ]] && print_warning_colored "🔍 DRY RUN MODE - nothing will be changed"
	echo "🔖 miquiz version ${current} → ${new}"

	print_step_colored ""
	print_step_colored "🔍 PHASE 1: CHECKS"
	print_step_colored ""
	check_condition '[[ $new =~ $SEMVER_RE ]]' \
		"'${new}' is semantic versioning X.Y.Z (no leading zeros, no suffix)"
	if [[ $new =~ $SEMVER_RE && $current =~ $VERSION_RE ]]; then
		check_condition 'version_gt "$new" "$current"' \
			"${new} is higher than the version in pyproject.toml (${current})"
	fi
	if [[ $DRY_RUN == false ]]; then
		git fetch --quiet origin develop --tags ||
			{ print_error_colored "git fetch failed; check the network and the remote"; exit 1; }
	fi
	latest=$(git tag -l 'miquiz-v*' | highest_tag_version)
	if [[ -n $latest && $new =~ $SEMVER_RE ]]; then
		check_condition 'version_gt "$new" "$latest"' \
			"${new} is higher than the latest release tag (${latest})"
	fi
	check_condition '! git rev-parse -q --verify "refs/tags/$tag" >/dev/null' \
		"Tag ${tag} does not exist yet"
	check_condition '[[ $(git symbolic-ref --short HEAD 2>/dev/null) == develop ]]' \
		"On branch develop"
	check_condition '[[ -z $(git status --porcelain -- .) ]]' \
		"miquiz/ has no uncommitted changes (the commit holds only the version)"
	check_condition 'git merge-base --is-ancestor "@{u}" HEAD 2>/dev/null' \
		"develop is not behind origin/develop (the push will be accepted)"
	check_condition 'command -v "$POETRY" >/dev/null' "poetry is available"

	if [[ $DRY_RUN == true && $FAILED_CHECKS -gt 0 ]]; then
		echo ""
		print_error_colored "${FAILED_CHECKS} check(s) would stop this bump (see ✗ above)"
		exit 1
	fi
	local ahead
	ahead=$(git rev-list --count "@{u}..HEAD" 2>/dev/null || echo 0)
	if ((ahead > 0)); then
		print_warning_colored "${ahead} local commit(s) not on origin yet will be pushed with the version"
	fi

	print_step_colored ""
	print_step_colored "✏️  PHASE 2: SET THE VERSION"
	print_step_colored ""
	run_command "$POETRY version $new" "Setting version ${new} in pyproject.toml"
	if [[ $DRY_RUN == false ]]; then
		if [[ $(project_version) != "$new" ]]; then
			git checkout -- pyproject.toml
			print_error_colored "pyproject.toml does not say ${new} after 'poetry version'; restored it"
			exit 1
		fi
		print_success "pyproject.toml: version = \"${new}\""
		if ! $POETRY install >/dev/null; then
			git checkout -- pyproject.toml
			print_error_colored "poetry install failed; pyproject.toml restored, nothing committed"
			exit 1
		fi
		print_success "Installed package refreshed (poetry install)"
	else
		echo -e "${YELLOW}[DRY-RUN]${NC} Would check pyproject.toml, then execute: $POETRY install"
	fi

	print_step_colored ""
	print_step_colored "📦 PHASE 3: COMMIT AND PUSH"
	print_step_colored ""
	# pyproject.toml always; poetry.lock only if poetry changed it.
	local files="pyproject.toml"
	if [[ $DRY_RUN == false && -n $(git status --porcelain -- poetry.lock) ]]; then
		files="$files poetry.lock"
	fi
	run_command "git add $files" "Staging ${files}"
	run_command "git commit -m \"chore(miquiz): version $new\"" "Committing the version"
	if [[ $DRY_RUN == false ]]; then
		if ! git push origin develop; then
			print_error_colored "git push failed. The version is committed locally; push it with:"
			echo "  git push origin develop"
			exit 1
		fi
		print_success "Pushed to origin/develop"
	else
		echo -e "${YELLOW}[DRY-RUN]${NC} Would execute: git push origin develop"
	fi

	echo ""
	if [[ $DRY_RUN == true ]]; then
		print_success_colored "All checks pass: run without --dry-run to set ${new}."
	else
		print_success_colored "🔖 miquiz ${new} committed and pushed ($(git rev-parse --short HEAD))"
		echo ""
		echo "   Next: scripts/mkrelease.sh --dry-run && scripts/mkrelease.sh"
	fi
}

if [[ -z ${MKBUMP_LIB:-} ]]; then
	bump_main "$@"
fi
