"""
engine/config_loader.py — load and validate engine_config.yaml.

Returned structure:
    EngineConfig
        .symbols: dict[str, SymbolConfig]
        .market_maker_combos: list[ComboSeedConfig]

    SymbolConfig
        .name:              str
        .outstanding_shares: int | None
        .last_buy_price:    float | None
        .last_sell_price:   float | None
        .market_maker_quotes: list[MMQuoteSeed]

Every price in the YAML is display money. This module is the only place that
converts one to ticks, and it converts exactly: a price that is not a multiple
of its symbol's tick size is a config error, not something to round off.
"""

from __future__ import annotations

from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any, Optional


from edumatcher.config import resolve_data_path
from edumatcher.config_coerce import as_bool, as_float, as_int
from edumatcher.config_include import load_config_mapping
from edumatcher.models.combo import ComboLeg, ComboType
from edumatcher.models.participant import DisconnectBehaviour, ParticipantRole
from edumatcher.models.quote import QuoteRefreshPolicy
from edumatcher.models.order import TIF, SmpAction
from edumatcher.models.price import TickViolation, to_ticks_exact_at
from edumatcher.models.mm_obligation import MarketMakerObligation

# Imported at runtime, not under TYPE_CHECKING: the compiled-config codec
# resolves these annotations with typing.get_type_hints(), which needs the
# names present in this module's namespace. Neither module imports this one,
# so there is no cycle to avoid.
from edumatcher.engine.collar import CollarConfig
from edumatcher.engine.order_limits import OrderLimitsConfig
from edumatcher.engine.circuit_breaker import (
    CircuitBreakerConfig,
    ExpansionLevel,
    ReopeningConfig,
)

_DEFAULT_MM_MAX_SPREAD_TICKS = 20
_DEFAULT_MM_MIN_QTY = 100
_DEFAULT_SNAPSHOT_INTERVAL_SEC = 0.5
# How often to republish the indicative uncross during a call phase. One
# second because price formation under an imbalance is something a reader
# watches change, and a slower cadence would show it as a series of jumps
# rather than as a process. Bounded work either way: one pass over the books
# per interval, regardless of how heavy order entry is.
_DEFAULT_AUCTION_INDICATIVE_INTERVAL_SEC = 1.0
_DEFAULT_QUOTE_HISTORY_MAXLEN = 30
_DEFAULT_DROP_COPY_BUFFER_SIZE = 10_000
_DEFAULT_RECENT_TRADES_MAXLEN = 20
_DEFAULT_DEPTH_SNAPSHOT_TOLERANCE_TICKS = 100
_DEFAULT_CB_LEVELS: dict[str, dict[str, Any]] = {
    "L1": {"price_shift_pct": 0.07, "halt_duration_ns": 300_000_000_000},
    "L2": {"price_shift_pct": 0.13, "halt_duration_ns": 900_000_000_000},
    "L3": {"price_shift_pct": 0.20, "halt_duration_ns": None},
}


DEFAULT_COUNTRY = "Sweden"

#: IANA timezone name every process bucketing events into a trading day
#: (pm-stats, pm-clearing, ...) must use. The single, ubiquitous source —
#: no process reads its own CLI override any more. Matches DEFAULT_COUNTRY.
DEFAULT_SESSION_TIMEZONE = "Europe/Stockholm"

#: Longest circuit-breaker level name a config may declare. Matches the
#: `max_len` `spec/messages/circuit_breaker.yaml` puts on `halt.level`, which
#: carries this name to every subscriber.
_MAX_CB_LEVEL_NAME = 32


def _int(raw: object) -> int:
    """``int()`` that refuses a bool and a fraction (L024). The ValueError
    lands in the caller's ``except``, which names the field."""
    return as_int(raw, "value")


def _float(raw: object) -> float:
    """``float()`` that refuses a bool and NaN/inf: ``nan <= 0`` is False."""
    return as_float(raw, "value")


def _config_ticks(price: float, tick_decimals: int, symbol: str, where: str) -> int:
    """Convert a display price from the config file to ticks, exactly.

    ``to_ticks_exact`` cannot be used here: it resolves the scale from the
    tick registry, and the registry is populated from this very config, so
    while the file is being read every symbol still answers the two-decimal
    default. The declared ``tick_decimals`` is passed in instead.

    ``where`` is the dotted config path, so an off-grid price reads like every
    other validation failure in this module rather than like an engine crash.
    """
    try:
        return to_ticks_exact_at(price, tick_decimals, symbol)
    except TickViolation as exc:
        raise ValueError(
            f"{where}: {price} is not a multiple of {symbol}'s tick size "
            f"{exc.tick_size:.{tick_decimals}f} (tick_decimals={tick_decimals})"
        ) from exc


def _parse_reopening(raw: Any, where: str) -> ReopeningConfig:
    """Build a ReopeningConfig from an already-merged ``reopening`` mapping.

    ``where`` names the owning block for error messages — either
    ``circuit_breaker_defaults`` or ``symbols.<SYM>.circuit_breaker``.
    """
    if raw is None:
        return ReopeningConfig()
    if not isinstance(raw, dict):
        raise ValueError(f"'{where}.reopening' must be a mapping")

    defaults = ReopeningConfig()

    enabled = raw.get("enabled", defaults.enabled)
    if not isinstance(enabled, bool):
        raise ValueError(f"'{where}.reopening.enabled' must be a boolean")

    try:
        initial_band_pct = _float(
            raw.get("initial_band_pct", defaults.initial_band_pct)
        )
    except (TypeError, ValueError) as exc:
        raise ValueError(
            f"'{where}.reopening.initial_band_pct' must be numeric"
        ) from exc
    if not (0 < initial_band_pct < 1):
        raise ValueError(f"'{where}.reopening.initial_band_pct' must be in (0, 1)")

    try:
        random_end_max_ns = _int(
            raw.get("random_end_max_ns", defaults.random_end_max_ns)
        )
    except (TypeError, ValueError) as exc:
        raise ValueError(
            f"'{where}.reopening.random_end_max_ns' must be an integer"
        ) from exc
    if random_end_max_ns < 0:
        raise ValueError(f"'{where}.reopening.random_end_max_ns' must be >= 0")

    seed_raw = raw.get("random_seed")
    if seed_raw is None:
        random_seed: int | None = None
    else:
        try:
            random_seed = _int(seed_raw)
        except (TypeError, ValueError) as exc:
            raise ValueError(
                f"'{where}.reopening.random_seed' must be an integer or null"
            ) from exc

    expansions_raw = raw.get("expansions")
    if expansions_raw is None:
        expansions = list(defaults.expansions)
    else:
        if not isinstance(expansions_raw, list) or not expansions_raw:
            raise ValueError(f"'{where}.reopening.expansions' must be a non-empty list")
        expansions = []
        for idx, rung_raw in enumerate(expansions_raw):
            path = f"{where}.reopening.expansions[{idx}]"
            if not isinstance(rung_raw, dict):
                raise ValueError(f"'{path}' must be a mapping")
            try:
                widen_pct = _float(rung_raw["widen_pct"])
            except KeyError as exc:
                raise ValueError(f"'{path}.widen_pct' is required") from exc
            except (TypeError, ValueError) as exc:
                raise ValueError(f"'{path}.widen_pct' must be numeric") from exc
            if not (0 < widen_pct < 1):
                raise ValueError(f"'{path}.widen_pct' must be in (0, 1)")
            try:
                min_duration_ns = _int(rung_raw["min_duration_ns"])
            except KeyError as exc:
                raise ValueError(f"'{path}.min_duration_ns' is required") from exc
            except (TypeError, ValueError) as exc:
                raise ValueError(
                    f"'{path}.min_duration_ns' must be an integer"
                ) from exc
            if min_duration_ns <= 0:
                raise ValueError(f"'{path}.min_duration_ns' must be > 0")
            expansions.append(
                ExpansionLevel(widen_pct=widen_pct, min_duration_ns=min_duration_ns)
            )

    return ReopeningConfig(
        enabled=enabled,
        initial_band_pct=initial_band_pct,
        expansions=expansions,
        random_end_max_ns=random_end_max_ns,
        random_seed=random_seed,
    )


def normalize_hhmm(raw: object) -> str | None:
    """Normalize a schedule time to canonical ``"HH:MM"``, or ``None``.

    Accepts ``"HH:MM"`` strings and the integers PyYAML produces for
    *unquoted* sexagesimal values such as ``9:30`` (parsed as
    ``9 * 60 + 30 == 570`` minutes past midnight), recovering the documented
    but unquoted form rather than storing ``"570"``.

    This lives here rather than in pm-scheduler because the compiled artifact
    is where a schedule time is decided; a loader that stored the raw value
    and a consumer that normalised it would disagree about the same file.
    """
    # bool is a subclass of int — reject it explicitly.
    if isinstance(raw, bool):
        return None
    if isinstance(raw, int):
        if 0 <= raw < 24 * 60:
            return f"{raw // 60:02d}:{raw % 60:02d}"
        return None
    if isinstance(raw, str):
        parts = raw.strip().split(":")
        if len(parts) != 2:
            return None
        hh, mm = parts
        if not (hh.isdigit() and mm.isdigit()):
            return None
        hours, minutes = int(hh), int(mm)
        if 0 <= hours < 24 and 0 <= minutes < 60:
            return f"{hours:02d}:{minutes:02d}"
        return None
    return None


