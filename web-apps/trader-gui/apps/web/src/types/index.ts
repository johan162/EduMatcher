/**
 * Core TypeScript types mirroring the pm-api-gwy REST shapes and pm-msgen
 * WebSocket payloads defined in Appendix A of EduMatcher-Trading-GUI.md.
 *
 * Two contracts live here:
 *  • REST resource shapes  — defined by gateway Pydantic models / OpenAPI
 *  • WS `data` payloads    — pm-msgen `to_dict()` payloads forwarded verbatim,
 *                            using ENGINE field names (qty, client_tag, …)
 */

// ── Enums ─────────────────────────────────────────────────────────────────────
export type Side = "BUY" | "SELL";

export type OrderType =
  "MARKET" | "LIMIT" | "STOP" | "STOP_LIMIT" | "FOK" | "ICEBERG" | "IOC" | "TRAILING_STOP";

export type Tif = "DAY" | "GTC" | "ATO" | "ATC";

export type SmpAction = "NONE" | "CANCEL_AGGRESSOR" | "CANCEL_RESTING" | "CANCEL_BOTH";

export type OrderStatus =
  "NEW" | "PARTIAL" | "FILLED" | "CANCELLED" | "REJECTED" | "EXPIRED" | "PENDING"; // local-only — not yet acked

export type SessionState =
  "PRE_OPEN" | "OPENING_AUCTION" | "CONTINUOUS" | "CLOSING_AUCTION" | "CLOSED";

export type GatewayRole = "TRADER" | "MARKET_MAKER" | "ADMIN";

export type ResumptionMode = "AUCTION" | "CONTINUOUS";

// M2 (docs-design/reviews/EduMatcher-Trader-GUI-Review.md): why the engine
// cancelled a resting/aggressor order itself, as opposed to a trader-
// requested cancel (which carries no cancel_reason). Mirrors the engine's
// OrderCancelledCancelReason (models/generated/order.py).
export type CancelReason =
  | "SELF_MATCH_PREVENTED"
  | "INSUFFICIENT_LIQUIDITY"
  | "KILL_SWITCH"
  | "CIRCUIT_BREAKER_HALT"
  | "GATEWAY_DISCONNECT"
  | "ADMIN_CANCEL_SYMBOL"
  | "QUOTE_REPLACED"
  | "QUOTE_LEG_FILLED"
  | "COMBO_FAILED";

export type RejectCode =
  | "MALFORMED_MESSAGE"
  | "MISSING_FIELD"
  | "INVALID_VALUE"
  | "UNSUPPORTED_FIELD"
  | "AUTH_REQUIRED"
  | "AUTH_FAILED"
  | "ROLE_DENIED"
  | "NOT_OWNER"
  | "RATE_LIMITED"
  | "GATEWAY_NOT_CONFIGURED"
  | "UNKNOWN_SYMBOL"
  | "SYMBOL_NOT_READY"
  | "TICK_VIOLATION"
  | "LOT_VIOLATION"
  | "PRICE_OUT_OF_RANGE"
  | "QTY_OUT_OF_RANGE"
  | "COLLAR_BREACH"
  | "MAX_ORDER_QTY"
  | "MAX_ORDER_VALUE"
  | "POSITION_LIMIT"
  | "KILL_SWITCH_ACTIVE"
  | "MARKET_CLOSED"
  | "SESSION_NOT_PERMITTED"
  | "INSTRUMENT_HALTED"
  | "CIRCUIT_BREAKER_ACTIVE"
  | "ORDER_NOT_FOUND"
  | "ORDER_ALREADY_TERMINAL"
  | "AMEND_NOT_PERMITTED"
  | "DUPLICATE_ORDER"
  | "INSUFFICIENT_LIQUIDITY"
  | "SELF_MATCH_PREVENTED"
  | "INTERNAL_ERROR"
  | "UNKNOWN";

// ── REST: status ──────────────────────────────────────────────────────────────
/** `GET /api/v1/status` — who the caller is. */
export interface StatusResponse {
  gateway_id: string;
  gateway_role: GatewayRole;
  gateway_count?: number; // ADMIN keys only
}

// ── REST: Order ───────────────────────────────────────────────────────────────
/**
 * Canonical order shape used across the UI. It is NOT the raw wire shape:
 * `GET /orders` returns the engine's pm-msgen `OrderDisplay`, whose id key is
 * `id`, whose timestamp is `ts_ns` (epoch nanoseconds), and whose client tag
 * is `client_tag`; the gateway's cached rows (private WebSocket
 * `orders.snapshot`) are thinner and keyed on `order_id`.
 * `normalizeOrder()` (below) folds both into this one shape, so
 * every screen reads `order_id`/`updated_at`/`client_tag` regardless of
 * which path served the data.
 */
export interface Order {
  order_id: string;
  client_tag?: string | null;
  symbol: string;
  side: Side;
  order_type: OrderType;
  tif: Tif;
  quantity: number;
  remaining_qty: number;
  price: number | null;
  stop_price: number | null;
  visible_qty: number | null;
  trail_offset: number | null;
  smp_action: SmpAction | null;
  status: OrderStatus;
  oco_group_id?: string | null;
  combo_parent_id?: string | null;
  /** Present on admin cross-gateway views; absent on own-gateway /orders */
  gateway_id?: string;
  /** Order timestamp, ISO-normalised for display. */
  updated_at: string | null;
}

/**
 * Response of `POST /api/v1/orders` (schemas.OrderAccepted). `202` means the
 * order reached the engine, NOT that it was accepted — that authority is the
 * `order.ack` event. Submitting with `?wait=ack` folds the first ack into this
 * response: `status` becomes `"ACKED"`, `accepted` is the ack verdict, and
 * `event` is the raw `order.ack` payload. Without `wait`, `status` is
 * `"PENDING"` and `accepted`/`event` are null. Under `wait=ack` an ack that
 * does not arrive in time is a `202` `PENDING` body with `ack_timeout: true`:
 * the order is submitted and must be reconciled (§12.9).
 */
