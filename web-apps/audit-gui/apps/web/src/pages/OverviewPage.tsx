/**
 * The Overview (design §9.2): where to look first. Tiles that state their
 * scope and counting basis (executions and shares per selected symbol,
 * never summed across symbols), the activity/phase strip whose brush opens
 * Market, Needs review per lane, evidence limitations, symbol activity, and
 * "What changed?", unavailable until comparison analytics exist.
 *
 * No raw event totals, process error counts, "clean market" score or
 * ranking without its denominator.
 */
import { useMemo, useState } from "react";
import { Link, useNavigate, useSearchParams } from "react-router-dom";
import { useActivity, useFindingsPage, useJob, useParticipants, useSnapshot, useSubmitJob, useSummary, useSymbols } from "@/api/queries";
import { JobArchive } from "@/components/shared/JobArchive";
import type { ActivityT, SummaryT, SymbolsT } from "@/api/schemas";
import { LAYERS, stripOption } from "@/components/overview/stripOption";
import { EChart } from "@/components/market/EChart";
import { EmptyState } from "@/components/shared/EmptyState";
import { ExplainLine } from "@/components/shared/Explain";
import { MetricCard } from "@/components/shared/MetricCard";
import { QueryState } from "@/components/shared/QueryState";
import { count } from "@/lib/format";
import { clockText, msToNs, nsToMs } from "@/lib/ns";
import { useSnapshotStore } from "@/store/useSnapshotStore";

export function OverviewPage() {
  const snapshotId = useSnapshotStore((s) => s.snapshotId);
  return (
    <div className="space-y-3">
      <h1 className="text-lg font-semibold">Overview</h1>
      {snapshotId ? (
        <Overview snapshotId={snapshotId} />
      ) : (
        <EmptyState
          title="No snapshot pinned"
          hint="Choose an evidence collection in the top bar: it is pinned as a snapshot, and every workspace reads that snapshot."
        />
      )}
    </div>
  );
}

const LANES = [
  { lane: "evidence", name: "Evidence" },
  { lane: "consistency", name: "Consistency" },
  { lane: "operations", name: "Operations" },
] as const;

/** Why the strip has no news markers. */
const NEWS_REASONS: Record<string, string> = {
  NOT_ATTACHED: "no simulator context is attached to this snapshot",
  CLOCK_OFFSET_UNKNOWN:
    "the simulator stamps news on its own clock, and its offset to the engine's is not measured, so a marker could not be placed on this timeline",
  NOT_IN_RELEASE: "the simulator's clock offset is measured, but news markers are not drawn on the strip in this release",
};

function Overview({ snapshotId }: { snapshotId: string }) {
  const summary = useSummary(snapshotId);
  const symbols = useSymbols(snapshotId);
  const activity = useActivity(snapshotId, null);
  const [params, setParams] = useSearchParams();
  const chosen = params.get("symbol") ?? symbols.data?.symbols[0]?.symbol ?? null;

  return (
    <>
      <QueryState query={summary} skeletonColumns={4}>
        {(s) => <Tiles summary={s} symbols={symbols.data ?? null} symbol={chosen} onSymbol={(v) => setParams({ symbol: v })} />}
      </QueryState>
      <section aria-label="Activity" className="space-y-1">
        <h2 className="text-sm font-semibold">Activity and phases</h2>
        <QueryState query={activity} skeletonColumns={5}>
          {(a) => <Strip activity={a} symbol={chosen} />}
        </QueryState>
      </section>
      <div className="grid gap-3 lg:grid-cols-2">
        <NeedsReview snapshotId={snapshotId} />
        {summary.data && <Limitations summary={summary.data} />}
      </div>
      {symbols.data && <SymbolActivity symbols={symbols.data} />}
      <DebriefPanel snapshotId={snapshotId} />
      <section aria-label="What changed?" className="rounded border border-line p-3 text-xs">
        <h2 className="text-sm font-semibold">What changed?</h2>
        <p className="text-fg-dim">
          Unavailable: the largest departures from a named earlier baseline need comparison analytics, which are not in
          this release.
        </p>
      </section>
    </>
  );
}

interface TilesProps {
  summary: SummaryT;
  symbols: SymbolsT | null;
  symbol: string | null;
  onSymbol: (symbol: string) => void;
}

