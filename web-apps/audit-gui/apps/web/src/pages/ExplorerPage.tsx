/**
 * Explorer (design §9.3): episodes first, raw records one toggle away with
 * the same scope, and a Pivot whose every cell drills to its rows. The
 * filter (`q`), the window (`from`, `to`), the tab, the open episode and the
 * Pivot's choice are in the address bar.
 *
 * Censoring is context, not a finding: an episode a window cuts says so and
 * keeps its recorded outcome (§11.2 scenario 3). What the replay could not
 * name is highlighted, never dropped.
 */
import { useCallback } from "react";
import { useSearchParams } from "react-router-dom";
import { useAnalysis, useEpisodes, useRawEvents, type AnalyzeBody } from "@/api/queries";
import type { AnalysisT } from "@/api/schemas";
import { Censoring, EPISODE_TABS, EpisodeDrawer, Unknown, type EpisodeTab } from "@/components/explorer/EpisodeDrawer";
import { FilterBar } from "@/components/market/FilterBar";
import { EmptyState } from "@/components/shared/EmptyState";
import { ErrorPanel, QueryState } from "@/components/shared/QueryState";
import { clockText, nsToMs } from "@/lib/ns";
import { receiptTime } from "@/lib/time";
import { filterRefusal } from "@/api/errors";
import { useSnapshotStore } from "@/store/useSnapshotStore";

type Tab = "episodes" | "raw" | "pivot";
const TABS: { id: Tab; label: string }[] = [
  { id: "episodes", label: "Episodes" },
  { id: "raw", label: "Raw" },
  { id: "pivot", label: "Pivot" },
];
/** The enumerated measures and dimensions of `/analyze` (metrics.py). */
const MEASURES = [
  { id: "owner_cancel_rate", label: "Owner-cancel rate" },
  { id: "orders", label: "Orders" },
  { id: "median_lifetime", label: "Median lifetime" },
];
const DIMENSIONS = [
  { id: "gateway", label: "Gateway" },
  { id: "symbol", label: "Symbol" },
  { id: "phase", label: "Phase at admission" },
  { id: "type", label: "Order type" },
  { id: "side", label: "Side" },
  { id: "end", label: "End" },
  { id: "run", label: "Engine run" },
];
const EPISODES = {
  label: "Filter episodes",
  one: "episode matches",
  many: "episodes match",
  example: "kind:order gateway:TRADER02 end:cancel.owner phase:continuous",
};

export function ExplorerPage() {
  const snapshotId = useSnapshotStore((s) => s.snapshotId);
  if (!snapshotId) {
    return (
      <div className="space-y-3">
        <h1 className="text-lg font-semibold">Explorer</h1>
        <EmptyState title="No snapshot pinned" hint="Choose an evidence collection in the top bar first." />
      </div>
    );
  }
  return <Explorer snapshotId={snapshotId} />;
}

function Explorer({ snapshotId }: { snapshotId: string }) {
  const [params, setParams] = useSearchParams();
  const get = (k: string) => params.get(k);
  const tab: Tab = (["episodes", "raw", "pivot"] as const).find((t) => t === get("tab")) ?? "episodes";
  const q = get("q");
  const from = get("from") && /^\d+$/.test(get("from")!) ? get("from") : null;
  const to = get("to") && /^\d+$/.test(get("to")!) ? get("to") : null;
  const raw = get("episode");
  const episode = raw && /^\d+$/.test(raw) ? Number(raw) : null;
  const dtab = (EPISODE_TABS as string[]).includes(get("dtab") ?? "") ? (get("dtab") as EpisodeTab) : "story";

  const update = useCallback(
    (changes: Record<string, string | null>) =>
      setParams((prev) => {
        const next = new URLSearchParams(prev);
        for (const [k, v] of Object.entries(changes)) {
          if (v === null) next.delete(k);
          else next.set(k, v);
        }
        return next;
      }),
    [setParams],
  );

  const episodes = useEpisodes(snapshotId, q, from, to);
  const first = episodes.data?.pages[0];

  return (
    <div className="flex h-full min-h-0 gap-3">
      <section aria-label="Explorer" className="flex min-w-0 flex-1 flex-col gap-2 overflow-auto text-sm">
        <h1 className="text-lg font-semibold">Explorer</h1>
        <FilterBar
          q={q}
          parsed={first?.filter ?? null}
          reproduce={first?.reproduce ?? null}
          total={first?.total.value ?? null}
          error={episodes.error}
          onFilter={(next) => update({ q: next })}
          what={EPISODES}
        />
        {(from || to) && (
          <p className="text-xs text-fg-dim">
            Window {from ? clockText(nsToMs(from)) : "start"} – {to ? clockText(nsToMs(to)) : "end"} UTC (receipt clock){" "}
            <button type="button" onClick={() => update({ from: null, to: null })} className="rounded bg-raised px-2 py-0.5 text-fg hover:bg-elevated">
              Whole session
            </button>
          </p>
        )}
        <div role="tablist" aria-label="Explorer view" className="flex gap-1 border-b border-line">
          {TABS.map((t) => (
            <button
              key={t.id}
              type="button"
              role="tab"
              aria-selected={tab === t.id}
              onClick={() => update({ tab: t.id === "episodes" ? null : t.id })}
              className={`px-2 py-1.5 text-xs ${tab === t.id ? "border-b-2 border-accent text-fg" : "text-fg-dim hover:text-fg"}`}
            >
              {t.label}
            </button>
          ))}
        </div>
        {filterRefusal(episodes.error) ? null : episodes.isError ? (
          <ErrorPanel error={episodes.error} onRetry={() => void episodes.refetch()} />
        ) : tab === "episodes" ? (
          <EpisodeTable query={episodes} onOpen={(id) => update({ episode: String(id), dtab: null })} />
        ) : tab === "raw" ? (
          <RawTable snapshotId={snapshotId} scope={first?.raw ?? null} />
        ) : (
          <Pivot
            snapshotId={snapshotId}
            body={{
              measure: MEASURES.some((m) => m.id === get("measure")) ? get("measure")! : "owner_cancel_rate",
              dimensions: (get("dims") ?? "gateway,phase").split(",").filter((d) => DIMENSIONS.some((x) => x.id === d)).slice(0, 2),
              q,
              from_ns: from,
              to_ns: to,
            }}
            onChoose={(changes) => update(changes)}
            onDrill={(drillQ) => update({ tab: null, q: drillQ })}
          />
        )}
      </section>
      {episode !== null && (
        <EpisodeDrawer
          key={episode}
          snapshotId={snapshotId}
          episodeId={episode}
          tab={dtab}
          onTab={(t) => update({ dtab: t })}
          onOpen={(id) => update({ episode: String(id), dtab: "causality" })}
          onClose={() => update({ episode: null, dtab: null })}
        />
      )}
    </div>
  );
}

