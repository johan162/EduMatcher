/**
 * Zod schemas for every response the audit GUI reads.
 *
 * Mirrors the released contract, `spec/rest/openapi.json` (the "Audit
 * (ADMIN)" chapter of the REST reference), field for field;
 * `test/contract.test.ts` parses the contract's examples with these schemas
 * and fails when a field is added, dropped or changes required-ness.
 *
 * Conventions (as clearing-gui's):
 * - a field the server always sends is required; `| null` is `.nullable()`;
 *   a field with a server default may be left out and is `.optional()`;
 * - nanosecond values are decimal strings on the wire (design §3.2) and stay
 *   strings here;
 * - objects are not `.strict()`: the contract test catches drift instead.
 */
import { z } from "zod";

const int = z.number().int();

// ── Session ────────────────────────────────────────────────────────────────

export const Status = z.object({
  gateway_id: z.string(),
  gateway_role: z.string(),
  gateway_count: int.nullable().optional(),
});

// ── Collections and snapshots ──────────────────────────────────────────────

export const Collections = z.object({
  collections: z.array(
    z.object({
      id: z.string(),
      available: z.boolean(),
      reason: z.string().nullable(),
      files: int,
    }),
  ),
  count: int,
});

const JobKind = z.enum(["prepare", "verify", "forensics_import", "rerun", "queue", "export", "debrief", "scan", "threshold_sweep"]);

export const Job = z.object({
  job_id: z.string(),
  kind: JobKind,
  snapshot_id: z.string(),
  options: z.record(z.string(), z.unknown()),
  state: z.enum(["queued", "running", "succeeded", "failed", "cancelled", "unavailable"]),
  stage: z.string().nullable(),
  progress: z.object({ done: int, total: int }).nullable(),
  heartbeat_at: z.string().nullable(),
  created_at: z.string(),
  started_at: z.string().nullable(),
  finished_at: z.string().nullable(),
  reason: z.string().nullable(),
  detail: z.string().nullable(),
  result_id: z.string().nullable(),
});

const Capability = z.object({
  available: z.boolean(),
  reason: z.string().nullable(),
  detail: z.string(),
});

const SourceFile = z.object({
  name: z.string(),
  kind: z.enum(["active", "part", "archive"]),
  size: int,
  cutoff: int,
  torn_bytes: int,
  sha256: z.string(),
  day: z.string().nullable(),
});

const Run = z.object({
  run: int,
  run_seq: int.nullable(),
  started_ts: z.string().nullable(),
  config_sha256: z.string().nullable(),
  first_ts: z.string(),
  last_ts: z.string(),
  records: int,
  with_envelope: int,
  ordering: z.enum(["eseq", "legacy", "mixed"]),
});

const Day = z.object({
  day: z.string(),
  state: z.enum(["retained", "unmanifested", "unsealed", "retired", "missing"]),
  files: z.array(z.string()),
  content_ok: z.boolean().nullable(),
});

const Manifest = z.object({
  state: z.enum(["absent", "verified", "failed"]),
  entries: int,
  head_sha256: z.string().nullable(),
  anchored: z.boolean(),
  problems: z.array(z.object({ day: z.string().nullable(), message: z.string(), kind: z.enum(["chain", "content"]) })),
  chain_ok: z.boolean().nullable(),
  content_ok: z.boolean().nullable(),
  anchor: z.string().nullable(),
  checked_at: z.string().nullable(),
});

/** A break of the engine-wide sequence: `topics` null = scope unknown (AG11). */
const Gap = z.object({
  kind: z.enum(["gap", "discontinuity"]),
  run: int,
  after_eseq: int,
  next_eseq: int,
  missing: int,
  before_ts: z.string(),
  after_ts: z.string(),
  file: z.string(),
  line: int,
  topics: z.record(z.string(), int).nullable(),
  affects: z.array(z.string()),
});

const Eligibility = z.object({
  eligible: z.boolean(),
  earliest_missing: z.string().nullable(),
  prerequisites: z.array(
    z.object({
      id: z.string(),
      label: z.string(),
      state: z.enum(["met", "missing", "unknown"]),
      detail: z.string(),
      at: z.string().nullable(),
      file: z.string().nullable(),
      line: int.nullable(),
    }),
  ),
});

export const Snapshot = z.object({
  snapshot_id: z.string(),
  generation: int.nullable(),
  prepare: Job.nullable(),
  collection_id: z.string(),
  created_at: z.string(),
  entries: int,
  first_ts: z.string().nullable(),
  last_ts: z.string().nullable(),
  files: z.array(SourceFile),
  runs: z.array(Run),
  days: z.array(Day),
  capabilities: z.record(z.string(), Capability),
  symbols: z.array(z.object({ symbol: z.string(), tick_decimals: int.nullable() })),
  manifest: Manifest,
  forensics: z
    .object({
      sha256: z.string(),
      size: int,
      tool_version: z.string().nullable(),
      cut_trade_id: z.string().nullable(),
      statuses: z.record(z.string(), int),
      inputs: z.array(
        z.object({ name: z.string(), kind: z.enum(["audit", "store"]), size: int, sha256: z.string() }),
      ),
      inputs_match: z.boolean(),
      differing: z.array(z.string()),
    })
    .nullable(),
  gaps: z.array(Gap),
  eligibility: z.record(z.string(), Eligibility),
  // The simulator's history, pinned as context (AG16): never audit evidence.
  sim_context: z
    .object({
      source: z.string(),
      sha256: z.string(),
      news_events: int,
      value_jumps: int,
      // Epoch nanoseconds as decimal strings (design §3.2).
      first_ns: z.string().nullable(),
      last_ns: z.string().nullable(),
      offset: z.object({
        measured: z.boolean(),
        offset_ns: z.string().nullable(),
        uncertainty_ns: z.string().nullable(),
        reason: z.string().nullable(),
        detail: z.string(),
      }),
      clock: z.literal("simulator"),
      evidence: z.boolean(),
    })
    .nullable(),
});

