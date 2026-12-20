#!/usr/bin/env bash
# install-runtime.sh — Install EduMatcher for end users (students / instructors).
#
# What this script does:
#   1. Looks for Python 3.14+. If there is none, pipx downloads one that only
#      EduMatcher uses; the system Python is left alone.
#   2. Ensures pipx is installed (installs it automatically on macOS/Linux),
#      and recent enough to download Python when that is needed.
#   3. Installs (or upgrades) EduMatcher from PyPI via pipx.
#   4. Runs pm-setup to create the data directory and copy a sample config.
#
# Usage:
#   ./scripts/install-runtime.sh           # first install
#   ./scripts/install-runtime.sh --upgrade # upgrade an existing installation
#   ./scripts/install-runtime.sh --help
#
# After this script completes, add the printed environment snippet to your
# shell profile (~/.zshrc or ~/.bashrc), then run pm-engine to start trading.

set -euo pipefail

PACKAGE="edumatcher"
MIN_PYTHON_MINOR=14
MIN_PIPX_MINOR=18      # first pipx 1.x that can still download Python

GREEN='\033[0;32m'
YELLOW='\033[1;33m'
RED='\033[0;31m'
BLUE='\033[0;34m'
NC='\033[0m'

ok()   { echo -e "${GREEN}  ✓${NC} $*"; }
info() { echo -e "${BLUE}  ℹ${NC} $*"; }
warn() { echo -e "${YELLOW}  ⚠${NC} $*"; }
err()  { echo -e "${RED}  ✗${NC} $*" >&2; }

UPGRADE=false
HELP=false

while [[ $# -gt 0 ]]; do
    case $1 in
        --upgrade) UPGRADE=true; shift ;;
        --help)    HELP=true;    shift ;;
        *) err "Unknown option: $1"; echo "Use --help for usage." >&2; exit 2 ;;
    esac
done

if [ "$HELP" = true ]; then
    cat <<EOF
EduMatcher Runtime Installer

USAGE
  $0 [OPTIONS]

OPTIONS
  --upgrade   Upgrade an existing pipx installation
  --help      Show this help

ENVIRONMENT
  EDUMATCHER_DATA_DIR   Override the data directory (default: ~/.local/share/edumatcher).
                        Also holds the deployed engine configuration, under
                        ref_data/engine_config.yaml

EXAMPLES
  $0                            # fresh install
  $0 --upgrade                  # upgrade to latest PyPI release
  EDUMATCHER_DATA_DIR=~/session $0   # install and initialise a custom session dir
EOF
    exit 0
fi

echo ""
echo "========================================"
echo "  EduMatcher Runtime Installer"
echo "========================================"
echo ""

# -----------------------------------------------------------------------
# 1. Check Python version
# -----------------------------------------------------------------------
info "Checking Python version..."
PYTHON_BIN=""
for candidate in python3 "python3.${MIN_PYTHON_MINOR}" python; do
    if command -v "$candidate" &>/dev/null; then
        version_output=$("$candidate" --version 2>&1 | awk '{print $2}')
        major=$(echo "$version_output" | cut -d. -f1)
        minor=$(echo "$version_output" | cut -d. -f2)
        if [ "$major" = 3 ] && [ "$minor" -ge "$MIN_PYTHON_MINOR" ]; then
            PYTHON_BIN="$(command -v "$candidate")"
            ok "Python ${version_output} found at ${PYTHON_BIN}"
            break
        fi
    fi
done

# Always name the interpreter. pipx otherwise uses the Python it runs on, and
# with an older one pip quietly picks the last EduMatcher release that still
# supported it (0.53.0 for Python 3.13).
if [ -n "$PYTHON_BIN" ]; then
    PYTHON_ARGS=(--python "$PYTHON_BIN")
else
    info "No Python 3.${MIN_PYTHON_MINOR}+ found — pipx will download one for EduMatcher."
    PYTHON_ARGS=(--python "3.${MIN_PYTHON_MINOR}" --fetch-python missing)
fi

# -----------------------------------------------------------------------
# 2. Ensure pipx is available
# -----------------------------------------------------------------------
# True when the pipx on PATH is able to download Python.
pipx_is_recent() {
    local version major minor
    version=$(pipx --version)
    major=$(echo "$version" | cut -d. -f1)
    minor=$(echo "$version" | cut -d. -f2)
    [ "$major" -gt 1 ] || { [ "$major" -eq 1 ] && [ "$minor" -ge "$MIN_PIPX_MINOR" ]; }
}

# Where pipx puts commands; not necessarily on PATH yet in this shell.
export PATH="$HOME/.local/bin:$PATH"

