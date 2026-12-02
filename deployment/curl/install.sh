#!/usr/bin/env bash
# Install and start EduMatcher from prebuilt container images.
#
#   curl -fsSL https://raw.githubusercontent.com/johan162/EduMatcher/main/deployment/curl/install.sh | bash
#
# With options (note the '-s --' so the shell passes them to the script):
#
#   curl -fsSL .../install.sh | bash -s -- --config s10-nominal
#   curl -fsSL .../install.sh | bash -s -- --version 0.20.5 --dir ~/exchange
#
# With --sim it installs the AI-trader simulation instead of the plain
# exchange: a market that trades itself, into ~/.edumatcher-sim.
#
#   curl -fsSL .../install.sh | bash -s -- --sim
#   curl -fsSL .../install.sh | bash -s -- --sim --speed 10 --start 2026-11-02T08:58
#   curl -fsSL .../install.sh | bash -s -- --sim --num-traders300
#
# With --guis it installs only the seven web GUIs, for an exchange you run
# yourself with pipx (plain or simulation), into ~/.edumatcher-guis.
#
#   curl -fsSL .../install.sh | bash -s -- --guis
#
# Needs podman or docker, and nothing else — no Python, no Node, no checkout.
# Everything lands in one directory you can inspect, move or delete.

set -euo pipefail

REPO_OWNER="${REPO_OWNER:-johan162}"
REPO_NAME="${REPO_NAME:-EduMatcher}"
# Branch or tag to fetch compose.yaml and edumatcher.sh from. Defaults to the
# release tag being installed, so the files and the images always come from the
# same commit. Override to test this installer before a release carries it:
#   REPO_REF=main curl -fsSL .../install.sh | bash -s -- --version 0.20.5
REPO_REF="${REPO_REF:-}"
INSTALL_DIR="${INSTALL_DIR:-}"
VERSION=""
CONFIG=""
START=1
SIM=0
GUIS=0
SPEED=""
SIM_START=""
NUM_TRADERS=""
TRADER_OPTIONS="--num-traders100, --num-traders150, --num-traders200, --num-traders250, --num-traders300, --num-traders350, --num-traders400, --num-traders450, --num-traders500"

GREEN='\033[0;32m'; RED='\033[0;31m'; YELLOW='\033[1;33m'; BLUE='\033[0;34m'; NC='\033[0m'
info() { echo -e "${BLUE}- $*${NC}"; }
ok()   { echo -e "${GREEN}✓ $*${NC}"; }
warn() { echo -e "${YELLOW}⚠ $*${NC}"; }
die()  { echo -e "${RED}✗ $*${NC}" >&2; exit 1; }

usage() {
    awk 'NR>1 && /^#/ {sub(/^# ?/, ""); print; next} NR>1 {exit}' "$0"
    cat <<'USAGE'
Options:
  --sim             Install the AI-trader simulation instead of the exchange
  --guis            Install only the web GUIs, for an exchange run with pipx
  --version X.Y.Z   Release to install (default: the latest release)
    --config NAME     Bundled example to deploy (default: s10-basic)
  --config FILE     ...or a path to an engine_config.yaml of your own
                    (with --sim, only a file of your own)
  --speed N         --sim only: run the calendar N times faster than real time
  --start TS        --sim only: where an accelerated calendar starts,
                    e.g. 2026-11-02T08:58
  --num-tradersN    --sim only, with the bundled config: N = 100 (default),
                    150, 200, 250, 300, 350, 400, 450 or 500 (e.g. --num-traders300)
  --dir PATH        Install location (default: ~/.edumatcher,
                    or ~/.edumatcher-sim with --sim)
  --no-start        Download the files and the container images, start nothing
  --help            This text
USAGE
}