export interface OrderAccepted {
  order_id: string;
  client_tag?: string | null;
  status: "PENDING" | "ACKED";
  /** null when not waited-on or the ack timed out; otherwise the ack verdict. */
  accepted: boolean | null;
  /** Stable machine-readable rejection code, if the wait-on-ack resolved with a reject. */
  reject_code?: RejectCode | null;
  /** Raw `order.ack` payload when `wait=ack` resolved, else null. */
  event: OrderAckData | null;
  /** True when `wait=ack` gave up waiting; the order was still sent. */
  ack_timeout: boolean;
}

/**
 * The two shapes `GET /orders` can return: the rich engine `OrderDisplay`
 * (id/ts_ns/client_tag) and the thin gateway cache fallback that a reply
 * timeout produces (order_id, no display prices). Everything is optional so a
 * single normalizer can accept either.
 */
export interface RawOrder {
  id?: string;
  order_id?: string;
  symbol?: string;
  side?: Side;
  order_type?: OrderType;
  tif?: Tif;
  quantity?: number;
  qty?: number; // ack/fill/amend events and the /ws/private snapshot cache use `qty`
  remaining_qty?: number;
  price?: number | null;
  stop_price?: number | null;
  visible_qty?: number | null;
  trail_offset?: number | null;
  smp_action?: SmpAction | null;
  // The gateway session cache (snapshot rows) also emits "AMENDED", which is
  // not a canonical OrderStatus — normalizeOrder folds it back to NEW/PARTIAL.
  status?: OrderStatus | "AMENDED";
  oco_group_id?: string | null;
  combo_parent_id?: string | null;
  gateway_id?: string;
  ts_ns?: number | null; // OrderDisplay: epoch nanoseconds
  client_tag?: string | null; // OrderDisplay
  updated_at?: string | null;
}

/** Every value {@link OrderStatus} admits, for narrowing an arbitrary string. */
const ORDER_STATUSES: ReadonlySet<string> = new Set<OrderStatus>([
  "NEW",
  "PARTIAL",
  "FILLED",
  "CANCELLED",
  "REJECTED",
  "EXPIRED",
  "PENDING",
]);

/**
 * Narrow a status from the wire, falling back to what the quantities say.
 *
 * A cast is not enough here, and that is not hypothetical. `order.fill.status`
 * was the one status field the message spec left as an unconstrained string,
 * and it drifted: six engine publish sites sent `PARTIAL` while the
 * continuous-matching path sent `PARTIAL_FILL`. `applyFill` cast the value
 * straight into this union, so the odd one landed in the store as something
 * the union does not contain — `isTerminal` returned false (right by accident)
 * and `orderGroups`' `STATUS_ORDER` never matched it, so a partially filled
 * order dropped out of every group summary. The tests all fed `PARTIAL` and
 * stayed green.
 *
 * The engine now declares the enum and sends one value. This is the belt: an
 * unknown status resolves from the quantities, which is the same fold that was
 * already applied to the cache-only `AMENDED` marker.
 *
 * *quantity* must be the order's total. A caller that does not have it on the
 * message should pass what it already knows about the order, because with
 * `quantity` at 0 every unfilled remainder reads as NEW.
 */
export function toOrderStatus(
  raw: string | null | undefined,
  remaining: number,
  quantity: number,
): OrderStatus {
  if (raw && ORDER_STATUSES.has(raw)) return raw as OrderStatus;
  if (raw === undefined || raw === null) return "PENDING";
  // All three outcomes, not two. `remaining <= 0` is a finished order, and
  // reading it as NEW — which an earlier version of this did — would have put
  // a filled order back at the top of the blotter.
  if (remaining <= 0) return "FILLED";
  return remaining < quantity ? "PARTIAL" : "NEW";
}

/**
 * Fold either `/orders` shape into the canonical {@link Order}. The engine
 * `OrderDisplay` uses `id`/`ts_ns`/`client_tag`; the reply-timeout cache
 * fallback uses `order_id` and omits the display fields — this reconciles both
 * so no screen has to know which one it got.
 */
export function normalizeOrder(raw: RawOrder): Order {
  const tsNs = raw.ts_ns ?? null;
  const quantity = raw.quantity ?? raw.qty ?? 0;
  const remaining = raw.remaining_qty ?? quantity;
  // "AMENDED" is a cache-only marker; an amended order is still working, so
  // it resolves to PARTIAL (some already filled) or NEW from the quantities —
  // as does any other status this union does not contain.
  const status = toOrderStatus(raw.status, remaining, quantity);
  return {
    order_id: raw.id ?? raw.order_id ?? "",
    client_tag: raw.client_tag ?? null,
    symbol: raw.symbol ?? "",
    side: raw.side ?? "BUY",
    order_type: raw.order_type ?? "LIMIT",
    tif: raw.tif ?? "DAY",
    quantity,
    remaining_qty: remaining,
    price: raw.price ?? null,
    stop_price: raw.stop_price ?? null,
    visible_qty: raw.visible_qty ?? null,
    trail_offset: raw.trail_offset ?? null,
    smp_action: raw.smp_action ?? null,
    status,
    oco_group_id: raw.oco_group_id ?? null,
    combo_parent_id: raw.combo_parent_id ?? null,
    gateway_id: raw.gateway_id,
    updated_at: raw.updated_at ?? (tsNs === null ? null : new Date(tsNs / 1e6).toISOString()),
  };
}

