#!/usr/bin/env bash
# PID 1 of the EduMatcher container.
#
#   1. prepare the (bind-mounted) data directory
#   2. optionally start sshd
#   3. start the pm-opctl-cli process profile
#   4. stay alive until the container is stopped, then stop the profile;
#      with EM_RESTART_DEAD=1, restart dead processes meanwhile

set -euo pipefail

DATA_DIR="${EDUMATCHER_DATA_DIR:-/data}"
CONFIG="${EM_CONFIG:-s10-basic}"
CONFIG_FILE="${EM_CONFIG_FILE:-}"
PROFILE="${EM_PROFILE:-default}"
CONFIG_STAMP="${DATA_DIR}/.container-config"
# The largest AI-trader count the bundled simulation has run on this data;
# kept when a configuration of your own removes CONFIG_STAMP.
SIM_TRADERS_STAMP="${DATA_DIR}/.container-sim-traders"
# The circuit-breaker time scale the deployed configuration was compiled with.
SCALE_STAMP="${DATA_DIR}/.container-time-scale"

log() { printf '==> %s\n' "$*"; }

# Total seconds `pm-opctl-cli stop` may take at container stop: inside the
# compose files' stop_grace_period (70 s), with room for tini and this script
# to exit before Docker's SIGKILL (L045). Anything but a positive number would
# make `stop` refuse its arguments and stop nothing, so that falls back to 60.
stop_timeout() {
    local value="${EM_STOP_TIMEOUT:-60}"
    if [[ "${value}" =~ ^[0-9]*\.?[0-9]+$ && ! "${value}" =~ ^[0.]+$ ]]; then
        printf '%s\n' "${value}"
    else
        log "warning: EM_STOP_TIMEOUT='${value}' is not a positive number of seconds; using 60" >&2
        printf '60\n'
    fi
}
STOP_TIMEOUT="$(stop_timeout)"

SIM_SIZES="100, 150, 200, 250 or 300"

# The example to deploy: s300-sim with EDUMATCHER_SIM_TRADERS (the AI-trader
# count, default 100) names s300-sim-N. Any other example is left alone.
sim_config() {
    local n="${EDUMATCHER_SIM_TRADERS:-}"
    case "${CONFIG}" in
        s300-sim-100|s300-sim-150|s300-sim-200|s300-sim-250|s300-sim-300) ;;
        s300-sim-*)
            echo "error: EM_CONFIG=${CONFIG} is not supported; use s300-sim with an AI-trader count of ${SIM_SIZES}" >&2
            return 1
            ;;
    esac
    if [ "${CONFIG}" != "s300-sim" ] || [ -z "${n}" ] || [ "${n}" = "100" ]; then
        printf '%s\n' "${CONFIG}"
        return
    fi
    case "${n}" in
        150|200|250|300) printf 's300-sim-%s\n' "${n}" ;;
        *)
            echo "error: EDUMATCHER_SIM_TRADERS=${n} (EM_NUM_TRADERS in .env) is not supported; use ${SIM_SIZES}" >&2
            return 1
            ;;
    esac
}

# The AI-trader count of an example name (100 for s300-sim), empty for others.
sim_traders_of() {
    case "$1" in
        s300-sim) echo 100 ;;
        s300-sim-[0-9]*) echo "${1#s300-sim-}" ;;
    esac
}

# Fewer traders than the data directory was built with would leave history of
# AI ids that are no longer registered: refuse, unless the data is wiped.
refuse_shrink() {
    local old="" new built="an earlier run" largest
    if [ -f "${CONFIG_STAMP}" ]; then
        built="$(cat "${CONFIG_STAMP}")"
        old="$(sim_traders_of "${built}")"
    fi
    largest="$(cat "${SIM_TRADERS_STAMP}" 2>/dev/null || true)"
    if [[ "${largest}" =~ ^[0-9]+$ ]] && { [ -z "${old}" ] || [ "${largest}" -gt "${old}" ]; }; then
        old="${largest}"
        built="an earlier run"
    fi
    new="$(sim_traders_of "$1")"
    if [ -n "${old}" ] && [ -n "${new}" ] && [ "${new}" -lt "${old}" ]; then
        echo "error: the data directory was built for ${built} (${old} AI traders); $1 has ${new}." >&2
        if [ "${old}" -gt 300 ]; then
            echo "       The bundled simulation now supports at most 300 AI traders. Use a fresh data directory, or back up the data before resetting this installation with './edumatcher.sh uninstall --data'." >&2
        else
            echo "       Wipe the data with './edumatcher.sh uninstall --data' and install again, or keep ${old} or more." >&2
        fi
        return 1
    fi
}