// ── Findings ───────────────────────────────────────────────────────────────

// ── Filters, counts and reproduce blocks (design §8.1, AG10) ─────────────

/** A filter as the server parsed it: the chips, and the text to send back. */
export const FilterBody = z.object({
  text: z.string(),
  clauses: z.array(
    z.object({
      field: z.string(),
      op: z.enum([":", "<", "<=", ">", ">="]),
      values: z.array(z.union([z.string(), int])),
      text: z.string(),
    }),
  ),
});

/** Every match of a filter: `lower_bound` when counting stopped. */
const Total = z.object({ value: int, qualifier: z.enum(["exact", "lower_bound"]) });

export const Reproduce = z.object({
  api: z.object({ method: z.literal("GET"), url: z.string() }),
  cli: z
    .object({ command: z.string(), collection_id: z.string(), env: z.string(), note: z.string() })
    .nullable(),
  cli_reason: z.string().nullable(),
});

// ── Integrity & Coverage (design §9.7, §2.2, AG11) ────────────────────────

const EvidenceCount = z.object({
  count: int,
  first: z
    .object({
      receipt_ts: z.string(),
      severity: z.string(),
      detail: z.string(),
      source: z.object({ file: z.string().nullable(), line: int }),
    })
    .nullable(),
});

export const Coverage = z.object({
  snapshot_id: z.string(),
  generation: int,
  current_generation: int.nullable(),
  integrity: z.object({
    state: z.enum(["absent", "checked_unanchored", "checked_anchored", "failed"]),
    manifest: Manifest,
    files: z.array(SourceFile),
    days: z.array(Day),
    sources: z.object({ state: z.enum(["ok", "failed"]), reason: z.string().nullable(), detail: z.string() }),
    verify: z
      .object({
        job_id: z.string(),
        state: z.string(),
        reason: z.string().nullable(),
        finished_at: z.string().nullable(),
        checked_at: z.string().nullable(),
        changed: z.array(z.string()),
        missing: z.array(z.string()),
      })
      .nullable(),
  }),
  coverage: z.object({
    entries: int,
    first_ts: z.string().nullable(),
    last_ts: z.string().nullable(),
    runs: z.array(Run),
    gaps: z.array(Gap),
    torn_bytes: int,
    evidence: z.record(z.string(), EvidenceCount),
  }),
  links: z.object({
    total: int,
    by_confidence: z.record(z.string(), int),
    records: int,
    with_envelope: int,
  }),
  behaviour: Capability,
  clocks: z.record(z.string(), EvidenceCount),
  eligibility: z.record(z.string(), Eligibility),
  index: z.object({
    generation: int,
    built_at: z.string().nullable(),
    records: int.nullable(),
    detection: z.string().nullable(),
    version: z.string().nullable(),
    rules_version: int.nullable(),
    current_version: z.string(),
    current_rules_version: int,
    current_detection: z.string(),
    stale: z.boolean(),
    stale_reason: z.string().nullable(),
    prepare: Job.nullable(),
  }),
  reproduce: Reproduce,
});

const Severity = z.enum(["info", "warn", "error"]);
const Lane = z.enum(["evidence", "consistency", "operations", "behaviour"]);

export const Finding = z.object({
  origin: z.enum(["replay", "forensics"]).optional(),
  code: z.string(),
  severity: Severity,
  lane: Lane,
  episode: int.nullable(),
  receipt_ts: z.string().nullable(),
  detail: z.string(),
  source: z.object({ file: z.string().nullable(), line: int }).nullable(),
  episode_kind: z.string().nullable().optional(),
  anchor: z.string().nullable().optional(),
  check: z
    .object({
      id: z.string(),
      oracle: z.string().nullable(),
      title: z.string().nullable(),
      status: z.enum(["FAIL", "ERROR", "SKIPPED"]),
      violations: int.nullable(),
      note: z.string(),
      samples: z.array(z.unknown()),
      scope: z.object({ stores: z.array(z.string()), cut_trade_id: z.string().nullable() }),
    })
    .nullable()
    .optional(),
  // On `/findings` rows (AG13): the card's address, its episode's scope, recurrence.
  pos: int.nullable().optional(),
  symbol: z.string().nullable().optional(),
  gateway: z.string().nullable().optional(),
  recurrence: int.nullable().optional(),
  // Its stable reference (AG31): what a disposition names.
  ref: z.string().nullable().optional(),
});

const Rules = z.object({
  detection: z.string().nullable(),
  rules_version: int.nullable(),
  version: z.string().nullable(),
});

export const FindingPage = z.object({
  snapshot_id: z.string(),
  generation: int,
  filter: FilterBody,
  total: Total,
  rules: Rules,
  reproduce: Reproduce,
  lanes: z.record(
    z.string(),
    z.object({ available: z.boolean(), reason: z.string().nullable().optional(), count: int.nullable(), detail: z.string().nullable().optional() }),  // prettier-ignore
  ),
  forensics: z.object({
    available: z.boolean(),
    reason: z.string().nullable(),
    detail: z.string(),
    statuses: z.record(z.string(), int).nullable(),
  }),
  findings: z.array(Finding),
  count: int,
  has_more: z.boolean(),
  next_cursor: z.string().nullable(),
});

