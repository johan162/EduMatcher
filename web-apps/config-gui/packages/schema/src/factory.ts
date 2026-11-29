/** Factory helpers producing fully-defaulted draft fragments. */

import {
  DEFAULT_ALF_GATEWAY,
  DEFAULT_API_GATEWAY,
  DEFAULT_BALF_GATEWAY,
  DEFAULT_CB_LADDER,
  DEFAULT_ACE_EXPANSIONS,
  DEFAULT_ACE_INITIAL_BAND_PCT,
  DEFAULT_ACE_RANDOM_END_MAX_NS,
  DEFAULT_CB_WINDOW_NS,
  DEFAULT_COUNTRY,
  DEFAULT_DC_GATEWAY,
  DEFAULT_DEPTH_SNAPSHOT_TOLERANCE_TICKS,
  DEFAULT_DROP_COPY_BUFFER_SIZE,
  DEFAULT_DYNAMIC_BAND_PCT,
  DEFAULT_INDEX_BASE_VALUE,
  DEFAULT_INDEX_PUBLISH_INTERVAL_SEC,
  DEFAULT_LOG_CLIENT,
  DEFAULT_LOG_SERVER,
  DEFAULT_MONITOR,
  DEFAULT_MONITOR_THRESHOLDS,
  DEFAULT_SESSION_TIMEZONE,
  DEFAULT_AUCTION_INDICATIVE_INTERVAL_SEC,
  DEFAULT_MARKET_DATA_GATEWAY,
  DEFAULT_MM_MIN_QTY,
  DEFAULT_MM_SPREAD_TICKS,
  DEFAULT_MM_STUB_QTY,
  DEFAULT_OPENING_SPREAD_TICKS,
  DEFAULT_POST_TRADE_GATEWAY,
  DEFAULT_QUOTE_HISTORY_MAXLEN,
  DEFAULT_RECENT_TRADES_MAXLEN,
  DEFAULT_SCHEDULE,
  DEFAULT_SNAPSHOT_INTERVAL_SEC,
  DEFAULT_STATIC_BAND_PCT,
  DEFAULT_TICK_DECIMALS,
  defaultDisconnectBehaviour,
} from "./defaults.js";
import { MONITOR_THRESHOLD_RULES } from "./types.js";
import type {
  MonitorConfigDraft,
  AlfGatewayProcConfig,
  ApiGatewayConfig,
  BalfGatewayConfig,
  CbLevel,
  ComboConfig,
  DcGatewayConfig,
  EngineConfigDraft,
  GatewayConfig,
  IndexConfig,
  LogServerConfig,
  MarketDataGatewayConfig,
  MmQuoteSeed,
  ParticipantRole,
  PostTradeGatewayConfig,
  SymbolConfig,
} from "./types.js";

const MINUTE_NS = 60 * 1_000_000_000;

export function minutesToNs(minutes: number | null): number | null {
  if (minutes === null || minutes === 0) return null;
  return minutes * MINUTE_NS;
}

export function nsToMinutes(ns: number | null): number | null {
  if (ns === null) return null;
  return Math.round(ns / MINUTE_NS);
}

export function defaultCbLevels(): {
  levels: Record<string, CbLevel>;
  levelOrder: string[];
} {
  const levels: Record<string, CbLevel> = {};
  const levelOrder: string[] = [];
  for (const entry of DEFAULT_CB_LADDER) {
    levels[entry.name] = {
      priceShiftPct: entry.priceShiftPct,
      haltDurationNs: minutesToNs(entry.haltMinutes),
    };
    levelOrder.push(entry.name);
  }
  return { levels, levelOrder };
}

export function createAlfGatewayProc(): AlfGatewayProcConfig {
  return {
    include: false,
    enabled: true,
    name: DEFAULT_ALF_GATEWAY.name,
    bindAddress: DEFAULT_ALF_GATEWAY.bindAddress,
    port: DEFAULT_ALF_GATEWAY.port,
    heartbeatIntervalSec: DEFAULT_ALF_GATEWAY.heartbeatIntervalSec,
    handshakeTimeoutSec: DEFAULT_ALF_GATEWAY.handshakeTimeoutSec,
    idleTimeoutSec: DEFAULT_ALF_GATEWAY.idleTimeoutSec,
    maxConnections: DEFAULT_ALF_GATEWAY.maxConnections,
    maxClientQueue: DEFAULT_ALF_GATEWAY.maxClientQueue,
    maxCommandsPerSecond: DEFAULT_ALF_GATEWAY.maxCommandsPerSecond,
    maxErrorsBeforeDisconnect: DEFAULT_ALF_GATEWAY.maxErrorsBeforeDisconnect,
    errorWindowSec: DEFAULT_ALF_GATEWAY.errorWindowSec,
  };
}

