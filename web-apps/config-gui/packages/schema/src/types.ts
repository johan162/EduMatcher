/**
 * Canonical client/server data model for the config builder.
 *
 * `EngineConfigDraft` mirrors the structure of `engine_config.yaml` directly
 * (see design §13) rather than the CLI flag surface. The CLI mini-languages are
 * strictly an input-encoding concern that the GUI avoids by editing structured
 * fields. Enum unions below mirror the Python engine models in
 * `src/edumatcher/models/`.
 */

// ---- Enums (mirror edumatcher.models.*) --------------------------------------

export const PARTICIPANT_ROLES = ["TRADER", "MARKET_MAKER", "ADMIN"] as const;
export type ParticipantRole = (typeof PARTICIPANT_ROLES)[number];

export const DISCONNECT_BEHAVIOURS = [
  "CANCEL_ALL",
  "CANCEL_QUOTES_ONLY",
  "LEAVE_ALL",
] as const;
export type DisconnectBehaviour = (typeof DISCONNECT_BEHAVIOURS)[number];

export const QUOTE_REFRESH_POLICIES = [
  "INACTIVATE_ON_ANY_FILL",
  "INACTIVATE_ON_FULL_FILL",
  "NEVER_INACTIVATE",
] as const;
export type QuoteRefreshPolicy = (typeof QUOTE_REFRESH_POLICIES)[number];

export const SIDES = ["BUY", "SELL"] as const;
export type Side = (typeof SIDES)[number];

export const ORDER_TYPES = [
  "MARKET",
  "LIMIT",
  "STOP",
  "STOP_LIMIT",
  "FOK",
  "ICEBERG",
  "IOC",
  "TRAILING_STOP",
] as const;
export type OrderType = (typeof ORDER_TYPES)[number];

export const TIF_VALUES = ["DAY", "GTC", "ATO", "ATC"] as const;
export type Tif = (typeof TIF_VALUES)[number];

export const SMP_ACTIONS = [
  "NONE",
  "CANCEL_AGGRESSOR",
  "CANCEL_RESTING",
  "CANCEL_BOTH",
] as const;
export type SmpAction = (typeof SMP_ACTIONS)[number];

export const COMBO_TYPES = ["AON"] as const;
export type ComboType = (typeof COMBO_TYPES)[number];

export const DUPLICATE_SESSION_POLICIES = ["REJECT_NEW", "EVICT_OLD"] as const;
export type DuplicateSessionPolicy =
  (typeof DUPLICATE_SESSION_POLICIES)[number];

export const API_LOG_LEVELS = ["debug", "info", "warning", "error"] as const;

/**
 * The `monitor.thresholds` rules, in the order pm-monitor documents them.
 * MAINTENANCE: mirrors `MonitorThresholds` in src/edumatcher/monitor/config.py
 * (pinned by tests/test_config_gui_mirrors.py).
 */
export const MONITOR_THRESHOLD_RULES = [
  "host_cpu_pct",
  "host_mem_pct",
  "disk_free_pct",
  "engine_handle_p99_us",
  "reject_pct_5m",
  "rss_growth_pct_1h",
  "heap_bloat_ratio",
  "engine_queue_p99_ms",
  "stats_feed_lag_ms",
] as const;
export type MonitorThresholdRule = (typeof MONITOR_THRESHOLD_RULES)[number];

/** Rules where a *low* value is bad, so warn sits above crit. */
export const INVERTED_THRESHOLD_RULES: ReadonlySet<MonitorThresholdRule> = new Set([
  "disk_free_pct",
]);
export type ApiLogLevel = (typeof API_LOG_LEVELS)[number];

export const POST_TRADE_ROLES = ["CLEARING", "DROP_COPY", "AUDIT"] as const;
export type PostTradeRole = (typeof POST_TRADE_ROLES)[number];

// ---- Personas ----------------------------------------------------------------

export const PERSONAS = ["BEGINNER", "INTERMEDIATE", "EXPERT"] as const;
export type Persona = (typeof PERSONAS)[number];

