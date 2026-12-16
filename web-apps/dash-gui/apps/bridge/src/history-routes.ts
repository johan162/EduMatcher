/**
 * History REST routes (design §11.2, WP-C2.4) over {@link MetricsDb}.
 *
 * Every parameter is validated here; a malformed or out-of-bounds request
 * is a 400 with `{ error, message }`, never a database error. Names,
 * labels and sources reach SQL only as bound parameters.
 *
 * Times: a request names an instant unambiguously — epoch milliseconds, or
 * ISO-8601 with `Z` or an offset (a bare local time would be read in the
 * bridge's own zone, which is neither the browser's nor the exchange's).
 * Responses are epoch ms. Buckets start on the session clock.
 */

import type { FastifyInstance, FastifyReply } from "fastify";
import type {
  ApiError,
  ConnectionsResponse,
  DailyResponse,
  EventKind,
  EventsResponse,
  MultiSeriesResponse,
  RangeName,
  RateByLabelResponse,
  RateResponse,
  SeriesResponse,
} from "@edumatcher/dash-types";
import { RANGE_MS } from "@edumatcher/dash-types";
import { MAX_POINTS, MetricsDb, QueryError, type TimeRange } from "./metrics-db.js";
import { utcOffsetSec } from "./session-time.js";

/** The longest range any history request may span: the minute table's window. */
export const MAX_RANGE_MS = 7 * 24 * 3600 * 1000;
/** Series (labels or sources) one `/api/series/multi` request may ask for. */
export const MAX_LABELS = 50;
/** Counters one `/api/rate?names=` request may sum. */
export const MAX_RATE_NAMES = 10;
export const MAX_EVENTS = 1000;
export const DEFAULT_EVENTS = 500;
export const MAX_DAYS = 366;
/**
 * How long a history answer is reused: every tab asks the same questions
 * (range= resolves to the bridge's now) every refresh interval, 10 s by
 * default, and a 7-day rate took 0.9 s of the bridge's only thread on a week
 * of soak data (dash-gui review 2026-12, P1). 10 s is also the finest history
 * there is (metrics.db's raw rows), so a reused answer is never more than one
 * sample behind.
 */
export const RESPONSE_TTL_MS = 10_000;
/** Answers kept at most; the oldest is let go first. */
export const RESPONSE_CACHE_MAX = 200;

/** A Record, so a kind added to `EventKind` (the spec) fails typecheck until listed. */
const EVENT_KINDS: Record<EventKind, true> = {
  CONNECT: true,
  AUTH_REJECT: true,
  DISCONNECT: true,
  DIAGNOSTIC: true,
  SESSION: true,
  HALT: true,
  RESUME: true,
  PROCESS_STATUS: true,
  THRESHOLD: true,
};

/** The time-picker set (§11.2, shared with the web); `range=` is an alternative to `from=`. */
const RANGES = RANGE_MS;

type Query = Record<string, string | undefined>;

/** ISO-8601 date and time with seconds optional, and a zone that is required. */
const ISO_INSTANT = /^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}(:\d{2}(\.\d{1,9})?)?(Z|[+-]\d{2}:\d{2})$/;

function bad(code: string, message: string): QueryError {
  return new QueryError(400, code, message);
}

/** The query string, each parameter given at most once. */
function query(raw: unknown): Query {
  const q = (raw ?? {}) as Record<string, unknown>;
  for (const [key, value] of Object.entries(q)) {
    if (typeof value !== "string") throw bad("bad_param", `${key}= is given more than once`);
  }
  return q as Query;
}

/** Epoch milliseconds, or ISO-8601 with `Z` or an offset (as metrics.db and the snapshot write it). */
export function parseTime(raw: string, param: string): number {
  const ms = /^\d+$/.test(raw) ? Number(raw) : ISO_INSTANT.test(raw) ? Date.parse(raw) : NaN;
  if (!Number.isFinite(ms)) {
    throw bad("bad_time", `${param}=${raw} is neither epoch milliseconds nor ISO-8601 with Z or an offset`);
  }
  return ms;
}