export function createPostTradeGateway(): PostTradeGatewayConfig {
  return {
    include: false,
    name: DEFAULT_POST_TRADE_GATEWAY.name,
    bindAddress: DEFAULT_POST_TRADE_GATEWAY.bindAddress,
    port: DEFAULT_POST_TRADE_GATEWAY.port,
    heartbeatIntervalSec: DEFAULT_POST_TRADE_GATEWAY.heartbeatIntervalSec,
    idleTimeoutSec: DEFAULT_POST_TRADE_GATEWAY.idleTimeoutSec,
    maxConnections: DEFAULT_POST_TRADE_GATEWAY.maxConnections,
    maxClientQueue: DEFAULT_POST_TRADE_GATEWAY.maxClientQueue,
    replayRetentionSec: DEFAULT_POST_TRADE_GATEWAY.replayRetentionSec,
    allowedRoles: [...DEFAULT_POST_TRADE_GATEWAY.allowedRoles],
  };
}

export function createMarketDataGateway(): MarketDataGatewayConfig {
  return {
    include: false,
    enabled: DEFAULT_MARKET_DATA_GATEWAY.enabled,
    name: DEFAULT_MARKET_DATA_GATEWAY.name,
    bindAddress: DEFAULT_MARKET_DATA_GATEWAY.bindAddress,
    port: DEFAULT_MARKET_DATA_GATEWAY.port,
    heartbeatIntervalSec: DEFAULT_MARKET_DATA_GATEWAY.heartbeatIntervalSec,
    idleTimeoutSec: DEFAULT_MARKET_DATA_GATEWAY.idleTimeoutSec,
    maxClientQueue: DEFAULT_MARKET_DATA_GATEWAY.maxClientQueue,
    replayWindowSec: DEFAULT_MARKET_DATA_GATEWAY.replayWindowSec,
    maxConnections: DEFAULT_MARKET_DATA_GATEWAY.maxConnections,
    maxMessagesPerSecond: DEFAULT_MARKET_DATA_GATEWAY.maxMessagesPerSecond,
    maxSymbolsPerClient: DEFAULT_MARKET_DATA_GATEWAY.maxSymbolsPerClient,
    depthLevels: DEFAULT_MARKET_DATA_GATEWAY.depthLevels,
  };
}

export function createBalfGateway(): BalfGatewayConfig {
  return {
    include: false,
    enabled: true,
    name: DEFAULT_BALF_GATEWAY.name,
    bindAddress: DEFAULT_BALF_GATEWAY.bindAddress,
    port: DEFAULT_BALF_GATEWAY.port,
    heartbeatIntervalSec: DEFAULT_BALF_GATEWAY.heartbeatIntervalSec,
    idleTimeoutSec: DEFAULT_BALF_GATEWAY.idleTimeoutSec,
    maxClientQueue: DEFAULT_BALF_GATEWAY.maxClientQueue,
    heartbeatTimeoutSec: DEFAULT_BALF_GATEWAY.heartbeatTimeoutSec,
    authTimeoutSec: DEFAULT_BALF_GATEWAY.authTimeoutSec,
    maxConnections: DEFAULT_BALF_GATEWAY.maxConnections,
    maxMessagesPerSecond: DEFAULT_BALF_GATEWAY.maxMessagesPerSecond,
    maxErrorsBeforeDisconnect: DEFAULT_BALF_GATEWAY.maxErrorsBeforeDisconnect,
    errorWindowSec: DEFAULT_BALF_GATEWAY.errorWindowSec,
    duplicateSessionPolicy: DEFAULT_BALF_GATEWAY.duplicateSessionPolicy,
  };
}

export function createDcGateway(): DcGatewayConfig {
  return {
    include: false,
    name: DEFAULT_DC_GATEWAY.name,
    bindAddress: DEFAULT_DC_GATEWAY.bindAddress,
    port: DEFAULT_DC_GATEWAY.port,
    heartbeatIntervalSec: DEFAULT_DC_GATEWAY.heartbeatIntervalSec,
    idleTimeoutSec: DEFAULT_DC_GATEWAY.idleTimeoutSec,
    maxConnections: DEFAULT_DC_GATEWAY.maxConnections,
    maxClientQueue: DEFAULT_DC_GATEWAY.maxClientQueue,
  };
}

