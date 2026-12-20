#!/usr/bin/env bash
# Install and start miquiz, the Market Infrastructure Quiz, from its
# published container image.
#
#   curl -fsSL https://raw.githubusercontent.com/johan162/EduMatcher/HEAD/miquiz/deploy/install.sh | bash
#
# With options (note the '-s --' so bash passes them on to the script):
#
#   curl -fsSL .../install.sh | bash -s -- --port 80 --dir /srv/miquiz
#
# Needs Podman or Docker and nothing else: no compose, no Python, no
# checkout. Everything lands in one directory (default ~/.miquiz):
#
#   miquiz.sh    the control script (start, stop, backup, upgrade, ...)
#   miquiz.env   the pinned version, port and container runtime
#   data/        the server's data directory (/data in the container)
#   backups/     backups copied out of the container, readable by you
#
# The latest final release is looked up at install time and then pinned,
# so restarts never change the app in the middle of a course. Moving to a
# newer release is `miquiz.sh upgrade`. Docs: miquiz/docs/install.md.
#
# For testing this installer before a release carries it:
#   MIQUIZ_REF=develop          fetch miquiz.sh from this branch, not the tag
#   MIQUIZ_SCRIPTS_FROM=DIR     copy miquiz.sh from a local directory
#   MIQUIZ_IMAGE=localhost/miquiz   use another image repository
#   MIQUIZ_NAME=NAME            another container name
set -euo pipefail

REPO=johan162/EduMatcher
RAW_BASE=https://raw.githubusercontent.com/$REPO
TAGS_API=https://api.github.com/repos/$REPO/git/matching-refs/tags/miquiz-v
VERSION_RE='^[0-9]+\.[0-9]+\.[0-9]+(-[0-9A-Za-z.]+)?$'

say() { printf '%s\n' "$*"; }
ok() { printf '  \033[32m✓\033[0m %s\n' "$*"; }
warn() { printf '  \033[33m!\033[0m %s\n' "$*" >&2; }
die() {
	printf '\033[31merror:\033[0m %s\n' "$*" >&2
	exit 1
}

# The highest final miquiz-vX.Y.Z among tag names on stdin (one per line),
# as X.Y.Z; nothing for no final release. Pre-releases (-rc1) never count.
pick_latest() {
	sed -n 's/^miquiz-v\([0-9][0-9]*\.[0-9][0-9]*\.[0-9][0-9]*\)$/\1/p' | sort -t. -k1,1n -k2,2n -k3,3n | tail -n 1
}

# The latest final release, asked from GitHub (no token needed).
latest_version() {
	curl -fsSL "$TAGS_API" | sed -n 's/.*"ref": *"refs\/tags\/\(miquiz-v[^"]*\)".*/\1/p' | pick_latest
}

usage() {
	cat <<'EOF'
Install and start miquiz from its container image.

Options:
  --version X.Y.Z     release to install (default: the latest final release)
  --port N            host port (default 8700)
  --dir PATH          install location (default ~/.miquiz)
  --engine NAME       podman or docker (default: podman if present, else docker)
  --admin-email ADDR  the first admin's e-mail (else asked)
  --admin-name NAME   the first admin's name (else asked)
  --admin-password-file FILE
                      read the first admin's password from FILE (for scripts;
                      otherwise it is asked for twice, without echo)
  --no-admin          do not create the first admin now
  --no-start          download and prepare only; start nothing
  --help              this text
EOF
}