// ── Market (design §9.4) ──────────────────────────────────────────────────

/** Epoch nanoseconds as a decimal string (design §3.2). */
const ns = z.string();
const MaskKind = z.enum(["gap", "halt"]);
const Cell = z.tuple([int, z.number()]);

export const Heatmap = z.object({
  snapshot_id: z.string(),
  symbol: z.string(),
  clock: z.literal("receipt"),
  tick_decimals: int.nullable(),
  from_ns: ns,
  to_ns: ns,
  bin_ns: ns,
  bins: int,
  requested_bins: int,
  cadence: z.object({
    observations: int,
    median_interval_ns: ns.nullable(),
    min_interval_ns: ns.nullable(),
    max_interval_ns: ns.nullable(),
  }),
  levels: z.array(z.object({ price_ticks: int, price: z.string().nullable() })),
  columns: z.array(
    z.object({
      start_ns: ns,
      end_ns: ns,
      covered_ns: ns,
      observations: int,
      age_ns: ns.nullable(),
      masks: z.array(MaskKind),
      bids: z.array(Cell),
      asks: z.array(Cell),
    }),
  ),
  masks: z.array(z.object({ kind: MaskKind, from_ns: ns, to_ns: ns, detail: z.string() })),
  phases: z.array(z.object({ phase: z.string().nullable(), from_ns: ns, to_ns: ns })),
  reproduce: Reproduce,
});

const SegmentState = z.enum(["book", "stop", "market"]);
const End = z.enum(["filled", "cancel.owner", "cancel.system", "expired", "open", "censored"]);

export const Lifelines = z.object({
  snapshot_id: z.string(),
  symbol: z.string(),
  clock: z.literal("receipt"),
  tick_decimals: int.nullable(),
  from_ns: ns,
  to_ns: ns,
  filter: FilterBody,
  total: Total,
  reproduce: Reproduce,
  aggregated: z.boolean(),
  segment_cap: int,
  segments: int,
  without_admission: int,
  lifelines: z.array(
    z.object({
      order_id: z.string(),
      run: int,
      gateway: z.string().nullable(),
      side: z.string().nullable(),
      order_type: z.string().nullable(),
      quote_id: z.string().nullable(),
      start_ns: ns,
      start_censored: z.boolean(),
      end: End,
      end_ns: ns.nullable(),
      end_reason: z.string().nullable(),
      filled_qty: int,
      segments: z.array(
        z.object({
          start_ns: ns,
          end_ns: ns,
          price_ticks: int.nullable(),
          displayed_qty: int,
          state: SegmentState,
          cause: z.enum(["admission", "fill", "refill", "amend", "trigger"]),
        }),
      ),
    }),
  ),
  levels: z.array(
    z.object({
      side: z.string().nullable(),
      state: SegmentState,
      price_ticks: int.nullable(),
      orders: int,
      segments: int,
      max_displayed_qty: int,
      from_ns: ns,
      to_ns: ns,
      ends: z.record(z.string(), int),
    }),
  ),
});

const Source = z.object({ file: z.string().nullable(), line: int });

export const EventPage = z.object({
  snapshot_id: z.string(),
  generation: int,
  filter: FilterBody,
  total: Total,
  reproduce: Reproduce,
  events: z.array(
    z.object({
      key: z.string(),
      run: int,
      eseq: int.nullable(),
      topic_seq: int.nullable(),
      receipt_ts: z.string(),
      receipt_ns: ns,
      topic: z.string(),
      kind: z.string(),
      symbol: z.string().nullable(),
      actor: z.string().nullable(),
      msg_id: z.string().nullable(),
      causation_id: z.string().nullable(),
      correlation_id: z.string().nullable(),
      late: z.boolean(),
      fields: z.record(z.string(), z.unknown()),
      prices: z.array(
        z.object({ name: z.string(), raw: z.number(), display: z.number().nullable(), tick_decimals: int.nullable() }),
      ),
      source: Source,
      flags: z.array(z.string()),
    }),
  ),
  count: int,
  has_more: z.boolean(),
  next_cursor: z.string().nullable(),
});

// ── Explorer (design §9.3, AG12) ──────────────────────────────────────────

export const Episode = z.object({
  id: int,
  kind: z.string(),
  anchor: z.string(),
  actor: z.string().nullable(),
  symbol: z.string().nullable(),
  run: int,
  opened: z.string(),
  closed: z.string().nullable(),
  opened_ns: ns,
  closed_ns: ns.nullable(),
  outcome: z.string(),
  summary: z.string(),
  correlation_id: z.string().nullable(),
  findings: int,
  worst: Severity.nullable(),
  weakest_link: z.string().nullable(),
  unknown: z.array(z.string()),
  side: z.string().nullable(),
  type: z.string().nullable(),
  end: z.string().nullable(),
  lifetime_ns: ns.nullable(),
  phase: z.string().nullable(),
  start_censored: z.boolean(),
  end_censored: z.boolean(),
});

export const EpisodePage = z.object({
  snapshot_id: z.string(),
  generation: int,
  filter: FilterBody,
  total: Total,
  window: z.object({ from_ns: ns.nullable(), to_ns: ns.nullable() }),
  raw: z.object({ q: z.string(), dropped: z.array(z.string()) }),
  episodes: z.array(Episode),
  count: int,
  has_more: z.boolean(),
  next_cursor: z.string().nullable(),
  reproduce: Reproduce,
});