def _parse_day_schedule(raw: Any, label: str) -> DaySchedule:
    """Parse one schedule block (``weekdays``/``weekend``/a single day/
    ``holidays``) into a :class:`DaySchedule`.

    All five transition-time keys are required on any block that is present
    at all -- a partial block would send the engine an out-of-sequence
    transition, so this is a hard error rather than a default-fill (same
    strict-parsing style used throughout this module, e.g. the tick-price
    checks).
    """
    if not isinstance(raw, dict):
        raise ValueError(
            f"Engine config 'schedule.{label}' must be a mapping of the five "
            "transition-time fields"
        )
    missing = [key for key in _SCHEDULE_TIME_KEYS if key not in raw]
    if missing:
        raise ValueError(
            f"Engine config 'schedule.{label}' is missing required field(s): "
            f"{', '.join(missing)} (all five transition times are required)"
        )
    values: dict[str, str] = {}
    for key in _SCHEDULE_TIME_KEYS:
        normalized = normalize_hhmm(raw[key])
        if normalized is None:
            raise ValueError(
                f"Engine config 'schedule.{label}.{key}' is not a valid "
                f'"HH:MM" time: {raw[key]!r}'
            )
        values[key] = normalized
    return DaySchedule(**values)


@dataclass
class MMObligationPolicy:
    enforce_mm_obligation: bool = False
    mm_max_spread_ticks: int = _DEFAULT_MM_MAX_SPREAD_TICKS
    mm_min_qty: int = _DEFAULT_MM_MIN_QTY


@dataclass
class SymbolConfig:
    name: str
    level: str | None = None
    tick_decimals: int = 2
    outstanding_shares: int | None = None
    # Display money. Unlike the quote seeds and combo legs below, these have
    # two consumers that want different units - the engine converts them to
    # ticks for the book, pm-index reads them as money for a market cap - so
    # they stay in the unit the file declares and each converts for itself.
    last_buy_price: Optional[float] = None
    last_sell_price: Optional[float] = None
    market_maker_quotes: list[MMQuoteSeed] = field(default_factory=list)
    collar: Optional[CollarConfig] = None  # populated by load_engine_config()
    order_limits: Optional[OrderLimitsConfig] = (
        None  # populated by load_engine_config()
    )
    circuit_breaker: Optional[CircuitBreakerConfig] = (
        None  # populated by load_engine_config()
    )


@dataclass
class MMQuoteSeed:
    gateway_id: str
    bid_price_ticks: int
    ask_price_ticks: int
    bid_qty: int
    ask_qty: int
    tif: TIF = TIF.DAY
    quote_id: str | None = None
    seed_once: bool = (
        True  # if True, skip injection when this (gateway_id, symbol) pair
        # already has an active quote restored into QuoteIndex — see
        # docs-design/EduMatcher-Revised-Quote-Persistence.md §5.4
    )


@dataclass
class ComboSeedConfig:
    combo_id: str
    combo_type: ComboType = ComboType.AON
    tif: TIF = TIF.DAY
    legs: list[ComboLeg] = field(default_factory=list)


@dataclass
class IndexConfig:
    id: str
    description: str
    base_value: float = 1000.0
    publish_interval_sec: float = 1.0
    history_file: str = ""
    state_file: str = ""
    constituents: list[str] = field(default_factory=list)


@dataclass
class ParticipantConfig:
    id: str
    description: str = ""
    role: ParticipantRole = ParticipantRole.TRADER
    disconnect_behaviour: DisconnectBehaviour = DisconnectBehaviour.CANCEL_QUOTES_ONLY
    quote_refresh_policy: QuoteRefreshPolicy = QuoteRefreshPolicy.INACTIVATE_ON_ANY_FILL
    enforce_mm_obligation: bool = False
    mm_max_spread_ticks: int = _DEFAULT_MM_MAX_SPREAD_TICKS
    mm_min_qty: int = _DEFAULT_MM_MIN_QTY
    # Self-match-prevention action applied by default to this gateway's live
    # MM quote legs (QUOTE -> quote.new bid/ask orders). Does not affect
    # NEW/combo order entry, which already carries its own explicit
    # per-order SMP= field.
    smp_action: SmpAction = SmpAction.NONE
    # Per-symbol MM obligations — supersede the flat fields above when present.
    # Populated from the ``mm_obligations`` mapping in gateway config.
    mm_obligations: dict[str, MarketMakerObligation] = field(default_factory=dict)
    # Per-symbol MM enforcement policy used by quote checks.
    mm_obligation_policies: dict[str, MMObligationPolicy] = field(default_factory=dict)


# The seven weekday keys, in week order. Shared by every consumer that
# needs to enumerate a resolved schedule (scheduler, engine wire replies,
# config_show, console) so nothing else re-declares this ordering.
DAY_KEYS: tuple[str, ...] = ("mon", "tue", "wed", "thu", "fri", "sat", "sun")
_WEEKDAY_KEYS: tuple[str, ...] = ("mon", "tue", "wed", "thu", "fri")
_WEEKEND_KEYS: tuple[str, ...] = ("sat", "sun")

_SCHEDULE_TIME_KEYS: tuple[str, ...] = (
    "pre_open",
    "opening_auction_start",
    "continuous_start",
    "closing_auction_start",
    "closing_auction_end",
)


@dataclass(frozen=True)
class DaySchedule:
    """One resolved day's session timeline -- all five transition times."""

    pre_open: str
    opening_auction_start: str
    continuous_start: str
    closing_auction_start: str
    closing_auction_end: str


@dataclass
class ScheduleConfig:
    """Fully-resolved weekly session schedule.

    The ``weekdays``/``weekend`` shortcuts and individual per-day overrides
    in the YAML are all resolved right here, at parse time, into a plain
    7-day table (``days``, keyed by :data:`DAY_KEYS`) plus a separate
    ``holidays`` entry. Every consumer -- pm-scheduler, the engine's wire
    replies, pm-cverify, config_show, the console, both GUIs -- reads this
    resolved shape and never re-implements the shortcut-resolution rules
    itself (the same "resolve once" philosophy ``normalize_hhmm`` already
    applies to individual time values).

    A ``None`` entry (for a day or for ``holidays``) means the venue is
    CLOSED all day.
    """

    days: dict[str, "DaySchedule | None"] = field(
        default_factory=lambda: {key: None for key in DAY_KEYS}
    )
    holidays: "DaySchedule | None" = None


@dataclass
class LocaleConfig:
    """Where this exchange is -- its country and its session timezone."""

    #: Country whose bank-holiday calendar pm-scheduler runs against.
    #: Validated against python-holidays by the scheduler, which is the
    #: only consumer; the loader only checks it is a non-empty string.
    country: str = DEFAULT_COUNTRY
    #: IANA timezone name that every process bucketing events into a
    #: trading day (pm-stats, pm-clearing, ...) must use. Validated against
    #: zoneinfo by the loader.
    session_timezone: str = DEFAULT_SESSION_TIMEZONE


