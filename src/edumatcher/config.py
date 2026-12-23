"""
ZeroMQ addresses and data-file paths.
All processes import constants from here — change ports in one place.

Runtime configuration
---------------------
Two environment variables allow end users to run EduMatcher without a source
checkout (e.g. after ``pipx install edumatcher``):

EDUMATCHER_DATA_DIR
    Directory where all persistent data files are stored.
    Priority order:
      1. ``EDUMATCHER_DATA_DIR`` environment variable
      2. Source-tree default: ``<repo>/src/data/``  (when running from a clone)
      3. Installed default:   ``~/.local/share/edumatcher``
      4. ``./data`` relative to the current working directory, if it exists
         and the directory of tier 2 or 3 does not. A directory set with
         ``EDUMATCHER_DATA_DIR`` is never replaced: when it does not exist
         yet, a warning says to run ``pm-setup`` (L049).

The engine configuration file is deliberately *not* separately configurable —
it always lives at ``<DATA_DIR>/ref_data/engine_config.yaml``. See
``ENGINE_CONFIG_FILE`` below for why.

Developer mode (poetry)
    When running from a source checkout nothing needs to change — the source-tree
    detection keeps the original ``src/data/`` root.

End-user mode (pipx / pip)
    After ``pipx install edumatcher``:
      1. Run ``pm-setup`` once to create the data directory and write a sample
         config into ``<DATA_DIR>/ref_data/``.
      2. Edit that ``engine_config.yaml``.
      3. Export ``EDUMATCHER_DATA_DIR`` if you want a location other than the
         default; every process follows it together.

Host/container split
    A display tool (pm-orders, pm-board, pm-ticker, pm-viewer) is often run
    on the host while the exchange itself runs in a container, sharing a
    volume for ``data/``. The container's source-tree/installed default is a
    container-local path that usually doesn't exist on the host, even though
    the same data is reachable at some other path via the shared volume.
    Tiers 2-3 are used as-is when they resolve to a directory that actually
    exists — nothing changes for a normal single-machine run. Only when it
    does not exist does tier 4 kick in: ``./data`` under the current
    directory, on the theory that a host process is typically launched from
    the repo/deploy root where the shared volume is mounted. If tier 4 also
    comes up empty, the tier-2..3 result is kept (so every path stays a
    valid, if missing, ``Path``) and a one-line warning is printed to
    stderr — deliberately not through the ``log.warning()``/pm-log-srv
    machinery other warnings use here, since that can be silently routed
    away from the terminal the operator is actually watching, defeating the
    point of a warning about a local path problem.
"""

import os
import sys
from pathlib import Path

from edumatcher.data_dir import data_dir_preference


def env_port(name: str, default: int) -> int:
    """Read a TCP port from environment variable *name*, or *default*.

    ``int()`` alone let ``5561x`` stop every command with a traceback naming
    no variable, and passed ``99999`` on to fail later as a ZeroMQ bind error
    (Config Loading review 2026-12, C6).
    """
    raw = os.getenv(name)
    if raw is None:
        return default
    try:
        port = int(raw)
    except ValueError:
        port = 0
    if not 1 <= port <= 65535:
        raise ValueError(f"{name} must be a TCP port 1-65535, got {raw!r}")
    return port


# ---------------------------------------------------------------------------
# ZMQ endpoints
# ---------------------------------------------------------------------------
# Index process endpoints
EDUMATCHER_INDEX_BIND_HOST = os.getenv("EDUMATCHER_INDEX_BIND_HOST", "127.0.0.1")
EDUMATCHER_ENGINE_HOST = os.getenv("EDUMATCHER_ENGINE_HOST", "127.0.0.1")
EDUMATCHER_INDEX_PUB_PORT = env_port("EDUMATCHER_INDEX_PUB_PORT", 5558)
EDUMATCHER_INDEX_PULL_PORT = env_port("EDUMATCHER_INDEX_PULL_PORT", 5559)

INDEX_PUB_ADDR = f"tcp://{EDUMATCHER_INDEX_BIND_HOST}:{EDUMATCHER_INDEX_PUB_PORT}"
INDEX_PULL_ADDR = f"tcp://{EDUMATCHER_INDEX_BIND_HOST}:{EDUMATCHER_INDEX_PULL_PORT}"

