#!/usr/bin/env bash
# Container smoke test (design §14, workplan MQ15).
#
# Runs a built image the way compose.yaml does (read-only root, /tmp tmpfs,
# no capabilities, no-new-privileges) against an empty bind-mounted data
# directory, then checks: first-start init, health, create-admin, sign-in
# over HTTP, bank import, persistence across a restart, backup, file
# ownership and modes, a clean stop with the WAL checkpointed, no writes
# outside /data and /tmp, and no answers.json anywhere in the image.
#
#   ENGINE=podman|docker IMAGE=localhost/miquiz:dev scripts/container-smoke.sh
#
# Run from miquiz/ (make container-test). The data directory is created
# under ./.smoke, because Podman on macOS can only bind-mount from /Users.
set -euo pipefail

ENGINE=${ENGINE:-podman}
IMAGE=${IMAGE:-localhost/miquiz:dev}
PORT=${PORT:-18700}
NAME=miquiz-smoke-$$
BASE=http://127.0.0.1:$PORT
WORK=$(mkdir -p .smoke && mktemp -d "$PWD/.smoke/run.XXXXXX")
DATA=$WORK/data
JAR=$WORK/cookies
PASSWORD="smoke test admin password"
mkdir "$DATA"

step() { printf '\n== %s\n' "$*"; }
fail() { printf 'FAIL: %s\n' "$*" >&2; exit 1; }
ok() { printf '   ok: %s\n' "$*"; }
# No proxy for the container on localhost.
http() { curl --noproxy '*' -sS -b "$JAR" -c "$JAR" "$@"; }
in_box() { "$ENGINE" exec -i "$NAME" "$@"; }
# Capture first: `logs | grep -q` would fail under pipefail when grep exits
# at the first match and the runtime gets SIGPIPE.
logs() { "$ENGINE" logs "$NAME" 2>&1; }

cleanup() {
	local code=$?
	if [[ $code -ne 0 ]]; then
		echo "--- container log ---" >&2
		"$ENGINE" logs "$NAME" >&2 2>&1 || true
	fi
	"$ENGINE" rm -f "$NAME" >/dev/null 2>&1 || true
	# The files belong to UID 10001 inside; remove them from inside too.
	"$ENGINE" run --rm --user 0 -v "$DATA:/data:Z" --entrypoint sh "$IMAGE" \
		-c 'rm -rf /data/* /data/.[!.]* 2>/dev/null; true' >/dev/null 2>&1 || true
	rm -rf "$WORK"
	rmdir .smoke 2>/dev/null || true
	[[ $code -eq 0 ]] && printf '\nPASS: container smoke test (%s, %s)\n' "$ENGINE" "$IMAGE"
	exit "$code"
}
trap cleanup EXIT

# The same check as compose.yaml, declared on the run like compose does: a
# Podman machine does not always run an image's own HEALTHCHECK. A short
# interval keeps the test quick; the command is what is being tested.
HEALTH_CMD="python -m miquiz.healthcheck"

start() {
	"$ENGINE" run -d --name "$NAME" \
		-p "127.0.0.1:$PORT:8700" \
		--health-cmd "$HEALTH_CMD" --health-interval 2s --health-timeout 5s \
		--health-retries 3 --health-start-period 10s \
		-v "$DATA:/data:Z" \
		--read-only --tmpfs /tmp \
		--cap-drop ALL --security-opt no-new-privileges \
		--stop-timeout 15 \
		"$IMAGE" >/dev/null
}

wait_healthy() {
	local status=""
	for _ in $(seq 1 60); do
		status=$("$ENGINE" inspect --format '{{.State.Health.Status}}' "$NAME" 2>/dev/null || true)
		[[ $status == healthy ]] && return 0
		[[ $("$ENGINE" inspect --format '{{.State.Running}}' "$NAME" 2>/dev/null) == true ]] ||
			fail "the container stopped (see its log below)"
		sleep 1
	done
	fail "not healthy after 60 s (status: ${status:-none})"
}