@dataclass
class EngineConfig:
    symbols: dict[str, SymbolConfig] = field(default_factory=dict)
    participants: dict[str, ParticipantConfig] = field(default_factory=dict)
    market_maker_combos: list[ComboSeedConfig] = field(default_factory=list)
    indices: list[IndexConfig] = field(default_factory=list)
    risk_control_levels: dict[str, dict[str, dict[str, Any]]] = field(
        default_factory=dict
    )
    default_risk_level: str | None = None
    global_mm_obligation_policy: MMObligationPolicy = field(
        default_factory=MMObligationPolicy
    )
    global_symbol_mm_obligation_policies: dict[str, MMObligationPolicy] = field(
        default_factory=dict
    )
    snapshot_interval_sec: float = _DEFAULT_SNAPSHOT_INTERVAL_SEC
    auction_indicative_interval_sec: float = _DEFAULT_AUCTION_INDICATIVE_INTERVAL_SEC
    quote_history_maxlen: int = _DEFAULT_QUOTE_HISTORY_MAXLEN
    drop_copy_buffer_size: int = _DEFAULT_DROP_COPY_BUFFER_SIZE
    recent_trades_maxlen: int = _DEFAULT_RECENT_TRADES_MAXLEN
    depth_snapshot_tolerance_ticks: int = _DEFAULT_DEPTH_SNAPSHOT_TOLERANCE_TICKS
    sessions_enabled: bool = False
    schedule: ScheduleConfig | None = None
    #: Where this exchange is: the country whose bank-holiday calendar
    #: pm-scheduler runs against, and the IANA timezone every process
    #: bucketing events into a trading day (pm-stats, pm-clearing, ...) uses.
    locale: LocaleConfig = field(default_factory=lambda: LocaleConfig())
    enforce_collars: bool = True
    enforce_circuit_breakers: bool = True
    #: When True (default), the engine refuses to start any symbol that has
    #: a MARKET_MAKER gateway but no market_maker_quotes seed (see
    #: ../../../docs/books/participant-guide/part-3-market-making/010-market-maker-quotes.md). Set to False to allow a
    #: MARKET_MAKER gateway to exist with a genuinely empty book at startup.
    #: When True (default), the engine refuses to start any symbol that has
    #: a MARKET_MAKER gateway but no market_maker_quotes seed (see
    #: ../../../docs/books/participant-guide/part-3-market-making/010-market-maker-quotes.md). Set to False to allow a
    #: MARKET_MAKER gateway to exist with a genuinely empty book at startup.
    require_mm_seed_quotes: bool = True
    #: This deployment is a simulation: nobody's real money is at stake.
    #: The engine itself does nothing different; tools that must never
    #: touch a real market (the scenario bots, ``pm-sim-scenarios``) refuse
    #: a configuration without it, and ``system.startup`` carries it in
    #: every audit trail.
    simulation: bool = False
    #: Sim time runs this many times faster than the wall clock (EM_SPEED).
    #: Every circuit-breaker duration is already divided by it, so a halt
    #: lasts its configured time in sim time. Only with ``simulation``.
    time_scale: int = 1
    #: Seeds the generator that picks each reopening call phase's random end.
    #: Engine-wide, so it lives here rather than on any one symbol. ``None``
    #: seeds from OS entropy; set an integer for reproducible demos and tests.
    reopening_random_seed: int | None = None

    @property
    def allowed_symbols(self) -> frozenset[str]:
        return frozenset(self.symbols)

    @property
    def allowed_participants(self) -> frozenset[str]:
        return frozenset(self.participants)


def _parse_gateway_default(
    node: object,
) -> tuple[DisconnectBehaviour, SmpAction]:
    """Resolve the top-level ``participant_defaults`` block.

    Returns the (disconnect_behaviour, smp_action) a ``participants`` entry
    inherits when it omits the key; absent keys fall back to the built-ins.
    """
    disconnect = DisconnectBehaviour.CANCEL_QUOTES_ONLY
    smp = SmpAction.NONE
    if node is None:
        return disconnect, smp
    if not isinstance(node, dict):
        raise ValueError("Engine config 'participant_defaults' must be a mapping")
    unknown = set(node) - {"disconnect_behaviour", "smp_action"}
    if unknown:
        raise ValueError(
            "Engine config 'participant_defaults' has unknown field(s): "
            f"{', '.join(sorted(str(k) for k in unknown))}"
        )
    if "disconnect_behaviour" in node:
        try:
            disconnect = DisconnectBehaviour(str(node["disconnect_behaviour"]).upper())
        except ValueError as exc:
            raise ValueError(
                "Engine config 'participant_defaults.disconnect_behaviour' is invalid"
            ) from exc
    if "smp_action" in node:
        try:
            smp = SmpAction(str(node["smp_action"]).upper())
        except ValueError as exc:
            raise ValueError(
                "Engine config 'participant_defaults.smp_action' is invalid"
            ) from exc
    return disconnect, smp


def is_known_timezone(name: str) -> bool:
    """Return True if *name* is 'UTC' or a zoneinfo-recognised IANA name."""
    if name.upper() == "UTC":
        return True
    try:
        from zoneinfo import ZoneInfo

        ZoneInfo(name)
        return True
    except Exception:
        return False


def load_engine_config(path: Path, time_scale: int | None = None) -> EngineConfig:
    """
    Parse *path* as YAML and return an EngineConfig.

    *time_scale*, when given, replaces the file's ``time_scale`` (the deploy
    step passes ``EM_SPEED`` this way).

    Raises
    ------
    FileNotFoundError  if the file does not exist.
    ValueError         if the YAML structure is invalid.
    """
    if not path.exists():
        raise FileNotFoundError(f"Engine config file not found: {path}")

    raw = load_config_mapping(path).data
    if time_scale is not None:
        raw = {**raw, "time_scale": time_scale}
    return engine_config_from_raw(raw)