# The ai-sim profile picks its swarm from EDUMATCHER_SIM_TRADERS, so set it
# to the deployed example's count (EM_CONFIG=s300-sim-N works too), and
# remember the largest count for refuse_shrink.
use_sim_traders() {
    local n largest
    n="$(sim_traders_of "$1")"
    [ -n "${n}" ] || return 0
    if [ -n "${EDUMATCHER_SIM_TRADERS:-}" ] && [ "${EDUMATCHER_SIM_TRADERS}" != "${n}" ]; then
        log "warning: EDUMATCHER_SIM_TRADERS=${EDUMATCHER_SIM_TRADERS} (EM_NUM_TRADERS in .env) is ignored; $1 has ${n} AI traders"
    fi
    export EDUMATCHER_SIM_TRADERS="${n}"
    largest="$(cat "${SIM_TRADERS_STAMP}" 2>/dev/null || true)"
    if ! [[ "${largest}" =~ ^[0-9]+$ ]] || [ "${n}" -gt "${largest}" ]; then
        printf '%s\n' "${n}" > "${SIM_TRADERS_STAMP}"
    fi
}

# The circuit-breaker time scale of an example: EM_SPEED when it is a whole
# number above 1 and the example is the bundled simulation, else empty (the
# breaker timers stay in wall-clock time). Only a simulation may scale them.
time_scale_of() {
    local speed="${EM_SPEED:-1}"
    case "$1" in s300-sim*) ;; *) return 0 ;; esac
    if [[ "${speed}" =~ ^[0-9]+$ ]] && [ "$((10#${speed}))" -gt 1 ]; then
        printf '%s\n' "$((10#${speed}))"
    elif [ "${speed}" != "1" ]; then
        log "warning: EM_SPEED=${speed} is not a whole number; the circuit-breaker timers stay in wall-clock time" >&2
    fi
}

wants_company_db() {
    case "$1" in s300-sim*) return 0 ;; *) return 1 ;; esac
}

setup_data_dir() {
    mkdir -p "${DATA_DIR}"
    # An engine configuration supplied as a file wins over the example name.
    # pm-config-deploy overwrites unconditionally, so there is no stamp to
    # keep: the file mounted now is the configuration that runs now.
    if [ -n "${CONFIG_FILE}" ]; then
        # The trader count sizes the bundled simulation only; a configuration
        # of your own runs the default swarm (AI001-AI100).
        if [ -n "${EDUMATCHER_SIM_TRADERS:-}" ] && [ "${EDUMATCHER_SIM_TRADERS}" != "100" ]; then
            log "warning: EDUMATCHER_SIM_TRADERS=${EDUMATCHER_SIM_TRADERS} (EM_NUM_TRADERS in .env) is ignored with your own configuration; running 100 AI traders"
        fi
        export EDUMATCHER_SIM_TRADERS=100
        log "deploying engine config from ${CONFIG_FILE}"
        pm-setup --no-config
        pm-config-deploy "${CONFIG_FILE}"
        if [ "${EM_SPEED:-1}" != "1" ]; then
            log "note: EM_SPEED does not scale the circuit-breaker timers of your own configuration; set time_scale in it"
        fi
        rm -f "${CONFIG_STAMP}" "${SCALE_STAMP}"
        return
    fi
    CONFIG="$(sim_config)" || exit 1
    refuse_shrink "${CONFIG}" || exit 1
    local scale old_scale
    scale="$(time_scale_of "${CONFIG}")"
    old_scale="$(cat "${SCALE_STAMP}" 2>/dev/null || true)"
    # pm-setup keeps an already-deployed configuration, which is what you want
    # across restarts — but not when EM_CONFIG now names a different example
    # than the one this data directory was built from, or EM_SPEED changed
    # the circuit-breaker time scale it was compiled with.
    if [ -f "${CONFIG_STAMP}" ] && [ "$(cat "${CONFIG_STAMP}")" != "${CONFIG}" ]; then
        log "engine config changed: $(cat "${CONFIG_STAMP}") -> ${CONFIG} (redeploying)"
        pm-setup --config "${CONFIG}" --force ${scale:+--time-scale "${scale}"}
    elif [ -f "${DATA_DIR}/ref_data/engine_config.json" ] && [ "${old_scale}" != "${scale}" ]; then
        log "circuit-breaker time scale changed: ${old_scale:-none} -> ${scale:-none} (redeploying)"
        pm-setup --config "${CONFIG}" --force ${scale:+--time-scale "${scale}"}
    else
        pm-setup --config "${CONFIG}" ${scale:+--time-scale "${scale}"}
    fi
    printf '%s\n' "${CONFIG}" > "${CONFIG_STAMP}"
    printf '%s\n' "${scale}" > "${SCALE_STAMP}"
    if [ -n "${scale}" ]; then
        log "circuit-breaker timers in sim time: durations divided by ${scale}"
    elif [ "${EM_SPEED:-1}" != "1" ] && [ -z "$(sim_traders_of "${CONFIG}")" ]; then
        log "note: ${CONFIG} is not a simulation; its circuit-breaker timers stay in wall-clock time"
    fi
    use_sim_traders "${CONFIG}"
    # The company profiles of the s300 tickers (pm-compdb-cli). Built once and
    # never overwritten, so companies added in the container survive restarts.
    if wants_company_db "${CONFIG}" && [ ! -f "${DATA_DIR}/companies.db" ]; then
        log "building the company database"
        pm-compdb-cli --db "${DATA_DIR}/companies.db" init \
            || log "warning: could not build ${DATA_DIR}/companies.db"
    fi
}