function Tiles({ summary, symbols, symbol, onSymbol }: TilesProps) {
  const m = summary.metrics;
  const sc = summary.scope;
  const whole = `Scope: whole snapshot, ${sc.runs} run(s), every symbol and gateway (receipt clock).`;
  const row = symbols?.symbols.find((s) => s.symbol === symbol) ?? null;
  const lanes = summary.findings;
  const behaviour = lanes["behaviour"];
  return (
    <section aria-label="Tiles" className="space-y-2">
      <h2 className="sr-only">Figures</h2>
      <div className="flex flex-wrap gap-2">
        <MetricCard
          metric={m["executions"]}
          value={count(summary.activity.executions)}
          sample={summary.activity.duplicate_trades ? `${summary.activity.duplicate_trades} duplicate record(s) not counted` : undefined}  // prettier-ignore
          scope={whole}
        />
        <MetricCard
          metric={m["orders_admitted"]}
          value={count(summary.activity.orders_admitted)}
          sample={`and ${count(summary.activity.quote_legs)} quote legs, counted apart`}
          scope={whole}
        />
        <MetricCard
          label="Active gateways"
          metric={undefined}
          value={count(sc.gateways.length)}
          sample="Gateways that submitted a command, traded or had an order admitted."
          scope={whole}
        />
        <MetricCard
          label="Consistency findings"
          metric={undefined}
          value={lanes["consistency"]?.count ?? "—"}
          sample="The replay's invariant checks and imported pm-sim-forensics results, one per finding."
          scope={whole}
        />
        <MetricCard
          label="Evidence findings"
          metric={undefined}
          value={lanes["evidence"]?.count ?? "—"}
          sample="Lost or damaged records: what the trail cannot show."
          scope={whole}
        />
        {behaviour?.available && (
          <MetricCard
            label="Behavioural candidates"
            metric={undefined}
            value={behaviour.count ?? "—"}
            sample={`Candidates of the completed rules of the last scan: patterns to review, not verdicts. ${behaviour.detail ?? ""}`}
            scope={whole}
          />
        )}
      </div>
      {symbols && symbols.symbols.length > 0 && (
        <div className="flex flex-wrap items-start gap-2">
          <label className="flex flex-col gap-1 text-xs text-fg-dim">
            Symbol
            <select
              value={symbol ?? ""}
              onChange={(e) => onSymbol(e.target.value)}
              className="rounded border border-line bg-raised px-1.5 py-0.5 font-mono text-xs text-fg"
            >
              {symbols.symbols.map((s) => (
                <option key={s.symbol}>{s.symbol}</option>
              ))}
            </select>
          </label>
          {row && (
            <>
              <MetricCard
                label={`Executions in ${row.symbol}`}
                metric={symbols.metrics["executions"]}
                value={count(row.executions)}
                scope={`Scope: whole snapshot, symbol ${row.symbol}.`}
              />
              <MetricCard
                label={`Traded shares in ${row.symbol}`}
                metric={symbols.metrics["volume"]}
                value={count(row.volume)}
                scope={`Scope: whole snapshot, symbol ${row.symbol}.`}
              />
            </>
          )}
        </div>
      )}
    </section>
  );
}