export const EpisodeDetail = z.object({
  snapshot_id: z.string(),
  generation: int,
  episode: Episode,
  findings: z.array(
    z.object({
      code: z.string(),
      severity: Severity,
      lane: Lane,
      receipt_ts: z.string(),
      detail: z.string(),
      source: Source,
    }),
  ),
  events: z.array(EventPage.shape.events.element.extend({ role: z.string() })),
  reproduce: Reproduce,
});

export const Graph = z.object({
  snapshot_id: z.string(),
  generation: int,
  root: int,
  depth: int,
  recorded_only: z.boolean(),
  node_cap: int,
  truncated: z.boolean(),
  omitted: int,
  nodes: z.array(Episode.extend({ level: int, more: int })),
  edges: z.array(
    z.object({
      from: int,
      to: int,
      relation: z.string(),
      confidence: z.string(),
      evidence: z.string(),
      recorded: z.boolean(),
    }),
  ),
  reproduce: Reproduce,
});

export const Analysis = z.object({
  snapshot_id: z.string(),
  generation: int,
  measure: z.object({ id: z.string(), label: z.string(), unit: z.string(), definition: z.string(), population: z.string() }),
  dimensions: z.array(z.object({ id: z.string(), label: z.string() })),
  filter: FilterBody,
  total: Total,
  cells: z.array(
    z.object({
      keys: z.record(z.string(), z.union([z.string(), int]).nullable()),
      value: z.number().nullable(),
      numerator: int.nullable(),
      denominator: int.nullable(),
      n: int,
      drill: z.object({ q: z.string(), from_ns: ns.nullable(), to_ns: ns.nullable() }).nullable(),
    }),
  ),
  reproduce: z.object({
    api: z.object({ method: z.literal("POST"), url: z.string(), body: z.record(z.string(), z.unknown()) }),
    cli: z.unknown().nullable(),
    cli_reason: z.string().nullable(),
  }),
});

export const FindingCard = z.object({
  snapshot_id: z.string(),
  generation: int,
  finding: Finding,
  card: z.object({
    claim: z.string(),
    not_established: z.string(),
    counter_explanations: z.array(z.string()),
    rule: Rules.extend({
      code: z.string(),
      lane: z.string(),
      severity: z.string(),
      measured: z.string(),
      check: Finding.shape.check.unwrap().unwrap().nullable(),
    }),
  }),
  episode: Episode.nullable(),
  sources: z.array(Source),
  reproduce: Reproduce,
});

export const Story = z.object({
  snapshot_id: z.string(),
  entity_kind: z.string(),
  entity_id: z.string(),
  run_id: int.nullable(),
  depth: int,
  episodes: z.array(
    z.object({
      id: int,
      kind: z.string(),
      anchor: z.string(),
      actor: z.string().nullable(),
      correlation_id: z.string().nullable(),
      root_msg_id: z.string().nullable(),
      symbol: z.string().nullable(),
      run: int,
      run_seq: int.nullable(),
      opened: z.string(),
      closed: z.string().nullable(),
      outcome: z.string(),
      summary: z.string(),
      derived: z.record(z.string(), z.unknown()),
    }),
  ),
  beats: z.array(
    z.object({
      episode: int,
      seq: int,
      sort_key: z.string(),
      msg_id: z.string().nullable(),
      causation_id: z.string().nullable(),
      correlation_id: z.string().nullable(),
      topic_seq: int.nullable(),
      eseq: int.nullable(),
      publisher_run: int,
      receipt_ts: z.string(),
      topic: z.string(),
      kind: z.string(),
      role: z.string().nullable(),
      late: z.boolean(),
      text: z.string(),
      source: Source,
      fields: z.record(z.string(), z.unknown()),
      prices: z.record(z.string(), z.number()),
    }),
  ),
  links: z.array(
    z.object({
      from: int,
      to: int,
      relation: z.string(),
      confidence: z.enum(["RECORDED", "CERTAIN", "STRONG", "HEURISTIC", "NONE"]),
      evidence: z.string(),
    }),
  ),
  anomalies: z.array(Finding),
  reproduce: Reproduce,
});

/** Route -> the schema of its success body (the contract test's table). */
// ── Aggregates, quality, flows and frames (AG14-AG18) ─────────────────────

/** A metric's definition (metrics.py): every figure carries its own. */
const Metric = z.object({
  label: z.string(),
  unit: z.string(),
  definition: z.string(),
  formula: z.string(),
  denominator: z.string().nullable(),
  policy: z.string().nullable(),
});
const Metrics = { metrics_version: int, metrics: z.record(z.string(), Metric) };
const Ratio = z.object({ value: z.number().nullable(), numerator: int, denominator: int, reason: z.string().nullable() });
const Value = z.object({ ticks: int, money: z.string().nullable(), reason: z.string().nullable() });
const Price = z.object({ ticks: int.nullable(), money: z.string().nullable() });
const Ticks = z.object({ ticks: z.number(), money: z.string().nullable() });