while [[ $# -gt 0 ]]; do
    case "$1" in
        --version) VERSION="${2:-}"; shift 2 ;;
        --config)  CONFIG="${2:-}";  shift 2 ;;
        --dir)     INSTALL_DIR="${2:-}"; shift 2 ;;
        --sim)     SIM=1; shift ;;
        --guis)    GUIS=1; shift ;;
        --speed)   SPEED="${2:-}"; shift 2 ;;
        --start)   SIM_START="${2:-}"; shift 2 ;;
        --num-traders100|--num-traders150|--num-traders200|--num-traders250|--num-traders300|--num-traders350|--num-traders400|--num-traders450|--num-traders500)
            NUM_TRADERS="${1#--num-traders}"; shift ;;
        --num-traders*) die "Unknown option: $1. Use one of: $TRADER_OPTIONS." ;;
        --no-start) START=0; shift ;;
        --help|-h) usage; exit 0 ;;
        *) die "Unknown option: $1  (try --help)" ;;
    esac
done

if [[ "$SIM" -eq 0 && ( -n "$SPEED" || -n "$SIM_START" ) ]]; then
    die "--speed and --start apply to the simulation only; add --sim."
fi
if [[ -n "$NUM_TRADERS" ]]; then
    [[ "$SIM" -eq 1 ]] || die "--num-traders applies to the simulation only; add --sim."
    [[ -z "$CONFIG" ]] || die "--num-traders cannot be combined with --config; it sizes the bundled simulation."
fi
if [[ "$GUIS" -eq 1 && ( "$SIM" -eq 1 || -n "$CONFIG" ) ]]; then
    die "--guis installs no exchange, so it takes neither --sim nor --config."
fi
if [[ -z "$INSTALL_DIR" ]]; then
    if [[ "$SIM" -eq 1 ]]; then INSTALL_DIR="$HOME/.edumatcher-sim"
    elif [[ "$GUIS" -eq 1 ]]; then INSTALL_DIR="$HOME/.edumatcher-guis"
    else INSTALL_DIR="$HOME/.edumatcher"; fi
fi
installed_config=""
if [[ -f "$INSTALL_DIR/.env" ]]; then
    installed_config=$(sed -n 's/^EM_CONFIG_FILE=//p' "$INSTALL_DIR/.env" | tail -1)
fi
if [[ -n "$NUM_TRADERS" && -n "${EM_CONFIG_FILE-$installed_config}" ]]; then
    die "--num-traders requires the bundled simulation; this installation uses its own configuration."
fi
# The container refuses to start with fewer traders than its data was built
# for, so refuse here instead of leaving it restarting.
if [[ -n "$NUM_TRADERS" ]]; then
    deployed=$(cat "$INSTALL_DIR/data/.container-config" 2>/dev/null || true)
    deployed_traders=""
    case "$deployed" in
        s300-sim) deployed_traders=100 ;;
        s300-sim-100|s300-sim-150|s300-sim-200|s300-sim-250|s300-sim-300|s300-sim-350|s300-sim-400|s300-sim-450|s300-sim-500)
            deployed_traders="${deployed#s300-sim-}" ;;
    esac
    # The largest count this data has run, kept across a configuration of your own.
    largest=$(cat "$INSTALL_DIR/data/.container-sim-traders" 2>/dev/null || true)
    if [[ "$largest" =~ ^[0-9]+$ ]] && [[ -z "$deployed_traders" || "$largest" -gt "$deployed_traders" ]]; then
        deployed_traders="$largest"
    fi
    if [[ -n "$deployed_traders" && "$NUM_TRADERS" -lt "$deployed_traders" ]]; then
        die "Cannot shrink from $deployed_traders to $NUM_TRADERS AI traders. To shrink, wipe the data with './edumatcher.sh uninstall --data' and install again."
    fi
fi

# --- Preflight -------------------------------------------------------------
command -v curl >/dev/null 2>&1 || die "curl is required but not installed."

if command -v podman >/dev/null 2>&1; then
    ENGINE=podman
elif command -v docker >/dev/null 2>&1; then
    ENGINE=docker
else
    die "Neither podman nor docker is installed. Install one, then re-run this."
fi
ok "Container engine: $ENGINE"

