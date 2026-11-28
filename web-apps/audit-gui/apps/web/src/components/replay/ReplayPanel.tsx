/**
 * Market's Replay mode (design §9.4.2): the canvas stays, with a cursor
 * line; below it the transport bar, the book at the cursor, the window's
 * records, and three persistently labelled modes:
 *
 * 1. **Recorded**: recorded events and observed snapshots only; the book
 *    is the last valid observation with its age, gaps stay unresolved.
 * 2. **Reproduced**: a `rerun` job's verdict and first divergence, placed
 *    against the cursor; a divergence is a banner, never an agreement.
 * 3. **Queue explanation**: a `queue` job for one order; the reading at the
 *    cursor, never past the first divergence, and "queue not determinable"
 *    when the trail cannot be re-run.
 *
 * The cursor is the URL (`at`, `key`); the modes' jobs too (`rjob`,
 * `qjob`), so a seek anywhere, backwards included, reads the job's
 * whole-trail result rather than re-running.
 */
import { useEffect, useMemo, useState, type KeyboardEvent } from "react";
import {
  firstRecordOf,
  useBook,
  useCancelJob,
  useEpisodes,
  useFindingsPage,
  useJob,
  useResult,
  useSubmitJob,
  useWindowEvents,
} from "@/api/queries";
import { QueueContent, RerunContent, type EventT, type HeatmapT, type JobT, type SnapshotT } from "@/api/schemas";
import { duration } from "@/components/illustrations/frames";
import { Illustrate } from "@/components/illustrations/ReplayIllustrations";
import { describeError } from "@/components/shared/QueryState";
import { Tabs, type TabDef } from "@/components/shared/Tabs";
import { clockText, msToNs, nsToMs } from "@/lib/ns";
import { IDLE_NS, UNITS, cursorAt, currentIndex, isoToNs, stepCursor, type Cursor, type Unit } from "./cursor";

interface ReplayProps {
  snapshotId: string;
  snapshot: SnapshotT | undefined;
  symbol: string;
  heatmap: HeatmapT | undefined;
  params: URLSearchParams;
  update: (changes: Record<string, string | null>, replace?: boolean) => void;
}

const ACTIVE = new Set(["queued", "running"]);
const ORDER_ID = /^[0-9a-f]{32}$/;

function when(ns: string): string {
  return `${clockText(nsToMs(ns))} UTC`;
}

function orderOf(e: EventT | undefined): string | null {
  if (!e) return null;
  for (const k of ["order_id", "id", "buy_order_id"]) {
    const v = e.fields[k];
    if (typeof v === "string" && ORDER_ID.test(v)) return v;
  }
  return null;
}

