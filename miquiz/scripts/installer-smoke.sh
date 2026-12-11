#!/usr/bin/env bash
# Installer smoke test: deploy/install.sh and deploy/miquiz.sh against a
# locally built image, the way a school runs them (make installer-test).
#
#   ENGINE=podman|docker IMAGE_REPO=localhost/miquiz VERSION=0.1.0 scripts/installer-smoke.sh
#
# It installs non-interactively into a scratch directory under ./.smoke, then
# checks: the first admin signs in over HTTP; status; bank import; a backup
# copied out and readable by the host user; restart; restore; an upgrade to
# another tag; an upgrade to an image that will not start, which must roll
# back; and uninstall. Extra image tags are removed again at the end.
set -euo pipefail

ENGINE=${ENGINE:-podman}
IMAGE_REPO=${IMAGE_REPO:-localhost/miquiz}
VERSION=${VERSION:?set VERSION to the built image tag}
PORT=${PORT:-18701}
NAME=miquiz-installer-smoke-$$
BASE=http://127.0.0.1:$PORT
WORK=$(mkdir -p .smoke && mktemp -d "$PWD/.smoke/installer.XXXXXX")
INST=$WORK/inst
JAR=$WORK/cookies
NEXT=9.9.9   # an "upgrade" target: the same image under another tag
BROKEN=9.9.10 # an image that exits at once
PASSWORD="installer smoke password"

step() { printf '\n== %s\n' "$*"; }
fail() { printf 'FAIL: %s\n' "$*" >&2; exit 1; }
ok() { printf '   ok: %s\n' "$*"; }
http() { curl --noproxy '*' -sS -b "$JAR" -c "$JAR" "$@"; }
ctl() { "$INST/miquiz.sh" "$@"; }

cleanup() {
	local code=$?
	if [[ $code -ne 0 ]]; then
		echo "--- container log ---" >&2
		"$ENGINE" logs "$NAME" >&2 2>&1 || true
	fi
	"$ENGINE" rm -f "$NAME" >/dev/null 2>&1 || true
	if [[ -d $INST/data ]]; then
		"$ENGINE" run --rm --user 0 -v "$INST/data:/data:Z" --entrypoint sh "$IMAGE_REPO:$VERSION" \
			-c 'rm -rf /data/* /data/.[!.]* 2>/dev/null; true' >/dev/null 2>&1 || true
	fi
	"$ENGINE" rmi "$IMAGE_REPO:$NEXT" "$IMAGE_REPO:$BROKEN" >/dev/null 2>&1 || true
	rm -rf "$WORK"
	rmdir .smoke 2>/dev/null || true
	[[ $code -eq 0 ]] && printf '\nPASS: installer smoke test (%s, %s:%s)\n' "$ENGINE" "$IMAGE_REPO" "$VERSION"
	exit "$code"
}
trap cleanup EXIT

sign_in() {
	local token location
	rm -f "$JAR"
	token=$(http "$BASE/login" | sed -n 's/.*name="csrf_token" value="\([^"]*\)".*/\1/p' | head -1)
	[[ -n $token ]] || fail "no CSRF token on the login page"
	location=$(http -o /dev/null -w '%{http_code} %{redirect_url}' -H "Origin: $BASE" \
		--data-urlencode "csrf_token=$token" --data-urlencode "email=smoke@example.com" \
		--data-urlencode "password=$PASSWORD" "$BASE/login")
	[[ $location == "303 $BASE/" ]] || fail "sign-in answered '$location'"
}

# ----------------------------------------------------------------------------------
step "install.sh, non-interactive ($ENGINE)"
printf '%s\n' "$PASSWORD" >"$WORK/password"
MIQUIZ_IMAGE=$IMAGE_REPO MIQUIZ_SCRIPTS_FROM=deploy MIQUIZ_NAME=$NAME \
	deploy/install.sh --version "$VERSION" --dir "$INST" --port "$PORT" --engine "$ENGINE" \
	--admin-email smoke@example.com --admin-name "Smoke Test" --admin-password-file "$WORK/password" \
	>"$WORK/install.log" 2>&1 || { cat "$WORK/install.log" >&2; fail "install.sh"; }