# --- Which release? --------------------------------------------------------
# The compose file and control script are fetched at the tag whose images we
# are about to pull, so the two can never describe different systems.
if [[ -z "$VERSION" ]]; then
    info "Resolving the latest release..."
    TAG=$(curl -fsSL "https://api.github.com/repos/${REPO_OWNER}/${REPO_NAME}/releases/latest" \
          | sed -n 's/.*"tag_name": *"\([^"]*\)".*/\1/p' | head -1)
    [[ -n "$TAG" ]] || die "Could not determine the latest release. Pass --version X.Y.Z."
    VERSION="${TAG#v}"
else
    TAG="v${VERSION#v}"
    VERSION="${TAG#v}"
fi
if [[ "$SIM" -eq 1 ]]; then
    ok "Installing the EduMatcher AI-trader simulation $VERSION"
elif [[ "$GUIS" -eq 1 ]]; then
    ok "Installing the EduMatcher web GUIs $VERSION"
else
    ok "Installing EduMatcher $VERSION"
fi

FETCH_REF="${REPO_REF:-$TAG}"
[[ -n "$REPO_REF" ]] && warn "Fetching support files from '${REPO_REF}', not from tag ${TAG}"
BASE_URL="https://raw.githubusercontent.com/${REPO_OWNER}/${REPO_NAME}/${FETCH_REF}/deployment/curl"

# Check the image's release tag even if REPO_REF fetches newer support files.
if [[ -n "$NUM_TRADERS" ]]; then
    release_compose=$(curl -fsSL "https://raw.githubusercontent.com/${REPO_OWNER}/${REPO_NAME}/${TAG}/deployment/curl/compose.ai-sim.yaml") \
        || die "Could not verify AI-trader count support in release ${TAG}."
    grep -q '^[[:space:]]*EDUMATCHER_SIM_TRADERS:' <<< "$release_compose" \
        || die "Release ${TAG} does not support --num-traders; choose a newer release."
fi

# --- Fetch ---------------------------------------------------------------
mkdir -p "$INSTALL_DIR"
cd "$INSTALL_DIR"
info "Downloading into $INSTALL_DIR ..."
if [[ "$SIM" -eq 1 ]]; then
    FILES="compose.ai-sim.yaml edumatcher.sh .env.sim.example"
    ENV_TEMPLATE=.env.sim.example
elif [[ "$GUIS" -eq 1 ]]; then
    FILES="compose.guis.yaml edumatcher.sh .env.guis.example"
    ENV_TEMPLATE=.env.guis.example
else
    FILES="compose.yaml compose.zmq.yaml edumatcher.sh .env.example"
    ENV_TEMPLATE=.env.example
fi
for f in $FILES; do
    curl -fsSL "${BASE_URL}/${f}" -o "$f" \
        || die "Could not download ${f} from ${BASE_URL} — does ${FETCH_REF} exist?"
done
chmod +x edumatcher.sh
[[ "$GUIS" -eq 1 ]] || mkdir -p data config

# --- Configure -------------------------------------------------------------
# An existing .env is the user's; keep settings unless explicitly changed.
if [[ -f .env ]]; then
    info "Keeping your existing .env"
else
    cp "$ENV_TEMPLATE" .env
fi

set_env() {
    local key="$1" value="${2:-}"
    if grep -qE "^${key}=" .env; then
        sed -i.bak -E "s|^${key}=.*|${key}=${value}|" .env && rm -f .env.bak
    else
        printf '%s=%s\n' "$key" "$value" >> .env
    fi
}
set_env EM_VERSION "$VERSION"
set_env GHCR_OWNER "$REPO_OWNER"

if [[ "$SIM" -eq 1 ]]; then
    set_env EM_STACK sim
    [[ -n "$SPEED" ]]     && set_env EM_SPEED "$SPEED"
    [[ -n "$SIM_START" ]] && set_env EM_START "$SIM_START"
    [[ -n "$NUM_TRADERS" ]] && set_env EM_NUM_TRADERS "$NUM_TRADERS"
fi

if [[ -n "$CONFIG" ]]; then
    if [[ -f "$CONFIG" ]]; then
        cp "$CONFIG" config/engine_config.yaml
        set_env EM_CONFIG_FILE /config/engine_config.yaml
        ok "Will deploy your configuration: $CONFIG"
    elif [[ "$SIM" -eq 1 ]]; then
        die "--sim takes a path to an engine_config.yaml of your own, not an example name."
    else
        set_env EM_CONFIG "$CONFIG"
        set_env EM_CONFIG_FILE ""
        ok "Will deploy bundled example: $CONFIG"
    fi
