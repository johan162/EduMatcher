#!/usr/bin/env bash
# miquiz control script, installed by install.sh next to miquiz.env and data/.
#
#   miquiz.sh status | start | stop | restart | logs [-f] | url
#   miquiz.sh admin | reset-password EMAIL
#   miquiz.sh import-bank QUESTIONS.json ANSWERS.json
#   miquiz.sh backup [--keep N] | restore BACKUP_DIR
#   miquiz.sh upgrade [--version X.Y.Z] | autostart | uninstall [--keep-data]
#
# It runs the image with Podman or Docker directly (no compose), with the
# same hardening as compose.yaml: read-only root, /tmp tmpfs, no
# capabilities, no-new-privileges. Docs: miquiz/docs/install.md.
set -euo pipefail

HERE=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
ENV_FILE=$HERE/miquiz.env
DATA=$HERE/data
EXPORTS=$HERE/backups
REPO=johan162/EduMatcher
RAW_BASE=https://raw.githubusercontent.com/$REPO
TAGS_API=https://api.github.com/repos/$REPO/git/matching-refs/tags/miquiz-v
VERSION_RE='^[0-9]+\.[0-9]+\.[0-9]+(-[0-9A-Za-z.]+)?$'
UID_IN_IMAGE=10001

say() { printf '%s\n' "$*"; }
ok() { printf '  \033[32m✓\033[0m %s\n' "$*"; }
warn() { printf '  \033[33m!\033[0m %s\n' "$*" >&2; }
die() {
	printf '\033[31merror:\033[0m %s\n' "$*" >&2
	exit 1
}

# Same as install.sh: the highest final miquiz-vX.Y.Z on stdin, as X.Y.Z.
pick_latest() {
	sed -n 's/^miquiz-v\([0-9][0-9]*\.[0-9][0-9]*\.[0-9][0-9]*\)$/\1/p' | sort -t. -k1,1n -k2,2n -k3,3n | tail -n 1
}

latest_version() {
	curl -fsSL "$TAGS_API" | sed -n 's/.*"ref": *"refs\/tags\/\(miquiz-v[^"]*\)".*/\1/p' | pick_latest
}

load_env() {
	[[ -f $ENV_FILE ]] || die "$ENV_FILE is missing; reinstall with install.sh"
	# shellcheck source=/dev/null
	source "$ENV_FILE"
	: "${MIQUIZ_TAG:?} ${MIQUIZ_PORT:?} ${MIQUIZ_ENGINE:?} ${MIQUIZ_IMAGE:?} ${MIQUIZ_NAME:?}"
	E=$MIQUIZ_ENGINE
	IMAGE=$MIQUIZ_IMAGE:$MIQUIZ_TAG
}

set_env() { # KEY VALUE: rewrite one setting in miquiz.env
	local tmp=$ENV_FILE.new
	sed "s|^$1=.*|$1=$2|" "$ENV_FILE" >"$tmp" && mv "$tmp" "$ENV_FILE"
}

exists() { "$E" container inspect "$MIQUIZ_NAME" >/dev/null 2>&1; }
running() { [[ $("$E" container inspect --format '{{.State.Running}}' "$MIQUIZ_NAME" 2>/dev/null) == true ]]; }
in_box() { "$E" exec -i "$MIQUIZ_NAME" "$@"; }

have_image() { "$E" image inspect "$1" >/dev/null 2>&1; }
ensure_image() { # an immutable version tag: pull only when missing
	have_image "$1" || "$E" pull "$1" >/dev/null || die "could not pull $1"
}

# A throwaway root container on the data directory, for what the host user
# cannot do on files owned by UID 10001 (or a subordinate UID under rootless
# Podman): set ownership, restore, remove.
as_root() { # IMAGE [RUN OPTIONS...] -- SHELL-COMMAND
	local image=$1 opts=()
	shift
	while [[ $1 != -- ]]; do
		opts+=("$1")
		shift
	done
	# ${opts[@]+...}: an empty array is an error under set -u in bash 3.2 (macOS).
	"$E" run --rm --user 0 --entrypoint sh -v "$DATA:/data:Z" ${opts[@]+"${opts[@]}"} "$image" -c "$2"
}

lan_ip() {
	local ip=""
	if command -v ip >/dev/null 2>&1; then
		ip=$(ip -4 route get 1.1.1.1 2>/dev/null | sed -n 's/.* src \([0-9.]*\).*/\1/p')
	elif command -v ipconfig >/dev/null 2>&1; then
		ip=$(ipconfig getifaddr en0 2>/dev/null || true)
	fi
	printf '%s' "${ip:-$(hostname)}"
}