export function ReplayPanel({ snapshotId, snapshot, symbol, heatmap, params, update }: ReplayProps) {
  const from = heatmap?.from_ns ?? null;
  const to = heatmap?.to_ns ?? null;
  const timeline = useWindowEvents(snapshotId, symbol, from, to);
  const findings = useFindingsPage(snapshotId, null, `symbol:${symbol}`, null);
  const episodes = useEpisodes(snapshotId, `symbol:${symbol}`, from, to);
  const events = useMemo(() => timeline.data?.events ?? [], [timeline.data]);
  const at = params.get("at") ?? from;
  const cursor: Cursor | null = at ? { at, key: params.get("key") } : null;
  const [unit, setUnit] = useState<Unit>("event");
  const [skipped, setSkipped] = useState<string | null>(null);
  const [seekError, setSeekError] = useState<string | null>(null);

  const times = useMemo(
    () => ({
      trade: events.filter((e) => e.kind === "trade.executed").map((e) => e.receipt_ns),  // prettier-ignore
      phase: (heatmap?.phases ?? []).map((p) => p.from_ns),
      episode: (episodes.data?.pages ?? []).flatMap((p) => p.episodes).map((e) => e.opened_ns).filter((t): t is string => !!t),  // prettier-ignore
      finding: (findings.data?.findings ?? []).map((f) => f.receipt_ts).filter((t): t is string => !!t).map(isoToNs),
    }),
    [events, heatmap, episodes.data, findings.data],
  );

  const go = (next: Cursor, extra: Record<string, string | null> = {}) => {
    const jump = cursor ? BigInt(next.at) - BigInt(cursor.at) : 0n;
    const gap = jump < 0n ? -jump : jump;
    setSkipped(gap > IDLE_NS ? `${duration(String(gap))} idle skipped` : null);
    const outside = from && to && (BigInt(next.at) < BigInt(from) || BigInt(next.at) >= BigInt(to));
    const window: Record<string, string> = outside
      ? { from: msToNs(nsToMs(next.at) - 30_000), to: msToNs(nsToMs(next.at) + 30_000) }
      : {};
    update({ at: next.at, key: next.key, ...window, ...extra });
  };

  const step = (direction: 1 | -1) => {
    if (!cursor) return;
    const next = stepCursor(unit, direction, cursor, events, times);
    if (next) go(next);
  };

  const seek = async (raw: string) => {
    const v = raw.trim();
    setSeekError(null);
    if (ORDER_ID.test(v)) {
      const first = await firstRecordOf(snapshotId, v).catch(() => null);
      if (!first) return setSeekError(`No record names order ${v}.`);
      return go({ at: first.receipt_ns, key: first.key }, { order: v, run: String(first.run), tab: "story" });
    }
    if (/^\d{6}-\d{9}$/.test(v)) {
      const e = events.find((x) => x.fields["id"] === v);
      if (!e) return setSeekError(`Trade ${v} is not in this window.`);
      return go({ at: e.receipt_ns, key: e.key });
    }
    if (v.includes("|")) {
      const e = events.find((x) => x.key === v);
      if (!e) return setSeekError("That record key is not in this window.");
      return go({ at: e.receipt_ns, key: e.key });
    }
    if (/^\d{16,}$/.test(v)) return go(cursorAt(events, v));
    const ms = Date.parse(v);
    if (/\d{4}-\d\d-\d\dT/.test(v) && !Number.isNaN(ms)) return go(cursorAt(events, msToNs(ms)));
    setSeekError("Seek takes an order id, trade id, record key or time (ISO, or epoch ns).");
  };

  useEffect(() => {
    if (!params.get("at") && from) update({ at: from }, true);
  }, [params, from, update]);

  const onKeyDown = (e: KeyboardEvent<HTMLElement>) => {
    if ((e.target as HTMLElement).closest("input, select")) return;
    if (e.key === "ArrowRight") step(1);
    else if (e.key === "ArrowLeft") step(-1);
    else return;
    e.preventDefault();
  };

  const index = cursor ? currentIndex(events, cursor) : -1;
  const under = events[index];
  return (
    <section aria-label="Replay" className="space-y-2 text-xs">
      <h2 className="sr-only">Replay</h2>
      <div role="toolbar" aria-label="Replay transport" tabIndex={0} onKeyDown={onKeyDown} className="flex flex-wrap items-center gap-2 rounded border border-line p-1.5">
        <label htmlFor="replay-unit" className="text-fg-dim">
          Step by
        </label>
        <select id="replay-unit" value={unit} onChange={(e) => setUnit(e.target.value as Unit)} className="rounded border border-line bg-raised px-1">
          {UNITS.map((u) => (
            <option key={u} value={u}>
              {u}
            </option>
          ))}
        </select>
        <button type="button" onClick={() => step(-1)} className="rounded bg-raised px-2 py-0.5 hover:bg-elevated">
          Previous
        </button>
        <button type="button" onClick={() => step(1)} className="rounded bg-raised px-2 py-0.5 hover:bg-elevated">
          Next
        </button>
        <span className="font-mono">{cursor ? when(cursor.at) : "—"}</span>
        <form
          className="ml-auto flex items-center gap-1"
          onSubmit={(e) => {
            e.preventDefault();
            void seek(String(new FormData(e.currentTarget).get("seek") ?? ""));
          }}
        >
          <label htmlFor="replay-seek" className="text-fg-dim">
            Seek
          </label>
          <input id="replay-seek" name="seek" placeholder="order id, trade id, key or time" className="w-64 rounded border border-line bg-raised px-1 font-mono" />
          <button type="submit" className="rounded bg-raised px-2 py-0.5 hover:bg-elevated">
            Seek
          </button>
        </form>
      </div>
      {skipped && (
        <p role="status" aria-label="Idle skip" className="text-halt">
          {skipped}: nothing was recorded for this symbol in between.
        </p>
      )}
      {seekError && (
        <p role="alert" className="text-ask">
          {seekError}
        </p>
      )}
      <Illustrate
        snapshotId={snapshotId}
        snapshot={snapshot}
        symbol={symbol}
        from={from}
        to={to}
        decimals={heatmap?.tick_decimals ?? null}
        at={cursor?.at ?? null}
        gateways={[...new Set(events.flatMap((e) => [e.fields["gateway_id"], e.fields["buy_gateway_id"], e.fields["sell_gateway_id"]]).filter((g): g is string => typeof g === "string"))].sort()}  // prettier-ignore
        params={params}
        update={update}
      />
      <div className="grid gap-3 lg:grid-cols-2">
        {cursor && <BookPane snapshotId={snapshotId} symbol={symbol} at={cursor.at} />}
        <Records
          events={events}
          index={index}
          truncated={!!timeline.data?.has_more}
          onPick={(e) => go({ at: e.receipt_ns, key: e.key })}
          onStory={(order, run) => update({ order, run: String(run), tab: "story" })}
        />
      </div>
      {cursor && (
        <Modes
          snapshotId={snapshotId}
          snapshot={snapshot}
          cursor={cursor}
          order={params.get("qorder") ?? orderOf(under) ?? params.get("order")}
          params={params}
          update={update}
        />
      )}
    </section>
  );
}