export const Summary = z.object({
  snapshot_id: z.string(),
  generation: int,
  scope: z.object({
    records: int,
    runs: int,
    first_ts: z.string().nullable(),
    last_ts: z.string().nullable(),
    gateways: z.array(z.string()),
    symbols: z.array(z.string()),
  }),
  activity: z.object({
    executions: int,
    duplicate_trades: int,
    orders_admitted: int,
    quote_legs: int,
    owner_cancels: int,
    system_cancels: z.record(z.string(), int),
    commands: z.record(z.string(), int),
  }),
  findings: z.record(
    z.string(),
    z.object({ available: z.boolean(), reason: z.string().nullable().optional(), count: int.nullable(), detail: z.string().nullable().optional() }),  // prettier-ignore
  ),
  evidence: z.object({ gaps: int, manifest: z.string(), unavailable: z.record(z.string(), z.string()) }),
  ...Metrics,
  reproduce: Reproduce,
});

const Outcomes = z.object({
  submitted: int,
  rejected: int,
  reject_reasons: z.record(z.string(), int),
  admitted: int,
  ends: z.array(z.object({ end: z.string(), reason: z.string().nullable(), orders: int, partially_filled: int })),
});

const Participant = z.object({
  gateway: z.string(),
  commands: z.record(z.string(), int),
  executions: int,
  orders_admitted: int,
  quote_legs: int,
  owner_cancels: int,
  system_cancels: z.record(z.string(), int),
  open: int,
  cancelled_order_rate: Ratio.extend({ censored: int }),
  message_to_trade: Ratio,
  lifetime: z.object({ median_ns: z.string().nullable(), n: int, censored: int }),
  symbols: z.array(z.string()),
  outcomes: Outcomes,
});

export const Participants = z.object({
  count: int,
  snapshot_id: z.string(),
  generation: int,
  participants: z.array(Participant),
  ...Metrics,
  reproduce: Reproduce,
});

export const ParticipantDetail = z.object({
  snapshot_id: z.string(),
  generation: int,
  participant: Participant,
  symbols: z.array(
    z.object({
      symbol: z.string(),
      tick_decimals: int.nullable(),
      orders: int,
      bought_qty: int,
      sold_qty: int,
      bought_value: Value,
      sold_value: Value,
      admitted_qty: int,
      executed_qty: int,
      fill_ratio: Ratio.extend({ policy: z.string() }),
    }),
  ),
  ...Metrics,
  reproduce: Reproduce,
});

export const Symbols = z.object({
  count: int,
  snapshot_id: z.string(),
  generation: int,
  symbols: z.array(
    z.object({
      symbol: z.string(),
      tick_decimals: int.nullable(),
      executions: int,
      volume: int,
      value: Value,
      low: Price,
      high: Price,
      first: Price,
      last: Price,
      orders_admitted: int,
      quote_legs: int,
      owner_cancels: int,
      system_cancels: z.record(z.string(), int),
      gateways: z.array(z.string()),
    }),
  ),
  ...Metrics,
  reproduce: Reproduce,
});

const Averages = z.object({ share_weighted: Ticks.nullable(), trade_weighted: Ticks.nullable() });

export const Quality = z.object({
  snapshot_id: z.string(),
  symbol: z.string(),
  generation: int,
  clock: z.literal("receipt"),
  tick_decimals: int.nullable(),
  from_ns: ns,
  to_ns: ns,
  coverage: z.object({
    window_ns: ns,
    eligible_ns: ns,
    excluded: z.object({ gap_ns: ns, halt_ns: ns, unobserved_ns: ns, other_phase_ns: ns, one_sided_ns: ns }),
  }),
  quoted_spread: z.object({
    ticks: z.number().nullable(),
    money: z.string().nullable(),
    weighting: z.literal("time"),
    reason: z.string().nullable(),
  }),
  depth: z.object({ within_ticks: int, bid: z.number().nullable(), ask: z.number().nullable(), weighting: z.literal("time") }),
  presence: z.object({ two_sided_ns: ns, one_sided_ns: ns, two_sided_share: z.number().nullable() }),
  phases: z.array(z.object({ phase: z.string(), observed_ns: ns, two_sided_ns: ns, quoted_spread: Ticks.nullable() })),
  trades: z.object({ total: int, auction_prints: int, outside_continuous: int, no_mid_before: int, benchmarked: int }),
  effective_spread: Averages.extend({ n: int }),
  horizons: z.array(
    z.object({
      horizon: z.string(),
      horizon_ns: ns,
      n: int,
      price_impact: Averages,
      realized_spread: Averages,
      excluded: z.object({ no_mid_after: int, not_covered: int }),
    }),
  ),
  ...Metrics,
  reproduce: Reproduce,
});

const BucketPair = z.object({ seller: z.string(), buyer: z.string(), trades: int, volume: int });

export const Flows = z.object({
  snapshot_id: z.string(),
  generation: int,
  symbol: z.string().nullable(),
  bucket: z.string().nullable(),
  from_ns: ns,
  to_ns: ns,
  pairs: z.array(
    z.object({
      seller: z.string(),
      buyer: z.string(),
      symbol: z.string(),
      trades: int,
      volume: int,
      value: Value,
      seller_share: z.number(),
      buyer_share: z.number(),
    }),
  ),
  gateways: z.array(
    z.object({
      gateway: z.string(),
      symbol: z.string(),
      bought: int,
      sold: int,
      maker: int,
      taker: int,
      auction: int,
      volume_share: z.number(),
    }),
  ),
  buckets: z.array(z.object({ symbol: z.string(), from_ns: ns, to_ns: ns, pairs: z.array(BucketPair) })),
  ...Metrics,
  reproduce: Reproduce,
});