/** Persona tier ordering: higher number reveals more fields. */
export const PERSONA_RANK: Record<Persona, number> = {
  BEGINNER: 0,
  INTERMEDIATE: 1,
  EXPERT: 2,
};

/** Minimum persona tags used across field definitions ("B" | "I" | "E"). */
export type MinPersona = "B" | "I" | "E";

export function personaMeets(current: Persona, min: MinPersona): boolean {
  const minRank = min === "B" ? 0 : min === "I" ? 1 : 2;
  return PERSONA_RANK[current] >= minRank;
}

// ---- Draft model -------------------------------------------------------------

export interface Schedule {
  preOpen: string;
  openingAuction: string;
  continuous: string;
  closingAuction: string;
  closingEnd: string;
}

/**
 * The schedule section as the user actually wrote it -- shortcuts held
 * separately from overrides, not pre-resolved, so the editor and the
 * yaml-codec round-trip can tell a `weekdays:` shortcut apart from five
 * identical explicit day blocks. `weekdays`/`weekend` are convenience
 * shortcuts for Mon-Fri / Sat+Sun; an individual day key overrides its
 * shortcut when both are present. `weekend` and an individual `sat`/`sun`
 * are mutually exclusive (CV20 in the app-config spec). Any day/holidays
 * left unset defaults to CLOSED. The GUI's own Schedule editor only
 * exposes `weekdays`/`weekend`/`holidays`; individual day overrides can
 * still arrive via import and are preserved on export.
 */
export interface WeeklyScheduleDraft {
  weekdays?: Schedule;
  mon?: Schedule;
  tue?: Schedule;
  wed?: Schedule;
  thu?: Schedule;
  fri?: Schedule;
  sat?: Schedule;
  sun?: Schedule;
  weekend?: Schedule;
  holidays?: Schedule;
}

export interface CbLevel {
  priceShiftPct: number;
  /**
   * Minimum length of the reopening call phase. null = rest of day, which
   * never enters the ACE cycle and waits for the closing backstop.
   */
  haltDurationNs: number | null;
}

/** One rung of the ACE ladder. widen_pct is additive on the reference price. */
export interface ExpansionRung {
  widenPct: number;
  minDurationNs: number;
}

/**
 * Automated Corridor Expansion. Exchange-wide under circuitBreakerDefaults;
 * symbols may override the three scalars but not the ladder, matching what
 * pm-config-gen's --symbol-opts exposes.
 */
export interface ReopeningConfig {
  enabled: boolean;
  initialBandPct: number;
  expansions: ExpansionRung[];
  randomEndMaxNs: number;
  /** Engine-wide; only valid under circuitBreakerDefaults. */
  randomSeed?: number;
}

/** Per-symbol ACE override. Absent fields inherit the exchange default. */
export interface ReopeningOverride {
  enabled?: boolean;
  initialBandPct?: number;
  randomEndMaxNs?: number;
}

export interface MmQuoteStub {
  gatewayId: string;
  bidPrice: number | null;
  askPrice: number | null;
  bidQty: number;
  askQty: number;
  tif: Tif;
  seedOnce: boolean;
}

/**
 * An explicit market-maker quote seed attached to a symbol. Unlike the
 * auto-generated {@link MmQuoteStub}, these are authored per-symbol in the GUI
 * and support multiple market makers per symbol (a symbol rarely has a single
 * MM in real life). `gatewayId` must reference a configured MARKET_MAKER
 * gateway (cross-checked by diagnostics).
 */
export interface MmQuoteSeed {
  gatewayId: string;
  /** Optional explicit quote label; auto-generated by the engine when omitted. */
  quoteId?: string;
  bidPrice: number | null;
  askPrice: number | null;
  bidQty: number;
  askQty: number;
  tif: Tif;
  seedOnce: boolean;
}