sign_in() {
	local token location
	token=$(http "$BASE/login" | sed -n 's/.*name="csrf_token" value="\([^"]*\)".*/\1/p' | head -1)
	[[ -n $token ]] || fail "no CSRF token on the login page"
	location=$(http -o /dev/null -w '%{http_code} %{redirect_url}' -H "Origin: $BASE" \
		--data-urlencode "csrf_token=$token" --data-urlencode "email=smoke@example.com" \
		--data-urlencode "password=$PASSWORD" "$BASE/login")
	[[ $location == "303 $BASE/" ]] || fail "sign-in answered '$location'"
}

owner_mode() { in_box stat -c '%u:%g %a' "$1"; }

# ----------------------------------------------------------------------------------
step "compose files parse"
if "$ENGINE" compose version >/dev/null 2>&1; then
	"$ENGINE" compose -f compose.yaml -f compose.build.yaml config >/dev/null 2>&1 ||
		fail "compose config rejected the files"
	ok "compose.yaml + compose.build.yaml"
else
	echo "   skipped: no compose provider for $ENGINE"
fi

step "prepare the bind mount for UID 10001 (docs/install.md ownership table)"
# The same effect as `sudo chown` (rootful Docker) or `podman unshare chown`
# (rootless Podman), done from inside so it works for every runtime. On
# macOS the VM maps ownership anyway. Without it, a Linux run stops at the
# startup check: /data is not writable by UID 10001.
"$ENGINE" run --rm --user 0 -v "$DATA:/data:Z" --entrypoint chown "$IMAGE" 10001:10001 /data
ok "data directory owned by 10001 inside the container"

step "first start on an empty bind mount ($ENGINE)"
start
wait_healthy
ok "healthy"
grep -q "miquiz-srv: initialised /data" <<<"$(logs)" || fail "no first-start init in the log"
ok "initialised /data on first start"
for f in miquiz.db secret.key; do
	[[ $(owner_mode "/data/$f") == "10001:10001 600" ]] || fail "/data/$f is $(owner_mode "/data/$f")"
done
[[ $(owner_mode /data/backups) == "10001:10001 700" ]] || fail "backups/ is $(owner_mode /data/backups)"
ok "files owned by 10001, modes 0600/0700"

step "create-admin with --password-stdin, then sign in over HTTP"
printf '%s\n' "$PASSWORD" | in_box miquiz-admin create-admin \
	--email smoke@example.com --name "Smoke Test" --password-stdin | grep -q "created admin" ||
	fail "create-admin"
sign_in
[[ $(http -o /dev/null -w '%{http_code}' "$BASE/admin") == 200 ]] || fail "/admin after sign-in"
headers=$(http -o /dev/null -D - "$BASE/admin")
grep -qi "^content-security-policy: default-src 'self'" <<<"$headers" || fail "no CSP header"
grep -qi "^cache-control: no-store" <<<"$headers" || fail "no Cache-Control: no-store"
ok "signed in; security headers present"

step "the page shell and static files come out of the wheel"
login_page=$(http "$BASE/login")
grep -q "class=\"menu display-menu" <<<"$login_page" || fail "no Display menu on the login page"
for asset in css/theme.css css/print.css js/app.js js/htmx.min.js favicon.svg; do
	code=$(http -o /dev/null -w "%{http_code}" "$BASE/static/$asset")
	[[ $code == 200 ]] || fail "/static/$asset answered $code"
done
[[ $(http -o /dev/null -w "%{http_code}" "$BASE/nowhere") == 404 ]] || fail "404 page"
grep -q "Page not found" <<<"$(http "$BASE/nowhere")" || fail "404 is not the HTML error page"
ok "templates, styles, scripts and htmx are served; errors are HTML pages"

step "import the synthetic bank through imports/"
for f in questions.json answers.json; do
	in_box sh -c "cat > /data/imports/$f" <"tests/fixtures/bank/$f"