grep -q "created admin smoke@example.com" "$WORK/install.log" || fail "no admin in the install log"
grep -q "miquiz is running:" "$WORK/install.log" || fail "no address in the install log"
grep -q "^MIQUIZ_TAG=$VERSION$" "$INST/miquiz.env" || fail "version not pinned in miquiz.env"
ok "installed, version $VERSION pinned, admin created"

step "the admin signs in; status"
sign_in
[[ $(http -o /dev/null -w '%{http_code}' "$BASE/admin") == 200 ]] || fail "/admin after sign-in"
grep -q "running, healthy" <<<"$(ctl status)" || fail "status: $(ctl status)"
ok "signed in; status healthy"

step "import-bank"
out=$(ctl import-bank tests/fixtures/bank/questions.json tests/fixtures/bank/answers.json)
grep -q "^activated bank version 1" <<<"$out" || fail "import-bank said: $out"
[[ -z $("$ENGINE" exec "$NAME" ls /data/imports) ]] || fail "the bank files were left in imports/"
ok "bank imported and activated; imports/ empty again"

step "backup, copied out to the host"
out=$(ctl backup --keep 3)
backup=$(sed -n 's/.*copied to \(.*\)$/\1/p' <<<"$out")
[[ -n $backup && -r $backup/miquiz.db && -r $backup/secret.key ]] ||
	fail "backup not readable on the host: $out"
ok "backup readable by $(id -un) at ${backup#"$WORK"/}"

step "restart keeps data and the session"
ctl restart >/dev/null
[[ $(http -o /dev/null -w '%{http_code}' "$BASE/admin") == 200 ]] || fail "session lost on restart"
out=$(ctl import-bank tests/fixtures/bank/questions.json tests/fixtures/bank/answers.json)
grep -q "^present   bank version 1" <<<"$out" || fail "bank lost on restart: $out"
ok "same session and bank"

step "restore"
ctl restore --yes "$backup" >/dev/null
grep -q "running, healthy" <<<"$(ctl status)" || fail "not healthy after restore"
sign_in
ok "restored, healthy, admin signs in"

step "upgrade to another tag"
"$ENGINE" tag "$IMAGE_REPO:$VERSION" "$IMAGE_REPO:$NEXT"
ctl upgrade --version "$NEXT" >"$WORK/upgrade.log" 2>&1 || { cat "$WORK/upgrade.log" >&2; fail "upgrade"; }
grep -q "^MIQUIZ_TAG=$NEXT$" "$INST/miquiz.env" || fail "miquiz.env not moved to $NEXT"
grep -q "running, healthy" <<<"$(ctl status)" || fail "not healthy after upgrade"
grep -q "already at $NEXT" <<<"$(ctl upgrade --version "$NEXT")" || fail "a second upgrade did something"
ok "upgraded to $NEXT (backup first); a repeat is a no-op"

step "an upgrade that does not start rolls back"
printf 'FROM %s\nCMD ["sh", "-c", "echo refusing >&2; exit 3"]\n' "$IMAGE_REPO:$VERSION" |
	"$ENGINE" build -q -t "$IMAGE_REPO:$BROKEN" - >/dev/null
if ctl upgrade --version "$BROKEN" >"$WORK/broken.log" 2>&1; then
	fail "a broken upgrade reported success"
fi
grep -q "rolled back to $NEXT" "$WORK/broken.log" || { cat "$WORK/broken.log" >&2; fail "no rollback message"; }
grep -q "^MIQUIZ_TAG=$NEXT$" "$INST/miquiz.env" || fail "miquiz.env not rolled back"
grep -q "running, healthy" <<<"$(ctl status)" || fail "not healthy after the rollback"
sign_in
ok "rolled back to $NEXT; healthy; data intact"

step "uninstall"
ctl uninstall --yes >/dev/null
[[ ! -e $INST ]] || fail "$INST still exists"
! "$ENGINE" container inspect "$NAME" >/dev/null 2>&1 || fail "the container still exists"
ok "container and files removed"