export interface SymbolConfig {
  tickDecimals: number;
  level?: string;
  outstandingShares?: number;
  lastBuyPrice?: number | null;
  lastSellPrice?: number | null;
  collar?: { staticBandPct?: number; dynamicBandPct?: number };
  /**
   * Pre-trade order-size and notional caps. Configured per symbol and nowhere
   * else — there is no risk-level or global default — so an absent cap is one
   * that is not enforced.
   */
  orderLimits?: { maxOrderQty?: number; maxOrderValue?: number };
  circuitBreaker?: {
    /** Per-symbol override of the rolling reference window (ns). */
    referenceWindowNs?: number;
    levels: Record<string, Partial<CbLevel>>;
    reopening?: ReopeningOverride;
  };
  marketMaker?: {
    enforceMmObligation?: boolean;
    mmMaxSpreadTicks?: number;
    mmMinQty?: number;
  };
  /**
   * Explicit per-symbol market-maker quote seeds. When present (non-empty),
   * these are emitted verbatim and take precedence over auto-generated stubs.
   * Supports multiple quotes (one or more MMs) per symbol.
   */
  marketMakerQuotes?: MmQuoteSeed[];
}

/**
 * Per-symbol market-maker obligation override for a single gateway
 * (`participants[*].mm_obligations.<SYM>`). Note the engine uses the nested
 * keys `max_spread_ticks` / `min_qty` here (no `mm_` prefix), unlike the flat
 * gateway/global fields. Undefined fields inherit the gateway's flat values.
 */
export interface GatewayMmObligationOverride {
  enforceMmObligation?: boolean;
  maxSpreadTicks?: number;
  minQty?: number;
}

export interface GatewayConfig {
  id: string;
  role: ParticipantRole;
  /**
   * Undefined = the key is omitted and the gateway inherits
   * `gatewayDefault.disconnectBehaviour` (else the engine's CANCEL_QUOTES_ONLY).
   */
  disconnectBehaviour?: DisconnectBehaviour;
  description?: string;
  /**
   * SMP action applied to this gateway's orders when the order itself does
   * not carry one. Undefined inherits `gatewayDefault.smpAction` (else NONE).
   * An explicit NONE is not the same: it overrides a non-NONE default.
   */
  smpAction?: SmpAction;
  /**
   * When quotes are inactivated after a fill. Only meaningful for MARKET_MAKER
   * gateways; omitted from output for other roles. Undefined = engine/GUI
   * default (INACTIVATE_ON_ANY_FILL).
   */
  quoteRefreshPolicy?: QuoteRefreshPolicy;
  /**
   * Per-gateway flat market-maker obligation overrides. Undefined = inherit the
   * global mm_obligation_defaults. Only meaningful for MARKET_MAKER gateways.
   */
  enforceMmObligation?: boolean;
  mmMaxSpreadTicks?: number;
  mmMinQty?: number;
  /** Per-symbol obligation overrides for this gateway, keyed by symbol. */
  mmObligations?: Record<string, GatewayMmObligationOverride>;
}

/**
 * The top-level `participant_defaults` block: values a `participants` entry
 * inherits when it omits the key. An undefined key is not written.
 */
export interface GatewayDefaultConfig {
  smpAction?: SmpAction;
  disconnectBehaviour?: DisconnectBehaviour;
}

/**
 * A named risk level's collar. A key left undefined is omitted from the file
 * and the engine applies its default for it (0.20 / 0.02); with both
 * undefined the level carries no collar at all.
 */
export interface RiskLevel {
  staticBandPct?: number;
  dynamicBandPct?: number;
}

export interface IndexConfig {
  id: string;
  /** Required and non-empty; written exactly as entered. */
  description: string;
  constituents: string[];
  baseValue: number;
  publishIntervalSec: number;
  historyFile?: string;
  stateFile?: string;
}

export interface ComboLeg {
  symbol: string;
  side: Side;
  orderType: OrderType;
  quantity: number;
  /** Decimal display price, as written to the YAML. */
  price?: number | null;
  stopPrice?: number | null;
  /**
   * Explicit per-leg SMP action. Undefined = omitted from the file, so the
   * engine falls back to the seeding gateway's `smp_action`. An explicit
   * NONE is not the same thing: it overrides the gateway default.
   */
  smpAction?: SmpAction;
}