/**
 * One row of `GET /api/v1/history/orders/{order_id}` — a durable `order_events`
 * record from stats.db, in chronological order. Prices are display money.
 * `event_type` is the stats vocabulary (ACK/REJECT/FILL/AMEND/CANCEL/EXPIRE and
 * combo/oco/quote variants), NOT the live OrderStatus. `priority_reset` is 0/1.
 */
export interface OrderHistoryEvent {
  seq: number;
  ts: string; // ISO-8601 UTC ms
  event_type: string;
  order_id: string;
  gateway_id: string;
  symbol: string;
  side: string | null;
  order_type: string | null;
  tif: string | null;
  price: number | null;
  quantity: number | null;
  remaining_qty: number | null;
  status: string | null;
  fill_price: number | null;
  fill_qty: number | null;
  /** The fill's trade ids as JSON text (`'["T1","T2"]'`), as pm-stats stores them; null when none. */
  trade_ids: string | null;
  reason: string | null;
  client_tag: string | null;
  combo_parent_id: string | null;
  oco_group_id: string | null;
  priority_reset: number | null;
}

export interface OrderHistoryResponse {
  events: OrderHistoryEvent[];
  count: number;
  /**
   * The point pm-stats prunes this gateway's order events from, or `null`
   * when nothing is pruned. Events before it are gone, so an order placed
   * earlier may have a partial timeline or none at all.
   */
  retained_from?: string | null;
}

/**
 * `GET /api/v1/history/fills` — durable FILL `order_events` from stats.db,
 * the same row shape as `/history/orders/{id}` filtered to fills (§13.5.1).
 * The historical `trade_ids` is the JSON text of the trade-id array; the live
 * `order.fill` event carries the array itself. `fill_price` is already display money
 * (persisted verbatim from the private `order.fill` payload). The envelope is
 * the standard keyset-paginated list shape.
 *
 * `retained_from` is the ISO timestamp of the oldest order event pm-stats
 * still holds. Anything earlier has been pruned by the recorder's retention
 * setting, so an apparently short history is a retention boundary rather
 * than an absence of trading. Null when the table is empty.
 */
export interface HistoryFillsResponse {
  events: OrderHistoryEvent[];
  count: number;
  has_more: boolean;
  next_cursor: string | null;
  retained_from?: string | null;
}

/**
 * Responses of `POST /api/v1/oco`, `POST /api/v1/combos` and `POST /api/v1/quotes`.
 * Each echoes the id its cancel takes; all answer `202`/`PENDING` at once (the
 * verdict follows on the private WebSocket).
 */
export interface OcoPending {
  oco_id: string;
  status: "PENDING";
}

export interface ComboPending {
  combo_id: string;
  status: "PENDING";
}

export interface QuotePending {
  symbol: string;
  quote_id: string | null;
  status: "PENDING";
}

// ── REST: Fill (private order.fill event / pm-msgen OrderFill) ────────────────
export interface Fill {
  gateway_id: string;
  order_id: string;
  fill_qty: number;
  fill_price: number;
  remaining_qty: number;
  status: OrderStatus; // PARTIAL | FILLED
  /** Public trade id(s) composing this fill; [] if none. */
  trade_ids: string[];
  symbol?: string;
  side?: Side;
  order_type?: OrderType; // present when the engine had the order to hand
  tif?: Tif;
  qty?: number; // original order qty (engine name)
  price?: number;
  client_tag?: string;
  oco_group_id?: string;
  combo_parent_id?: string;
  quote_id?: string;
  leg_index?: number;
}

// ── REST: Trade (public print) ────────────────────────────────────────────────
export interface Trade {
  id: string;
  run_seq?: number;
  symbol: string;
  price: number;
  quantity: number;
  aggressor_side: Side;
  ts: string;
}

/**
 * One row of `GET /api/v1/history/trades` (stats `trade_log`, prices already
 * converted to display money). Note the id field is `trade_id`, `ts` is ISO,
 * and an auction print carries `aggressor_side: "AUCTION"`.
 */
export interface HistoryTrade {
  ts: string;
  trade_id: string;
  symbol: string;
  price: number;
  quantity: number;
  tick_decimals: number;
  aggressor_side: "BUY" | "SELL" | "AUCTION";
  buy_gateway_id?: string;
  sell_gateway_id?: string;
}

export interface HistoryTradesResponse {
  trades: HistoryTrade[];
  count: number;
  has_more: boolean;
  next_cursor: string | null;
}

// ── Book / Depth / Auction (market-data) ─────────────────────────────────────
export interface BookLevel {
  price: number;
  qty: number;
  count: number;
}

export interface BookSnapshot {
  symbol: string;
  bids: BookLevel[];
  asks: BookLevel[];
  last_price: number | null;
  last_qty: number | null;
  last_buy_price?: number | null;
  last_sell_price?: number | null;
}

export interface DepthMetrics {
  symbol: string;
  mid_price: number;
  bid_depth: number;
  ask_depth: number;
  imbalance: number;
  cost_to_move: number;
}

/**
 * Final uncross result. pm-msgen carries `reason`, NOT an `indicative` flag.
 * The indicative is a separate message type (AuctionIndicative).
 * Envelope type: "auction"
 */
export type AuctionReason = "SCHEDULED" | "REOPEN" | "RECOVERY" | "BACKSTOP";

export interface AuctionResult {
  symbol: string;
  eq_price: number | null; // null if nothing crossed
  eq_qty: number;
  imbalance_side: Side | null;
  imbalance_qty: number;
  trades_count: number;
  reason: AuctionReason;
}

/**
 * Running call-phase indicative.
 * Envelope type: "auction.indicative" (same `auction` channel).
 */
export interface AuctionIndicative {
  symbol: string;
  phase: "OPENING_AUCTION" | "CLOSING_AUCTION";
  eq_price: number | null; // null if book would not cross yet
  eq_qty: number;
  imbalance_side: Side | null;
  imbalance_qty: number;
}