export const Frames = z.object({
  snapshot_id: z.string(),
  generation: int,
  kind: z.string(),
  symbol: z.string(),
  source: z.enum(["recorded", "reproduced"]),
  from_ns: ns,
  to_ns: ns,
  budget: int,
  bucketed: z.boolean(),
  frames: z.array(
    z.object({
      seq: int,
      event: z.enum(["trade", "gap", "halt", "bucket", "book", "order", "trigger", "halted", "resumed", "indicative", "uncross", "resting", "incoming", "smp", "message", "missing"]),  // prettier-ignore
      key: z.string().nullable().optional(),
      t_ns: ns.nullable().optional(),
      seller: z.string().nullable().optional(),
      buyer: z.string().nullable().optional(),
      qty: int.nullable().optional(),
      price: Price.nullable().optional(),
      from_ns: ns.nullable().optional(),
      to_ns: ns.nullable().optional(),
      freeze: z.boolean().nullable().optional(),
      detail: z.string().nullable().optional(),
      trades: int.nullable().optional(),
      volume: int.nullable().optional(),
      first_key: z.string().nullable().optional(),
      last_key: z.string().nullable().optional(),
      masks: z.array(z.string()).nullable().optional(),
      net: z.record(z.string(), int).nullable().optional(),
      pairs: z.array(BucketPair).nullable().optional(),
      // A replay illustration's own state (AG22), parsed per kind where drawn.
      state: z.record(z.string(), z.unknown()).nullable().optional(),
    }),
  ),
  skipped: z.array(z.object({ from_ns: ns, to_ns: ns, duration_ns: ns })),
  skipped_ns: ns,
  context: z.record(z.string(), z.unknown()),
  reproduce: Reproduce,
});

export const Activity = z.object({
  snapshot_id: z.string(),
  generation: int,
  symbol: z.string().nullable(),
  clock: z.string(),
  from_ns: ns,
  to_ns: ns,
  bin_ns: ns,
  bins: z.array(
    z.object({
      from_ns: ns,
      to_ns: ns,
      orders: int,
      executions: int,
      owner_cancels: int,
      system_cancels: int,
      rejects: int,
    }),
  ),
  phases: z.array(z.object({ phase: z.string(), from_ns: ns, to_ns: ns })),
  masks: z.array(z.object({ kind: z.string(), from_ns: ns, to_ns: ns, detail: z.string() })),
  news: z.object({ available: z.boolean(), reason: z.string().nullable() }),
  ...Metrics,
  reproduce: Reproduce,
});

/** A succeeded job's result (`GET /results/{job_id}`): `content` is the kind's own. */
export const Result = z.object({
  job_id: z.string(),
  kind: JobKind,
  snapshot_id: z.string(),
  finished_at: z.string().nullable(),
  content: z.record(z.string(), z.unknown()),
});

const Break = z.object({
  step: int,
  ts: z.string(),
  check: z.string(),
  symbols: z.array(z.string()).nullable(),
  sample: z.record(z.string(), z.unknown()),
});

/** A `rerun` result's content (AG20); parsed apart, since `content` differs per kind. */
export const RerunContent = z.object({
  verdict: z.enum(["agree", "differ"]),
  checks: z.record(z.string(), z.object({ count: int, samples: z.array(z.unknown()) })),
  commands: int,
  first_divergence: Break.nullable(),
  diverged_at_end: z.array(z.string()),
  book: z.object({ checked: z.boolean(), reason: z.string().nullable() }),
  versions: z.object({ run: z.string(), rerun: z.string() }),
  restarts: int,
  note: z.string(),
});

const BookLevel = z.object({ price_ticks: int, price: z.string().nullable(), qty: int });

/** The recorded book at the Replay cursor (AG21). */
export const BookAt = z.object({
  snapshot_id: z.string(),
  symbol: z.string(),
  generation: int,
  clock: z.literal("receipt"),
  source: z.literal("recorded"),
  tick_decimals: int.nullable(),
  at_ns: ns,
  state: z.enum(["observed", "ended", "none"]),
  observation: z
    .object({
      observed_ns: ns,
      valid_until_ns: ns.nullable(),
      age_ns: ns,
      run: int,
      bids: z.array(BookLevel),
      asks: z.array(BookLevel),
    })
    .nullable(),
  ended: z
    .object({ at_ns: ns, by: z.enum(["gap", "phase_change", "run_end", "uncross"]), last_observed_ns: ns })
    .nullable(),
  phase: z.string().nullable(),
  masks: z.array(z.object({ kind: z.string(), from_ns: ns, to_ns: ns, detail: z.string() })),
  reproduce: Reproduce,
});

/** A `queue` result's content (AG20), parsed apart like the re-run's. */
export const QueueContent = z.object({
  target: z.record(z.string(), z.unknown()),
  rows: z.array(
    z.object({
      step: int,
      ts: z.string(),
      text: z.string(),
      position: int.nullable().optional(),
      of: int.nullable().optional(),
      ahead_qty: int.nullable().optional(),
      ahead: z
        .array(z.object({ order_id: z.string().nullable(), gateway: z.string(), qty: int, better_price: z.boolean() }))
        .optional(),
      orders: z
        .array(z.object({ order_id: z.string().nullable(), gateway: z.string(), side: z.string(), qty: int }))
        .optional(),
    }),
  ),
  verdict: z.string().nullable(),
  validity: z.object({
    state: z.enum(["exact", "invalidated"]),
    invalid_from: Break.nullable(),
    withheld: int,
  }),
  rerun: RerunContent,
});