# Connect-side addresses for clients subscribing/sending to pm-index
INDEX_PUB_CONNECT_ADDR = f"tcp://{EDUMATCHER_ENGINE_HOST}:{EDUMATCHER_INDEX_PUB_PORT}"
INDEX_PULL_CONNECT_ADDR = f"tcp://{EDUMATCHER_ENGINE_HOST}:{EDUMATCHER_INDEX_PULL_PORT}"

# Engine bus endpoints. EDUMATCHER_ENGINE_BIND_HOST controls where pm-engine
# itself binds these three sockets (default 127.0.0.1, matching every
# process's existing loopback-only behaviour); EDUMATCHER_ENGINE_HOST controls
# where every other process — gateways, board, viewer, scheduler, and the
# rest — connects to reach them, exactly mirroring the index pair above.
# EDUMATCHER_ENGINE_HOST already exists for the index connect addresses and
# defaults to 127.0.0.1, so nothing downstream changes value unless one or
# both variables are set.
EDUMATCHER_ENGINE_BIND_HOST = os.getenv("EDUMATCHER_ENGINE_BIND_HOST", "127.0.0.1")

ENGINE_PULL_BIND_ADDR = f"tcp://{EDUMATCHER_ENGINE_BIND_HOST}:5555"
ENGINE_PUB_BIND_ADDR = f"tcp://{EDUMATCHER_ENGINE_BIND_HOST}:5556"
DROP_COPY_PUB_BIND_ADDR = f"tcp://{EDUMATCHER_ENGINE_BIND_HOST}:5557"

# Connect-side addresses for clients sending to / subscribing from pm-engine
ENGINE_PULL_ADDR = f"tcp://{EDUMATCHER_ENGINE_HOST}:5555"  # engine receives orders here
ENGINE_PUB_ADDR = (
    f"tcp://{EDUMATCHER_ENGINE_HOST}:5556"  # engine publishes all events here
)
DROP_COPY_PUB_ADDR = f"tcp://{EDUMATCHER_ENGINE_HOST}:5557"  # engine drop-copy feed (per-participant fills)

# pm-market-sim endpoints: true values and heartbeat out (PUB), instructor
# commands in (PULL). Off the engine bus on purpose, and loopback by default:
# nothing a student's client reaches carries a true value.
EDUMATCHER_SIM_BIND_HOST = os.getenv("EDUMATCHER_SIM_BIND_HOST", "127.0.0.1")
EDUMATCHER_SIM_PUB_PORT = env_port("EDUMATCHER_SIM_PUB_PORT", 5553)
EDUMATCHER_SIM_PULL_PORT = env_port("EDUMATCHER_SIM_PULL_PORT", 5554)
SIM_PUB_BIND_ADDR = f"tcp://{EDUMATCHER_SIM_BIND_HOST}:{EDUMATCHER_SIM_PUB_PORT}"
SIM_PULL_BIND_ADDR = f"tcp://{EDUMATCHER_SIM_BIND_HOST}:{EDUMATCHER_SIM_PULL_PORT}"
SIM_PUB_ADDR = f"tcp://{EDUMATCHER_ENGINE_HOST}:{EDUMATCHER_SIM_PUB_PORT}"
SIM_PULL_ADDR = f"tcp://{EDUMATCHER_ENGINE_HOST}:{EDUMATCHER_SIM_PULL_PORT}"

# pm-stats healthcheck endpoint: a REP socket pm-stats binds purely so
# `pm-stats-cli health` can confirm the recorder's receive loop itself is
# alive and pumping, not just that its process exists (pgrep) or that its
# database file is readable. Bind/connect hosts mirror the index/sim pairs
# above: EDUMATCHER_ENGINE_HOST is the same "where the core services live"
# variable every other connect-side address here already uses. Port 5561 is
# the first free one above the 5553-5560 core/gateway block (deployment/
# docker/Dockerfile's EXPOSE list and compose.yaml's port mappings) --5560
# is already pm-balf-gwy's.
EDUMATCHER_STATS_BIND_HOST = os.getenv("EDUMATCHER_STATS_BIND_HOST", "127.0.0.1")
EDUMATCHER_STATS_HEALTH_PORT = env_port("EDUMATCHER_STATS_HEALTH_PORT", 5561)
STATS_HEALTH_BIND_ADDR = (
    f"tcp://{EDUMATCHER_STATS_BIND_HOST}:{EDUMATCHER_STATS_HEALTH_PORT}"
)
STATS_HEALTH_ADDR = f"tcp://{EDUMATCHER_ENGINE_HOST}:{EDUMATCHER_STATS_HEALTH_PORT}"