// ── Session event ─────────────────────────────────────────────────────────────
export interface SessionEvent {
  state: SessionState;
  prev_state?: SessionState;
  /** Present only on a scheduler-driven transition. pm-msgen NextTransition:
   * the phase moved-to is `state` (NOT `to_state`), plus an ISO `at`. */
  next?: {
    state: SessionState;
    at: string; // scheduled transition time (ISO-8601)
  };
}

// ── Circuit breaker events ────────────────────────────────────────────────────
/** Discriminate halt vs resume on the envelope `topic`, not an `action` field. */
export interface CircuitBreakerHalt {
  symbol: string;
  level: string | null; // level NAME, e.g. "L2"; null on ADMIN halt
  trigger_price: number | null; // null on non-price halt
  reference_price: number | null;
  resume_at_ns: number | null; // epoch nanoseconds; null = indefinite halt
  halt_source?: string; // "CIRCUIT_BREAKER" | "ADMIN"
  corridor_low?: number | null;
  corridor_high?: number | null;
  expansion?: number | null;
}

export interface CircuitBreakerResume {
  symbol: string;
  halt_source?: string;
  reason?: string;
  clamped?: boolean | null;
  print_price?: number | null;
}

// ── Positions ─────────────────────────────────────────────────────────────────
export interface Position {
  symbol: string;
  net_qty: number; // + long, - short
  last_price: number | null;
  avg_cost?: number | null;
  market_value?: number | null;
  /**
   * Realized P&L from `clearing.db`, over three windows: today's trading
   * session, month-to-date and year-to-date. Durable across a gateway
   * restart, unlike the old in-memory figure, and `null` when pm-clearing
   * is not deployed.
   */
  realized_pnl_session?: number | null;
  realized_pnl_mtd?: number | null;
  realized_pnl_ytd?: number | null;
  unrealized_pnl?: number | null;
}

// ── MM quote legs (§14.3) ─────────────────────────────────────────────────────
/** pm-msgen QuoteLeg. leg_side is "BUY"/"SELL", not "bid"/"ask". */
export interface QuoteLeg {
  quote_id: string;
  order_id: string;
  symbol: string;
  leg_side: Side;
  price?: number | null;
  qty: number;
  remaining: number;
  filled: number;
  status: string;
  quote_status: string;
}

/**
 * pm-msgen `ActiveQuote` — one active two-sided quote with both legs' live
 * state, from `GET /api/v1/quotes` (§14.3). This is the authoritative
 * per-side source for the quote cards (§14.1): it always carries bid/ask price,
 * qty, remaining_qty and status, so `filled = qty - remaining_qty`. A leg whose
 * resting order is gone reports `MISSING` with zero quantities rather than being
 * omitted. `bid_price`/`ask_price` are display money and ALWAYS present (may be
 * null). `tif` is NOT carried here — it lives only on the submitted request.
 */
export interface ActiveQuote {
  quote_id: string;
  gateway_id: string;
  symbol: string;
  state: string;
  bid_order_id: string;
  ask_order_id: string;
  bid_price: number | null;
  ask_price: number | null;
  bid_qty: number;
  ask_qty: number;
  bid_remaining_qty: number;
  ask_remaining_qty: number;
  bid_status: string;
  ask_status: string;
}

/** `GET /api/v1/quotes` response. */
export interface QuoteBootstrapResponse {
  quotes: ActiveQuote[];
}

/**
 * `GET /api/v1/quotes/legs` response. IMPORTANT: this endpoint returns TWO
 * structurally different `legs` shapes (§14.3 finding):
 *  - engine round-trip (cold cache): `legs` are full {@link QuoteLeg} records,
 *    plus the `show_requested`/`complete`/`recent` envelope keys.
 *  - session-cache fast-path (warm, after any quote.ack/status landed): `legs`
 *    are per-QUOTE ack/status dicts (`quote_id`, `accepted`, `reason`,
 *    `bid_order_id`, `ask_order_id`, `status`) — NO `order_id`/`leg_side`/qty.
 * So `legs` is typed `unknown[]` and normalized defensively in `lib/quotes.ts`.
 */
export interface QuoteLegsResponse {
  legs: unknown[];
  show_requested?: string;
  complete?: boolean;
  recent?: unknown[];
}

// ── Symbol metadata ───────────────────────────────────────────────────────────
/** Raw shape from GET /api/v1/symbols (pm-msgen SymbolInfo). */
export interface SymbolInfoDTO {
  symbol: string;
  tick_decimals: number;
  prev_close?: number | null;
  enforce_mm_obligation?: boolean | null;
  mm_max_spread_ticks?: number | null;
  mm_min_qty?: number | null;
}

/**
 * Merged view stored in useSymbolStore (§18.1.5).
 * tick_decimals/prev_close from /symbols, level from /reference (ReferenceSymbol).
 *
 * `collar_reference_price` is the live per-symbol collar anchor. It is NOT in
 * /symbols, /reference or /reference/risk (those carry no per-symbol price); it
 * is exposed ONLY on the ADMIN-only GET /api/v1/admin/risk/state as
 * `collar_reference_price`, so it stays null for TRADER/MARKET_MAKER and is
 * populated only by the ADMIN Symbol/Risk screens. Order-entry uses a live
 * price hint instead (see usePriceHint).
 */
export interface Symbol {
  symbol: string;
  tick_decimals: number;
  prev_close: number | null;
  collar_reference_price: number | null; // ADMIN-only, from /admin/risk/state
  level?: string | null; // collar profile name from /reference
}

// ── Admin types ───────────────────────────────────────────────────────────────
export interface AdminGateway {
  id: string; // pm-msgen GatewayInfo.id
  role: GatewayRole;
  connected: boolean;
  description?: string;
  /** When the engine accepted the current connection (epoch ns); absent while offline. */
  connected_since_ns?: number;
}