/** An `export` result's content (AG23): the archive, its members, what was redacted and cut. */
export const ExportContent = z.object({
  snapshot_id: z.string(),
  generation: int,
  format: z.enum(["bundle", "csv", "parquet", "debrief"]),
  created_at: z.string(),
  archive: z.object({ name: z.string(), bytes: int, sha256: z.string() }),
  members: z.array(z.object({ name: z.string(), sha256: z.string(), bytes: int })),
  redactions: z.array(z.object({ rule: z.string(), count: int })),
  truncations: z.array(z.object({ what: z.string(), kept: int, total: int })),
});

// ── Review state (design §4.3 dispositions, §9.8 cases, AG31) ─────────────

export const DISPOSITION_STATES = ["unreviewed", "in_review", "explained", "needs_follow_up", "escalated"] as const;
const DispositionState = z.enum(DISPOSITION_STATES);
const ReviewSubject = z.object({ kind: z.enum(["finding", "candidate"]), ref: z.string() });

export const Disposition = z.object({
  id: z.string(),
  snapshot_id: z.string(),
  subject: ReviewSubject,
  state: DispositionState,
  reason: z.string(),
  reviewer: z.string(),
  at: z.string(),
  superseded_by: z.string().nullable(),
});

export const DispositionHistory = z.object({
  snapshot_id: z.string(),
  subject: ReviewSubject,
  state: DispositionState,
  history: z.array(Disposition),
});

const Dispositions = z.object({ snapshot_id: z.string(), subjects: z.array(Disposition) });

const CaseItemKind = z.enum(["order", "episode", "finding", "gap", "gateway", "candidate"]);

export const CaseItem = z.object({
  item_id: z.string(),
  snapshot_id: z.string(),
  kind: CaseItemKind,
  ref: z.string(),
  added_by: z.string(),
  added_at: z.string(),
  removed_by: z.string().nullable(),
  removed_at: z.string().nullable(),
  disposition: z
    .object({
      state: DispositionState,
      reason: z.string().nullable().optional(),
      reviewer: z.string().nullable().optional(),
      at: z.string().nullable().optional(),
    })
    .nullable(),
});

export const CaseNote = z.object({ note_id: z.string(), author: z.string(), body: z.string(), at: z.string() });

const CaseStatus = z.enum(["open", "closed"]);

export const Case = z.object({
  case_id: z.string(),
  title: z.string(),
  question: z.string(),
  owner: z.string(),
  status: CaseStatus,
  created_at: z.string(),
  updated_at: z.string(),
  items: z.array(CaseItem),
  snapshots: z.array(z.string()),
  notes: z.array(CaseNote),
});

export const Cases = z.object({
  cases: z.array(
    z.object({
      case_id: z.string(),
      title: z.string(),
      question: z.string(),
      owner: z.string(),
      status: CaseStatus,
      created_at: z.string(),
      updated_at: z.string(),
      items: int,
    }),
  ),
});

export const ReviewLog = z.object({
  entries: z.array(
    z.object({
      seq: int,
      at: z.string(),
      actor: z.string(),
      action: z.enum(["disposition.set", "case.create", "case.update", "case.item_add", "case.item_remove", "case.note"]),
      target: z.string(),
      case_id: z.string().nullable(),
      snapshot_id: z.string().nullable(),
      before: z.record(z.string(), z.unknown()).nullable(),
      after: z.record(z.string(), z.unknown()).nullable(),
    }),
  ),
});

export type DispositionHistoryT = z.infer<typeof DispositionHistory>;
export type CaseT = z.infer<typeof Case>;
export type CasesT = z.infer<typeof Cases>;
export type ReviewLogT = z.infer<typeof ReviewLog>;

// ── The behavioural lane and the threshold workbench (AG32) ───────────────

const JobState = z.enum(["queued", "running", "succeeded", "failed", "cancelled", "unavailable"]);

export const Candidate = z.object({
  id: z.string(),
  ref: z.string(),
  key: z.string(),
  gateways: z.array(z.string()),
  symbols: z.array(z.string()),
  from_ns: z.string(),
  to_ns: z.string(),
  strength: z.number().nullable(),
  escalated: z.boolean(),
  components: z.array(z.record(z.string(), z.unknown())),
  components_total: int,
  disposition: z.string().nullable(),
});

export const BehaviourDetector = z.object({
  detector: z.record(z.string(), z.unknown()),
  profile: z.record(z.string(), z.string()),
  thresholds: z.record(z.string(), z.unknown()),
  scope: z.record(z.string(), z.unknown()),
  state: z.enum(["completed", "insufficient_data", "unsupported", "failed"]),
  reason: z.string().nullable(),
  detail: z.string(),
  windows: z.record(z.string(), z.unknown()),
  comparisons: int,
  baseline: z.record(z.string(), z.unknown()),
  truncated: z.boolean(),
  counter_explanations: z.array(z.string()),
  groups: int,
  escalated: int,
  no_candidates: z.boolean(),
  candidates: z.array(Candidate),
});

export const Behaviour = z.object({
  snapshot_id: z.string(),
  symbol: z.string().nullable(),
  scan: z
    .object({
      job_id: z.string(),
      state: JobState,
      stage: z.string().nullable(),
      created_at: z.string(),
      finished_at: z.string().nullable(),
      reason: z.string().nullable(),
      detail: z.string().nullable(),
    })
    .nullable(),
  result: z
    .object({ job_id: z.string(), finished_at: z.string().nullable(), generation: int, profile: z.record(z.string(), z.string()) })  // prettier-ignore
    .nullable(),
  detectors: z.array(BehaviourDetector),
});