export interface ComboConfig {
  comboId: string;
  comboType: ComboType;
  tif: Tif;
  legs: ComboLeg[];
}

/**
 * Every auxiliary gateway block carries `include`: whether the section is
 * written to the file at all. It is deliberately not called `enabled` — for
 * the blocks that have an `enabled` key, leaving the section out does NOT
 * disable the process; it runs on its built-in defaults.
 */
export interface NetworkGatewayBase {
  include: boolean;
  name: string;
  bindAddress: string;
  port: number;
  heartbeatIntervalSec: number;
  idleTimeoutSec: number;
  maxClientQueue: number;
}

export interface PostTradeGatewayConfig extends NetworkGatewayBase {
  replayRetentionSec: number;
  maxConnections: number;
  allowedRoles: string[];
}

export interface MarketDataGatewayConfig extends NetworkGatewayBase {
  /** The block's own `enabled` key. */
  enabled: boolean;
  replayWindowSec: number;
  maxConnections: number;
  maxMessagesPerSecond: number;
  maxSymbolsPerClient: number;
  /** Aggregated price levels per side sent on the CALF DEPTH channel. */
  depthLevels: number;
}

/** `alf_gateway` — the pm-alf-gwy process block (spec §6.1). */
export interface AlfGatewayProcConfig extends NetworkGatewayBase {
  /** The block's own `enabled` key. */
  enabled: boolean;
  handshakeTimeoutSec: number;
  maxConnections: number;
  maxCommandsPerSecond: number;
  maxErrorsBeforeDisconnect: number;
  errorWindowSec: number;
}

export interface BalfGatewayConfig extends NetworkGatewayBase {
  /** The block's own `enabled` key. */
  enabled: boolean;
  heartbeatTimeoutSec: number;
  authTimeoutSec: number;
  maxConnections: number;
  maxMessagesPerSecond: number;
  maxErrorsBeforeDisconnect: number;
  errorWindowSec: number;
  duplicateSessionPolicy: DuplicateSessionPolicy;
}

/**
 * Drop-copy TCP relay gateway (`pm-dc-gwy`). Exposes the engine's internal
 * ZMQ drop-copy feed to plain-TCP DC1 clients (risk systems, clearing
 * pipelines, compliance monitors). No authentication or replay-by-sequence.
 */
export interface DcGatewayConfig {
  /** Whether the section is written; the block has no `enabled` key. */
  include: boolean;
  name: string;
  bindAddress: string;
  port: number;
  heartbeatIntervalSec: number;
  idleTimeoutSec: number;
  maxConnections: number;
  maxClientQueue: number;
}

/**
 * Centralized LALF log collector (`pm-log-srv`). Accepts logging over TCP
 * from every other `pm-*` process and appends it to a queryable SQLite
 * database (`log.db`), inspected via `pm-log-cli`. Unrelated to the ZeroMQ
 * bus and to any other gateway; a standalone operational-logging sink.
 */
export interface LogServerConfig {
  /** Whether the section is written (see {@link NetworkGatewayBase}). */
  include: boolean;
  /** The block's own `enabled` key. */
  enabled: boolean;
  name: string;
  bindAddress: string;
  port: number;
  dbPath: string;
  /** Days before old rows are pruned; `null`/`0` both mean unbounded retention. */
  retentionDays: number | null;
  maxMessageBytes: number;
  maxClientQueue: number;
  writeBatchSize: number;
  writeBatchIntervalMs: number;
  heartbeatIntervalSec: number;