export function createLogServer(): LogServerConfig {
  return {
    include: false,
    enabled: DEFAULT_LOG_SERVER.enabled,
    name: DEFAULT_LOG_SERVER.name,
    bindAddress: DEFAULT_LOG_SERVER.bindAddress,
    port: DEFAULT_LOG_SERVER.port,
    dbPath: DEFAULT_LOG_SERVER.dbPath,
    retentionDays: DEFAULT_LOG_SERVER.retentionDays,
    maxMessageBytes: DEFAULT_LOG_SERVER.maxMessageBytes,
    maxClientQueue: DEFAULT_LOG_SERVER.maxClientQueue,
    writeBatchSize: DEFAULT_LOG_SERVER.writeBatchSize,
    writeBatchIntervalMs: DEFAULT_LOG_SERVER.writeBatchIntervalMs,
    heartbeatIntervalSec: DEFAULT_LOG_SERVER.heartbeatIntervalSec,
    pubsubEnabled: DEFAULT_LOG_SERVER.pubsubEnabled,
    pubPort: DEFAULT_LOG_SERVER.pubPort,
    pullPort: DEFAULT_LOG_SERVER.pullPort,
    leaseSec: DEFAULT_LOG_SERVER.leaseSec,
    maxLeaseSec: DEFAULT_LOG_SERVER.maxLeaseSec,
    maxSubscribers: DEFAULT_LOG_SERVER.maxSubscribers,
    notifyIntervalMs: DEFAULT_LOG_SERVER.notifyIntervalMs,
    backfillChunkRows: DEFAULT_LOG_SERVER.backfillChunkRows,
    maxBackfillMinutes: DEFAULT_LOG_SERVER.maxBackfillMinutes,
    maxBackfillRows: DEFAULT_LOG_SERVER.maxBackfillRows,
    maxPendingRows: DEFAULT_LOG_SERVER.maxPendingRows,
    pubSndhwm: DEFAULT_LOG_SERVER.pubSndhwm,
    client: { ...DEFAULT_LOG_CLIENT },
  };
}

/** The `monitor` block at its defaults, not written until `include`. */
export function createMonitor(): MonitorConfigDraft {
  return {
    include: false,
    ...DEFAULT_MONITOR,
    thresholds: Object.fromEntries(
      MONITOR_THRESHOLD_RULES.map((rule) => [rule, { ...DEFAULT_MONITOR_THRESHOLDS[rule] }]),
    ) as MonitorConfigDraft["thresholds"],
  };
}

export function createApiGateway(
  name: string = DEFAULT_API_GATEWAY.name,
): ApiGatewayConfig {
  return {
    name,
    enabled: true,
    host: DEFAULT_API_GATEWAY.host,
    port: DEFAULT_API_GATEWAY.port,
    swaggerEnabled: DEFAULT_API_GATEWAY.swaggerEnabled,
    logLevel: DEFAULT_API_GATEWAY.logLevel,
    statsDb: DEFAULT_API_GATEWAY.statsDb,
    credentials: [],
    rateLimitWritesPerSecond: DEFAULT_API_GATEWAY.rateLimitWritesPerSecond,
    rateLimitBurst: DEFAULT_API_GATEWAY.rateLimitBurst,
    engineAuthSec: DEFAULT_API_GATEWAY.engineAuthSec,
    engineReplySec: DEFAULT_API_GATEWAY.engineReplySec,
    waitAckSec: DEFAULT_API_GATEWAY.waitAckSec,
    orderRetentionSec: DEFAULT_API_GATEWAY.orderRetentionSec,
  };
}

export function createGateway(
  id: string,
  role: ParticipantRole = "TRADER",
): GatewayConfig {
  return {
    id,
    role,
    disconnectBehaviour: defaultDisconnectBehaviour(role),
  };
}

/** A new symbol config with the given tick precision and optional seed prices. */
export function createSymbol(
  tickDecimals: number = DEFAULT_TICK_DECIMALS,
  opts?: { lastBuyPrice?: number | null; lastSellPrice?: number | null },
): SymbolConfig {
  const config: SymbolConfig = { tickDecimals };
  if (opts?.lastBuyPrice !== undefined) config.lastBuyPrice = opts.lastBuyPrice;
  if (opts?.lastSellPrice !== undefined)
    config.lastSellPrice = opts.lastSellPrice;
  return config;
}

/** A blank explicit MM quote seed owned by the given MARKET_MAKER gateway. */
export function createMmQuoteSeed(gatewayId: string): MmQuoteSeed {
  return {
    gatewayId,
    bidPrice: null,
    askPrice: null,
    bidQty: DEFAULT_MM_STUB_QTY,
    askQty: DEFAULT_MM_STUB_QTY,
    tif: "DAY",
    seedOnce: true,
  };
}

/**
 * Derive an opening ("IPO") two-sided quote from a single reference price.
 *
 * The quote straddles the reference by `spreadTicks` total (half below, half
 * above), snapped to the symbol's tick grid. This keeps the reference price
 * within `[bid, ask]` so the seeded last prices, the visible book, and the
 * collar reference stay mutually consistent.
 */