info "Checking pipx..."
if command -v pipx &>/dev/null; then
    ok "pipx $(pipx --version) found at $(command -v pipx)"
else
    warn "pipx not found — installing it now..."
    if command -v brew &>/dev/null; then
        brew install pipx
        pipx ensurepath
    elif command -v apt-get &>/dev/null; then
        sudo apt-get install -y pipx
        pipx ensurepath
    else
        if ! "${PYTHON_BIN:-python3}" -m pip install --user pipx; then
            err "Could not install pipx."
            echo "  Install it with your package manager, then re-run this script."
            exit 1
        fi
        "${PYTHON_BIN:-python3}" -m pipx ensurepath
    fi
    if ! command -v pipx &>/dev/null; then
        err "pipx installation succeeded but it is not on PATH."
        echo "  Add ~/.local/bin to your PATH, open a new shell, and re-run."
        exit 1
    fi
    ok "pipx installed successfully"
fi

# Debian and Ubuntu package a pipx whose Python download no longer works.
if [ -z "$PYTHON_BIN" ] && ! pipx_is_recent; then
    info "pipx $(pipx --version) is too old to download Python — installing a current one..."
    pipx install pipx
    pipx ensurepath
    hash -r
    if ! pipx_is_recent; then
        err "pipx 1.${MIN_PIPX_MINOR}+ is needed to download Python, but this system gets $(pipx --version)."
        echo "  Install Python 3.${MIN_PYTHON_MINOR}+ yourself (https://python.org/downloads) and"
        echo "  re-run this script, or use the container installation instead."
        exit 1
    fi
    ok "pipx $(pipx --version) installed"
fi

# -----------------------------------------------------------------------
# 3. Install / upgrade EduMatcher
# -----------------------------------------------------------------------
# "package edumatcher 0.90.2, installed using Python 3.14.0"; the space keeps
# edumatcher-miquiz from matching.
installed=$(pipx list 2>/dev/null | grep "package ${PACKAGE} " || true)
installed_minor=$(echo "$installed" | sed -n 's/.*Python 3\.\([0-9]*\).*/\1/p')

if [ -z "$installed" ]; then
    info "Installing ${PACKAGE} via pipx..."
    pipx install "${PYTHON_ARGS[@]}" "${PACKAGE}"
elif [ "${installed_minor:-0}" -lt "$MIN_PYTHON_MINOR" ]; then
    # An upgrade keeps the old Python, and with it the old release.
    if [ "$UPGRADE" = true ]; then
        info "Replacing the installation, which uses a Python older than 3.${MIN_PYTHON_MINOR}..."
        pipx uninstall "${PACKAGE}"
        pipx install "${PYTHON_ARGS[@]}" "${PACKAGE}"
    else
        err "${PACKAGE} is installed with a Python older than 3.${MIN_PYTHON_MINOR}, so it is an old release."
        echo "  Re-run with --upgrade to replace it. Your data directory is kept."
        exit 1
    fi
elif [ "$UPGRADE" = true ]; then
    info "Upgrading ${PACKAGE} via pipx..."
    pipx upgrade "${PACKAGE}"
else
    ok "${PACKAGE} is already installed"
    info "Use --upgrade to get the latest release."
fi

# Verify the key commands are on PATH
if ! command -v pm-engine &>/dev/null; then
    warn "pm-engine is not yet on PATH."
    info "Run:  pipx ensurepath  then open a new terminal."
else
    ok "pm-engine available at $(command -v pm-engine)"
fi

# -----------------------------------------------------------------------
# 4. Run pm-setup to initialise session directory
# -----------------------------------------------------------------------
echo ""
info "Initialising session directory..."
pm-setup ${EDUMATCHER_DATA_DIR:+--data-dir "$EDUMATCHER_DATA_DIR"}

# -----------------------------------------------------------------------
# 5. Final checklist
# -----------------------------------------------------------------------
echo ""
echo "========================================"
echo "  Next steps"
echo "========================================"
echo ""
echo "  1. Copy the shell snippet above into your profile (~/.zshrc or ~/.bashrc)"
echo "     so every new terminal inherits the correct EDUMATCHER_DATA_DIR."
echo ""
echo "  2. Edit engine_config.yaml in your working directory:"
echo "     - Add student participant IDs under participants"
echo "     - Add symbols and their seed quotes"
echo ""
echo "  3. Verify the config:"
echo "     pm-admin-cli status"
echo ""
echo "  4. Start the exchange:"
echo "     pm-engine --verbose         # terminal 1"
echo "     pm-scheduler                # terminal 2 (optional)"
echo "     pm-alf-console --id TRADER01    # terminal 3"
echo ""
echo "  Full classroom launcher (macOS):"
echo "     tools/launch_all.sh"
echo ""