  // --- LALF-PS: the ZeroMQ log-distribution interface -------------------
  // Everything above governs how logging gets *in* to pm-log-srv over
  // LALF/TCP. These govern how it gets back *out* to live log viewers over
  // ZeroMQ. See ../../../../../docs/books/operator-gateways-and-recovery/part-2-observe-and-recover/040-log-server.md.
  /** Master switch; when false no ZeroMQ socket is bound at all. */
  pubsubEnabled: boolean;
  /** ZeroMQ PUB port: live rows, notify ticks, backfill chunks, acks. */
  pubPort: number;
  /** ZeroMQ PULL port: subscriber control requests. */
  pullPort: number;
  /** Subscription lease TTL; a subscriber that stops renewing is reaped. */
  leaseSec: number;
  /** Ceiling on a subscriber's requested lease. Must be >= leaseSec. */
  maxLeaseSec: number;
  maxSubscribers: number;
  /** Coalescing window for NOTIFY-mode ticks. */
  notifyIntervalMs: number;
  /** Rows per backfill chunk, and per live stream message. */
  backfillChunkRows: number;
  maxBackfillMinutes: number;
  maxBackfillRows: number;
  /** Per-subscription stream buffer cap before oldest rows are shed. */
  maxPendingRows: number;
  pubSndhwm: number;

  /** `log_server.client`, read by every other process. */
  client: LogClientDraft;
}

/**
 * `log_server.client` — read by every pm-* process (not by pm-log-srv) to
 * configure its connection to the log server. Written only when a field
 * differs from its default.
 */
export interface LogClientDraft {
  connectTimeoutSec: number;
  /** Seconds a process keeps retrying before switching to a local log file. */
  failoverTimeoutSec: number;
  failoverDir: string;
}

/** One `monitor.thresholds` band. */
export interface ThresholdBandDraft {
  warn: number;
  crit: number;
}

/**
 * The `monitor` block: health beacons (every process) and pm-monitor. See
 * docs/books/operator-gateways-and-recovery/part-2-observe-and-recover/060-health-monitor.md.
 */
export interface MonitorConfigDraft {
  /** Whether the section is written; when off every process uses the defaults. */
  include: boolean;
  /** The block's own `enabled` key: false = no beacons, pm-monitor idles. */
  enabled: boolean;
  /** Interface pm-monitor binds (EDUMATCHER_GATEWAY_BIND_HOST overrides it). */
  bindAddress: string;
  /** Where every process sends its beacons; must reach bindAddress. */
  host: string;
  pullPort: number;
  pubPort: number;
  beaconIntervalSec: number;
  hungAfterSec: number;
  silentAfterBeacons: number;
  bookMetricsIntervalSec: number;
  rawHours: number;
  minuteDays: number;
  thresholds: Record<MonitorThresholdRule, ThresholdBandDraft>;
}

export interface ApiCredential {
  apiKey: string;
  /** null = read-only market-data key. */
  gatewayId: string | null;
  description?: string;
}

/** One `api_gateways.<name>.audit_collections` entry: evidence the Audit GUI reads. */
export interface AuditCollection {
  /** 1-32 letters, digits, "_" or "-"; what browsers name it by. */
  id: string;
  /** Directory holding audit.log and audit/ (relative paths resolve in data/). */
  path: string;
}

export interface ApiGatewayConfig {
  name: string;
  enabled: boolean;
  host: string;
  port: number;
  swaggerEnabled: boolean;
  logLevel: ApiLogLevel;
  statsDb: string;
  /** Undefined = key omitted; pm-api-gwy resolves its default audit_index.db. */
  auditDb?: string;
  /** Undefined = key omitted (default data/clearing.db, read by /history). */
  clearingDb?: string;
  /** Undefined = key omitted (default data/eod.db, read by /clearing/settlements and /clearing/balances). */
  eodDb?: string;
  /** Undefined = key omitted (one collection "default": the data directory). */
  auditCollections?: AuditCollection[];
  /** Undefined = key omitted (default 60 s market-data cache). */
  marketDataCacheSec?: number;
  /** Bus addresses; undefined = key omitted (the local engine/index defaults). */
  enginePullAddr?: string;
  enginePubAddr?: string;
  indexPullAddr?: string;
  indexPubAddr?: string;
  credentials: ApiCredential[];
  /**
   * File beside the main one that holds `credentials` (`credentials_file`).
   * Undefined = the credentials are written inline.
   */
  credentialsFile?: string;
  rateLimitWritesPerSecond: number;
  rateLimitBurst: number;
  engineAuthSec: number;
  engineReplySec: number;
  waitAckSec: number;
  /**
   * Seconds a terminal order stays in pm-api-gwy's in-memory cache before
   * eviction. 0 disables eviction, letting the cache grow for the lifetime
   * of the process.
   */
  orderRetentionSec: number;
}