/** pm-msgen news.event — one pm-market-sim headline (public). */
export interface NewsEvent {
  id: string;
  ts_ns: number;
  scope: "SYMBOL" | "SECTOR" | "MARKET";
  /** Symbols (SYMBOL) or sector names (SECTOR); empty for MARKET. */
  targets: string[];
  kind: string;
  status: "RUMOUR" | "CONFIRMED" | "RETRACTED";
  headline: string;
  /** Tone, -1 (bad) to 1 (good). */
  sentiment: number;
  /** Rumours only. */
  credibility?: number;
  /** The rumour a CONFIRMED or RETRACTED event resolves. */
  related_id: string;
}

/** GET /api/v1/news: one page, newest first, plus each sector's symbols. */
export interface NewsSnapshot {
  news: NewsEvent[];
  sectors: Record<string, string[]>;
}

/**
 * GET /api/v1/companies/{symbol}: one pm-compdb-cli company profile. Money is
 * in millions of USD; the last five fields are derived by the database view.
 */
export interface CompanyProfile {
  symbol: string;
  name: string;
  sector: string;
  industry: string;
  headquarters: string | null;
  purpose: string | null;
  key_market: string | null;
  market_position: string | null;
  origin: string | null;
  founders: string | null;
  founder_story: string | null;
  founded_year: number | null;
  ipo_year: number | null;
  ipo_valuation_musd: number | null;
  ceo_name: string | null;
  ceo_since: number | null;
  ceo_industry_years: number | null;
  employees: number | null;
  fiscal_year: number | null;
  revenue_musd: number | null;
  net_income_musd: number | null;
  revenue_growth_pct: number | null;
  operating_margin_pct: number | null;
  free_cash_flow_musd: number | null;
  market_cap_musd: number | null;
  dividend_yield_pct: number | null;
  debt_to_equity: number | null;
  credit_rating: string | null;
  /** Comma-separated tickers. */
  competitors: string | null;
  key_risk: string | null;
  years_in_business: number | null;
  ceo_tenure_years: number | null;
  pe_ratio: number | null;
  ps_ratio: number | null;
  net_margin_pct: number | null;
}

/** pm-msgen HaltedSymbol / circuit_breaker.halt broadcast. */
export interface HaltEntry {
  symbol: string;
  level?: string | null;
  resume_at_ns?: number | null;
  halt_source?: string | null;
  trigger_price?: number | null;
  reference_price?: number | null;
}

/**
 * Kinds surfaced in the admin Monitor Log / dashboard feed. Derived from the
 * envelope `type`/`topic` — NOT from a server `event_type` field (the admin
 * monitor forwards the SAME uniform envelopes as the other sockets; there is no
 * `monitor.event` wrapper). `GAP` is a client-side marker inserted when a
 * reconnect snapshot arrives and events between disconnect and it were lost.
 */
export type MonitorEventKind =
  | "ACK"
  | "FILL"
  | "CANCEL"
  | "AMEND"
  | "EXPIRE"
  | "REJECT"
  | "SESSION"
  | "CB"
  | "ADMIN"
  | "GAP";

/** One normalized row in the admin Monitor Log (§15.9) / dashboard feed (§15.1.3). */
export interface MonitorEvent {
  /** Client-assigned key for React lists. */
  id: string;
  /** Per-topic sequence from the envelope, or null (session/CB/gap). */
  seq: number | null;
  ts: string;
  kind: MonitorEventKind;
  topic: string;
  gateway_id: string | null;
  symbol: string | null;
  order_id: string | null;
  detail: string;
}

/**
 * One cross-gateway order from the admin monitor snapshot / `GET /admin/orders`.
 * Only `order_id`, `status`, `gateway_id` are gateway-guaranteed; the rest are
 * engine-payload passthrough (present depending on the last event folded in).
 */
export interface AdminOrder {
  order_id: string;
  gateway_id: string;
  status: string;
  symbol?: string;
  side?: Side;
  order_type?: OrderType;
  price?: number | null;
  quantity?: number;
  remaining_qty?: number;
  fill_qty?: number;
  fill_price?: number | null;
  [key: string]: unknown;
}

/**
 * `monitor.snapshot` frame `data` (§6.9). `halts`/`gateways` are OBJECTS
 * (`{halted:[]}` / `{gateways:[]}`) and are `null` when their engine query timed
 * out — the failed keys are listed in `incomplete`. `orders` and `last_seq` are
 * always present.
 */
export interface MonitorSnapshotData {
  orders: AdminOrder[];
  halts: { halted: HaltEntry[] } | null;
  gateways: { gateways: AdminGateway[] } | null;
  last_seq: Record<string, number>;
  incomplete: string[];
}

/** `GET /api/v1/admin/orders` — current-state cross-gateway orders, filtered. */
export interface AdminOrdersResponse {
  count: number;
  orders: AdminOrder[];
  /** Terminal orders age out of the cache after this many seconds (0 = never). */
  retention_sec: number;
}

/** One audited event from `GET /api/v1/admin/orders/{order_id}/audit` (pm-audit index). */
export interface AdminOrderLifecycleEvent {
  timestamp: string;
  topic: string;
  gateway_id: string;
  symbol: string | null;
  order_id: string;
  /** Raw stored payload (JSON string or object depending on the audit index). */
  payload: unknown;
}

export interface AdminOrderLifecycleResponse {
  order_id: string;
  /** Stamp of the newest audit line the (hand-built) index holds; null when empty. */
  indexed_through: string | null;
  count: number;
  events: AdminOrderLifecycleEvent[];
}