done
out=$(in_box miquiz-admin import-bank /data/imports/questions.json /data/imports/answers.json --activate)
if ! grep -q "^imported  bank version 1" <<<"$out" || ! grep -q "^activated bank version 1" <<<"$out"; then
	fail "import-bank said: $out"
fi
in_box rm /data/imports/questions.json /data/imports/answers.json
ok "bank version 1 imported and active; drop files removed"

step "restart: data, bank and session persist"
"$ENGINE" restart "$NAME" >/dev/null
wait_healthy
[[ $(http -o /dev/null -w '%{http_code}' "$BASE/admin") == 200 ]] || fail "session lost on restart"
[[ $(grep -c "miquiz-srv: initialised" <<<"$(logs)") == 1 ]] || fail "re-initialised on restart"
for f in questions.json answers.json; do
	in_box sh -c "cat > /data/imports/$f" <"tests/fixtures/bank/$f"
done
out=$(in_box miquiz-admin import-bank /data/imports/questions.json /data/imports/answers.json)
grep -q "^present   bank version 1" <<<"$out" || fail "bank not persisted: $out"
in_box rm /data/imports/questions.json /data/imports/answers.json
ok "same session and bank after restart, no second init"

step "backup while running"
out=$(in_box miquiz-admin backup)
backup_dir=$(sed -n 's/^backup   //p' <<<"$out")
[[ $backup_dir == /data/backups/miquiz-* ]] || fail "backup said: $out"
for f in miquiz.db secret.key miquiz.toml; do
	[[ $(owner_mode "$backup_dir/$f") == "10001:10001 600" ]] || fail "$backup_dir/$f is $(owner_mode "$backup_dir/$f")"
done
in_box cmp -s /data/secret.key "$backup_dir/secret.key" || fail "backup secret.key differs"
ok "backup holds miquiz.db, secret.key and miquiz.toml (0600, UID 10001)"
host_owner=$(stat -c '%u' "$DATA/miquiz.db" 2>/dev/null || stat -f '%u' "$DATA/miquiz.db")
echo "   host sees miquiz.db owned by UID $host_owner (see the ownership table in docs/install.md)"
if [[ $ENGINE == docker && $(uname -s) == Linux ]]; then
	[[ $host_owner == 10001 ]] || fail "rootful Docker: host owner should be 10001"
fi

step "nothing written outside /data and /tmp"
if grep -E -i "read-only file system|EROFS|Traceback" <<<"$(logs)"; then
	fail "the container tried to write to its read-only root, or crashed"
fi
# The runtime itself mounts /etc/hosts, /etc/hostname and /etc/resolv.conf,
# which shows as a changed /etc; everything else must be unchanged.
changed=$("$ENGINE" diff "$NAME" 2>/dev/null |
	grep -v -E '^[ACD] /(data|tmp|run|dev)(/|$)' |
	grep -v -E '^C /etc$|^[AC] /etc/(hosts|hostname|resolv\.conf)$' || true)
[[ -z $changed ]] || fail "changes outside /data and /tmp: $changed"
ok "read-only root untouched"

step "clean stop: SIGTERM, WAL checkpointed"
"$ENGINE" stop -t 15 "$NAME" >/dev/null
code=$("$ENGINE" inspect --format '{{.State.ExitCode}}' "$NAME")
grep -q "Finished server process" <<<"$(logs)" || fail "no clean uvicorn shutdown in the log"
"$ENGINE" run --rm -v "$DATA:/data:Z" --entrypoint sh "$IMAGE" -c '! test -s /data/miquiz.db-wal' ||
	fail "WAL not checkpointed at shutdown"
ok "stopped (exit code $code), WAL empty"

step "no answers.json in the image"
# As root, so no directory is skipped for lack of permission.
found=$("$ENGINE" run --rm --user 0 --entrypoint sh "$IMAGE" -c \
	'find / -xdev \( -path /proc -o -path /sys \) -prune -o -name "answers.json" -print 2>/dev/null; true')
[[ -z $found ]] || fail "answers.json in the image: $found"
ok "none"