/** `from`/`to`, or `range` ending now; at most seven days. */
export function parseRange(q: Query, now: number, required = true): TimeRange | undefined {
  if (q.range !== undefined) {
    if (q.from !== undefined) throw bad("bad_range", "give either range= or from=, not both");
    const span = Object.hasOwn(RANGES, q.range) ? RANGES[q.range as RangeName] : undefined;
    if (span === undefined) throw bad("bad_range", `range=${q.range}; use one of ${Object.keys(RANGES).join(", ")}`);
    const toMs = q.to !== undefined ? parseTime(q.to, "to") : now;
    return { fromMs: toMs - span, toMs };
  }
  if (q.from === undefined) {
    if (required) throw bad("missing_param", "from= (or range=) is required");
    return undefined;
  }
  const fromMs = parseTime(q.from, "from");
  const toMs = q.to !== undefined ? parseTime(q.to, "to") : now;
  if (toMs <= fromMs) throw bad("bad_range", "to must be after from");
  if (toMs - fromMs > MAX_RANGE_MS) throw bad("range_too_long", "a range may span at most 7 days");
  return { fromMs, toMs };
}

function requireName(q: Query): string {
  const name = q.name;
  if (!name) throw bad("missing_param", "name= is required");
  if (name.length > 64) throw bad("bad_name", "name= is at most 64 characters");
  return name;
}

function optionalText(q: Query, key: string, max: number): string | undefined {
  const value = q[key];
  if (value !== undefined && value.length > max) throw bad(`bad_${key}`, `${key}= is at most ${max} characters`);
  return value;
}

function positiveInt(raw: string | undefined, param: string, fallback: number, max: number): number {
  if (raw === undefined) return fallback;
  if (!/^\d+$/.test(raw) || Number(raw) < 1 || Number(raw) > max) {
    throw bad("bad_param", `${param}= must be an integer from 1 to ${max}`);
  }
  return Number(raw);
}

function knownMetric(db: MetricsDb, name: string): void {
  if (!db.knows(name)) throw bad("unknown_metric", `no metric named ${name} in metrics.db`);
}

/** The last answers by request URL, for {@link RESPONSE_TTL_MS}; errors are never kept. */
class ResponseCache {
  private readonly answers = new Map<string, { atMs: number; body: unknown }>();

  constructor(private readonly now: () => number) {}

  get(url: string, run: () => unknown): unknown {
    const hit = this.answers.get(url);
    if (hit && this.now() - hit.atMs < RESPONSE_TTL_MS) return hit.body;
    const body = run();
    this.answers.delete(url);
    this.answers.set(url, { atMs: this.now(), body });
    if (this.answers.size > RESPONSE_CACHE_MAX) this.answers.delete(this.answers.keys().next().value!);
    return body;
  }
}

function send(reply: FastifyReply, run: () => unknown): unknown {
  try {
    return run();
  } catch (err) {
    if (err instanceof QueryError) {
      const body: ApiError = { error: err.code, message: err.message };
      return reply.status(err.status).send(body);
    }
    throw err;
  }
}

/**
 * `sessionTz` is the exchange's IANA zone as the bridge knows it now: buckets
 * start on that clock.
 */