fi

ok "Installed in $INSTALL_DIR"

if [[ "$SIM" -eq 1 && -z "${EM_CONFIG_FILE-$(sed -n 's/^EM_CONFIG_FILE=//p' .env | tail -1)}" ]]; then
    count="${EM_NUM_TRADERS-$(sed -n 's/^EM_NUM_TRADERS=//p' .env | tail -1)}"
    info "Configured simulation: ${count:-100} AI traders"
    case "$count" in
        300|350|400|450|500) warn "A multi-week run at this size can use tens of GB of disk space." ;;
    esac
fi

if [[ "$GUIS" -eq 1 ]]; then
    cat <<EOF

These are the web applications only. The exchange is the one you installed
with pipx (pipx install edumatcher && pm-setup) and start yourself:

  pm-opctl-cli start            # or: pm-opctl-cli start ai-sim

Then, from $INSTALL_DIR:
  ./edumatcher.sh start         pull the GUI images and start them
  ./edumatcher.sh status        containers, plus the exchange's process table
  ./edumatcher.sh stop          stop the GUIs; the exchange is untouched
EOF
    echo
    if [[ "$START" -eq 1 ]]; then
        ./edumatcher.sh start || warn "Not started. Run ./edumatcher.sh start once pm-setup has run."
    else
        ./edumatcher.sh pull
    fi
    exit 0
fi

if [[ "$START" -eq 0 ]]; then
    echo
    info "Downloading the container images (nothing is started)..."
    ./edumatcher.sh pull
    echo
    echo "Not starting (--no-start). When you are ready:"
    echo "  cd $INSTALL_DIR && ./edumatcher.sh start"
    exit 0
fi

# --- Start -----------------------------------------------------------------
echo
info "Pulling images and starting the exchange (this is the slow part; nothing is built locally)..."
./edumatcher.sh start

if [[ "$SIM" -eq 1 ]]; then
    cat <<EOF

To login to the Trading Workstation you need an API-key. The simulation have a pre-configured API-key 
that you can use for testing purposes.

The first five API keys and the Admin key are:

====================================================
| Participant | Role         | API key             |
|-------------|--------------|---------------------|
| TRADER01    | student desk | key-trader01-rwlr0v |
| TRADER02    | student desk | key-trader02-uzytnc |
| TRADER03    | student desk | key-trader03-rwqo7n |
| TRADER04    | student desk | key-trader04-3etdg0 |
| TRADER05    | student desk | key-trader05-k0c8fm |
| OPS01       | (ADMIN)      | key-ops01-3e34rs    |
| RDASHBOARD  | DASHBOARD    | key-readonly-b60r77 |
====================================================

MON01, a second ADMIN in the instructor's screens, is the admin monitor
feed's own API gateway: it uses the OPS01 key and needs nothing from you.

You can find the full list of API keys in the simulation configuration in the "Ten Minute Start" chapter in 
the "AI Traders and Market Simulation" book.

Everything lives in $INSTALL_DIR:
  ./edumatcher.sh status            what is running
  ./edumatcher.sh shell             a shell inside the simulation container
  ./edumatcher.sh shell pm-market-sim --status --id OPS01
  ./edumatcher.sh logs terminal-gui follow one service
  ./edumatcher.sh stop              stop everything, keep the data

The market keeps real trading hours (09:00-16:05 Stockholm time, weekdays).
To watch a day right now, run it on an accelerated clock:
  ./edumatcher.sh speed 10 2026-11-02T08:58 && ./edumatcher.sh restart
EOF
else
    cat <<EOF

Everything lives in $INSTALL_DIR:
  ./edumatcher.sh status            what is running
  ./edumatcher.sh logs terminal-gui follow one service
    ./edumatcher.sh config s10-nominal    switch example configuration
  ./edumatcher.sh config ./mine.yaml    ...or run one of your own
  ./edumatcher.sh stop              stop everything, keep the data
EOF
fi