# pm-audit healthcheck endpoint: the same REP-socket ping as pm-stats' above,
# so `pm-audit-cli health` can confirm the recorder's receive loop is alive
# rather than just that its process exists or its log file is writable.
# Port 5562 is the next free one after pm-stats' 5561.
EDUMATCHER_AUDIT_BIND_HOST = os.getenv("EDUMATCHER_AUDIT_BIND_HOST", "127.0.0.1")
EDUMATCHER_AUDIT_HEALTH_PORT = env_port("EDUMATCHER_AUDIT_HEALTH_PORT", 5562)
AUDIT_HEALTH_BIND_ADDR = (
    f"tcp://{EDUMATCHER_AUDIT_BIND_HOST}:{EDUMATCHER_AUDIT_HEALTH_PORT}"
)
AUDIT_HEALTH_ADDR = f"tcp://{EDUMATCHER_ENGINE_HOST}:{EDUMATCHER_AUDIT_HEALTH_PORT}"

# pm-clearing healthcheck endpoint: the same REP-socket ping again, for
# `pm-clearing-cli health`. Port 5563 follows pm-audit's 5562.
EDUMATCHER_CLEARING_BIND_HOST = os.getenv("EDUMATCHER_CLEARING_BIND_HOST", "127.0.0.1")
EDUMATCHER_CLEARING_HEALTH_PORT = env_port("EDUMATCHER_CLEARING_HEALTH_PORT", 5563)
CLEARING_HEALTH_BIND_ADDR = (
    f"tcp://{EDUMATCHER_CLEARING_BIND_HOST}:{EDUMATCHER_CLEARING_HEALTH_PORT}"
)
CLEARING_HEALTH_ADDR = (
    f"tcp://{EDUMATCHER_ENGINE_HOST}:{EDUMATCHER_CLEARING_HEALTH_PORT}"
)

# pm-index healthcheck endpoint: the same REP-socket ping again, for
# `pm-index-cli health`. pm-index already has its own bind host for 5558/5559
# (EDUMATCHER_INDEX_BIND_HOST above), so the health socket uses it too. Port
# 5564 follows pm-clearing's 5563 and is the last free one before 5565.
EDUMATCHER_INDEX_HEALTH_PORT = env_port("EDUMATCHER_INDEX_HEALTH_PORT", 5564)
INDEX_HEALTH_BIND_ADDR = (
    f"tcp://{EDUMATCHER_INDEX_BIND_HOST}:{EDUMATCHER_INDEX_HEALTH_PORT}"
)
INDEX_HEALTH_ADDR = f"tcp://{EDUMATCHER_ENGINE_HOST}:{EDUMATCHER_INDEX_HEALTH_PORT}"

# ---------------------------------------------------------------------------
# Service-layer bind host
# ---------------------------------------------------------------------------
# The client-facing listeners — pm-alf-gwy, pm-balf-gwy, pm-md-gwy,
# pm-ralf-gwy, pm-dc-gwy, pm-log-srv and pm-api-gwy — take their bind address
# from engine_config.yaml, defaulting to 0.0.0.0. This variable overrides all
# of them at once, which is what a container or a locked-down host needs:
# one setting rather than an edit to every section of a deployed artifact.
#
# It completes the pair with EDUMATCHER_ENGINE_BIND_HOST above, so both planes
# are steered the same way:
#
#   core plane    5555-5559   EDUMATCHER_ENGINE_BIND_HOST / _INDEX_BIND_HOST
#   service layer the rest    EDUMATCHER_GATEWAY_BIND_HOST, or per-section YAML
#
# Precedence for a service listener is: an explicit --host flag where the
# process has one, then this variable, then engine_config.yaml, then the
# 0.0.0.0 default. Unset (the normal case) changes nothing.
EDUMATCHER_GATEWAY_BIND_HOST = os.getenv("EDUMATCHER_GATEWAY_BIND_HOST") or None

#: The value a service-layer listener binds when its section says nothing.
DEFAULT_GATEWAY_BIND_HOST = "0.0.0.0"