// ── The book at the cursor ─────────────────────────────────────────────────

const ENDED_BY: Record<string, string> = {
  gap: "lost records",
  phase_change: "a phase change",
  run_end: "the engine stopping",
  uncross: "an uncross",
};

function BookPane({ snapshotId, symbol, at }: { snapshotId: string; symbol: string; at: string }) {
  const book = useBook(snapshotId, symbol, at);
  const b = book.data;
  const levels = useMemo(() => {
    const o = b?.observation;
    if (!o) return [];
    const rows = new Map<number, { price: string; bid: number | null; ask: number | null }>();
    for (const lv of o.bids) rows.set(lv.price_ticks, { price: lv.price ?? String(lv.price_ticks), bid: lv.qty, ask: null });  // prettier-ignore
    for (const lv of o.asks) rows.set(lv.price_ticks, { ...(rows.get(lv.price_ticks) ?? { price: lv.price ?? String(lv.price_ticks), bid: null }), ask: lv.qty });  // prettier-ignore
    return [...rows.entries()].sort((x, y) => y[0] - x[0]);
  }, [b]);
  return (
    <section aria-label="Book at the cursor" className="space-y-1 rounded border border-line p-2">
      <h3 className="flex items-center gap-2 font-semibold">
        Book at the cursor
        <span className="rounded border border-accent px-1 text-accent">Recorded</span>
      </h3>
      {book.isError ? (
        <p role="alert" className="text-ask">
          {describeError(book.error)}
        </p>
      ) : !b ? (
        <p className="text-fg-dim">Reading the book…</p>
      ) : b.state === "observed" && b.observation ? (
        <>
          <p className="text-fg-dim">
            Observed {when(b.observation.observed_ns)}, {duration(b.observation.age_ns)} before the cursor
            {b.phase ? `; ${b.phase}` : ""}
            {b.masks.some((m) => m.kind === "halt") ? "; halted: the book observed while halted" : ""}.
          </p>
          <table aria-label="Ladder" className="w-full text-right font-mono">
            <thead className="text-fg-dim">
              <tr>
                <th className="font-normal">Bids</th>
                <th className="text-center font-normal">Price</th>
                <th className="text-left font-normal">Asks</th>
              </tr>
            </thead>
            <tbody>
              {levels.map(([ticks, r]) => (
                <tr key={ticks} className="border-t border-line">
                  <td className="text-bid">{r.bid ?? ""}</td>
                  <td className="text-center">{r.price}</td>
                  <td className="text-left text-ask">{r.ask ?? ""}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </>
      ) : b.state === "ended" && b.ended ? (
        <p className="text-halt">
          No valid observation at the cursor: the last one (observed {when(b.ended.last_observed_ns)}) ended at{" "}
          {when(b.ended.at_ns)} by {ENDED_BY[b.ended.by] ?? b.ended.by}. It is not carried past that.
        </p>
      ) : (
        <p className="text-fg-dim">No observation of {symbol} before the cursor.</p>
      )}
      <p className="text-fg-faint">Displayed quantity per level only: no queue is implied.</p>
    </section>
  );
}

// ── The window's records ───────────────────────────────────────────────────

function brief(e: EventT): string {
  const f = e.fields;
  const parts = ["side", "quantity", "qty", "price_ticks", "reason", "state"].filter((k) => f[k] !== undefined && f[k] !== null).map((k) => `${k} ${String(f[k])}`);  // prettier-ignore
  const order = orderOf(e);
  return [order ? `order ${order.slice(0, 8)}` : "", ...parts].filter(Boolean).join(" · ");
}

interface RecordsProps {
  events: EventT[];
  index: number;
  truncated: boolean;
  onPick: (e: EventT) => void;
  onStory: (order: string, run: number) => void;
}

function Records({ events, index, truncated, onPick, onStory }: RecordsProps) {
  return (
    <section aria-label="Records at the cursor" className="space-y-1">
      <div className="max-h-72 overflow-auto rounded border border-line">
        <table aria-label="Records" className="w-full text-left font-mono">
          <thead className="font-sans text-fg-dim">
            <tr>
              <th className="font-normal">Time (UTC)</th>
              <th className="font-normal">Topic</th>
              <th className="font-normal">What</th>
              <th>
                <span className="sr-only">Story</span>
              </th>
            </tr>
          </thead>
          <tbody>
            {events.map((e, i) => {
              const order = orderOf(e);
              return (
                <tr
                  key={e.key}
                  tabIndex={0}
                  aria-selected={i === index}
                  onClick={() => onPick(e)}
                  onKeyDown={(k) => {
                    if (k.key === "Enter") onPick(e);
                  }}
                  className={`cursor-pointer border-t border-line ${i === index ? "bg-accent/20" : "hover:bg-raised"}`}
                >
                  <td>{clockText(nsToMs(e.receipt_ns))}</td>
                  <td>{e.topic}</td>
                  <td className="text-fg-dim">{brief(e)}</td>
                  <td>
                    {order && (
                      <button
                        type="button"
                        onClick={(ev) => {
                          ev.stopPropagation();
                          onStory(order, e.run);
                        }}
                        className="underline"
                      >
                        Story
                      </button>
                    )}
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
      {truncated && <p className="text-halt">Only the first 1,000 records of the window are listed: narrow it to step through the rest.</p>}
    </section>
  );
}

// ── Recorded, Reproduced and Queue explanation ─────────────────────────────

type Mode = "recorded" | "reproduced" | "queue";
const MODES: TabDef<Mode>[] = [
  { key: "recorded", name: "Recorded" },
  { key: "reproduced", name: "Reproduced" },
  { key: "queue", name: "Queue explanation" },
];

interface ModesProps {
  snapshotId: string;
  snapshot: SnapshotT | undefined;
  cursor: Cursor;
  order: string | null;
  params: URLSearchParams;
  update: (changes: Record<string, string | null>, replace?: boolean) => void;
}

function Label({ text }: { text: string }) {
  return (
    <span data-testid="mode-label" className="rounded border border-accent px-1 font-semibold text-accent">
      {text}
    </span>
  );
}

function Modes({ snapshotId, snapshot, cursor, order, params, update }: ModesProps) {
  const mode = (MODES.find((m) => m.key === params.get("rmode"))?.key ?? "recorded") as Mode;
  return (
    <Tabs label="Replay mode" tabs={MODES} active={mode} onSelect={(rmode) => update({ rmode })}>
      {mode === "recorded" && (
        <p className="flex items-center gap-2">
          <Label text="Recorded" />
          Recorded events and observed snapshots only. Seeking shows the last valid observation and its age; gaps stay
          shaded and unresolved.
        </p>
      )}
      {mode === "reproduced" && (
        <Reproduced snapshotId={snapshotId} snapshot={snapshot} cursor={cursor} jobId={params.get("rjob")} onJob={(rjob) => update({ rjob })} />
      )}
      {mode === "queue" && (
        <QueuePane snapshotId={snapshotId} snapshot={snapshot} cursor={cursor} order={order} jobId={params.get("qjob")} onJob={(qjob, qorder) => update({ qjob, qorder })} />
      )}
    </Tabs>
  );
}

function Unavailable({ snapshot, capability }: { snapshot: SnapshotT | undefined; capability: "rerun" | "queue" }) {
  const c = snapshot?.capabilities[capability];
  if (!c || c.available) return null;
  return (
    <p className="text-halt">
      {capability === "queue" ? "Queue not determinable" : "Not reproducible"}: {c.reason}
      {c.detail ? `: ${c.detail}` : ""}. The recorded answer above is the supported one.
    </p>
  );
}

/** A job of the mode: its state, stage and a cancel while it runs; its failure as an alert. */
function JobState({ job }: { job: JobT | undefined }) {
  const cancel = useCancelJob();
  if (!job) return null;
  if (job.state === "failed" || job.state === "unavailable" || job.state === "cancelled") {
    return (
      <p role="alert" className="text-ask">
        The {job.kind} job {job.state}
        {job.reason ? ` (${job.reason})` : ""}
        {job.detail ? `: ${job.detail}` : ""}. Nothing is shown in its place.
      </p>
    );
  }
  if (!ACTIVE.has(job.state)) return null;
  return (
    <p className="flex items-center gap-2 text-fg-dim">
      {job.kind} {job.state}
      {job.stage ? `: ${job.stage}` : ""}
      {job.progress ? ` (${job.progress.done} of ${job.progress.total})` : ""}
      <button type="button" onClick={() => cancel.mutate(job.job_id)} className="rounded bg-raised px-2 py-0.5 hover:bg-elevated">
        Cancel
      </button>
    </p>
  );
}

function useModeJob(jobId: string | null) {
  const job = useJob(jobId);
  const done = job.data?.state === "succeeded" ? jobId : null;
  return { job: job.data, result: useResult(done) };
}

interface ReproducedProps {
  snapshotId: string;
  snapshot: SnapshotT | undefined;
  cursor: Cursor;
  jobId: string | null;
  onJob: (jobId: string) => void;
}

function Reproduced({ snapshotId, snapshot, cursor, jobId, onJob }: ReproducedProps) {
  const submit = useSubmitJob();
  const { job, result } = useModeJob(jobId);
  const capability = snapshot?.capabilities["rerun"];
  const parsed = result.data ? RerunContent.safeParse(result.data.content) : null;
  const r = parsed?.success ? parsed.data : null;
  const first = r?.first_divergence ?? null;
  const after = first ? BigInt(cursor.at) >= BigInt(isoToNs(first.ts)) : false;
  return (
    <div className="space-y-1">
      <p className="flex items-center gap-2">
        <Label text="Reproduced" />
        The recorded commands re-executed through a fresh engine, its outputs compared with the recorded ones.
      </p>
      <button
        type="button"
        disabled={!capability?.available || submit.isPending || (job ? ACTIVE.has(job.state) : false)}
        onClick={() => submit.mutate({ kind: "rerun", snapshot_id: snapshotId }, { onSuccess: (j) => onJob(j.job_id) })}
        className="rounded bg-raised px-2 py-0.5 hover:bg-elevated disabled:opacity-60"
      >
        Re-run
      </button>
      <Unavailable snapshot={snapshot} capability="rerun" />
      <JobState job={job} />
      {parsed && !parsed.success && <p role="alert">The re-run's result does not match this version of the audit GUI.</p>}
      {r && r.verdict === "agree" && (
        <p>
          Reproduced: the fresh engine agreed with every recorded output ({r.commands} commands; run {r.versions.run},
          re-run {r.versions.rerun}). That is agreement with this engine build and the recorded inputs, not proof of no
          exchange bug.
        </p>
      )}
      {r && r.verdict === "differ" && (
        <p role="alert" className="text-ask">
          {first
            ? `Diverged at ${clockText(Date.parse(first.ts))} UTC on ${first.symbols?.join(", ") ?? "every symbol"} (${first.check}): the cursor is ${after ? "after the first divergence, and the reproduced state is not the recorded one here" : "before the first divergence"}.`  // prettier-ignore
            : "The re-run differs from the recording at the end of the trail (the persisted book)."}
        </p>
      )}
    </div>
  );
}

interface QueueProps {
  snapshotId: string;
  snapshot: SnapshotT | undefined;
  cursor: Cursor;
  order: string | null;
  jobId: string | null;
  onJob: (jobId: string, order: string) => void;
}

function QueuePane({ snapshotId, snapshot, cursor, order, jobId, onJob }: QueueProps) {
  const submit = useSubmitJob();
  const { job, result } = useModeJob(jobId);
  const capability = snapshot?.capabilities["queue"];
  const parsed = result.data ? QueueContent.safeParse(result.data.content) : null;
  const q = parsed?.success ? parsed.data : null;
  const at = BigInt(cursor.at);
  const invalid = q?.validity.invalid_from ?? null;
  const past = invalid ? at >= BigInt(isoToNs(invalid.ts)) : false;
  const reading = q && !past ? [...q.rows].reverse().find((r) => BigInt(isoToNs(r.ts)) <= at) : undefined;
  return (
    <div className="space-y-1">
      <p className="flex items-center gap-2">
        <Label text="Reproduced · queue" />
        An order's place in its level after every change, read from the re-run's book, never from the recording.
      </p>
      <button
        type="button"
        disabled={!order || !capability?.available || submit.isPending || (job ? ACTIVE.has(job.state) : false)}
        onClick={() =>
          order && submit.mutate({ kind: "queue", snapshot_id: snapshotId, options: { order } }, { onSuccess: (j) => onJob(j.job_id, order) })  // prettier-ignore
        }
        className="rounded bg-raised px-2 py-0.5 hover:bg-elevated disabled:opacity-60"
      >
        {order ? `Explain the queue of ${order.slice(0, 8)}` : "Explain the queue (move the cursor to an order's record)"}
      </button>
      <Unavailable snapshot={snapshot} capability="queue" />
      <JobState job={job} />
      {parsed && !parsed.success && <p role="alert">The queue result does not match this version of the audit GUI.</p>}
      {q && invalid && past && (
        <p role="alert" className="text-ask">
          Queue not determinable from {clockText(Date.parse(invalid.ts))} UTC: the re-run diverged on{" "}
          {invalid.symbols?.join(", ") ?? "every symbol"} ({invalid.check}). {q.validity.withheld} later readings and the
          verdict are withheld.
        </p>
      )}
      {q && invalid && !past && (
        <p role="status" className="text-halt">
          The re-run diverges later, at {clockText(Date.parse(invalid.ts))} UTC: readings stop there.
        </p>
      )}
      {q && !past && (
        <p data-testid="queue-at-cursor" className="font-mono">
          {reading
            ? reading.position
              ? `At the cursor: ${reading.position} of ${reading.of} in its level, ${reading.ahead_qty} shares ahead (${reading.ahead?.length ?? 0} order${reading.ahead?.length === 1 ? "" : "s"})${reading.ahead?.length ? ": " + reading.ahead.map((a) => `${a.gateway} ${a.qty}${a.better_price ? " (better price)" : ""}`).join(", ") : ""}`  // prettier-ignore
              : `At the cursor: ${reading.text}`
            : "At the cursor: not yet in the book."}
        </p>
      )}
      {q && q.verdict && <p>{q.verdict}</p>}
      {q && q.rows.length > 0 && (
        <details open={past}>
          <summary className="cursor-pointer text-fg-dim">{past ? "Readings before the divergence" : "Every reading"}</summary>
          <ul aria-label={past ? "Readings before the divergence" : "Every reading"} className="font-mono">
            {q.rows.map((r) => (
              <li key={r.step} className={r === reading ? "bg-accent/20" : ""}>
                {clockText(Date.parse(r.ts))} {r.text}
              </li>
            ))}
          </ul>
        </details>
      )}
      <p className="text-fg-faint">
        Shares ahead are displayed shares: an iceberg's reserve joins the back of the level when its slice is refilled.
      </p>
    </div>
  );
}