export function registerHistoryRoutes(
  app: FastifyInstance,
  db: MetricsDb,
  sessionTz: () => string,
  now: () => number = Date.now,
): void {
  const offsetFor = (range: TimeRange) => utcOffsetSec(sessionTz(), range.toMs);
  const cache = new ResponseCache(now);

  app.get("/api/series", (request, reply) =>
    send(reply, () => cache.get(request.url, (): SeriesResponse => {
      const q = query(request.query);
      const name = requireName(q);
      const label = optionalText(q, "label", 32) ?? "";
      const source = optionalText(q, "source", 200);
      const range = parseRange(q, now())!;
      knownMetric(db, name);
      const result = db.series(name, label, source, range, offsetFor(range));
      return { name, label, ...result };
    })),
  );

  // Several series for one chart: a metric's labels (labels=, all of them by
  // default) from one source, one label from several processes (sources=:
  // CPU per process), or several metrics of one process (names=: the
  // engine's latency figures). One resolution for the whole chart: if any
  // series had to fall back to the minute table, every one is read from it,
  // so they share bucket starts and line up (TimeSeries' data contract).
  app.get("/api/series/multi", (request, reply) =>
    send(reply, () => cache.get(request.url, (): MultiSeriesResponse => {
      const q = query(request.query);
      const range = parseRange(q, now())!;
      const offsetSec = offsetFor(range);
      const list = (raw: string) => [...new Set(raw.split(","))].filter((x) => x !== "");
      let wanted: { name: string; label: string; source: string | undefined }[];
      if (q.names !== undefined) {
        if (q.name !== undefined || q.labels !== undefined || q.sources !== undefined) {
          throw bad("bad_param", "names= takes the place of name=, labels= and sources=");
        }
        const names = list(q.names);
        if (names.length === 0) throw bad("missing_param", "names= names no metric");
        if (names.length > MAX_LABELS) throw bad("too_many_series", `at most ${MAX_LABELS} series per request`);
        if (names.some((n) => n.length > 64)) throw bad("bad_name", "a name is at most 64 characters");
        const label = optionalText(q, "label", 32) ?? "";
        const source = optionalText(q, "source", 200);
        names.forEach((n) => knownMetric(db, n));
        wanted = names.map((name) => ({ name, label, source }));
      } else if (q.sources !== undefined) {
        const name = requireName(q);
        if (q.labels !== undefined || q.source !== undefined) {
          throw bad("bad_param", "sources= takes the place of labels= and source=");
        }
        const label = optionalText(q, "label", 32) ?? "";
        const sources = list(q.sources);
        if (sources.length === 0) throw bad("missing_param", "sources= names no source");
        if (sources.length > MAX_LABELS) throw bad("too_many_series", `at most ${MAX_LABELS} series per request`);
        if (sources.some((s) => s.length > 200)) throw bad("bad_source", "a source is at most 200 characters");
        knownMetric(db, name);
        wanted = sources.map((source) => ({ name, label, source }));
      } else {
        const name = requireName(q);
        const source = optionalText(q, "source", 200);
        knownMetric(db, name);
        const labels = q.labels !== undefined && q.labels !== "" ? list(q.labels) : db.labels(name, MAX_LABELS + 1);
        if (labels.length > MAX_LABELS) throw bad("too_many_series", `at most ${MAX_LABELS} series per request`);
        if (labels.some((l) => l.length > 32)) throw bad("bad_label", "a label is at most 32 characters");
        wanted = labels.map((label) => ({ name, label, source }));
      }
      const read = (only?: "1m") =>
        wanted.map(({ name, label, source }) => ({ name, label, ...db.series(name, label, source, range, offsetSec, only) }));
      let results = read();
      if (results.some((r) => r.resolution === "1m") && results.some((r) => r.resolution === "raw")) {
        results = read("1m");
      }
      return {
        name: [...new Set(wanted.map((w) => w.name))].join(","),
        resolution: results[0]?.resolution ?? "raw",
        bucketSec: results[0]?.bucketSec ?? 0,
        series: results.map((r) => ({ name: r.name, label: r.label, source: r.source, points: r.points })),
      };
    })),
  );

  /** bucket= and the range it must fit in at most MAX_POINTS buckets. */
  const rateBucket = (q: Query, range: TimeRange): { bucket: "1m" | "1h"; bucketSec: number } => {
    const bucket = q.bucket ?? "1m";
    if (bucket !== "1m" && bucket !== "1h") throw bad("bad_bucket", "bucket= is 1m or 1h");
    const bucketSec = bucket === "1m" ? 60 : 3600;
    if ((range.toMs - range.fromMs) / 1000 / bucketSec > MAX_POINTS) {
      throw bad("too_many_points", `this range has more than ${MAX_POINTS} ${bucket} buckets; use bucket=1h`);
    }
    return { bucket, bucketSec };
  };

  // One counter (name=), or several summed (names=a,b: requests = orders +
  // cancels + amends + quotes, for a reject ratio).
  app.get("/api/rate", (request, reply) =>
    send(reply, () => cache.get(request.url, (): RateResponse => {
      const q = query(request.query);
      let names: string[];
      if (q.names !== undefined) {
        if (q.name !== undefined) throw bad("bad_param", "give either name= or names=, not both");
        names = [...new Set(q.names.split(","))].filter((n) => n !== "");
        if (names.length === 0) throw bad("missing_param", "names= names no metric");
        if (names.length > MAX_RATE_NAMES) throw bad("too_many_series", `at most ${MAX_RATE_NAMES} names per request`);
        if (names.some((n) => n.length > 64)) throw bad("bad_name", "a name is at most 64 characters");
      } else {
        names = [requireName(q)];
      }
      const label = optionalText(q, "label", 32);
      const source = optionalText(q, "source", 200);
      const range = parseRange(q, now())!;
      const { bucket, bucketSec } = rateBucket(q, range);
      for (const name of names) knownMetric(db, name);
      return {
        name: names.join(","),
        label: label ?? null,
        bucket,
        points: db.rate(names, label, source, range, bucketSec, offsetFor(range)),
      };
    })),
  );

  app.get("/api/rate/by-label", (request, reply) =>
    send(reply, () => cache.get(request.url, (): RateByLabelResponse => {
      const q = query(request.query);
      const name = requireName(q);
      const source = optionalText(q, "source", 200);
      const range = parseRange(q, now())!;
      const { bucket, bucketSec } = rateBucket(q, range);
      knownMetric(db, name);
      return { name, bucket, series: db.rateByLabel(name, source, range, bucketSec, offsetFor(range)) };
    })),
  );

  app.get("/api/daily", (request, reply) =>
    send(reply, () => cache.get(request.url, (): DailyResponse => {
      const q = query(request.query);
      const name = requireName(q);
      const label = optionalText(q, "label", 32);
      const source = optionalText(q, "source", 200);
      const days = positiveInt(q.days, "days", 30, MAX_DAYS);
      knownMetric(db, name);
      return { name, label: label ?? null, days: db.daily(name, label, source, days) };
    })),
  );

  // The Participants row's lanes: the whole range, with each participant's
  // state at its start (C1, dash-gui review 2026-12).
  app.get("/api/connections", (request, reply) =>
    send(reply, () => cache.get(request.url, (): ConnectionsResponse => db.connections(parseRange(query(request.query), now())!))),
  );

  app.get("/api/events", (request, reply) =>
    send(reply, (): EventsResponse => {
      const q = query(request.query);
      const limit = positiveInt(q.limit, "limit", DEFAULT_EVENTS, MAX_EVENTS);
      let afterSeq: number | undefined;
      if (q.after_seq !== undefined) {
        if (!/^\d+$/.test(q.after_seq)) throw bad("bad_param", "after_seq= must be a non-negative integer");
        afterSeq = Number(q.after_seq);
      }
      const range = parseRange(q, now(), afterSeq === undefined);
      const kinds = q.kind !== undefined && q.kind !== "" ? q.kind.split(",") : undefined;
      const unknown = kinds?.filter((k) => !Object.hasOwn(EVENT_KINDS, k)) ?? [];
      if (unknown.length > 0) {
        throw bad("bad_kind", `unknown kind ${unknown.join(", ")}; use ${Object.keys(EVENT_KINDS).join(", ")}`);
      }
      // One participant's, process's or symbol's events (a drawer).
      const subject = optionalText(q, "subject", 200);
      return { events: db.events({ range, afterSeq, kinds, subject, limit }) };
    }),
  );
}