wait_healthy() { # up to 60 s; the image's own health check, run inside
	local _
	for _ in $(seq 1 60); do
		running || return 1
		if in_box python -m miquiz.healthcheck >/dev/null 2>&1; then
			return 0
		fi
		sleep 1
	done
	return 1
}

# --- commands --------------------------------------------------------------------

cmd_prepare() {
	load_env
	mkdir -p "$DATA" "$EXPORTS"
	chmod 700 "$EXPORTS"
	ensure_image "$IMAGE"
	ok "image $IMAGE"
	# Give the bind mount to UID 10001 inside the container: the same effect
	# as `sudo chown` (rootful Docker) or `podman unshare chown` (rootless
	# Podman), and harmless on macOS, where the VM maps owners.
	as_root "$IMAGE" -- "chown $UID_IN_IMAGE:$UID_IN_IMAGE /data && chmod 700 /data"
	ok "data directory $DATA, owned by UID $UID_IN_IMAGE inside the container"
}

run_container() { # IMAGE
	local restart=unless-stopped
	[[ $E == podman ]] && restart=always # podman-restart.service restarts only "always"
	"$E" run -d --name "$MIQUIZ_NAME" \
		-p "$MIQUIZ_PORT:8700" \
		-v "$DATA:/data:Z" \
		--read-only --tmpfs /tmp \
		--cap-drop ALL --security-opt no-new-privileges \
		--restart "$restart" --stop-timeout 15 \
		--health-cmd "python -m miquiz.healthcheck" --health-interval 30s \
		--health-timeout 5s --health-start-period 10s --health-retries 3 \
		"$1" >/dev/null
}

cmd_start() {
	load_env
	if running; then
		ok "already running ($IMAGE)"
		return 0
	fi
	if exists; then
		"$E" start "$MIQUIZ_NAME" >/dev/null
	else
		ensure_image "$IMAGE"
		run_container "$IMAGE"
	fi
	local t0=$SECONDS
	if ! wait_healthy; then
		"$E" logs --tail 20 "$MIQUIZ_NAME" >&2 || true
		die "miquiz did not become healthy (log above)"
	fi
	ok "started $IMAGE; healthy after $((SECONDS - t0)) s"
}

cmd_stop() {
	load_env
	if running; then
		"$E" stop -t 15 "$MIQUIZ_NAME" >/dev/null
		ok "stopped"
	else
		ok "not running"
	fi
}

cmd_restart() {
	cmd_stop
	cmd_start
}

cmd_status() {
	load_env
	say "version   $MIQUIZ_TAG ($MIQUIZ_IMAGE, $E)"
	say "data      $DATA"
	if ! exists; then
		say "state     not created (miquiz.sh start)"
	elif ! running; then
		say "state     stopped (miquiz.sh start)"
	elif in_box python -m miquiz.healthcheck >/dev/null 2>&1; then
		say "state     running, healthy"
		say "address   http://$(lan_ip):$MIQUIZ_PORT"
	else
		say "state     running, not healthy (miquiz.sh logs)"
	fi
}

cmd_logs() {
	load_env
	"$E" logs "$@" "$MIQUIZ_NAME"
}

cmd_url() {
	load_env
	say "miquiz is running:  http://$(lan_ip):$MIQUIZ_PORT   (this machine: http://localhost:$MIQUIZ_PORT)"
}

need_running() { running || die "miquiz is not running (miquiz.sh start)"; }

cmd_admin() {
	load_env
	need_running
	local email="" name="" password_file=""
	while [[ $# -gt 0 ]]; do
		case $1 in
		--email) email=$2; shift 2 ;;
		--name) name=$2; shift 2 ;;
		--password-file) password_file=$2; shift 2 ;;
		*) die "admin: unknown option $1" ;;
		esac
	done
	# Under `curl | bash` stdin is the script, so questions go to the terminal.
	if [[ -z $email || -z $name || -z $password_file ]] && ! { : </dev/tty; } 2>/dev/null; then
		warn "no terminal to ask on; create the admin later with: $HERE/miquiz.sh admin"
		return 1
	fi
	say ""
	say "Create an admin account"
	[[ -n $email ]] || read -r -p "  E-mail: " email </dev/tty
	[[ -n $name ]] || read -r -p "  Name:   " name </dev/tty
	if [[ -n $password_file ]]; then
		in_box miquiz-admin create-admin --email "$email" --name "$name" --password-stdin <"$password_file"
	else
		"$E" exec -it "$MIQUIZ_NAME" miquiz-admin create-admin --email "$email" --name "$name" </dev/tty
	fi
}