function Strip({ activity, symbol }: { activity: ActivityT; symbol: string | null }) {
  const navigate = useNavigate();
  const option = useMemo(() => stripOption(activity), [activity]);
  const news = activity.news;
  return (
    <>
      <EChart
        option={option}
        height={180}
        ariaLabel="Activity per time bin: orders, executions, cancellations and rejected entries, with phases and gaps"
        onBrush={(a, b) => {
          const q = new URLSearchParams({ from: msToNs(a), to: msToNs(b) });
          if (symbol) q.set("symbol", symbol);
          navigate(`/market?${q}`);
        }}
      />
      <ExplainLine>
        Each bar counts events in its bin on the receipt clock: orders at admission, cancellations at the order's end.
        Brush an interval to open it in Market.
      </ExplainLine>
      <p className="text-xs text-fg-dim">
        {news.available
          ? "News markers (N) from the simulator context."
          : `News markers are not shown: ${NEWS_REASONS[news.reason ?? ""] ?? news.reason}.`}
      </p>
      {activity.masks.length > 0 && (
        <ul aria-label="Strip masks" className="text-xs">
          {activity.masks.map((m, i) => (
            <li key={i}>
              ▨ {m.kind} {clockText(nsToMs(m.from_ns))}–{clockText(nsToMs(m.to_ns))} UTC {m.detail && `(${m.detail})`}
            </li>
          ))}
        </ul>
      )}
      <details className="text-xs">
        <summary className="cursor-pointer text-fg-dim">The strip as a table</summary>
        <div className="max-h-64 overflow-auto">
          <table aria-label="Activity per bin" className="w-full text-left font-mono">
            <thead className="text-fg-dim">
              <tr>
                <th className="font-normal">Bin (UTC)</th>
                {LAYERS.map((l) => (
                  <th key={l.key} className="font-normal">
                    {l.name}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {activity.bins.map((b) => (
                <tr key={b.from_ns} className="border-t border-line">
                  <td>{clockText(nsToMs(b.from_ns))}</td>
                  {LAYERS.map((l) => (
                    <td key={l.key}>{b[l.key]}</td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </details>
    </>
  );
}

function NeedsReview({ snapshotId }: { snapshotId: string }) {
  return (
    <section aria-label="Needs review" className="space-y-2 rounded border border-line p-3 text-xs">
      <h2 className="text-sm font-semibold">Needs review</h2>
      {LANES.map((l) => (
        <LaneFindings key={l.lane} snapshotId={snapshotId} lane={l.lane} name={l.name} />
      ))}
    </section>
  );
}

/** A lane's first findings, worst first (the route's order), each to its card. */
function LaneFindings({ snapshotId, lane, name }: { snapshotId: string; lane: string; name: string }) {
  const page = useFindingsPage(snapshotId, lane, null, null);
  const rows = (page.data?.findings ?? []).filter((f) => f.lane === lane).slice(0, 5);
  return (
    <div>
      <h3 className="flex gap-2 text-fg-dim">
        {name}
        {page.data && <span>({page.data.lanes[lane]?.count ?? 0})</span>}
        <Link to={`/findings?lane=${lane}`} className="underline">
          All
        </Link>
      </h3>
      {page.isError ? (
        <p className="text-ask">This lane could not be read.</p>
      ) : rows.length === 0 && page.data ? (
        <p className="text-fg-faint">Nothing in this lane.</p>
      ) : (
        <ul>
          {rows.map((f, i) => (
            <li key={`${f.code}-${f.pos ?? i}`} className="flex flex-wrap gap-x-2 border-t border-line py-0.5">
              <span className="font-mono">{f.code}</span>
              <span className="text-fg-dim">{f.severity}</span>
              {f.receipt_ts && <span className="font-mono text-fg-dim">{f.receipt_ts.slice(11, 23)}</span>}
              {(f.gateway || f.symbol) && <span className="font-mono">{[f.gateway, f.symbol].filter(Boolean).join(" · ")}</span>}
              {f.recurrence && f.recurrence > 1 && <span className="text-fg-dim">×{f.recurrence}</span>}
              <span className="min-w-0 flex-1 truncate text-fg-dim">{f.detail}</span>
              {f.pos !== null && f.pos !== undefined && (
                <Link to={`/findings?${new URLSearchParams({ lane, finding: String(f.pos) })}`} className="underline">
                  Open card
                </Link>
              )}
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}

function Limitations({ summary }: { summary: SummaryT }) {
  const e = summary.evidence;
  const unavailable = Object.entries(e.unavailable);
  return (
    <section aria-label="Evidence limitations" className="space-y-1 rounded border border-line p-3 text-xs">
      <h2 className="text-sm font-semibold">Evidence limitations</h2>
      <p>{e.gaps === 0 ? "No recorder gap." : `${e.gaps} recorder gap(s): records the engine published and the trail lost.`}</p>
      <p>Manifest: {e.manifest}.</p>
      {unavailable.length > 0 && (
        <ul>
          {unavailable.map(([cap, reason]) => (
            <li key={cap}>
              <span className="font-mono">{cap}</span>: {reason}
            </li>
          ))}
        </ul>
      )}
      <Link to="/integrity" className="underline">
        Integrity & Coverage
      </Link>
    </section>
  );
}

function SymbolActivity({ symbols }: { symbols: SymbolsT }) {
  return (
    <section aria-label="Symbol activity" className="space-y-1 text-xs">
      <h2 className="text-sm font-semibold">Symbol activity</h2>
      <table aria-label="Per symbol" className="w-full text-left">
        <thead className="text-fg-dim">
          <tr>
            <th className="font-normal">Symbol</th>
            <th className="font-normal">Executions</th>
            <th className="font-normal">Shares</th>
            <th className="font-normal">Value</th>
            <th className="font-normal">Admitted orders</th>
            <th className="font-normal">Gateways</th>
          </tr>
        </thead>
        <tbody>
          {symbols.symbols.map((s) => (
            <tr key={s.symbol} className="border-t border-line">
              <td>
                <Link to={`/market?symbol=${encodeURIComponent(s.symbol)}`} className="font-mono underline">
                  {s.symbol}
                </Link>
              </td>
              <td className="font-mono">{count(s.executions)}</td>
              <td className="font-mono">{count(s.volume)}</td>
              <td className="font-mono">{s.value.money ?? `${s.value.ticks} ticks`}</td>
              <td className="font-mono">{count(s.orders_admitted)}</td>
              <td className="space-x-1">
                {s.gateways.map((g) => (
                  <Link key={g} to={`/participants/${encodeURIComponent(g)}?symbol=${encodeURIComponent(s.symbol)}`} className="font-mono underline">
                    {g}
                  </Link>
                ))}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </section>
  );
}

/**
 * The session debrief (design §9.8; journey 10.5): the whole session's
 * report, or one gateway's own page for a student (every other gateway
 * under an alias); teaching clips; the simulator's true value only with
 * simulator context, and the server refuses it for an unfinished session.
 */
function DebriefPanel({ snapshotId }: { snapshotId: string }) {
  const participants = useParticipants(snapshotId);
  const snapshot = useSnapshot(snapshotId);
  const submit = useSubmitJob();
  const [gateway, setGateway] = useState("");
  const [clips, setClips] = useState(false);
  const [trueValue, setTrueValue] = useState(false);
  const [jobId, setJobId] = useState<string | null>(null);
  const job = useJob(jobId);
  const sim = !!snapshot.data?.sim_context;
  const busy = submit.isPending || job.data?.state === "queued" || job.data?.state === "running";
  const run = () =>
    submit.mutate(
      {
        kind: "debrief",
        snapshot_id: snapshotId,
        options: { ...(gateway ? { gateway } : {}), ...(clips ? { clips: true } : {}), ...(trueValue && sim ? { true_value: true } : {}) },  // prettier-ignore
      },
      { onSuccess: (j) => setJobId(j.job_id) },
    );
  return (
    <section aria-label="Debrief" className="space-y-1 rounded border border-line p-3 text-xs">
      <h2 className="text-sm font-semibold">Debrief</h2>
      <div className="flex flex-wrap items-center gap-3">
        <label htmlFor="debrief-for" className="text-fg-dim">
          For
        </label>
        <select id="debrief-for" value={gateway} onChange={(e) => setGateway(e.target.value)} className="rounded border border-line bg-raised px-1 font-mono">
          <option value="">the whole session</option>
          {(participants.data?.participants ?? []).map((p) => (
            <option key={p.gateway} value={p.gateway}>
              {p.gateway}
            </option>
          ))}
        </select>
        <label className="flex items-center gap-1">
          <input type="checkbox" checked={clips} onChange={(e) => setClips(e.target.checked)} />
          Teaching clips
        </label>
        <label className="flex items-center gap-1">
          <input type="checkbox" checked={trueValue && sim} disabled={!sim} onChange={(e) => setTrueValue(e.target.checked)} />
          Include the simulator's true value
        </label>
        <button type="button" disabled={busy} onClick={run} className="rounded bg-raised px-2 py-0.5 hover:bg-elevated disabled:opacity-60">
          Run the debrief
        </button>
      </div>
      <p className="text-fg-dim">
        {gateway
          ? `${gateway}'s own page only: every other gateway under an alias, no reserve data and no other gateway's records. A reviewed extract to hand to that student.`
          : "The session report: timeline, market quality per symbol, every gateway's page, and the notable episodes by their rules."}{" "}
        {sim ? "The true value is shown only for a finished session." : "The true value needs simulator context: there is no simulator context for this snapshot."}
      </p>
      <JobArchive jobId={jobId} />
    </section>
  );
}