def resolve_gateway_bind_host(configured: str | None = None) -> str:
    """Return the bind host a service-layer listener should use.

    ``configured`` is whatever engine_config.yaml asked for, or ``None`` when
    the section is absent. The environment wins so that one variable can open
    or close every client-facing socket without rewriting a deployed
    configuration.
    """
    if EDUMATCHER_GATEWAY_BIND_HOST:
        return EDUMATCHER_GATEWAY_BIND_HOST
    return configured if configured else DEFAULT_GATEWAY_BIND_HOST


# ---------------------------------------------------------------------------
# Data directory resolution
# ---------------------------------------------------------------------------
# The preference itself lives in data_dir.py: importing this module resolves
# (and may warn about) the directory, which pm-setup must not do before
# creating it.


def _resolve_data_dir() -> Path:
    _candidate, _source = data_dir_preference()

    if _candidate.exists():
        return _candidate

    # A directory the operator named is the data directory even before it
    # exists: a command that creates data (pm-config-deploy) creates it, and
    # one that reads data fails on its own missing file. Replacing it with
    # ./data sent pm-config-deploy's artifact into the wrong directory (L049).
    if _source == "EDUMATCHER_DATA_DIR":
        print(
            f"[edumatcher] WARNING: EDUMATCHER_DATA_DIR={_candidate} does not "
            "exist; run pm-setup first",
            file=sys.stderr,
        )
        return _candidate

    # The default directory does not exist on THIS host, e.g. a display tool
    # run on the host side of a host/container split. Try the current
    # working directory as a last resort before giving up, since that's
    # typically where a host process sharing the container's data volume is
    # launched from.
    _cwd_candidate = Path.cwd() / "data"
    if _cwd_candidate.exists():
        print(
            f"[edumatcher] WARNING: data directory from {_source} "
            f"({_candidate}) not found; using ./data found in the current "
            f"directory ({_cwd_candidate}) instead.",
            file=sys.stderr,
        )
        return _cwd_candidate

    print(
        f"[edumatcher] WARNING: data directory from {_source} "
        f"({_candidate}) not found, and no ./data in the current directory "
        f"either. Using {_candidate} anyway — set EDUMATCHER_DATA_DIR to "
        "the correct path if this is wrong.",
        file=sys.stderr,
    )
    return _candidate


DATA_DIR = _resolve_data_dir()


def resolve_data_path(path: str | os.PathLike[str] | Path) -> Path:
    """Resolve a configured relative path inside the shared data directory.

    Generated configs historically spell paths as ``data/stats.db``. In a
    source checkout that means ``src/data/stats.db``, not a working-directory
    relative ``data/stats.db``. Absolute paths remain explicit overrides.
    """
    candidate = Path(path).expanduser()
    if candidate.is_absolute():
        return candidate
    parts = candidate.parts
    if parts and parts[0] == "data":
        parts = parts[1:]
    return DATA_DIR.joinpath(*parts)


GTC_ORDERS_FILE = DATA_DIR / "gtc_orders.json"
GTC_COMBOS_FILE = DATA_DIR / "gtc_combos.json"
BOOK_STATS_FILE = DATA_DIR / "book_stats.json"
#: The schedule day of the engine's last PRE_OPEN: which session the resting
#: DAY orders belong to (X62).
SCHEDULE_DAY_FILE = DATA_DIR / "schedule_day.json"
RUN_SEQ_FILE = DATA_DIR / "engine_run_seq.json"
AUDIT_LOG_FILE = DATA_DIR / "audit.log"
AUDIT_INDEX_DB_FILE = DATA_DIR / "audit_index.db"
#: pm-audit-replay's episode index. Separate from the event index above
#: because the two have different lifecycles: the event index is
#: append-only, while the episode index is derived and is rebuilt
#: whenever the reconstruction rules change.
AUDIT_REPLAY_DB_FILE = DATA_DIR / "audit_replay.db"
#: The Audit GUI's derivative store: evidence snapshots and what is built
#: from them (decision D1). Never the evidence itself.
AUDIT_GUI_DIR = DATA_DIR / "audit-gui"
CLEARING_DB_FILE = DATA_DIR / "clearing.db"
STATS_DB_FILE = DATA_DIR / "stats.db"
#: pm-eod's settlement ledger (cash balances per trader).
EOD_DB_FILE = DATA_DIR / "eod.db"
#: pm-eod's statements and summaries, one directory per trading date.  Not
#: ``DATA_DIR / "eod"``: the engine archives its persistence files there.
SETTLEMENT_DIR = DATA_DIR / "settlement"
LOG_DB_FILE = DATA_DIR / "log.db"
#: pm-monitor's history for the operator dashboard (WP-B4).
METRICS_DB_FILE = DATA_DIR / "metrics.db"
LOG_FALLBACK_DIR = DATA_DIR / "logs"