/**
 * `POST /api/v1/admin/symbols/{symbol}/cancel-orders` response (engine `CancelSymbolAck`).
 * A rejected command is surfaced by the gateway as `409 KILL_SWITCH_REJECTED`,
 * so a `200` body here always has `accepted: true`.
 */
export interface AdminSymbolKillSwitchResponse {
  accepted: boolean;
  symbol: string;
  reason: string;
  cancelled_orders: number;
  cancelled_quotes: number;
  command_id?: string;
}

/**
 * `POST /api/v1/admin/gateways/{gateway_id}/kill-switch` response (engine `KillSwitchGatewayAck`).
 * Cancels every resting order/quote of one named participant (without
 * disconnecting it). Rejection → `409 KILL_SWITCH_REJECTED`, so a success body always has
 * `accepted: true`.
 */
export interface AdminGatewayKillSwitchResponse {
  accepted: boolean;
  target_gateway_id: string;
  reason: string;
  cancelled_orders: number;
  cancelled_quotes: number;
  command_id?: string;
}

/**
 * `POST /api/v1/admin/gateways/{gateway_id}/disconnect` response (engine `GatewayKickAck`).
 * The engine ended the participant's session (`risk.gateway_kick`, naming the
 * calling ADMIN). An unknown, a disconnected or the caller's own gateway →
 * `409 DISCONNECT_REJECTED`, so a success body always has `accepted: true`.
 */
export interface AdminGatewayDisconnectResponse {
  accepted: boolean;
  target_gateway_id: string;
  reason: string;
  command_id?: string;
}

/**
 * `POST /api/v1/admin/market/kill-switch` response (engine `KillSwitchGlobalAck`).
 * Full-market emergency stop: cancels every resting order/quote for every
 * gateway. Adds `affected_gateways` to the usual counters.
 */
export interface AdminGlobalKillSwitchResponse {
  accepted: boolean;
  reason: string;
  cancelled_orders: number;
  cancelled_quotes: number;
  affected_gateways: number;
  command_id?: string;
}

/**
 * `POST /api/v1/admin/symbols/{symbol}/halt` response (engine `SymbolHaltAck`).
 * `level` is honoured end-to-end: naming one of the symbol's configured CB
 * levels runs the real breaker activation (auto-resume); omitting it is an
 * indefinite halt. Rejection → `409 HALT_REJECTED`.
 */
export interface SymbolHaltAckResponse {
  accepted: boolean;
  symbol: string;
  reason: string;
  cancelled_quotes: number;
  command_id?: string;
}

/** `POST /api/v1/admin/symbols/{symbol}/resume` response (engine `SymbolResumeAck`). */
export interface SymbolResumeAckResponse {
  accepted: boolean;
  symbol: string;
  reason: string;
  command_id?: string;
}

/** One configured exchange index (static config from `/admin/indexes`). */
export interface AdminIndex {
  id: string;
  description: string;
  base_value: number;
  constituents: string[];
}

/** `GET /api/v1/reference/indexes` — static index config (not live level/divisor). */
export interface ReferenceIndexesResponse {
  indexes: AdminIndex[];
  config_version: string | null;
}

/** `GET /api/v1/history/indexes` — index ids with recorded stats. */
export interface IndexIdsResponse {
  index_ids: string[];
  count: number;
}

/**
 * One `daily_stats`-style row for an index (dimensionless levels, no tick
 * conversion). Columns beyond the documented ones are passed through.
 */
export interface IndexDailyRow {
  date?: string;
  index_id?: string;
  open_level?: number | null;
  high_level?: number | null;
  low_level?: number | null;
  close_level?: number | null;
  close_session_state?: string | null;
  [key: string]: unknown;
}

/** `GET /api/v1/history/index-daily` — keyset-paginated index OHLC. */
export interface IndexDailyResponse {
  daily: IndexDailyRow[];
  count: number;
  has_more: boolean;
  next_cursor: string | null;
}

// ── History: daily rollup (GET /history/daily) ───────────────────────────────
/**
 * One row of `daily_stats`, already converted from integer ticks to display
 * money by the gateway using the row's own `tick_decimals`.
 */
export interface DailyStat {
  date: string; // YYYY-MM-DD
  symbol: string;
  open_price: number | null;
  high_price: number | null;
  low_price: number | null;
  close_price: number | null;
  open_bid: number | null;
  open_ask: number | null;
  close_bid: number | null;
  close_ask: number | null;
  volume: number;
  trade_count: number;
  turnover: number;
  vwap: number | null;
  largest_trade_qty: number | null;
  largest_trade_price: number | null;
  tick_decimals: number | null;
}

/**
 * The standard paginated list envelope. Note the key is `daily`, not `stats`
 * as an earlier revision of the design document had it.
 */
export interface DailyStatsResponse {
  daily: DailyStat[];
  count: number;
  has_more: boolean;
  next_cursor: string | null;
}

// ── Reference bundle (GET /reference, and `reference` inside bootstrap) ──────
/** Static price-collar bands, in percent. Omitted (undefined) when unconfigured. */
export interface Collar {
  static_band_pct: number | null;
  dynamic_band_pct: number | null;
}

/** One rung of a symbol's circuit-breaker ladder (§15.5.2). */
export interface CircuitBreakerLevel {
  name: string;
  price_shift_pct: number | null;
  /** Halt duration in NANOSECONDS (note the `_ns`). */
  halt_duration_ns: number | null;
}

/**
 * A symbol's circuit-breaker configuration. The ladder lives HERE, per symbol —
 * NOT on the named risk levels (which carry only a collar). Omitted when the
 * symbol has no circuit breaker configured.
 */
export interface SymbolCircuitBreaker {
  reference_window_ns?: number | null;
  levels: CircuitBreakerLevel[];
}

