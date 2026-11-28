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

export const Job = z.object({
  job_id: z.string(),
  kind: z.enum(["prepare", "verify", "forensics_import"]),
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

const Reproduce = z.object({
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
    z.object({ available: z.boolean(), reason: z.string().nullable().optional(), count: int.nullable() }),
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
      drill: z.object({ q: z.string(), from_ns: int.nullable(), to_ns: int.nullable() }).nullable(),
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
export const ROUTE_SCHEMAS: Record<string, z.ZodType> = {
  "/api/v1/status": Status,
  "/api/v1/audit/collections": Collections,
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