main() {
	local version="" port=8700 dir="$HOME/.miquiz" engine="" email="" name=""
	local password_file="" admin=1 start=1
	while [[ $# -gt 0 ]]; do
		case $1 in
		--version) version=${2:?--version needs a value}; shift 2 ;;
		--port) port=${2:?--port needs a value}; shift 2 ;;
		--dir) dir=${2:?--dir needs a value}; shift 2 ;;
		--engine) engine=${2:?--engine needs a value}; shift 2 ;;
		--admin-email) email=${2:?--admin-email needs a value}; shift 2 ;;
		--admin-name) name=${2:?--admin-name needs a value}; shift 2 ;;
		--admin-password-file) password_file=${2:?--admin-password-file needs a value}; shift 2 ;;
		--no-admin) admin=0; shift ;;
		--no-start) start=0; admin=0; shift ;;
		-h | --help) usage; exit 0 ;;
		*) usage >&2; printf '\nunknown option: %s\n' "$1" >&2; exit 2 ;;
		esac
	done
	if ! [[ $port =~ ^[0-9]+$ ]] || ((port < 1 || port > 65535)); then
		die "--port must be 1-65535, not '$port'"
	fi

	say "miquiz installer"

	if [[ -z $engine ]]; then
		if command -v podman >/dev/null 2>&1; then
			engine=podman
		elif command -v docker >/dev/null 2>&1; then
			engine=docker
		else
			die "neither podman nor docker was found; install one of them first"
		fi
	fi
	[[ $engine == podman || $engine == docker ]] || die "--engine must be podman or docker"
	command -v "$engine" >/dev/null 2>&1 || die "$engine was not found"
	"$engine" info >/dev/null 2>&1 || die "$engine is installed but not working (is the service or machine running?)"
	ok "$engine $("$engine" version --format '{{.Client.Version}}' 2>/dev/null || echo '') found"

	if [[ -z $version ]]; then
		version=$(latest_version) || die "could not ask GitHub for the latest release; pass --version X.Y.Z"
		[[ -n $version ]] || die "no final miquiz release yet; pass --version (e.g. --version 0.1.0-rc1)"
		ok "latest release: $version"
	else
		version=${version#v}
		ok "release: $version"
	fi
	[[ $version =~ $VERSION_RE ]] || die "'$version' is not a version like 1.2.0"

	if [[ -e $dir/miquiz.env ]]; then
		die "$dir already holds an installation; use $dir/miquiz.sh (upgrade, start, ...) or pick another --dir"
	fi
	mkdir -p "$dir"
	dir=$(cd "$dir" && pwd)

	# The control script comes from the same tag as the image, so the two
	# always match.
	local ref=${MIQUIZ_REF:-miquiz-v$version}
	if [[ -n ${MIQUIZ_SCRIPTS_FROM:-} ]]; then
		cp "$MIQUIZ_SCRIPTS_FROM/miquiz.sh" "$dir/miquiz.sh"
		warn "miquiz.sh copied from $MIQUIZ_SCRIPTS_FROM (testing)"
	else
		[[ $ref == "miquiz-v$version" ]] || warn "fetching miquiz.sh from '$ref', not from the release tag"
		curl -fsSL "$RAW_BASE/$ref/miquiz/deploy/miquiz.sh" -o "$dir/miquiz.sh.new" ||
			die "could not download miquiz.sh for $ref"
		mv "$dir/miquiz.sh.new" "$dir/miquiz.sh"
	fi
	chmod 755 "$dir/miquiz.sh"

	cat >"$dir/miquiz.env" <<EOF
# miquiz installation settings, read by miquiz.sh. Change the version only
# with 'miquiz.sh upgrade', which backs up first and rolls back on failure.
MIQUIZ_TAG=$version
MIQUIZ_PORT=$port
MIQUIZ_ENGINE=$engine
MIQUIZ_IMAGE=${MIQUIZ_IMAGE:-ghcr.io/johan162/miquiz}
MIQUIZ_NAME=${MIQUIZ_NAME:-miquiz}
EOF
	ok "installed into $dir"

	"$dir/miquiz.sh" prepare
	if ((start)); then
		"$dir/miquiz.sh" start
	else
		say ""
		say "Prepared. Start it with: $dir/miquiz.sh start"
		return 0
	fi

	if ((admin)); then
		local args=()
		[[ -n $email ]] && args+=(--email "$email")
		[[ -n $name ]] && args+=(--name "$name")
		[[ -n $password_file ]] && args+=(--password-file "$password_file")
		"$dir/miquiz.sh" admin ${args[@]+"${args[@]}"} ||
			warn "no admin was created; run '$dir/miquiz.sh admin' to create one"
	fi

	say ""
	"$dir/miquiz.sh" url
	say "Manage it with:     $dir/miquiz.sh   (status, logs, backup, upgrade, ...)"
}

# Tests source this file with MIQUIZ_LIB=1 to call the functions alone.
if [[ -z ${MIQUIZ_LIB:-} ]]; then
	main "$@"
fi