cmd_reset_password() {
	load_env
	need_running
	[[ $# -eq 1 ]] || die "usage: miquiz.sh reset-password EMAIL"
	"$E" exec -it "$MIQUIZ_NAME" miquiz-admin reset-password "$1" </dev/tty
}

cmd_import_bank() {
	load_env
	need_running
	[[ $# -eq 2 ]] || die "usage: miquiz.sh import-bank QUESTIONS.json ANSWERS.json"
	local q=$1 a=$2
	[[ -f $q && -f $a ]] || die "both files must exist"
	# Streamed in as the server user, imported, and removed again, so the
	# plaintext answer key does not stay in the data directory.
	in_box sh -c 'cat > /data/imports/questions.json' <"$q"
	in_box sh -c 'cat > /data/imports/answers.json' <"$a"
	local status=0
	in_box miquiz-admin import-bank /data/imports/questions.json /data/imports/answers.json --activate || status=$?
	in_box rm -f /data/imports/questions.json /data/imports/answers.json
	return "$status"
}

cmd_backup() {
	load_env
	need_running
	local out name
	out=$(in_box miquiz-admin backup "$@")
	say "$out"
	name=$(sed -n 's|^backup   /data/backups/||p' <<<"$out")
	[[ -n $name ]] || die "the backup did not say where it went"
	# Copy it out so it is owned by you and can go to another disk.
	"$E" cp "$MIQUIZ_NAME:/data/backups/$name" "$EXPORTS/$name"
	chmod -R go-rwx "$EXPORTS/$name"
	ok "copied to $EXPORTS/$name"
	if [[ ${1:-} == --keep ]]; then # the same retention for the copies
		local old
		find "$EXPORTS" -mindepth 1 -maxdepth 1 -type d -name 'miquiz-*' | sort -r |
			tail -n +$(($2 + 1)) | while IFS= read -r old; do
			rm -rf "$old"
			say "removed  $old"
		done
	fi
}

cmd_restore() {
	load_env
	local yes=0
	if [[ ${1:-} == --yes ]]; then
		yes=1
		shift
	fi
	[[ $# -eq 1 ]] || die "usage: miquiz.sh restore [--yes] BACKUP_DIR (one made by miquiz.sh backup)"
	local from
	from=$(cd "$1" 2>/dev/null && pwd) || die "no such directory: $1"
	[[ -f $from/miquiz.db && -f $from/secret.key ]] || die "$from has no miquiz.db and secret.key"
	((yes)) || confirm "Replace the current database with the backup in $from?" || die "nothing changed"
	local was_running=0
	running && was_running=1
	cmd_stop
	local stamp
	stamp=$(date -u +%Y%m%dT%H%M%SZ)
	# The current database is kept beside it, and a -wal file is never left
	# next to the restored database (SQLite would apply it).
	as_root "$IMAGE" -v "$from:/restore:ro,Z" -- "
		set -e
		mkdir -p /data/pre-restore-$stamp
		for f in miquiz.db miquiz.db-wal miquiz.db-shm secret.key; do
			[ ! -e /data/\$f ] || mv /data/\$f /data/pre-restore-$stamp/
		done
		cp /restore/miquiz.db /restore/secret.key /data/
		chown -R $UID_IN_IMAGE:$UID_IN_IMAGE /data/miquiz.db /data/secret.key /data/pre-restore-$stamp
		chmod 600 /data/miquiz.db /data/secret.key"
	ok "restored; the previous database is in data/pre-restore-$stamp/"
	((was_running)) && cmd_start || true
}

cmd_upgrade() {
	load_env
	local target=""
	while [[ $# -gt 0 ]]; do
		case $1 in
		--version) target=${2#v}; shift 2 ;;
		*) die "upgrade: unknown option $1" ;;
		esac
	done
	if [[ -z $target ]]; then
		target=$(latest_version) || die "could not ask GitHub for the latest release"
		[[ -n $target ]] || die "no final release found"
	fi
	[[ $target =~ $VERSION_RE ]] || die "'$target' is not a version like 1.2.0"
	if [[ $target == "$MIQUIZ_TAG" ]]; then
		ok "already at $target"
		return 0
	fi
	local old=$MIQUIZ_TAG new_image=$MIQUIZ_IMAGE:$target
	say "Upgrading $old → $target"
	ensure_image "$new_image"
	ok "image $new_image"
	if running; then
		cmd_backup
	else
		warn "not running, so no backup was made first"
	fi
	# The control script of the new release (same commit as its image).
	local ref=${MIQUIZ_REF:-miquiz-v$target}
	if curl -fsSL "$RAW_BASE/$ref/miquiz/deploy/miquiz.sh" -o "$HERE/miquiz.sh.new" 2>/dev/null; then
		chmod 755 "$HERE/miquiz.sh.new"
	else
		rm -f "$HERE/miquiz.sh.new"
		warn "no miquiz.sh found for $ref; keeping this one"
	fi
	cmd_stop
	"$E" rm "$MIQUIZ_NAME" >/dev/null 2>&1 || true
	set_env MIQUIZ_TAG "$target"
	load_env
	run_container "$IMAGE"
	if wait_healthy; then
		[[ -f $HERE/miquiz.sh.new ]] && mv "$HERE/miquiz.sh.new" "$HERE/miquiz.sh"
		ok "upgraded to $target"
		return 0
	fi
	# A version that will not start (for example a newer database schema
	# against an old database) is rolled back; the data was not changed.
	"$E" logs --tail 20 "$MIQUIZ_NAME" >&2 || true
	"$E" rm -f "$MIQUIZ_NAME" >/dev/null 2>&1 || true
	rm -f "$HERE/miquiz.sh.new"
	set_env MIQUIZ_TAG "$old"
	load_env
	run_container "$IMAGE"
	wait_healthy || die "rollback to $old did not become healthy either (miquiz.sh logs)"
	die "$target did not start (log above); rolled back to $old"
}

cmd_autostart() {
	load_env
	if [[ $E == docker ]]; then
		ok "Docker restarts miquiz by itself (--restart unless-stopped) once the Docker service starts at boot"
		say "  if it does not: sudo systemctl enable docker"
		return 0
	fi
	command -v systemctl >/dev/null 2>&1 || die "autostart with Podman needs systemd"
	systemctl --user enable --now podman-restart.service
	ok "podman-restart.service enabled for $(id -un)"
	if command -v loginctl >/dev/null 2>&1 && [[ $(loginctl show-user "$(id -un)" -p Linger --value 2>/dev/null) != yes ]]; then
		loginctl enable-linger "$(id -un)"
		ok "lingering enabled, so it starts without anyone logging in"
	fi
}

confirm() { # QUESTION: true when answered yes on the terminal
	local answer
	{ : </dev/tty; } 2>/dev/null || return 1
	read -r -p "$1 [y/N] " answer </dev/tty
	[[ $answer == y || $answer == Y || $answer == yes ]]
}

cmd_uninstall() {
	load_env
	local keep=0 yes=0
	while [[ $# -gt 0 ]]; do
		case $1 in
		--keep-data) keep=1; shift ;;
		--yes) yes=1; shift ;;
		*) die "uninstall: unknown option $1" ;;
		esac
	done
	local what="the miquiz container"
	((keep)) || what="$what AND ALL DATA in $HERE (students, results, backups)"
	((yes)) || confirm "Remove $what?" || die "nothing removed"
	"$E" rm -f "$MIQUIZ_NAME" >/dev/null 2>&1 || true
	ok "container removed"
	if ((keep)); then
		ok "data kept in $DATA"
		return 0
	fi
	as_root "$IMAGE" -- 'rm -rf /data/* /data/.[!.]* 2>/dev/null; true' || true
	rm -rf "$HERE"
	ok "removed $HERE (the image $IMAGE is still cached: $E rmi $IMAGE)"
}

usage() {
	cat <<'EOF'
miquiz.sh COMMAND

  status                 version, state and address
  start | stop | restart
  logs [-f]              the server log
  url                    the addresses to open
  admin                  create an admin account (asks)
  reset-password EMAIL   set a temporary password for any account
  import-bank Q.json A.json
                         import and activate a question bank
  backup [--keep N]      back up while running; copied to ./backups/
  restore [--yes] DIR    restore a backup made by 'backup'
  upgrade [--version X.Y.Z]
                         back up, then move to the latest (or given) release;
                         rolls back if the new version does not start
  autostart              start miquiz when the machine boots
  uninstall [--keep-data] [--yes]
EOF
}

# Tests source this file with MIQUIZ_LIB=1 to call the functions alone.
[[ -n ${MIQUIZ_LIB:-} ]] && return 0

case ${1:-} in
prepare) shift; cmd_prepare "$@" ;;
start) shift; cmd_start "$@" ;;
stop) shift; cmd_stop "$@" ;;
restart) shift; cmd_restart "$@" ;;
status) shift; cmd_status "$@" ;;
logs) shift; cmd_logs "$@" ;;
url) shift; cmd_url "$@" ;;
admin) shift; cmd_admin "$@" ;;
reset-password) shift; cmd_reset_password "$@" ;;
import-bank) shift; cmd_import_bank "$@" ;;
backup) shift; cmd_backup "$@" ;;
restore) shift; cmd_restore "$@" ;;
upgrade) shift; cmd_upgrade "$@" ;;
autostart) shift; cmd_autostart "$@" ;;
uninstall) shift; cmd_uninstall "$@" ;;
"" | -h | --help | help) usage ;;
*) usage >&2; exit 2 ;;
esac