def _scale_circuit_breaker(
    cb: CircuitBreakerConfig, time_scale: int
) -> CircuitBreakerConfig:
    """*cb* with every duration divided by *time_scale* (integer division).

    New objects throughout: symbols share the default expansion ladder. A
    duration that must be positive stays at least 1 ns; ``None`` (a halt for
    the rest of the day) stays ``None``.
    """

    def div(ns: int) -> int:
        return max(1, ns // time_scale)

    return replace(
        cb,
        reference_window_ns=div(cb.reference_window_ns),
        levels=[
            replace(
                lv,
                halt_duration_ns=(
                    None if lv.halt_duration_ns is None else div(lv.halt_duration_ns)
                ),
            )
            for lv in cb.levels
        ],
        reopening=replace(
            cb.reopening,
            random_end_max_ns=cb.reopening.random_end_max_ns // time_scale,
            expansions=[
                replace(e, min_duration_ns=div(e.min_duration_ns))
                for e in cb.reopening.expansions
            ],
        ),
    )


def engine_config_from_raw(raw: dict[str, Any]) -> EngineConfig:
    """Build an EngineConfig from an already-loaded config mapping.

    Raises ValueError if the structure is invalid. pm-cverifier calls this
    on the mapping it has already parsed, so it judges the file exactly as
    ``load_engine_config`` does.
    """
    symbols_raw = raw.get("symbols")
    if not isinstance(symbols_raw, dict):
        raise ValueError("Engine config must have a 'symbols' mapping")

    participants_raw = raw.get("participants")
    if not isinstance(participants_raw, list):
        raise ValueError("Engine config must have a 'participants' list")

    cb_defaults_raw = raw.get("circuit_breaker_defaults")
    if cb_defaults_raw is not None and not isinstance(cb_defaults_raw, dict):
        raise ValueError("Engine config 'circuit_breaker_defaults' must be a mapping")

    default_disconnect, default_smp = _parse_gateway_default(
        raw.get("participant_defaults")
    )

    mm_global_raw = raw.get("mm_obligation_defaults")
    mm_global_policy = MMObligationPolicy()
    mm_global_symbol_policies: dict[str, MMObligationPolicy] = {}
    if mm_global_raw is not None:
        if not isinstance(mm_global_raw, dict):
            raise ValueError("Engine config 'mm_obligation_defaults' must be a mapping")

        enforce_raw = mm_global_raw.get(
            "enforce_mm_obligation", mm_global_policy.enforce_mm_obligation
        )
        if not isinstance(enforce_raw, bool):
            raise ValueError(
                "Engine config 'mm_obligation_defaults.enforce_mm_obligation' must be a boolean"
            )
        mm_global_policy.enforce_mm_obligation = enforce_raw

        max_spread_raw = mm_global_raw.get(
            "mm_max_spread_ticks", mm_global_policy.mm_max_spread_ticks
        )
        min_qty_raw = mm_global_raw.get("mm_min_qty", mm_global_policy.mm_min_qty)
        try:
            mm_global_policy.mm_max_spread_ticks = _int(max_spread_raw)
        except (TypeError, ValueError) as exc:
            raise ValueError(
                "Engine config 'mm_obligation_defaults.mm_max_spread_ticks' must be an integer"
            ) from exc
        try:
            mm_global_policy.mm_min_qty = _int(min_qty_raw)
        except (TypeError, ValueError) as exc:
            raise ValueError(
                "Engine config 'mm_obligation_defaults.mm_min_qty' must be an integer"
            ) from exc
        if mm_global_policy.mm_max_spread_ticks <= 0:
            raise ValueError(
                "Engine config 'mm_obligation_defaults.mm_max_spread_ticks' must be > 0"
            )
        if mm_global_policy.mm_min_qty <= 0:
            raise ValueError(
                "Engine config 'mm_obligation_defaults.mm_min_qty' must be > 0"
            )

        mm_symbol_raw = mm_global_raw.get("symbols") or {}
        if not isinstance(mm_symbol_raw, dict):
            raise ValueError(
                "Engine config 'mm_obligation_defaults.symbols' must be a mapping"
            )
        for sym_raw, sym_cfg_raw in mm_symbol_raw.items():
            sym_name = str(sym_raw).upper()
            if not isinstance(sym_cfg_raw, dict):
                raise ValueError(
                    f"Engine config 'mm_obligation_defaults.symbols.{sym_name}' must be a mapping"
                )
            sym_enforce_raw = sym_cfg_raw.get(
                "enforce_mm_obligation", mm_global_policy.enforce_mm_obligation
            )
            if not isinstance(sym_enforce_raw, bool):
                raise ValueError(
                    f"Engine config 'mm_obligation_defaults.symbols.{sym_name}.enforce_mm_obligation' must be a boolean"
                )
            sym_max_raw = sym_cfg_raw.get(
                "mm_max_spread_ticks", mm_global_policy.mm_max_spread_ticks
            )
            sym_min_raw = sym_cfg_raw.get("mm_min_qty", mm_global_policy.mm_min_qty)
            try:
                sym_max = _int(sym_max_raw)
            except (TypeError, ValueError) as exc:
                raise ValueError(
                    f"Engine config 'mm_obligation_defaults.symbols.{sym_name}.mm_max_spread_ticks' must be an integer"
                ) from exc
            try:
                sym_min = _int(sym_min_raw)
            except (TypeError, ValueError) as exc:
                raise ValueError(
                    f"Engine config 'mm_obligation_defaults.symbols.{sym_name}.mm_min_qty' must be an integer"
                ) from exc
            if sym_max <= 0:
                raise ValueError(
                    f"Engine config 'mm_obligation_defaults.symbols.{sym_name}.mm_max_spread_ticks' must be > 0"
                )
            if sym_min <= 0:
                raise ValueError(
                    f"Engine config 'mm_obligation_defaults.symbols.{sym_name}.mm_min_qty' must be > 0"
                )
            mm_global_symbol_policies[sym_name] = MMObligationPolicy(
                enforce_mm_obligation=sym_enforce_raw,
                mm_max_spread_ticks=sym_max,
                mm_min_qty=sym_min,
            )

    risk_controls_raw = raw.get("risk_controls")
    risk_control_levels: dict[str, dict[str, Any]] = {}
    default_risk_level: str | None = None
    if risk_controls_raw is not None:
        if not isinstance(risk_controls_raw, dict):
            raise ValueError("Engine config 'risk_controls' must be a mapping")

        default_level_raw = risk_controls_raw.get("default_level")
        if default_level_raw is not None:
            if not isinstance(default_level_raw, str) or not default_level_raw.strip():
                raise ValueError(
                    "Engine config 'risk_controls.default_level' must be a non-empty string"
                )
            default_risk_level = default_level_raw.strip().upper()

        levels_raw = risk_controls_raw.get("levels") or {}
        if not isinstance(levels_raw, dict):
            raise ValueError("Engine config 'risk_controls.levels' must be a mapping")

        for level_name_raw, level_cfg_raw in levels_raw.items():
            level_name = str(level_name_raw).strip().upper()
            if not level_name:
                raise ValueError(
                    "Engine config 'risk_controls.levels' contains an empty level name"
                )
            if not isinstance(level_cfg_raw, dict):
                raise ValueError(
                    f"Engine config 'risk_controls.levels.{level_name}' must be a mapping"
                )

            level_collar_raw = level_cfg_raw.get("collar")
            if level_collar_raw is not None and not isinstance(level_collar_raw, dict):
                raise ValueError(
                    f"Engine config 'risk_controls.levels.{level_name}.collar' must be a mapping"
                )

            if level_cfg_raw.get("order_limits") is not None:
                raise ValueError(
                    f"Engine config 'risk_controls.levels.{level_name}.order_limits' is not supported; set order_limits on each symbol instead"
                )

            level_cb_raw = level_cfg_raw.get("circuit_breaker")
            if level_cb_raw is not None:
                raise ValueError(
                    f"Engine config 'risk_controls.levels.{level_name}.circuit_breaker' is no longer supported; use top-level 'circuit_breaker_defaults'"
                )

            risk_control_levels[level_name] = {
                "collar": dict(level_collar_raw or {}),
            }

        if (
            default_risk_level is not None
            and default_risk_level not in risk_control_levels
        ):
            raise ValueError(
                "Engine config 'risk_controls.default_level' must reference a key in 'risk_controls.levels'"
            )

    symbols: dict[str, SymbolConfig] = {}
    for sym, cfg in symbols_raw.items():
        sym = str(sym).upper()
        if cfg is None:
            cfg = {}
        if not isinstance(cfg, dict):
            raise ValueError(f"Config for symbol '{sym}' must be a mapping")

        level_raw = cfg.get("level")
        level: str | None
        if level_raw is not None:
            if not isinstance(level_raw, str) or not level_raw.strip():
                raise ValueError(f"Symbol '{sym}': level must be a non-empty string")
            level = level_raw.strip().upper()
        else:
            level = default_risk_level
        if level is not None and level not in risk_control_levels:
            raise ValueError(
                f"Symbol '{sym}': level '{level}' is not defined in risk_controls.levels"
            )
        level_cfg = risk_control_levels[level] if level is not None else {}

        lbp = cfg.get("last_buy_price")
        lsp = cfg.get("last_sell_price")
        tick_decimals = cfg.get("tick_decimals", 2)
        outstanding_shares_raw = cfg.get("outstanding_shares")
        mm_quotes_raw = cfg.get("market_maker_quotes") or []

        try:
            tick_decimals = _int(tick_decimals)
        except TypeError, ValueError:
            raise ValueError(f"Symbol '{sym}': tick_decimals must be an integer")
        if not (0 <= tick_decimals <= 8):
            raise ValueError(f"Symbol '{sym}': tick_decimals must be in range 0..8")

        if lbp is not None:
            try:
                lbp = _float(lbp)
            except TypeError, ValueError:
                raise ValueError(f"Symbol '{sym}': last_buy_price must be a number")
            # Converted only to reject a price the symbol's grid cannot
            # represent; the value kept is the display price.
            _config_ticks(lbp, tick_decimals, sym, f"Symbol '{sym}': last_buy_price")
        if lsp is not None:
            try:
                lsp = _float(lsp)
            except TypeError, ValueError:
                raise ValueError(f"Symbol '{sym}': last_sell_price must be a number")
            _config_ticks(lsp, tick_decimals, sym, f"Symbol '{sym}': last_sell_price")
        outstanding_shares: int | None = None
        if outstanding_shares_raw is not None:
            try:
                outstanding_shares = _int(outstanding_shares_raw)
            except TypeError, ValueError:
                raise ValueError(
                    f"Symbol '{sym}': outstanding_shares must be a positive integer"
                )
            if outstanding_shares <= 0:
                raise ValueError(f"Symbol '{sym}': outstanding_shares must be > 0")

        if not isinstance(mm_quotes_raw, list):
            raise ValueError(f"Symbol '{sym}': market_maker_quotes must be a list")

        mm_quotes: list[MMQuoteSeed] = []
        for i, quote_raw in enumerate(mm_quotes_raw):
            if not isinstance(quote_raw, dict):
                raise ValueError(
                    f"Symbol '{sym}': market_maker_quotes[{i}] must be a mapping"
                )

            gateway_id_raw = quote_raw.get("gateway_id")
            if not isinstance(gateway_id_raw, str) or not gateway_id_raw.strip():
                raise ValueError(
                    f"Symbol '{sym}': market_maker_quotes[{i}].gateway_id must be a non-empty string"
                )
            gateway_id = gateway_id_raw.strip().upper()

            where = f"Symbol '{sym}': market_maker_quotes[{i}]"
            try:
                bid_price = as_float(quote_raw["bid_price"], f"{where}.bid_price")
                ask_price = as_float(quote_raw["ask_price"], f"{where}.ask_price")
                bid_qty = as_int(quote_raw["bid_qty"], f"{where}.bid_qty")
                ask_qty = as_int(quote_raw["ask_qty"], f"{where}.ask_qty")
                tif = TIF(str(quote_raw.get("tif", TIF.DAY.value)).upper())
            except (KeyError, TypeError, ValueError) as exc:
                raise ValueError(f"{where} is invalid: {exc}") from exc

            quote_id_raw = quote_raw.get("quote_id")
            if quote_id_raw is not None and not isinstance(quote_id_raw, str):
                raise ValueError(
                    f"Symbol '{sym}': market_maker_quotes[{i}].quote_id must be a string"
                )
            quote_id = quote_id_raw.strip() if isinstance(quote_id_raw, str) else None
            if quote_id == "":
                quote_id = None

            if bid_qty <= 0 or ask_qty <= 0:
                raise ValueError(
                    f"Symbol '{sym}': market_maker_quotes[{i}] quantities must be positive"
                )
            if bid_price >= ask_price:
                raise ValueError(
                    f"Symbol '{sym}': market_maker_quotes[{i}] requires bid_price < ask_price"
                )

            seed_once = as_bool(quote_raw.get("seed_once", True), f"{where}.seed_once")

            mm_quotes.append(
                MMQuoteSeed(
                    gateway_id=gateway_id,
                    bid_price_ticks=_config_ticks(
                        bid_price,
                        tick_decimals,
                        sym,
                        f"Symbol '{sym}': market_maker_quotes[{i}].bid_price",
                    ),
                    ask_price_ticks=_config_ticks(
                        ask_price,
                        tick_decimals,
                        sym,
                        f"Symbol '{sym}': market_maker_quotes[{i}].ask_price",
                    ),
                    bid_qty=bid_qty,
                    ask_qty=ask_qty,
                    tif=tif,
                    quote_id=quote_id,
                    seed_once=seed_once,
                )
            )

        # --- Optional collar section -------------------------------------------
        collar_cfg: Optional[CollarConfig] = None
        collar_raw = cfg.get("collar")
        if collar_raw is not None and not isinstance(collar_raw, dict):
            raise ValueError(f"Symbol '{sym}': collar must be a mapping")
        level_collar = level_cfg.get("collar")
        effective_collar_raw: dict[str, Any] | None = None
        if level_collar is not None or collar_raw is not None:
            effective_collar_raw = {}
            if isinstance(level_collar, dict):
                effective_collar_raw.update(level_collar)
            if isinstance(collar_raw, dict):
                effective_collar_raw.update(collar_raw)

        if effective_collar_raw is not None:
            from edumatcher.engine.collar import CollarConfig

            try:
                collar_cfg = CollarConfig(
                    symbol=sym,
                    reference_price=0,  # populated in Engine._load_config()
                    static_band_pct=float(
                        effective_collar_raw.get("static_band_pct", 0.20)
                    ),
                    dynamic_band_pct=float(
                        effective_collar_raw.get("dynamic_band_pct", 0.02)
                    ),
                )
            except (TypeError, ValueError) as exc:
                raise ValueError(
                    f"Symbol '{sym}': invalid collar configuration"
                ) from exc
            if not (0 < collar_cfg.static_band_pct < 1):
                raise ValueError(
                    f"Symbol '{sym}': collar.static_band_pct must be in (0, 1)"
                )
            if not (0 < collar_cfg.dynamic_band_pct < 1):
                raise ValueError(
                    f"Symbol '{sym}': collar.dynamic_band_pct must be in (0, 1)"
                )

        # --- Optional order_limits section -------------------------------------
        limits_cfg: Optional[OrderLimitsConfig] = None
        limits_raw = cfg.get("order_limits")
        if limits_raw is not None and not isinstance(limits_raw, dict):
            raise ValueError(f"Symbol '{sym}': order_limits must be a mapping")
        # Symbol scope only: there is no level default and no global default,
        # so an unconfigured cap is simply not enforced.
        effective_limits_raw: dict[str, Any] = dict(limits_raw or {})

        max_qty: int | None = None
        max_qty_raw = effective_limits_raw.get("max_order_qty")
        if max_qty_raw is not None:
            try:
                max_qty = _int(max_qty_raw)
            except TypeError, ValueError:
                raise ValueError(
                    f"Symbol '{sym}': order_limits.max_order_qty must be an integer"
                )
            if max_qty <= 0:
                raise ValueError(
                    f"Symbol '{sym}': order_limits.max_order_qty must be > 0"
                )

        max_value: float | None = None
        max_value_raw = effective_limits_raw.get("max_order_value")
        if max_value_raw is not None:
            try:
                max_value = _float(max_value_raw)
            except TypeError, ValueError:
                raise ValueError(
                    f"Symbol '{sym}': order_limits.max_order_value must be a number"
                )
            if max_value <= 0:
                raise ValueError(
                    f"Symbol '{sym}': order_limits.max_order_value must be > 0"
                )
        # Both absent means no cap is configured at either scope, which is the
        # same thing as having no order_limits block at all.
        if max_qty is not None or max_value is not None:
            limits_cfg = OrderLimitsConfig(
                max_order_qty=max_qty,
                max_order_value=max_value,
            )

        # --- Optional circuit_breaker section ---------------------------------
        cb_cfg: Optional[CircuitBreakerConfig] = None
        cb_raw = cfg.get("circuit_breaker")
        if cb_raw is not None and not isinstance(cb_raw, dict):
            raise ValueError(f"Symbol '{sym}': circuit_breaker must be a mapping")

        effective_cb_raw: dict[str, Any] | None = None
        if cb_defaults_raw is not None or cb_raw is not None:
            effective_cb_raw = {}
            if isinstance(cb_defaults_raw, dict):
                effective_cb_raw.update(cb_defaults_raw)
            if isinstance(cb_raw, dict):
                for key, value in cb_raw.items():
                    if key == "levels":
                        continue
                    if key == "reopening":
                        # Merge field-by-field so a symbol can override one
                        # ACE setting without restating the whole block.
                        base_reopening = effective_cb_raw.get("reopening")
                        merged_reopening = (
                            dict(base_reopening)
                            if isinstance(base_reopening, dict)
                            else {}
                        )
                        if not isinstance(value, dict):
                            raise ValueError(
                                f"Symbol '{sym}': circuit_breaker.reopening "
                                "must be a mapping"
                            )
                        if "random_seed" in value:
                            raise ValueError(
                                f"Symbol '{sym}': circuit_breaker.reopening."
                                "random_seed is engine-wide; set it in "
                                "circuit_breaker_defaults"
                            )
                        if "expansions" in value:
                            # The corridor's starting width describes the
                            # instrument; the escalation schedule describes how
                            # long the exchange tolerates a suspended symbol,
                            # which is a venue policy and uniform by design.
                            raise ValueError(
                                f"Symbol '{sym}': circuit_breaker.reopening."
                                "expansions is exchange-wide; set the ladder in "
                                "circuit_breaker_defaults"
                            )
                        merged_reopening.update(value)
                        effective_cb_raw["reopening"] = merged_reopening
                        continue
                    effective_cb_raw[key] = value

            merged_levels: dict[str, dict[str, Any]] = {}
            defaults_levels = (
                cb_defaults_raw.get("levels")
                if isinstance(cb_defaults_raw, dict)
                else None
            )
            if defaults_levels is not None:
                if not isinstance(defaults_levels, dict):
                    raise ValueError(
                        "Engine config 'circuit_breaker_defaults.levels' must be a mapping"
                    )
                for lvl_name, lvl_cfg in defaults_levels.items():
                    if not isinstance(lvl_cfg, dict):
                        raise ValueError(
                            "Engine config 'circuit_breaker_defaults.levels' values must be mappings"
                        )
                    merged_levels[str(lvl_name).upper()] = dict(lvl_cfg)

            symbol_levels = cb_raw.get("levels") if isinstance(cb_raw, dict) else None
            if symbol_levels is not None:
                if not isinstance(symbol_levels, dict):
                    raise ValueError(
                        f"Symbol '{sym}': circuit_breaker.levels must be a mapping"
                    )
                for lvl_name, lvl_cfg in symbol_levels.items():
                    if not isinstance(lvl_cfg, dict):
                        raise ValueError(
                            f"Symbol '{sym}': circuit_breaker.levels.{lvl_name} must be a mapping"
                        )
                    key = str(lvl_name).upper()
                    merged = dict(merged_levels.get(key, {}))
                    merged.update(lvl_cfg)
                    merged_levels[key] = merged

            if not merged_levels:
                merged_levels = {k: dict(v) for k, v in _DEFAULT_CB_LEVELS.items()}
            effective_cb_raw["levels"] = merged_levels

        if effective_cb_raw is not None:
            from edumatcher.engine.circuit_breaker import (
                CircuitBreakerConfig,
                CircuitBreakerLevel,
            )

            levels_raw = effective_cb_raw.get("levels")
            if not isinstance(levels_raw, dict) or not levels_raw:
                raise ValueError(
                    f"Symbol '{sym}': circuit_breaker.levels must be a non-empty mapping"
                )

            levels: list[CircuitBreakerLevel] = []
            for level_name_raw, level_cfg_raw in levels_raw.items():
                level_name = str(level_name_raw).upper()
                if len(level_name) > _MAX_CB_LEVEL_NAME:
                    # Bounded here rather than at the publish call: the name is
                    # echoed as `level` on every circuit_breaker.halt, which
                    # the spec bounds at 32. An over-long one would raise
                    # inside the generated builder at halt time — far from the
                    # config line that caused it — and take the halt with it.
                    raise ValueError(
                        f"Symbol '{sym}': circuit_breaker.levels.{level_name} "
                        f"name exceeds {_MAX_CB_LEVEL_NAME} characters"
                    )
                if not isinstance(level_cfg_raw, dict):
                    raise ValueError(
                        f"Symbol '{sym}': circuit_breaker.levels.{level_name} must be a mapping"
                    )
                if "price_shift_pct" not in level_cfg_raw:
                    raise ValueError(
                        f"Symbol '{sym}': circuit_breaker.levels.{level_name}.price_shift_pct is required"
                    )
                try:
                    price_shift_pct = _float(level_cfg_raw["price_shift_pct"])
                except (TypeError, ValueError) as exc:
                    raise ValueError(
                        f"Symbol '{sym}': circuit_breaker.levels.{level_name}.price_shift_pct must be numeric"
                    ) from exc
                if not (0 < price_shift_pct < 1):
                    raise ValueError(
                        f"Symbol '{sym}': circuit_breaker.levels.{level_name}.price_shift_pct must be in (0, 1)"
                    )

                halt_duration_raw = level_cfg_raw.get("halt_duration_ns")
                if halt_duration_raw is None:
                    halt_duration_ns: int | None = None
                else:
                    try:
                        halt_duration_ns = _int(halt_duration_raw)
                    except (TypeError, ValueError) as exc:
                        raise ValueError(
                            f"Symbol '{sym}': circuit_breaker.levels.{level_name}.halt_duration_ns must be an integer or null"
                        ) from exc
                    if halt_duration_ns <= 0:
                        raise ValueError(
                            f"Symbol '{sym}': circuit_breaker.levels.{level_name}.halt_duration_ns must be > 0 when provided"
                        )

                levels.append(
                    CircuitBreakerLevel(
                        name=level_name,
                        price_shift_pct=price_shift_pct,
                        halt_duration_ns=halt_duration_ns,
                    )
                )

            reopening_cfg = _parse_reopening(
                effective_cb_raw.get("reopening"),
                f"symbols.{sym}.circuit_breaker",
            )

            try:
                cb_cfg = CircuitBreakerConfig(
                    symbol=sym,
                    reference_window_ns=int(
                        effective_cb_raw.get("reference_window_ns", 300_000_000_000)
                    ),
                    levels=sorted(levels, key=lambda lvl: lvl.price_shift_pct),
                    reopening=reopening_cfg,
                )
            except (TypeError, ValueError) as exc:
                raise ValueError(
                    f"Symbol '{sym}': invalid circuit_breaker configuration"
                ) from exc

        symbols[sym] = SymbolConfig(
            name=sym,
            level=level,
            tick_decimals=tick_decimals,
            outstanding_shares=outstanding_shares,
            last_buy_price=lbp,
            last_sell_price=lsp,
            market_maker_quotes=mm_quotes,
            collar=collar_cfg,
            order_limits=limits_cfg,
            circuit_breaker=cb_cfg,
        )

    mm_combos_raw = raw.get("market_maker_combos") or []
    if not isinstance(mm_combos_raw, list):
        raise ValueError("Engine config 'market_maker_combos' must be a list")

    market_maker_combos: list[ComboSeedConfig] = []
    for i, combo_raw in enumerate(mm_combos_raw):
        if not isinstance(combo_raw, dict):
            raise ValueError(f"market_maker_combos[{i}] must be a mapping")

        combo_id_raw = combo_raw.get("combo_id")
        if not isinstance(combo_id_raw, str) or not combo_id_raw.strip():
            raise ValueError(
                f"market_maker_combos[{i}].combo_id must be a non-empty string"
            )

        try:
            combo_type = ComboType(
                str(combo_raw.get("combo_type", ComboType.AON.value)).upper()
            )
        except ValueError as exc:
            raise ValueError(f"market_maker_combos[{i}].combo_type is invalid") from exc

        try:
            tif = TIF(str(combo_raw.get("tif", TIF.DAY.value)).upper())
        except ValueError as exc:
            raise ValueError(f"market_maker_combos[{i}].tif is invalid") from exc

        legs_raw = combo_raw.get("legs")
        if not isinstance(legs_raw, list):
            raise ValueError(f"market_maker_combos[{i}].legs must be a list")
        if len(legs_raw) < 2:
            raise ValueError(f"market_maker_combos[{i}] requires at least 2 legs")
        if len(legs_raw) > 10:
            raise ValueError(f"market_maker_combos[{i}] supports at most 10 legs")

        legs: list[ComboLeg] = []
        seen_symbols: set[str] = set()
        for j, leg_raw in enumerate(legs_raw):
            if not isinstance(leg_raw, dict):
                raise ValueError(
                    f"market_maker_combos[{i}].legs[{j}] must be a mapping"
                )

            leg_payload = dict(leg_raw)
            if "symbol" in leg_payload:
                leg_payload["symbol"] = str(leg_payload["symbol"]).upper()
            if "side" in leg_payload:
                leg_payload["side"] = str(leg_payload["side"]).upper()
            if "order_type" in leg_payload:
                leg_payload["order_type"] = str(leg_payload["order_type"]).upper()
            if "smp_action" in leg_payload and leg_payload["smp_action"] is not None:
                leg_payload["smp_action"] = str(leg_payload["smp_action"]).upper()
            # Leg prices are display money, like every other price in this
            # file. The scale is resolved per leg rather than per combo: the
            # legs of one combo trade different instruments, which need not
            # share a tick size.
            leg_symbol = str(leg_payload.get("symbol", ""))
            if leg_symbol not in symbols:
                raise ValueError(
                    f"market_maker_combos[{i}] references unknown symbol '{leg_symbol}'"
                )
            leg_decimals = symbols[leg_symbol].tick_decimals
            leg_payload["tick_decimals"] = leg_decimals
            for yaml_key, leg_key in (
                ("price", "price_ticks"),
                ("stop_price", "stop_price_ticks"),
            ):
                leg_price = leg_payload.pop(yaml_key, None)
                if leg_price is None:
                    continue
                try:
                    leg_price = _float(leg_price)
                except TypeError, ValueError:
                    raise ValueError(
                        f"market_maker_combos[{i}].legs[{j}].{yaml_key} must be a number"
                    )
                leg_payload[leg_key] = _config_ticks(
                    leg_price,
                    leg_decimals,
                    leg_symbol,
                    f"market_maker_combos[{i}].legs[{j}].{yaml_key}",
                )

            try:
                leg = ComboLeg.from_dict(leg_payload)
            except (KeyError, TypeError, ValueError) as exc:
                raise ValueError(
                    f"market_maker_combos[{i}].legs[{j}] is invalid"
                ) from exc

            if leg.symbol in seen_symbols:
                raise ValueError(
                    f"market_maker_combos[{i}] contains duplicate symbol '{leg.symbol}'"
                )

            seen_symbols.add(leg.symbol)
            legs.append(leg)

        market_maker_combos.append(
            ComboSeedConfig(
                combo_id=combo_id_raw.strip(),
                combo_type=combo_type,
                tif=tif,
                legs=legs,
            )
        )

    indices_raw = raw.get("indices") or []
    if not isinstance(indices_raw, list):
        raise ValueError("Engine config 'indices' must be a list")
    if len(indices_raw) > 5:
        raise ValueError("Engine config supports at most 5 indices")

    indices: list[IndexConfig] = []
    seen_index_ids: set[str] = set()
    for i, idx_raw in enumerate(indices_raw):
        if not isinstance(idx_raw, dict):
            raise ValueError(f"indices[{i}] must be a mapping")

        idx_id_raw = idx_raw.get("id")
        if not isinstance(idx_id_raw, str) or not idx_id_raw.strip():
            raise ValueError(f"indices[{i}].id must be a non-empty string")
        idx_id = idx_id_raw.strip().upper()
        if not idx_id.isalnum():
            raise ValueError(f"indices[{i}].id must be alphanumeric")
        if idx_id in seen_index_ids:
            raise ValueError(f"Duplicate index id in indices: {idx_id}")
        seen_index_ids.add(idx_id)

        desc_raw = idx_raw.get("description")
        if not isinstance(desc_raw, str) or not desc_raw.strip():
            raise ValueError(f"indices[{i}].description must be a non-empty string")
        description = desc_raw.strip()

        try:
            base_value = _float(idx_raw.get("base_value", 1000.0))
        except (TypeError, ValueError) as exc:
            raise ValueError(f"indices[{i}].base_value must be numeric") from exc
        if base_value <= 0.0:
            raise ValueError(f"indices[{i}].base_value must be > 0")

        try:
            publish_interval_sec = _float(idx_raw.get("publish_interval_sec", 1.0))
        except (TypeError, ValueError) as exc:
            raise ValueError(
                f"indices[{i}].publish_interval_sec must be numeric"
            ) from exc
        if publish_interval_sec <= 0.0:
            raise ValueError(f"indices[{i}].publish_interval_sec must be > 0")

        history_file_raw = idx_raw.get(
            "history_file", f"data/indexes/{idx_id}_history.jsonl"
        )
        state_file_raw = idx_raw.get("state_file", f"data/indexes/{idx_id}_state.json")
        if not isinstance(history_file_raw, str) or not history_file_raw.strip():
            raise ValueError(f"indices[{i}].history_file must be a non-empty string")
        if not isinstance(state_file_raw, str) or not state_file_raw.strip():
            raise ValueError(f"indices[{i}].state_file must be a non-empty string")
        history_file = str(resolve_data_path(history_file_raw.strip()))
        state_file = str(resolve_data_path(state_file_raw.strip()))

        constituents_raw = idx_raw.get("constituents")
        if not isinstance(constituents_raw, list) or not constituents_raw:
            raise ValueError(f"indices[{i}].constituents must be a non-empty list")

        constituents: list[str] = []
        seen_constituents: set[str] = set()
        for sym_raw in constituents_raw:
            sym = str(sym_raw).upper()
            if sym in seen_constituents:
                raise ValueError(
                    f"indices[{i}].constituents contains duplicate symbol '{sym}'"
                )
            if sym not in symbols:
                raise ValueError(
                    f"indices[{i}] references unknown constituent symbol '{sym}'"
                )
            if symbols[sym].outstanding_shares is None:
                raise ValueError(
                    f"indices[{i}] constituent '{sym}' requires symbols.{sym}.outstanding_shares"
                )
            seen_constituents.add(sym)
            constituents.append(sym)

        indices.append(
            IndexConfig(
                id=idx_id,
                description=description,
                base_value=base_value,
                publish_interval_sec=publish_interval_sec,
                history_file=history_file,
                state_file=state_file,
                constituents=constituents,
            )
        )

    participants: dict[str, ParticipantConfig] = {}
    for i, item in enumerate(participants_raw):
        if not isinstance(item, dict):
            raise ValueError(f"participants[{i}] must be a mapping")
        gw_id_raw = item.get("id")
        if not isinstance(gw_id_raw, str) or not gw_id_raw.strip():
            raise ValueError(f"participants[{i}].id must be a non-empty string")
        gw_id = gw_id_raw.strip().upper()
        desc = item.get("description", "")
        if desc is None:
            desc = ""
        if not isinstance(desc, str):
            raise ValueError(f"participants[{i}].description must be a string")

        role_raw = str(item.get("role", ParticipantRole.TRADER.value)).upper()
        disconnect_raw = str(
            item.get("disconnect_behaviour", default_disconnect.value)
        ).upper()
        refresh_raw = str(
            item.get(
                "quote_refresh_policy",
                QuoteRefreshPolicy.INACTIVATE_ON_ANY_FILL.value,
            )
        ).upper()
        smp_action_raw = str(item.get("smp_action", default_smp.value)).upper()
        enforce_mm_obligation = item.get(
            "enforce_mm_obligation", mm_global_policy.enforce_mm_obligation
        )
        if not isinstance(enforce_mm_obligation, bool):
            raise ValueError(
                f"participants[{i}].enforce_mm_obligation must be a boolean"
            )

        mm_max_spread_ticks_raw = item.get(
            "mm_max_spread_ticks", mm_global_policy.mm_max_spread_ticks
        )
        mm_min_qty_raw = item.get("mm_min_qty", mm_global_policy.mm_min_qty)
        try:
            mm_max_spread_ticks = _int(mm_max_spread_ticks_raw)
        except (TypeError, ValueError) as exc:
            raise ValueError(
                f"participants[{i}].mm_max_spread_ticks must be an integer"
            ) from exc
        try:
            mm_min_qty = _int(mm_min_qty_raw)
        except (TypeError, ValueError) as exc:
            raise ValueError(
                f"participants[{i}].mm_min_qty must be an integer"
            ) from exc
        if mm_max_spread_ticks <= 0:
            raise ValueError(f"participants[{i}].mm_max_spread_ticks must be > 0")
        if mm_min_qty <= 0:
            raise ValueError(f"participants[{i}].mm_min_qty must be > 0")

        try:
            role = ParticipantRole(role_raw)
        except ValueError as exc:
            raise ValueError(f"participants[{i}].role is invalid") from exc

        try:
            disconnect_behaviour = DisconnectBehaviour(disconnect_raw)
        except ValueError as exc:
            raise ValueError(
                f"participants[{i}].disconnect_behaviour is invalid"
            ) from exc

        try:
            quote_refresh_policy = QuoteRefreshPolicy(refresh_raw)
        except ValueError as exc:
            raise ValueError(
                f"participants[{i}].quote_refresh_policy is invalid"
            ) from exc

        try:
            smp_action = SmpAction(smp_action_raw)
        except ValueError as exc:
            raise ValueError(f"participants[{i}].smp_action is invalid") from exc

        # --- Optional per-symbol mm_obligations mapping -----------------------
        mm_obligations: dict[str, MarketMakerObligation] = {}
        mm_obligation_policies: dict[str, MMObligationPolicy] = {}
        mm_obligations_raw = item.get("mm_obligations") or {}
        if not isinstance(mm_obligations_raw, dict):
            raise ValueError(f"participants[{i}].mm_obligations must be a mapping")
        for obl_sym, obl_raw in mm_obligations_raw.items():
            obl_sym = str(obl_sym).upper()
            if not isinstance(obl_raw, dict):
                raise ValueError(
                    f"participants[{i}].mm_obligations.{obl_sym} must be a mapping"
                )
            obl_enforce_raw = obl_raw.get(
                "enforce_mm_obligation", enforce_mm_obligation
            )
            if not isinstance(obl_enforce_raw, bool):
                raise ValueError(
                    f"participants[{i}].mm_obligations.{obl_sym}.enforce_mm_obligation must be a boolean"
                )
            obl_max_raw = obl_raw.get("max_spread_ticks", mm_max_spread_ticks)
            obl_min_raw = obl_raw.get("min_qty", mm_min_qty)
            try:
                mm_obligations[obl_sym] = MarketMakerObligation(
                    gateway_id=gw_id,
                    symbol=obl_sym,
                    max_spread_ticks=int(obl_max_raw),
                    min_qty=int(obl_min_raw),
                )
                mm_obligation_policies[obl_sym] = MMObligationPolicy(
                    enforce_mm_obligation=obl_enforce_raw,
                    mm_max_spread_ticks=int(obl_max_raw),
                    mm_min_qty=int(obl_min_raw),
                )
            except (TypeError, ValueError) as exc:
                raise ValueError(
                    f"participants[{i}].mm_obligations.{obl_sym} is invalid"
                ) from exc

        if gw_id in participants:
            raise ValueError(f"Duplicate participant id in participants: {gw_id}")
        participants[gw_id] = ParticipantConfig(
            id=gw_id,
            description=desc,
            role=role,
            disconnect_behaviour=disconnect_behaviour,
            quote_refresh_policy=quote_refresh_policy,
            enforce_mm_obligation=enforce_mm_obligation,
            mm_max_spread_ticks=mm_max_spread_ticks,
            mm_min_qty=mm_min_qty,
            smp_action=smp_action,
            mm_obligations=mm_obligations,
            mm_obligation_policies=mm_obligation_policies,
        )

    if not participants:
        raise ValueError("Engine config must define at least one participants entry")

    mm_gateway_ids = {
        gw_id
        for gw_id, gw_cfg in participants.items()
        if gw_cfg.role == ParticipantRole.MARKET_MAKER
    }

    require_mm_seed_quotes_raw = raw.get("require_mm_seed_quotes", True)
    if not isinstance(require_mm_seed_quotes_raw, bool):
        raise ValueError("Engine config 'require_mm_seed_quotes' must be a boolean")
    simulation_raw = raw.get("simulation", False)
    if not isinstance(simulation_raw, bool):
        raise ValueError("Engine config 'simulation' must be a boolean")
    time_scale_raw = raw.get("time_scale", 1)
    if (
        not isinstance(time_scale_raw, int)
        or isinstance(time_scale_raw, bool)
        or time_scale_raw < 1
    ):
        raise ValueError("Engine config 'time_scale' must be an integer >= 1")
    if time_scale_raw != 1 and not simulation_raw:
        # A production configuration must never shorten its halts by mistake.
        raise ValueError(
            "Engine config 'time_scale' needs 'simulation: true': it shortens "
            "every circuit-breaker halt"
        )
    if time_scale_raw != 1:
        for sym_cfg in symbols.values():
            if sym_cfg.circuit_breaker is not None:
                sym_cfg.circuit_breaker = _scale_circuit_breaker(
                    sym_cfg.circuit_breaker, time_scale_raw
                )
    for sym in mm_global_symbol_policies:
        if sym not in symbols:
            raise ValueError(
                f"Engine config 'mm_obligation_defaults.symbols.{sym}' references unknown symbol"
            )

    for sym, sym_cfg in symbols.items():
        if (
            mm_gateway_ids
            and require_mm_seed_quotes_raw
            and not sym_cfg.market_maker_quotes
        ):
            raise ValueError(
                f"Symbol '{sym}': at least one market_maker_quotes entry is required when "
                "MARKET_MAKER gateways are configured (set require_mm_seed_quotes: false to "
                "allow an empty book)"
            )
        for i, quote_seed in enumerate(sym_cfg.market_maker_quotes):
            if quote_seed.gateway_id not in participants:
                raise ValueError(
                    f"Symbol '{sym}': market_maker_quotes[{i}].gateway_id references unknown gateway '{quote_seed.gateway_id}'"
                )
            if quote_seed.gateway_id not in mm_gateway_ids:
                raise ValueError(
                    f"Symbol '{sym}': market_maker_quotes[{i}].gateway_id must reference a MARKET_MAKER gateway"
                )

    sessions_enabled_raw = raw.get("sessions_enabled", True)
    if not isinstance(sessions_enabled_raw, bool):
        raise ValueError("Engine config 'sessions_enabled' must be a boolean")

    engine_tuning_raw = raw.get("engine_tuning") or {}
    if not isinstance(engine_tuning_raw, dict):
        raise ValueError("Engine config 'engine_tuning' must be a mapping")

    snapshot_interval_raw = engine_tuning_raw.get(
        "snapshot_interval_sec", _DEFAULT_SNAPSHOT_INTERVAL_SEC
    )
    if snapshot_interval_raw is None:
        raise ValueError("Engine config 'snapshot_interval_sec' must be numeric")
    try:
        snapshot_interval_sec = _float(snapshot_interval_raw)
    except (TypeError, ValueError) as exc:
        raise ValueError(
            "Engine config 'snapshot_interval_sec' must be numeric"
        ) from exc
    if snapshot_interval_sec <= 0:
        raise ValueError("Engine config 'snapshot_interval_sec' must be > 0")

    auction_indicative_raw = raw.get(
        "auction_indicative_interval_sec", _DEFAULT_AUCTION_INDICATIVE_INTERVAL_SEC
    )
    try:
        auction_indicative_interval_sec = _float(auction_indicative_raw)
    except TypeError, ValueError:
        raise ValueError(
            "Engine config 'auction_indicative_interval_sec' must be numeric"
        )
    if auction_indicative_interval_sec <= 0:
        raise ValueError("Engine config 'auction_indicative_interval_sec' must be > 0")

    quote_history_raw = engine_tuning_raw.get(
        "quote_history_maxlen", _DEFAULT_QUOTE_HISTORY_MAXLEN
    )
    try:
        quote_history_maxlen = _int(quote_history_raw)
    except (TypeError, ValueError) as exc:
        raise ValueError(
            "Engine config 'engine_tuning.quote_history_maxlen' must be an integer"
        ) from exc
    if quote_history_maxlen <= 0:
        raise ValueError(
            "Engine config 'engine_tuning.quote_history_maxlen' must be > 0"
        )

    drop_copy_buffer_raw = engine_tuning_raw.get(
        "drop_copy_buffer_size", _DEFAULT_DROP_COPY_BUFFER_SIZE
    )
    try:
        drop_copy_buffer_size = _int(drop_copy_buffer_raw)
    except (TypeError, ValueError) as exc:
        raise ValueError(
            "Engine config 'engine_tuning.drop_copy_buffer_size' must be an integer"
        ) from exc
    if drop_copy_buffer_size <= 0:
        raise ValueError(
            "Engine config 'engine_tuning.drop_copy_buffer_size' must be > 0"
        )

    recent_trades_raw = engine_tuning_raw.get(
        "recent_trades_maxlen", _DEFAULT_RECENT_TRADES_MAXLEN
    )
    try:
        recent_trades_maxlen = _int(recent_trades_raw)
    except (TypeError, ValueError) as exc:
        raise ValueError(
            "Engine config 'engine_tuning.recent_trades_maxlen' must be an integer"
        ) from exc
    if recent_trades_maxlen <= 0:
        raise ValueError(
            "Engine config 'engine_tuning.recent_trades_maxlen' must be > 0"
        )

    depth_snapshot_raw = engine_tuning_raw.get(
        "depth_snapshot_tolerance_ticks", _DEFAULT_DEPTH_SNAPSHOT_TOLERANCE_TICKS
    )
    try:
        depth_snapshot_tolerance_ticks = _int(depth_snapshot_raw)
    except (TypeError, ValueError) as exc:
        raise ValueError(
            "Engine config 'engine_tuning.depth_snapshot_tolerance_ticks' must be an integer"
        ) from exc
    if depth_snapshot_tolerance_ticks <= 0:
        raise ValueError(
            "Engine config 'engine_tuning.depth_snapshot_tolerance_ticks' must be > 0"
        )

    enforce_collars_raw = raw.get("enforce_collars", True)
    if not isinstance(enforce_collars_raw, bool):
        raise ValueError("Engine config 'enforce_collars' must be a boolean")

    enforce_cb_raw = raw.get("enforce_circuit_breakers", True)
    if not isinstance(enforce_cb_raw, bool):
        raise ValueError("Engine config 'enforce_circuit_breakers' must be a boolean")

    # Optional schedule section. ``weekdays``/``weekend`` shortcuts and
    # individual mon..sun/holidays overrides are all resolved here into a
    # plain 7-day table (see ScheduleConfig) -- downstream consumers read
    # that resolved shape rather than re-implementing shortcut resolution.
    schedule_cfg: ScheduleConfig | None = None
    schedule_raw = raw.get("schedule")
    if schedule_raw is not None and not isinstance(schedule_raw, dict):
        raise ValueError(
            f"Engine config 'schedule' must be a mapping, got {schedule_raw!r}"
        )
    if isinstance(schedule_raw, dict):
        known_schedule_keys = {"weekdays", "weekend", "holidays", *DAY_KEYS}
        unknown_schedule_keys = set(schedule_raw) - known_schedule_keys
        if unknown_schedule_keys:
            raise ValueError(
                "Engine config 'schedule' has unknown field(s): "
                f"{', '.join(sorted(unknown_schedule_keys))}"
            )

        has_weekend_block = "weekend" in schedule_raw
        has_individual_weekend_day = any(key in schedule_raw for key in _WEEKEND_KEYS)
        if has_weekend_block and has_individual_weekend_day:
            raise ValueError(
                "Engine config 'schedule' specifies both 'weekend' and "
                "'sat'/'sun' -- use one or the other, not both"
            )

        weekdays_default: DaySchedule | None = None
        if "weekdays" in schedule_raw:
            weekdays_default = _parse_day_schedule(schedule_raw["weekdays"], "weekdays")

        weekend_default: DaySchedule | None = None
        if "weekend" in schedule_raw:
            weekend_default = _parse_day_schedule(schedule_raw["weekend"], "weekend")

        resolved_days: dict[str, DaySchedule | None] = {}
        for key in _WEEKDAY_KEYS:
            if key in schedule_raw:
                resolved_days[key] = _parse_day_schedule(schedule_raw[key], key)
            else:
                resolved_days[key] = weekdays_default
        for key in _WEEKEND_KEYS:
            if key in schedule_raw:
                resolved_days[key] = _parse_day_schedule(schedule_raw[key], key)
            else:
                resolved_days[key] = weekend_default

        holidays_cfg: DaySchedule | None = None
        if "holidays" in schedule_raw:
            holidays_cfg = _parse_day_schedule(schedule_raw["holidays"], "holidays")

        schedule_cfg = ScheduleConfig(days=resolved_days, holidays=holidays_cfg)

    locale_raw = raw.get("locale")
    country = DEFAULT_COUNTRY
    session_timezone = DEFAULT_SESSION_TIMEZONE
    if locale_raw is not None:
        if not isinstance(locale_raw, dict):
            raise ValueError("Engine config 'locale' must be a mapping")

        country_raw = locale_raw.get("country")
        if isinstance(country_raw, str) and country_raw.strip():
            country = country_raw.strip()

        session_timezone_raw = locale_raw.get("session_timezone")
        if session_timezone_raw is not None:
            if (
                not isinstance(session_timezone_raw, str)
                or not session_timezone_raw.strip()
            ):
                raise ValueError(
                    "Engine config 'locale.session_timezone' must be a non-empty string"
                )
            session_timezone = session_timezone_raw.strip()
            if not is_known_timezone(session_timezone):
                raise ValueError(
                    "Engine config 'locale.session_timezone': unknown timezone "
                    f"{session_timezone!r}"
                )

    return EngineConfig(
        symbols=symbols,
        participants=participants,
        market_maker_combos=market_maker_combos,
        indices=indices,
        risk_control_levels=risk_control_levels,
        default_risk_level=default_risk_level,
        global_mm_obligation_policy=mm_global_policy,
        global_symbol_mm_obligation_policies=mm_global_symbol_policies,
        snapshot_interval_sec=snapshot_interval_sec,
        auction_indicative_interval_sec=auction_indicative_interval_sec,
        quote_history_maxlen=quote_history_maxlen,
        drop_copy_buffer_size=drop_copy_buffer_size,
        recent_trades_maxlen=recent_trades_maxlen,
        depth_snapshot_tolerance_ticks=depth_snapshot_tolerance_ticks,
        sessions_enabled=sessions_enabled_raw,
        schedule=schedule_cfg,
        locale=LocaleConfig(country=country, session_timezone=session_timezone),
        enforce_collars=enforce_collars_raw,
        enforce_circuit_breakers=enforce_cb_raw,
        require_mm_seed_quotes=require_mm_seed_quotes_raw,
        simulation=simulation_raw,
        time_scale=time_scale_raw,
        reopening_random_seed=_parse_reopening(
            (
                cb_defaults_raw.get("reopening")
                if isinstance(cb_defaults_raw, dict)
                else None
            ),
            "circuit_breaker_defaults",
        ).random_seed,
    )
