#!/usr/bin/env bash
# Wheel smoke test: what PyPI will serve, installed the way
# docs/install-package.md tells a user to, without Poetry or the source tree.
#
# Checks the built files (package data present; no tests, no answers.json),
# installs the wheel into a fresh virtualenv, and then: init, create-admin,
# start miquiz-srv, health, sign-in over HTTP, static files, bank import,
# backup, and a clean stop on SIGTERM with the WAL checkpointed.
#
#   PYTHON=python3.14 scripts/wheel-smoke.sh dist/pypi
#
# Run from miquiz/ (make wheel-test builds dist/pypi first). The dependencies
# come from PyPI; on networks that intercept TLS, SSL_CERT_FILE is passed to
# pip as its CA bundle.
set -euo pipefail

DIST=${1:?usage: $0 DIST_DIR}
PYTHON=${PYTHON:-python3.14}
PORT=${PORT:-18701}
BASE=http://127.0.0.1:$PORT
WORK=$(mktemp -d "${TMPDIR:-/tmp}/miquiz-wheel.XXXXXX")
DATA=$WORK/data
JAR=$WORK/cookies
LOG=$WORK/server.log
PASSWORD="wheel smoke admin password"
SERVER_PID=""

step() { printf '\n== %s\n' "$*"; }
fail() { printf 'FAIL: %s\n' "$*" >&2; exit 1; }
ok() { printf '   ok: %s\n' "$*"; }
http() { curl --noproxy '*' -sS -b "$JAR" -c "$JAR" "$@"; }

cleanup() {
	local code=$?
	if [[ -n $SERVER_PID ]] && kill -0 "$SERVER_PID" 2>/dev/null; then
		kill "$SERVER_PID" 2>/dev/null || true
		wait "$SERVER_PID" 2>/dev/null || true
	fi
	if [[ $code -ne 0 && -f $LOG ]]; then
		echo "--- server log ---" >&2
		cat "$LOG" >&2
	fi
	rm -rf "${WORK:?}"
	[[ $code -eq 0 ]] && printf '\nPASS: wheel smoke test (%s)\n' "$(basename "$WHEEL")"
	exit "$code"
}
trap cleanup EXIT