function EpisodeTable({ query, onOpen }: { query: ReturnType<typeof useEpisodes>; onOpen: (id: number) => void }) {
  const rows = query.data?.pages.flatMap((p) => p.episodes) ?? [];
  return (
    <QueryState query={query} isEmpty={() => rows.length === 0} emptyTitle="No episode matches">
      {() => (
        <>
          <table aria-label="Episodes" className="w-full border-collapse text-left text-xs">
            <thead className="text-fg-dim">
              <tr>
                <th className="pr-2 font-normal">Opened (UTC)</th>
                <th className="pr-2 font-normal">Kind</th>
                <th className="pr-2 font-normal">Gateway</th>
                <th className="pr-2 font-normal">Symbol</th>
                <th className="pr-2 font-normal">Outcome</th>
                <th className="pr-2 font-normal">Summary</th>
                <th className="font-normal">Findings</th>
              </tr>
            </thead>
            <tbody>
              {rows.map((e) => (
                <tr key={e.id} className="border-t border-line align-top">
                  <td className="pr-2 font-mono">
                    <button type="button" onClick={() => onOpen(e.id)} className="underline decoration-dotted">
                      {receiptTime(e.opened).slice(11)}
                    </button>
                  </td>
                  <td className="pr-2">{e.kind}</td>
                  <td className="pr-2 font-mono">{e.actor ?? "—"}</td>
                  <td className="pr-2 font-mono">{e.symbol ?? "—"}</td>
                  <td className="pr-2">{e.outcome}</td>
                  <td className="pr-2">
                    {e.summary}
                    <Censoring e={e} />
                    <Unknown codes={e.unknown} />
                  </td>
                  <td>{e.findings ? `${e.findings} (worst ${e.worst})` : "none"}</td>
                </tr>
              ))}
            </tbody>
          </table>
          {query.hasNextPage && (
            <button type="button" onClick={() => void query.fetchNextPage()} className="self-start rounded bg-raised px-2 py-0.5 text-xs hover:bg-elevated">
              Load more
            </button>
          )}
        </>
      )}
    </QueryState>
  );
}