const SweepCounts = {
  comparisons: int.nullable(),
  groups: int.nullable(),
  escalated: int.nullable(),
  labels: int.nullable(),
  found: int.nullable(),
  missed: int.nullable(),
  true_groups: int.nullable(),
  false_groups: int.nullable(),
};

/** A `threshold_sweep` job's result content (`/results` content is the kind's own). */
export const SweepResult = z.object({
  detector: z.record(z.string(), z.unknown()),
  parameter: z.string(),
  base: z.object({ id: z.string(), version: z.string(), value: z.unknown() }),
  values: z.array(
    z.object({
      value: z.unknown(),
      profile: z.object({ id: z.string(), version: z.string(), detectors: z.record(z.string(), z.record(z.string(), z.unknown())) }),  // prettier-ignore
      totals: z.object({ ...SweepCounts, sessions_not_completed: int }),
      snapshots: z.array(
        z.object({ snapshot_id: z.string(), scenario: z.string().nullable(), state: z.string(), reason: z.string().nullable(), detail: z.string(), ...SweepCounts }),  // prettier-ignore
      ),
    }),
  ),
});

export type BehaviourT = z.infer<typeof Behaviour>;
export type BehaviourDetectorT = z.infer<typeof BehaviourDetector>;
export type CandidateT = z.infer<typeof Candidate>;
export type SweepResultT = z.infer<typeof SweepResult>;

export const ROUTE_SCHEMAS: Record<string, z.ZodType> = {
  "/api/v1/status": Status,
  "/api/v1/audit/collections": Collections,
  "/api/v1/audit/dispositions": z.union([DispositionHistory, Dispositions]),
  "/api/v1/audit/cases": Cases,
  "/api/v1/audit/cases/{case_id}": Case,
  "/api/v1/audit/review-log": ReviewLog,
  "/api/v1/audit/behaviour": Behaviour,
  "/api/v1/audit/snapshots/{snapshot_id}": Snapshot,
  "/api/v1/audit/findings": FindingPage,
  "/api/v1/audit/events": EventPage,
  "/api/v1/audit/stories/{entity_kind}/{entity_id}": Story,
  "/api/v1/audit/market/{symbol}/heatmap": Heatmap,
  "/api/v1/audit/market/{symbol}/lifelines": Lifelines,
  "/api/v1/audit/jobs/{job_id}": Job,
  "/api/v1/audit/snapshots/{snapshot_id}/coverage": Coverage,
  "/api/v1/audit/episodes": EpisodePage,
  "/api/v1/audit/episodes/{episode_id}": EpisodeDetail,
  "/api/v1/audit/graph": Graph,
  "/api/v1/audit/analyze": Analysis,
  "/api/v1/audit/findings/{pos}": FindingCard,
  "/api/v1/audit/summary": Summary,
  "/api/v1/audit/participants": Participants,
  "/api/v1/audit/participants/{gateway}": ParticipantDetail,
  "/api/v1/audit/symbols": Symbols,
  "/api/v1/audit/market/{symbol}/quality": Quality,
  "/api/v1/audit/flows": Flows,
  "/api/v1/audit/frames": Frames,
  "/api/v1/audit/activity": Activity,
  "/api/v1/audit/results/{job_id}": Result,
  "/api/v1/audit/market/{symbol}/book": BookAt,
};

export type SnapshotT = z.infer<typeof Snapshot>;
export type JobT = z.infer<typeof Job>;
export type FilterBodyT = z.infer<typeof FilterBody>;
export type CoverageT = z.infer<typeof Coverage>;
export type EligibilityT = z.infer<typeof Eligibility>;
export type GapT = z.infer<typeof Gap>;
export type EpisodeT = z.infer<typeof Episode>;
export type EpisodePageT = z.infer<typeof EpisodePage>;
export type EpisodeDetailT = z.infer<typeof EpisodeDetail>;
export type GraphT = z.infer<typeof Graph>;
export type AnalysisT = z.infer<typeof Analysis>;
export type FindingT = z.infer<typeof Finding>;
export type FindingPageT = z.infer<typeof FindingPage>;
export type FindingCardT = z.infer<typeof FindingCard>;
export type HeatmapT = z.infer<typeof Heatmap>;
export type LifelinesT = z.infer<typeof Lifelines>;
export type LifelineT = LifelinesT["lifelines"][number];
export type EventT = z.infer<typeof EventPage>["events"][number];
export type StoryT = z.infer<typeof Story>;
export type CollectionsT = z.infer<typeof Collections>;
export type SummaryT = z.infer<typeof Summary>;
export type ParticipantsT = z.infer<typeof Participants>;
export type ParticipantT = z.infer<typeof Participant>;
export type ParticipantDetailT = z.infer<typeof ParticipantDetail>;
export type OutcomesT = z.infer<typeof Outcomes>;
export type MetricT = z.infer<typeof Metric>;
export type SymbolsT = z.infer<typeof Symbols>;
export type QualityT = z.infer<typeof Quality>;
export type FlowsT = z.infer<typeof Flows>;
export type FramesT = z.infer<typeof Frames>;
export type ActivityT = z.infer<typeof Activity>;
export type ResultT = z.infer<typeof Result>;
export type RerunContentT = z.infer<typeof RerunContent>;
export type BookAtT = z.infer<typeof BookAt>;
export type QueueContentT = z.infer<typeof QueueContent>;