shopt -s nullglob
wheels=("$DIST"/edumatcher_miquiz-*.whl)
sdists=("$DIST"/edumatcher_miquiz-*.tar.gz)
shopt -u nullglob
[[ ${#wheels[@]} -eq 1 && ${#sdists[@]} -eq 1 ]] ||
	fail "expected one wheel and one sdist in $DIST, found: ${wheels[*]-} ${sdists[*]-}"
WHEEL=${wheels[0]}
SDIST=${sdists[0]}

# ----------------------------------------------------------------------------------
step "the built files hold the package data and nothing private"
"$PYTHON" - "$WHEEL" "$SDIST" <<'PY'
import sys, tarfile, zipfile

wheel, sdist = sys.argv[1], sys.argv[2]
names = zipfile.ZipFile(wheel).namelist()
for needed in ("miquiz/templates/", "miquiz/static/js/htmx.min.js",
               "miquiz/schemas/answers.schema.json", "miquiz/py.typed"):
    if not any(n.startswith(needed) for n in names):
        sys.exit(f"wheel lacks {needed}")
members = names + tarfile.open(sdist).getnames()
bad = [n for n in members if n.endswith("answers.json") or "/tests/" in f"/{n}"]
if bad:
    sys.exit(f"must not be packaged: {bad[:5]}")
PY
ok "templates, static, schemas in the wheel; no tests or answers.json in either file"

step "install the wheel into a fresh virtualenv ($("$PYTHON" --version))"
"$PYTHON" -m venv "$WORK/venv"
if [[ -n ${SSL_CERT_FILE:-} ]]; then export PIP_CERT=$SSL_CERT_FILE; fi
"$WORK/venv/bin/pip" install --quiet --disable-pip-version-check "$WHEEL"
BIN=$WORK/venv/bin
version=$(basename "$WHEEL" | cut -d- -f2)
[[ $("$BIN/miquiz-srv" --version) == "miquiz-srv $version" ]] ||
	fail "miquiz-srv --version says '$("$BIN/miquiz-srv" --version)', not $version"
ok "miquiz-srv and miquiz-admin $version installed"

export MIQUIZ_DATA_DIR=$DATA MIQUIZ_BIND=127.0.0.1 MIQUIZ_PORT=$PORT

step "init and create-admin, as the guide does"
"$BIN/miquiz-admin" init >/dev/null
printf '%s\n' "$PASSWORD" | "$BIN/miquiz-admin" create-admin \
	--email smoke@example.com --name "Smoke Test" --password-stdin | grep -q "created admin" ||
	fail "create-admin"
for f in miquiz.db secret.key; do
	[[ $(stat -c '%a' "$DATA/$f" 2>/dev/null || stat -f '%Lp' "$DATA/$f") == 600 ]] ||
		fail "$f is not mode 0600"
done
ok "data directory initialised (0600 files), admin created"

step "start miquiz-srv"
"$BIN/miquiz-srv" >"$LOG" 2>&1 &
SERVER_PID=$!
for _ in $(seq 1 60); do
	"$BIN/python" -m miquiz.healthcheck && break
	kill -0 "$SERVER_PID" 2>/dev/null || fail "miquiz-srv exited (see its log below)"
	sleep 0.5
done
"$BIN/python" -m miquiz.healthcheck || fail "not healthy after 30 s"
ok "healthy on $BASE"

step "sign in over HTTP; static files come out of the wheel"
token=$(http "$BASE/login" | sed -n 's/.*name="csrf_token" value="\([^"]*\)".*/\1/p' | head -1)
[[ -n $token ]] || fail "no CSRF token on the login page"
location=$(http -o /dev/null -w '%{http_code} %{redirect_url}' -H "Origin: $BASE" \
	--data-urlencode "csrf_token=$token" --data-urlencode "email=smoke@example.com" \
	--data-urlencode "password=$PASSWORD" "$BASE/login")
[[ $location == "303 $BASE/" ]] || fail "sign-in answered '$location'"
[[ $(http -o /dev/null -w '%{http_code}' "$BASE/admin") == 200 ]] || fail "/admin after sign-in"
for asset in css/theme.css js/app.js js/htmx.min.js favicon.svg; do
	code=$(http -o /dev/null -w "%{http_code}" "$BASE/static/$asset")
	[[ $code == 200 ]] || fail "/static/$asset answered $code"
done
ok "signed in; templates and static files served"

step "import a bank and back up while running"
out=$("$BIN/miquiz-admin" import-bank tests/fixtures/bank/questions.json \
	tests/fixtures/bank/answers.json --activate)
grep -q "^activated bank version 1" <<<"$out" || fail "import-bank said: $out"
out=$("$BIN/miquiz-admin" backup)
backup_dir=$(sed -n 's/^backup   //p' <<<"$out")
for f in miquiz.db secret.key miquiz.toml; do
	[[ -f $backup_dir/$f ]] || fail "backup lacks $f: $out"
done
ok "bank version 1 active; backup holds miquiz.db, secret.key, miquiz.toml"

step "clean stop on SIGTERM"
kill -TERM "$SERVER_PID"
code=0
wait "$SERVER_PID" || code=$?
SERVER_PID=""
# uvicorn re-raises SIGTERM after a clean shutdown: 143 (128 + 15) is normal,
# and systemd counts it as a clean exit.
[[ $code -eq 0 || $code -eq 143 ]] || fail "miquiz-srv exited with $code on SIGTERM"
grep -q "Finished server process" "$LOG" || fail "no clean shutdown in the log"
[[ ! -s $DATA/miquiz.db-wal ]] || fail "WAL not checkpointed at shutdown"
ok "exit code $code, WAL empty"