/** One instrument's static configuration (from the `/reference` bundle). */
export interface ReferenceSymbol {
  symbol: string;
  tick_decimals: number;
  /** Assigned risk-level name, or null to inherit `default_level`. */
  level?: string | null;
  collar?: Collar | null;
  circuit_breaker?: SymbolCircuitBreaker | null;
}

/** One named risk level — carries only a collar (no CB ladder). */
export interface RiskLevel {
  name: string;
  collar?: Collar | null;
}

/** `GET /api/v1/reference/risk` — the static risk config plus config_version. */
export interface RiskConfig {
  default_level: string | null;
  levels: RiskLevel[];
  config_version?: string | null;
}

/**
 * One resolved day's five wall-clock times. Individually nullable at the
 * wire level for structural uniformity, though in practice all five are
 * always populated together — the config loader rejects a `schedule:` day
 * block that defines some of the five keys but not all.
 */
export interface SessionTimesDTO {
  pre_open?: string | null;
  opening_auction_start?: string | null;
  continuous_start?: string | null;
  closing_auction_start?: string | null;
  closing_auction_end?: string | null;
}

/**
 * pm-msgen WeeklySchedule — the fully-resolved weekly table (`weekdays`/
 * `weekend` shortcuts already expanded). Each day is a `SessionTimesDTO` or
 * null for CLOSED. `today`/`today_is_holiday` are server-resolved: the
 * engine already runs the holiday calendar for pm-scheduler, so it answers
 * "which entry applies right now" once rather than making every client
 * carry its own.
 */
export interface WeeklyScheduleDTO {
  mon?: SessionTimesDTO | null;
  tue?: SessionTimesDTO | null;
  wed?: SessionTimesDTO | null;
  thu?: SessionTimesDTO | null;
  fri?: SessionTimesDTO | null;
  sat?: SessionTimesDTO | null;
  sun?: SessionTimesDTO | null;
  holidays?: SessionTimesDTO | null;
  today?: SessionTimesDTO | null;
  today_is_holiday: boolean;
}

/** pm-msgen ReferenceSchedule — note `schedule` is nested, not flattened. */
export interface ReferenceScheduleDTO {
  sessions_enabled: boolean;
  country?: string | null;
  schedule?: WeeklyScheduleDTO | null;
}

export interface ReferenceBundle {
  gateway_id?: string;
  symbols: ReferenceSymbol[];
  risk: { levels: RiskLevel[]; default_level?: string | null };
  indexes: AdminIndex[];
  schedule: ReferenceScheduleDTO;
  config_version: string | null;
}

/** pm-msgen SessionStatus — the polled answer to the `session.state` broadcast. */
export interface SessionStatusDTO {
  gateway_id?: string;
  state: SessionState;
  sessions_enabled: boolean;
}

export interface BootstrapCapabilities {
  sessions_enabled: boolean;
  stats_db_available: boolean;
  audit_db_available: boolean;
  index_available: boolean;
}

/** GET /api/v1/bootstrap/trader — also serves MARKET_MAKER (§7.2). */
export interface BootstrapTrader {
  ts: string;
  /** Names of optional fields whose engine query timed out; retry those. */
  incomplete: string[];
  gateway_id: string | null;
  gateway_role: GatewayRole | "READ_ONLY";
  /** IANA name of the exchange session timezone; every clock renders in it. */
  session_timezone: string;
  reference: ReferenceBundle;
  session: SessionStatusDTO | null;
  positions: Position[];
  /** Engine OrderDisplay rows (keyed on `id`); normalize via normalizeOrder. */
  orders: RawOrder[];
  /** Today's fills; null + `incomplete` when the stats DB is unavailable. */
  recent_fills: unknown[] | null;
  /** Currently-halted symbols (§H4) — null + `incomplete` on engine timeout. */
  halts: HaltEntry[] | null;
  capabilities: BootstrapCapabilities;
}

/** GET /api/v1/bootstrap/admin. */
export interface BootstrapAdmin {
  ts: string;
  incomplete: string[];
  gateway_id: string;
  gateway_role: "ADMIN";
  session_timezone: string;
  reference: ReferenceBundle;
  session: SessionStatusDTO | null;
  gateways: AdminGateway[] | null;
  halts: HaltEntry[] | null;
  active_order_counts: Record<string, number>;
  monitor_last_seq: Record<string, number>;
  capabilities: BootstrapCapabilities;
}

// ── Market-data subscription item ────────────────────────────────────────────
export interface MarketDataSubscriptionItem {
  symbols: string[]; // may include "*" for broad coverage
  channels: Array<"book" | "trades" | "depth" | "auction">;
}

// ── WebSocket envelope ────────────────────────────────────────────────────────
export interface WsEnvelope<T = unknown> {
  type: string;
  topic: string;
  ts: string;
  gateway_id?: string;
  seq?: number; // per-TOPIC counter (market data + admin monitor)
  stream_seq?: number; // private events only
  data: T;
}

// ── WS data payloads (pm-msgen wire) ─────────────────────────────────────────
export interface OrderAckData {
  gateway_id: string;
  order_id: string;
  accepted: boolean;
  reason: string;
  reject_code?: RejectCode | null;
  request_tag?: string | null;
  /** Which request this ack answers; a refused CANCEL/AMEND leaves the order resting. */
  request?: "NEW" | "CANCEL" | "AMEND" | null;
  symbol?: string;
  side?: Side;
  order_type?: OrderType;
  tif?: Tif;
  qty?: number;
  price?: number;
  stop_price?: number;
  visible_qty?: number;
  trail_offset?: number;
  smp_action?: SmpAction;
  client_tag?: string;
  oco_group_id?: string;
  combo_parent_id?: string;
  quote_id?: string;
  leg_index?: number;
}