# ---------------------------------------------------------------------------
# pm-log-srv (LALF log server) endpoint
# ---------------------------------------------------------------------------
# See docs-design/EduMatcher-log-srv.md for the full design and the LALF
# protocol (§15). Only a host/port default lives here, matching how
# ENGINE_PULL_ADDR/ENGINE_PUB_ADDR are plain module-level constants rather
# than going through the YAML config loader — pm-log-srv's own config.py
# (mirroring md_gateway/config.py) is the actual source of truth for a
# running server; this default is only used when no engine_config.yaml
# log_server: block and no CLI override are present.
LOG_SRV_HOST = "127.0.0.1"
LOG_SRV_PORT = 5600

# LALF-PS (the ZeroMQ log distribution interface) endpoints. pm-log-srv binds
# both: a PUB socket that carries every outbound stream/notify/backfill/ack
# message, and a PULL socket that receives subscriber control requests. The
# split mirrors pm-index's own INDEX_PUB_ADDR/INDEX_PULL_ADDR pair exactly, so
# a subscriber written against pm-index needs no new socket vocabulary. Ports
# are deliberately adjacent to LOG_SRV_PORT so the whole log subsystem occupies
# one contiguous 5600-5602 block.
LOG_SRV_PUB_PORT = 5601
LOG_SRV_PULL_PORT = 5602
LOG_SRV_PUB_ADDR = f"tcp://{LOG_SRV_HOST}:{LOG_SRV_PUB_PORT}"
LOG_SRV_PULL_ADDR = f"tcp://{LOG_SRV_HOST}:{LOG_SRV_PULL_PORT}"

# ---------------------------------------------------------------------------
# pm-monitor (health collector) endpoints
# ---------------------------------------------------------------------------
# See docs-design/EduMatcher-Operator-Dashboard.md. pm-monitor binds a PULL
# socket that receives every process's health.beacon and a PUB socket that
# carries health.snapshot/health.event to the dashboard bridge. As with the
# LOG_SRV_* constants above, these are only defaults: the compiled `monitor`
# section (edumatcher.monitor.config.MonitorConfig) is the source of truth for
# a running process. 5610/5611 sit clear of the 5600-5602 log block so that
# block keeps room to grow.
MONITOR_HOST = "127.0.0.1"
MONITOR_PULL_PORT = 5610
MONITOR_PUB_PORT = 5611


# ---------------------------------------------------------------------------
# Engine configuration file resolution
# ---------------------------------------------------------------------------
# Derived from DATA_DIR with no per-process override, and deliberately so.
# While a --config flag and an EDUMATCHER_CONFIG variable existed, any single
# process could be pointed at a different file from the rest of the exchange.
# That failed quietly: pm-md-gwy started with an empty symbol universe and
# looked healthy, while the engine ran the ten symbols the operator expected.
# One data directory is one exchange instance, exactly as it already is for
# stats.db, log.db and audit.log — so a mistake now detaches a process from
# its logs and statistics too, and is noticed immediately.
#
# ref_data/ holds *deployed* configuration, not authored configuration. The
# YAML kept under version control is the source; a deploy step validates and
# copies it here. Nothing at runtime accepts a path.
REF_DATA_DIR = DATA_DIR / "ref_data"
ENGINE_CONFIG_FILE = REF_DATA_DIR / "engine_config.yaml"
# What every process actually reads: the compiled artifact, with all defaults
# resolved and all validation already done. The YAML beside it is the source it
# was built from, kept for provenance and for recompiling.
COMPILED_CONFIG_FILE = REF_DATA_DIR / "engine_config.json"

# ---------------------------------------------------------------------------
# Misc
# ---------------------------------------------------------------------------
ORDERBOOK_DEPTH = 10  # top-N levels shown in viewer
CLEARING_PRINT_EVERY = 10  # print P&L table every N trades