export interface EngineConfigDraft {
  sessionsEnabled: boolean;
  /**
   * When false, a MARKET_MAKER gateway may exist with no seed quotes (CV3
   * waived) and no quote stubs are generated.
   */
  requireMmSeedQuotes: boolean;
  /**
   * `simulation`: this deployment is a simulation. The engine does nothing
   * different; pm-sim-scenarios refuses a configuration without it, and
   * every audit trail's system.startup carries it. Written only when true.
   */
  simulation: boolean;
  /**
   * Country pm-scheduler uses for its bank-holiday/weekend calendar (name,
   * e.g. "Sweden", or ISO 3166-1 alpha-2 code, e.g. "SE"). Defaults to
   * "Sweden" -- see DEFAULT_COUNTRY in defaults.ts.
   */
  country: string;
  /**
   * `locale.session_timezone`: the IANA zone every process that buckets
   * events into a trading day uses. Written only when it differs from
   * DEFAULT_SESSION_TIMEZONE.
   */
  sessionTimezone: string;
  /** Seconds between indicative-price broadcasts during auctions. */
  auctionIndicativeIntervalSec: number;
  emitSchedule: boolean;
  snapshotIntervalSec: number;
  quoteHistoryMaxlen: number;
  dropCopyBufferSize: number;
  recentTradesMaxlen: number;
  depthSnapshotToleranceTicks: number;
  enforceCollars: boolean;
  enforceCircuitBreakers: boolean;
  schedule: WeeklyScheduleDraft;

  /**
   * Tick decimals given to newly created symbols. GUI-only: there is no
   * global tick_decimals key, every symbol writes its own.
   */
  tickDecimals: number;

  symbols: Record<string, SymbolConfig>;
  /** Preserves symbol insertion order for stable output. */
  symbolOrder: string[];
  gateways: GatewayConfig[];
  /** Written as `participant_defaults` when any key is set. */
  gatewayDefault: GatewayDefaultConfig;

  riskControls: {
    /** DEFAULT level derived from global static/dynamic band, if set. */
    globalStaticBandPct?: number;
    globalDynamicBandPct?: number;
    defaultLevel?: string;
    levels: Record<string, RiskLevel>;
  };

  circuitBreakerDefaults: {
    /**
     * Whether `circuit_breaker_defaults` is written. Without it a symbol
     * that has no `circuit_breaker` of its own has no circuit breaker.
     */
    include: boolean;
    windowNs: number;
    /** Empty = key omitted; the engine then applies its built-in ladder. */
    levels: Record<string, CbLevel>;
    levelOrder: string[];
    reopening: ReopeningConfig;
  };

  mmObligationDefaults: {
    enforceMmObligation: boolean;
    mmMaxSpreadTicks: number;
    mmMinQty: number;
  };

  /** Market-maker quote seeding controls. */
  seeding: {
    mmMidRange?: { min: number; max: number };
    seedLastPricesFromMm: boolean;
    seedLastPrices: boolean;
  };

  indices: IndexConfig[];
  combos: ComboConfig[];

  alfGateway: AlfGatewayProcConfig;
  postTradeGateway: PostTradeGatewayConfig;
  marketDataGateway: MarketDataGatewayConfig;
  balfGateway: BalfGatewayConfig;
  dcGateway: DcGatewayConfig;
  logServer: LogServerConfig;
  apiGateways: ApiGatewayConfig[];
  /** `monitor`: health beacons and pm-monitor. */
  monitor: MonitorConfigDraft;

  output: {
    filename: string;
    commentDefaultFields: boolean;
    /**
     * Write symbols and participants to symbols.yaml / participants.yaml,
     * listed under `include:` in the main file (pm-config-gen --split).
     */
    splitIncludes: boolean;
  };

  /** YAML this GUI version does not model; preserved on export keyed by top-level section. */
  unmappedYaml: Record<string, unknown>;
}