export interface OrderAmendedData {
  gateway_id: string;
  order_id: string;
  qty: number;
  remaining_qty: number;
  priority_reset: boolean;
  price: number | null;
  client_tag?: string | null;
  request_tag?: string | null;
}

export interface OrderTerminalData {
  gateway_id: string;
  order_id: string;
  client_tag?: string;
  request_tag?: string | null;
  oco_group_id?: string;
  combo_parent_id?: string;
  quote_id?: string;
  leg_index?: number;
  /** Set on order.cancelled when the engine cancelled it itself (M2), e.g.
   * an unfilled MARKET/IOC remainder; absent on a trader-requested cancel. */
  cancel_reason?: CancelReason;
}

export interface ComboAckData {
  gateway_id: string;
  combo_id: string;
  accepted: boolean;
  reason: string;
}

export interface ComboStatusData {
  gateway_id: string;
  combo_id: string;
  status: string;
  reason?: string;
}

export interface OcoAckData {
  gateway_id: string;
  oco_id: string;
  accepted: boolean;
  reason: string;
  order_id_1: string;
  order_id_2: string;
}

export interface OcoCancelledData {
  gateway_id: string;
  oco_id: string;
  cancelled_order_id: string;
  reason?: string;
}

export interface QuoteAckData {
  gateway_id: string;
  accepted: boolean;
  quote_id: string;
  reason: string;
  bid_order_id: string;
  ask_order_id: string;
}

/**
 * The outcome of one OCO, combo or quote cancel (WP-API17): every cancel gets
 * exactly one, accepted or refused. The submit acks report submissions only.
 */
interface StructureCancelAckBase {
  gateway_id: string;
  accepted: boolean;
  reason: string;
  /** On a refusal: ORDER_NOT_FOUND, ORDER_ALREADY_TERMINAL, ... */
  reject_code?: RejectCode;
  request_tag?: string;
  cancelled_order_ids: string[];
}
export interface OcoCancelAckData extends StructureCancelAckBase {
  oco_id: string;
}
export interface ComboCancelAckData extends StructureCancelAckBase {
  combo_id: string;
}
export interface QuoteCancelAckData extends StructureCancelAckBase {
  symbol: string;
  quote_id: string;
}

export interface QuoteStatusData {
  gateway_id: string;
  status: string;
  quote_id: string;
  reason?: string;
}

export interface MassCancelAckData {
  gateway_id: string;
  accepted: boolean;
  reason: string;
  cancelled_orders: number;
  cancelled_quotes: number;
  command_id: string;
}

export interface RecentTrade {
  id: string;
  symbol: string;
  buy_order_id: string;
  sell_order_id: string;
  buy_gateway_id: string;
  sell_gateway_id: string;
  price: number;
  quantity: number;
  /** Epoch nanoseconds (int on the wire). Not exact after JSON.parse -- see lib/time.ts. */
  ts_ns: number;
}

/** Full book snapshot — includes tick_decimals and recent_trades tail. */
export interface BookData {
  symbol: string;
  tick_decimals: number;
  bids: BookLevel[];
  asks: BookLevel[];
  recent_trades: RecentTrade[];
  last_price: number | null;
  last_qty: number | null;
  last_buy_price: number | null;
  last_sell_price: number | null;
}

/** Full depth snapshot (no deltas). */
export interface DepthData {
  symbol: string;
  mid_price_ticks: number;
  mid_price: number;
  tolerance_ticks: number;
  bid_depth: number;
  ask_depth: number;
  imbalance: number; // [-1, 1]
  microprice: number;
  cost_to_move: number;
}

/** Public print (pm-msgen TradeExecuted). */
export interface TradeData {
  id: string;
  run_seq: number;
  symbol: string;
  buy_order_id: string;
  sell_order_id: string;
  buy_gateway_id: string;
  sell_gateway_id: string;
  price: number;
  quantity: number;
  aggressor_side: "BUY" | "SELL" | "AUCTION";
  /** Epoch nanoseconds (int on the wire). Not exact after JSON.parse -- see lib/time.ts. */
  ts_ns: number;
  tick_decimals: number;
}

/**
 * The `/ws/private` socket's first data frame on (re)connect — a point-in-time
 * snapshot of this gateway's cached orders/positions/quote legs, accurate as of
 * `stream_seq`. `orders` rows are the accreted session-cache shape (keyed
 * `order_id`, `qty`/`quantity` both possible, status incl. PENDING/AMENDED),
 * so they normalize through {@link normalizeOrder} like `GET /orders` rows.
 */
export interface OrdersSnapshotData {
  orders: RawOrder[];
  positions: Record<string, number>;
  quote_legs: unknown[];
}

/** type → data binding map. */
export interface WsDataByType {
  "orders.snapshot": OrdersSnapshotData;
  "order.ack": OrderAckData;
  "order.fill": Fill;
  "order.amended": OrderAmendedData;
  "order.cancelled": OrderTerminalData;
  "order.expired": OrderTerminalData;
  "combo.ack": ComboAckData;
  "combo.status": ComboStatusData;
  "oco.ack": OcoAckData;
  "oco.cancelled": OcoCancelledData;
  "quote.ack": QuoteAckData;
  "quote.status": QuoteStatusData;
  "oco.cancel_ack": OcoCancelAckData;
  "combo.cancel_ack": ComboCancelAckData;
  "quote.cancel_ack": QuoteCancelAckData;
  "mass_cancel.ack": MassCancelAckData;
  book: BookData;
  depth: DepthData;
  trade: TradeData;
  auction: AuctionResult;
  "auction.indicative": AuctionIndicative;
  session: SessionEvent;
  /** Discriminate halt vs resume on envelope `topic`. */
  circuit_breaker: CircuitBreakerHalt | CircuitBreakerResume;
}

export type WsEventType = keyof WsDataByType;