export function deriveIpoQuote(
  gatewayId: string,
  referencePrice: number,
  tickDecimals: number,
  spreadTicks: number = DEFAULT_OPENING_SPREAD_TICKS,
  size: number = DEFAULT_MM_STUB_QTY,
): MmQuoteSeed {
  const tick = Math.pow(10, -tickDecimals);
  const halfDown = Math.floor(spreadTicks / 2);
  const halfUp = spreadTicks - halfDown;
  const bid = Number((referencePrice - halfDown * tick).toFixed(tickDecimals));
  const ask = Number((referencePrice + halfUp * tick).toFixed(tickDecimals));
  return {
    gatewayId,
    bidPrice: bid,
    askPrice: ask,
    bidQty: size,
    askQty: size,
    tif: "DAY",
    seedOnce: true,
  };
}

export function createIndex(id: string): IndexConfig {
  return {
    id,
    description: "",
    constituents: [],
    baseValue: DEFAULT_INDEX_BASE_VALUE,
    publishIntervalSec: DEFAULT_INDEX_PUBLISH_INTERVAL_SEC,
  };
}

export function createCombo(comboId: string): ComboConfig {
  return { comboId, comboType: "AON", tif: "DAY", legs: [] };
}

/** A blank, fully-defaulted draft — the "New" starting point. */
export function createBlankDraft(): EngineConfigDraft {
  const cb = defaultCbLevels();
  return {
    sessionsEnabled: false,
    requireMmSeedQuotes: true,
    simulation: false,
    country: DEFAULT_COUNTRY,
    sessionTimezone: DEFAULT_SESSION_TIMEZONE,
    auctionIndicativeIntervalSec: DEFAULT_AUCTION_INDICATIVE_INTERVAL_SEC,
    emitSchedule: true,
    snapshotIntervalSec: DEFAULT_SNAPSHOT_INTERVAL_SEC,
    quoteHistoryMaxlen: DEFAULT_QUOTE_HISTORY_MAXLEN,
    dropCopyBufferSize: DEFAULT_DROP_COPY_BUFFER_SIZE,
    recentTradesMaxlen: DEFAULT_RECENT_TRADES_MAXLEN,
    depthSnapshotToleranceTicks: DEFAULT_DEPTH_SNAPSHOT_TOLERANCE_TICKS,
    enforceCollars: true,
    enforceCircuitBreakers: true,
    schedule: {
      weekdays: {
        preOpen: DEFAULT_SCHEDULE.preOpen,
        openingAuction: DEFAULT_SCHEDULE.openingAuction,
        continuous: DEFAULT_SCHEDULE.continuous,
        closingAuction: DEFAULT_SCHEDULE.closingAuction,
        closingEnd: DEFAULT_SCHEDULE.closingEnd,
      },
    },
    tickDecimals: DEFAULT_TICK_DECIMALS,
    symbols: {},
    symbolOrder: [],
    gateways: [],
    gatewayDefault: {},
    riskControls: {
      globalStaticBandPct: undefined,
      globalDynamicBandPct: undefined,
      defaultLevel: undefined,
      levels: {},
    },
    circuitBreakerDefaults: {
      include: true,
      windowNs: DEFAULT_CB_WINDOW_NS,
      levels: cb.levels,
      levelOrder: cb.levelOrder,
      reopening: {
        enabled: true,
        initialBandPct: DEFAULT_ACE_INITIAL_BAND_PCT,
        expansions: DEFAULT_ACE_EXPANSIONS.map((r) => ({ ...r })),
        randomEndMaxNs: DEFAULT_ACE_RANDOM_END_MAX_NS,
      },
    },
    mmObligationDefaults: {
      enforceMmObligation: false,
      mmMaxSpreadTicks: DEFAULT_MM_SPREAD_TICKS,
      mmMinQty: DEFAULT_MM_MIN_QTY,
    },
    seeding: {
      mmMidRange: undefined,
      seedLastPricesFromMm: false,
      seedLastPrices: false,
    },
    indices: [],
    combos: [],
    alfGateway: createAlfGatewayProc(),
    postTradeGateway: createPostTradeGateway(),
    marketDataGateway: createMarketDataGateway(),
    balfGateway: createBalfGateway(),
    dcGateway: createDcGateway(),
    logServer: createLogServer(),
    apiGateways: [],
    monitor: createMonitor(),
    output: { filename: "engine_config.yaml", commentDefaultFields: false, splitIncludes: false },
    unmappedYaml: {},
  };
}

/** Effective static/dynamic band for the derived DEFAULT collar level. */
export function effectiveDefaultCollar(
  draft: EngineConfigDraft,
): { staticBandPct: number; dynamicBandPct: number } | undefined {
  const { globalStaticBandPct, globalDynamicBandPct } = draft.riskControls;
  if (globalStaticBandPct === undefined && globalDynamicBandPct === undefined) {
    return undefined;
  }
  return {
    staticBandPct: globalStaticBandPct ?? DEFAULT_STATIC_BAND_PCT,
    dynamicBandPct: globalDynamicBandPct ?? DEFAULT_DYNAMIC_BAND_PCT,
  };
}