function RawTable({ snapshotId, scope }: { snapshotId: string; scope: { q: string; dropped: string[] } | null }) {
  const raw = useRawEvents(snapshotId, scope?.q ?? null);
  const rows = raw.data?.pages.flatMap((p) => p.events) ?? [];
  return (
    <>
      {scope && (
        <p data-testid="raw-scope" className="text-xs text-fg-dim">
          The same scope over raw records: <span className="font-mono">{scope.q || "everything"}</span>
          {scope.dropped.length > 0 && (
            <>
              {" "}
              · not on raw records: <span className="font-mono">{scope.dropped.join(" ")}</span>
            </>
          )}
        </p>
      )}
      <QueryState query={raw} isEmpty={() => rows.length === 0} emptyTitle="No record in this scope">
        {() => (
          <>
            <table aria-label="Raw records" className="w-full border-collapse text-left text-xs">
              <thead className="text-fg-dim">
                <tr>
                  <th className="pr-2 font-normal">Receipt (UTC)</th>
                  <th className="pr-2 font-normal">Topic</th>
                  <th className="pr-2 font-normal">Actor</th>
                  <th className="font-normal">Source</th>
                </tr>
              </thead>
              <tbody>
                {rows.map((r) => (
                  <tr key={r.key} className="border-t border-line align-top">
                    <td className="pr-2 font-mono">{receiptTime(r.receipt_ts).slice(11)}</td>
                    <td className="pr-2 font-mono">
                      {r.topic}
                      <Unknown codes={r.flags} />
                    </td>
                    <td className="pr-2 font-mono">{r.actor ?? "—"}</td>
                    <td className="font-mono">{`${r.source.file ?? "?"}:${r.source.line}`}</td>
                  </tr>
                ))}
              </tbody>
            </table>
            {raw.hasNextPage && (
              <button type="button" onClick={() => void raw.fetchNextPage()} className="self-start rounded bg-raised px-2 py-0.5 text-xs hover:bg-elevated">
                Load more
              </button>
            )}
          </>
        )}
      </QueryState>
    </>
  );
}

function cellText(a: AnalysisT, c: AnalysisT["cells"][number]): string {
  if (c.value === null) return "—";
  if (a.measure.unit === "share") return `${(c.value * 100).toFixed(1)}% (${c.numerator}/${c.denominator})`;
  if (a.measure.unit === "ns") return `${(c.value / 1e6).toFixed(1)} ms (n ${c.n})`;
  return String(c.value);
}

interface PivotProps {
  snapshotId: string;
  body: AnalyzeBody;
  onChoose: (changes: Record<string, string | null>) => void;
  onDrill: (q: string) => void;
}

function Pivot({ snapshotId, body, onChoose, onDrill }: PivotProps) {
  const analysis = useAnalysis(snapshotId, body);
  const [rowDim, colDim] = body.dimensions;
  const choose = (i: number, v: string) => {
    const dims = [...body.dimensions];
    if (v) dims[i] = v;
    else dims.splice(i, 1);
    onChoose({ dims: dims.filter((d, k) => d && dims.indexOf(d) === k).join(",") || null });
  };
  return (
    <div className="space-y-2 text-xs">
      <div className="flex flex-wrap items-center gap-3">
        <label className="flex items-center gap-1">
          Measure
          <select value={body.measure} onChange={(e) => onChoose({ measure: e.target.value })} className="rounded border border-line bg-raised px-1">
            {MEASURES.map((m) => (
              <option key={m.id} value={m.id}>
                {m.label}
              </option>
            ))}
          </select>
        </label>
        {[0, 1].map((i) => (
          <label key={i} className="flex items-center gap-1">
            {i === 0 ? "Rows" : "Columns"}
            <select value={body.dimensions[i] ?? ""} onChange={(e) => choose(i, e.target.value)} className="rounded border border-line bg-raised px-1">
              <option value="">none</option>
              {DIMENSIONS.map((d) => (
                <option key={d.id} value={d.id}>
                  {d.label}
                </option>
              ))}
            </select>
          </label>
        ))}
      </div>
      <QueryState query={analysis}>
        {(a) => {
          const rowsKeys = [...new Set(a.cells.map((c) => (rowDim ? String(c.keys[rowDim]) : "")))];
          const colKeys = [...new Set(a.cells.map((c) => (colDim ? String(c.keys[colDim]) : "")))];
          const at = (r: string, k: string) =>
            a.cells.find((c) => (rowDim ? String(c.keys[rowDim]) === r : true) && (colDim ? String(c.keys[colDim]) === k : true));
          return (
            <>
              <p data-testid="pivot-definition" className="text-fg-dim">
                {a.measure.label}: {a.measure.definition}. Over: {a.measure.population} ({a.total.value} in all).
              </p>
              <table aria-label="Pivot" className="border-collapse text-left">
                <thead className="text-fg-dim">
                  <tr>
                    <th className="pr-3 font-normal">{rowDim ?? ""}</th>
                    {colKeys.map((k) => (
                      <th key={k} className="pr-3 font-mono font-normal">
                        {colDim ? k : a.measure.label}
                      </th>
                    ))}
                  </tr>
                </thead>
                <tbody>
                  {rowsKeys.map((r) => (
                    <tr key={r} className="border-t border-line">
                      <th scope="row" className="pr-3 text-left font-mono font-normal">
                        {r}
                      </th>
                      {colKeys.map((k) => {
                        const c = at(r, k);
                        return (
                          <td key={k} className="pr-3">
                            {!c ? (
                              "—"
                            ) : c.drill ? (
                              <button type="button" aria-label={`Show the ${c.n} rows`} title={c.drill.q} onClick={() => onDrill(c.drill!.q)} className="underline decoration-dotted">
                                {cellText(a, c)}
                              </button>
                            ) : (
                              cellText(a, c)
                            )}
                          </td>
                        );
                      })}
                    </tr>
                  ))}
                </tbody>
              </table>
            </>
          );
        }}
      </QueryState>
    </div>
  );
}

