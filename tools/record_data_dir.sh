#!/usr/bin/env bash
# Record a small data directory with an installed EduMatcher release, for
# tests/test_upgrade_data_dir.py: one trading day with trades, resting GTC
# orders, a close and an end-of-day settlement.
#
#   tools/record_data_dir.sh <bin directory of the release> <output.tar.gz>
#
#   python3.14 -m venv /tmp/v100 && /tmp/v100/bin/pip install edumatcher==1.0.0
#   tools/record_data_dir.sh /tmp/v100/bin tests/fixtures/data_dir_1_0_0.tar.gz
#
# Record it with every minor release, while that release is the current one.
#
# It runs in its own network and process namespaces. Both matter: the ports
# are fixed, and pm-opctl-cli finds processes by looking through /proc, so
# without the second one its `stop` also stops an exchange that is already
# running on this machine, in a rootless container too.
set -euo pipefail

if [ "${1:-}" != "--inside" ]; then
    [ $# -eq 2 ] || { sed -n '2,12p' "$0"; exit 2; }
    exec unshare --map-root-user --net --pid --fork --mount-proc \
        bash "$0" --inside "$(realpath "$1")" "$(realpath -m "$2")"
fi

export PATH="$2:$PATH"
out="$3"
work="$(mktemp -d)"
trap 'rm -rf "$work"' EXIT
export EDUMATCHER_DATA_DIR="$work/data"
ip link set lo up

if pgrep -af 'bin/pm-'; then
    echo "another exchange is visible from here; nothing was started" >&2
    exit 1
fi

pm-setup --config s3-basic >/dev/null
config="$work/engine_config.yaml"
# Sessions on, so the day can be closed; the phases are driven from here.
sed 's/^sessions_enabled: false/sessions_enabled: true/' \
    "$EDUMATCHER_DATA_DIR/ref_data/engine_config.yaml" >"$config"
pm-config-deploy "$config"
key() { grep -oE "key-$1-[a-z0-9]+" "$config" | tail -1; }

pm-opctl-cli start
for _ in $(seq 60); do pm-opctl-cli health >/dev/null 2>&1 && break; sleep 1; done
pm-opctl-cli health

session() { pm-admin-cli --id OPS01 session --state "$1"; sleep 1; }
order() { # participant, order as JSON
    curl -sS --fail-with-body -X POST localhost:8080/api/v1/orders \
        -H "Authorization: Bearer $(key "$1")" -H 'content-type: application/json' -d "$2"
    echo
}
session PRE_OPEN
session OPENING_AUCTION
session CONTINUOUS
order trader01 '{"symbol":"AAPL","side":"SELL","order_type":"LIMIT","quantity":300,"price":160.50,"tif":"GTC"}'
order trader02 '{"symbol":"AAPL","side":"BUY","order_type":"LIMIT","quantity":100,"price":160.50,"tif":"DAY"}'
order trader02 '{"symbol":"MSFT","side":"BUY","order_type":"LIMIT","quantity":50,"price":260.00,"tif":"GTC"}'
sleep 65 # pm-monitor writes its minute rows
session CLOSING_AUCTION
session CLOSED
sleep 3
pm-eod run --pending || [ $? -eq 3 ] # 3: settled, with warnings
pm-eod balances
# The engine first: a gateway that stops before it has its orders cancelled.
pkill -TERM -f bin/pm-engine
sleep 3
pm-opctl-cli stop
sleep 2

find "$EDUMATCHER_DATA_DIR" \( -name '*.lock' -o -path '*/emo/*' \) -type f -delete
tar -C "$work" -czf "$out" data
ls -l "$out"