start_sshd() {
    # Host keys live in the data directory so they survive `make down`; without
    # that, every recreated container would trip the client's known_hosts.
    mkdir -p /run/sshd /root/.ssh "${DATA_DIR}/ssh-hostkeys"
    if ls "${DATA_DIR}"/ssh-hostkeys/ssh_host_* >/dev/null 2>&1; then
        cp -a "${DATA_DIR}"/ssh-hostkeys/ssh_host_* /etc/ssh/
    else
        ssh-keygen -A
        cp -a /etc/ssh/ssh_host_* "${DATA_DIR}/ssh-hostkeys/"
    fi
    chmod 600 /etc/ssh/ssh_host_*_key

    # The keys are mounted read-only from the host; copying them in is what
    # gives them the root ownership and 0600 mode sshd insists on.
    if [ -s /run/host-authorized-keys ]; then
        install -m 600 -o root -g root /run/host-authorized-keys /root/.ssh/authorized_keys
        log "sshd starting on port 22 with $(wc -l < /root/.ssh/authorized_keys) authorized key(s)"
    else
        log "sshd starting on port 22 but no authorized keys were mounted — logins will fail"
    fi
    /usr/sbin/sshd -e
}

shutdown() {
    log "stopping profile '${PROFILE}' (at most ${STOP_TIMEOUT}s)"
    pm-opctl-cli stop --timeout "${STOP_TIMEOUT}" || true
    exit 0
}

# Sourced by the tests for the functions above.
if [ "${BASH_SOURCE[0]}" != "$0" ]; then
    return 0
fi

setup_data_dir

if [ "${EM_SSH:-0}" = "1" ]; then
    start_sshd
fi

# Accelerated time: pm-scheduler reads its --speed/--start defaults from the
# environment, which pm-opctl-cli passes on to every process it starts.
if [ -n "${EM_SPEED:-}" ] && [ "${EM_SPEED}" != "1" ]; then
    export EDUMATCHER_SCHEDULER_SPEED="${EM_SPEED}"
    log "accelerated time: x${EM_SPEED}${EM_START:+ from ${EM_START}}"
fi
if [ -n "${EM_START:-}" ]; then
    export EDUMATCHER_SCHEDULER_START="${EM_START}"
fi

log "starting profile '${PROFILE}'"
# start exits 1 when a process died at once (named above it, with its log);
# the container stays up so `make status`, the logs and EM_RESTART_DEAD can
# deal with it, as they deal with a process that dies later.
if ! pm-opctl-cli start "${PROFILE}"; then
    log "warning: not every process of '${PROFILE}' is running (see above)"
fi
pm-opctl-cli list --no-restart || true

trap shutdown TERM INT

log "EduMatcher is up — attach with 'make shell'"
if [ "${EM_RESTART_DEAD:-0}" = "1" ]; then
    # Long unattended runs: once a minute, restart any process of the profile
    # that has died (a crash, or a bot that started before the engine).
    log "restarting dead processes once a minute (EM_RESTART_DEAD=1)"
    while true; do
        sleep 60 & wait $!
        pm-opctl-cli list --restart --no-tcp-probe 2>&1 | sed -n '/^Restarting:/,$p' | while IFS= read -r line; do
            log "$(date '+%F %T') ${line}"
        done
    done
fi
sleep infinity & wait $!
