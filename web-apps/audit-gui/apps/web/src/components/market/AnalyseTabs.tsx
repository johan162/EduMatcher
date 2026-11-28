/**
 * Market's Analyse tabs under the canvas (design §9.4.1), over the same
 * symbol and window:
 *
 * - Quality: time-weighted quoted spread, depth and two-sided presence,
 *   effective and realized spread and price impact per horizon, per phase,
 *   with covered and excluded time (`/market/{symbol}/quality`);
 * - Participants: each gateway's bought and sold shares as maker, taker or
 *   in an auction, and its share of the symbol's two sides (`/flows`);
 * - Levels: per price level, the orders that rested there, how long, and
 *   how they ended (from the canvas's lifelines);
 * - Patterns: R2, said so;
 * - Events & checks: the symbol's findings, the window's gaps and halts,
 *   and its episodes and raw records.
 *
 * The tab is the URL's `analyse` parameter.
 */
import { Link } from "react-router-dom";
import { useFindingsPage, useFlows, useQuality } from "@/api/queries";
import type { HeatmapT, LifelinesT, QualityT } from "@/api/schemas";
import { maskText } from "@/components/market/chartOption";
import { QueryState } from "@/components/shared/QueryState";
import { Tabs, type TabDef } from "@/components/shared/Tabs";
import { count, percent, seconds, tickMoney } from "@/lib/format";
import { END_MARKS } from "@/lib/marks";
import { priceText } from "@/lib/ns";

type Key = "quality" | "participants" | "levels" | "patterns" | "checks";

const TABS: TabDef<Key>[] = [
  { key: "quality", name: "Quality" },
  { key: "participants", name: "Participants" },
  { key: "levels", name: "Levels" },
  { key: "patterns", name: "Patterns" },
  { key: "checks", name: "Events & checks" },
];

interface AnalyseProps {
  snapshotId: string;
  symbol: string;
  from: string | null;
  to: string | null;
  tab: string | null;
  onTab: (tab: string) => void;
  heatmap: HeatmapT | undefined;
  lifelines: LifelinesT | undefined;
}

export function AnalyseTabs({ snapshotId, symbol, from, to, tab, onTab, heatmap, lifelines }: AnalyseProps) {
  const active = (TABS.find((t) => t.key === tab)?.key ?? "quality") as Key;
  return (
    <section aria-label="Analyse" className="space-y-1 text-xs">
      <h2 className="text-sm font-semibold">Analyse {symbol} in this window</h2>
      <Tabs label="Analyse" tabs={TABS} active={active} onSelect={onTab}>
        {active === "quality" && <QualityTab snapshotId={snapshotId} symbol={symbol} from={from} to={to} />}
        {active === "participants" && <ParticipantsTab snapshotId={snapshotId} symbol={symbol} from={from} to={to} />}
        {active === "levels" && <LevelsTab lifelines={lifelines} />}
        {active === "patterns" && (
          <p className="text-fg-dim">
            Patterns are R2: the rule-by-rule candidate timeline and baseline comparisons come with the behavioural
            detectors. No single "manipulation probability" is shown for a symbol.
          </p>
        )}
        {active === "checks" && <ChecksTab snapshotId={snapshotId} symbol={symbol} from={from} to={to} heatmap={heatmap} />}
      </Tabs>
    </section>
  );
}

// ── Quality ─────────────────────────────────────────────────────────────────

function QualityTab({ snapshotId, symbol, from, to }: { snapshotId: string; symbol: string; from: string | null; to: string | null }) {  // prettier-ignore
  const quality = useQuality(snapshotId, symbol, from, to);
  return <QueryState query={quality}>{(q) => <QualityBody q={q} />}</QueryState>;
}

function avg(a: { ticks: number; money: string | null } | null, decimals: number | null): string {
  return a === null ? "—" : (a.money ?? tickMoney(a.ticks, decimals));
}

function QualityBody({ q }: { q: QualityT }) {
  const c = q.coverage;
  const window = Number(BigInt(c.window_ns));
  const share = (ns: string) => (window ? percent(Number(BigInt(ns)) / window) : "—");
  const m = q.metrics;
  const excluded: [string, string][] = [
    ["Gap", c.excluded.gap_ns],
    ["Halt", c.excluded.halt_ns],
    ["Unobserved", c.excluded.unobserved_ns],
    ["Other phase", c.excluded.other_phase_ns],
    ["One-sided", c.excluded.one_sided_ns],
  ];
  const d = q.tick_decimals;
  return (
    <div className="space-y-3">
      <div className="flex flex-wrap gap-4">
        <p title={m["quoted_spread"]?.definition}>
          Quoted spread: <span className="font-mono">{q.quoted_spread.money ?? tickMoney(q.quoted_spread.ticks, d)}</span>
          {q.quoted_spread.reason && <span className="text-fg-dim"> ({q.quoted_spread.reason})</span>}
        </p>
        <p title={m["depth"]?.definition}>
          Depth within {q.depth.within_ticks} ticks: bid <span className="font-mono">{q.depth.bid?.toFixed(1) ?? "—"}</span>, ask{" "}
          <span className="font-mono">{q.depth.ask?.toFixed(1) ?? "—"}</span> shares
        </p>
        <p title={m["presence"]?.definition}>
          Two-sided presence: <span className="font-mono">{percent(q.presence.two_sided_share)}</span>
        </p>
        <p title={m["effective_spread"]?.definition}>
          Effective spread: <span className="font-mono">{avg(q.effective_spread.share_weighted, d)}</span> share-weighted,{" "}
          <span className="font-mono">{avg(q.effective_spread.trade_weighted, d)}</span> trade-weighted (n {q.effective_spread.n})
        </p>
      </div>
      <p className="text-fg-dim">
        Spread, depth and presence are time-weighted over eligible time (continuous trading, two-sided, outside gaps and
        halts), never averaged per event. Of {count(q.trades.total)} trades, {count(q.trades.benchmarked)} are
        benchmarked; {count(q.trades.auction_prints)} auction prints, {count(q.trades.outside_continuous)} outside
        continuous trading and {count(q.trades.no_mid_before)} without an eligible mid before are excluded.
      </p>
      <table aria-label="Covered and excluded time" className="text-left">
        <thead className="text-fg-dim">
          <tr>
            <th className="pr-3 font-normal">Time</th>
            <th className="pr-3 font-normal">Duration</th>
            <th className="font-normal">Of the window</th>
          </tr>
        </thead>
        <tbody className="font-mono">
          <tr className="border-t border-line">
            <th scope="row" className="pr-3 text-left font-normal">Eligible</th>
            <td className="pr-3">{seconds(c.eligible_ns)}</td>
            <td>{share(c.eligible_ns)}</td>
          </tr>
          {excluded.map(([name, ns]) => (
            <tr key={name} className="border-t border-line">
              <th scope="row" className="pr-3 text-left font-normal">{name}</th>
              <td className="pr-3">{seconds(ns)}</td>
              <td>{share(ns)}</td>
            </tr>
          ))}
        </tbody>
      </table>
      <table aria-label="Per phase" className="text-left">
        <thead className="text-fg-dim">
          <tr>
            <th className="pr-3 font-normal">Phase</th>
            <th className="pr-3 font-normal">Observed</th>
            <th className="pr-3 font-normal">Two-sided</th>
            <th className="font-normal">Quoted spread</th>
          </tr>
        </thead>
        <tbody className="font-mono">
          {q.phases.map((p) => (
            <tr key={p.phase} className="border-t border-line">
              <td className="pr-3">{p.phase}</td>
              <td className="pr-3">{seconds(p.observed_ns)}</td>
              <td className="pr-3">{seconds(p.two_sided_ns)}</td>
              <td>{avg(p.quoted_spread, d)}</td>
            </tr>
          ))}
        </tbody>
      </table>
      <table aria-label="Benchmarks per horizon" className="text-left">
        <thead className="text-fg-dim">
          <tr>
            <th className="pr-3 font-normal">Horizon</th>
            <th className="pr-3 font-normal">n</th>
            <th className="pr-3 font-normal" title={m["price_impact"]?.definition}>
              Price impact (share / trade-weighted)
            </th>
            <th className="pr-3 font-normal" title={m["realized_spread"]?.definition}>
              Realized spread (share / trade-weighted)
            </th>
            <th className="font-normal">Excluded: no mid after, past the evidence</th>
          </tr>
        </thead>
        <tbody className="font-mono">
          {q.horizons.map((h) => (
            <tr key={h.horizon} className="border-t border-line">
              <td className="pr-3">{h.horizon}</td>
              <td className="pr-3">{h.n}</td>
              <td className="pr-3">
                {avg(h.price_impact.share_weighted, d)} / {avg(h.price_impact.trade_weighted, d)}
              </td>
              <td className="pr-3">
                {avg(h.realized_spread.share_weighted, d)} / {avg(h.realized_spread.trade_weighted, d)}
              </td>
              <td>
                {h.excluded.no_mid_after}, {h.excluded.not_covered}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

// ── Participants ────────────────────────────────────────────────────────────

function ParticipantsTab({ snapshotId, symbol, from, to }: { snapshotId: string; symbol: string; from: string | null; to: string | null }) {  // prettier-ignore
  const flows = useFlows(snapshotId, symbol, from, to);
  return (
    <QueryState query={flows} isEmpty={(f) => f.gateways.length === 0} emptyTitle={`No execution of ${symbol} in this window`}>
      {(f) => (
        <div className="space-y-1">
          <table aria-label={`Contributions, ${symbol}`} className="w-full text-left">
            <thead className="text-fg-dim">
              <tr>
                <th className="font-normal">Gateway</th>
                <th className="font-normal">Bought</th>
                <th className="font-normal">Sold</th>
                <th className="font-normal">As maker</th>
                <th className="font-normal">As taker</th>
                <th className="font-normal">In auctions</th>
                <th className="font-normal" title={f.metrics["roles"]?.definition}>
                  Share of the two sides
                </th>
              </tr>
            </thead>
            <tbody className="font-mono">
              {[...f.gateways]
                .sort((a, b) => b.volume_share - a.volume_share || a.gateway.localeCompare(b.gateway))
                .map((g) => (
                  <tr key={g.gateway} className="border-t border-line">
                    <th scope="row" className="text-left font-normal">
                      <Link to={`/participants/${encodeURIComponent(g.gateway)}?symbol=${encodeURIComponent(symbol)}`} className="underline">
                        {g.gateway}
                      </Link>
                    </th>
                    <td>{count(g.bought)}</td>
                    <td>{count(g.sold)}</td>
                    <td>{count(g.maker)}</td>
                    <td>{count(g.taker)}</td>
                    <td>{count(g.auction)}</td>
                    <td>{percent(g.volume_share)}</td>
                  </tr>
                ))}
            </tbody>
          </table>
          <p className="text-fg-dim">
            Shares of {symbol} in this window. Maker: its resting order was hit; taker: it was the aggressor; auction: an
            uncross has no aggressor. Each gateway's bought and sold shares are each split among the three.
          </p>
        </div>
      )}
    </QueryState>
  );
}

// ── Levels ──────────────────────────────────────────────────────────────────

interface Level {
  side: string | null;
  price: number;
  orders: Set<string>;
  /** Time each order rested at the level, ns. */
  rest: Map<string, number>;
  ends: Record<string, number>;
}

/** Per (side, price) of the book segments: who rested there, how long, and how they ended there. */
export function levels(body: LifelinesT): Level[] {
  const out = new Map<string, Level>();
  for (const life of body.lifelines) {
    const id = `${life.run}|${life.order_id}`;
    const book = life.segments.filter((s) => s.state === "book" && s.price_ticks !== null);
    for (const s of book) {
      const key = `${life.side}|${s.price_ticks}`;
      const level = out.get(key) ?? { side: life.side, price: s.price_ticks!, orders: new Set(), rest: new Map(), ends: {} };
      level.orders.add(id);
      level.rest.set(id, (level.rest.get(id) ?? 0) + Number(BigInt(s.end_ns) - BigInt(s.start_ns)));
      out.set(key, level);
    }
    const last = book.at(-1);
    if (last) {
      const level = out.get(`${life.side}|${last.price_ticks}`)!;
      level.ends[life.end] = (level.ends[life.end] ?? 0) + 1;
    }
  }
  return [...out.values()].sort((a, b) => (a.side ?? "").localeCompare(b.side ?? "") || b.price - a.price);
}

function median(values: number[]): number | null {
  if (!values.length) return null;
  const s = [...values].sort((a, b) => a - b);
  const mid = s.length >> 1;
  return s.length % 2 ? s[mid]! : (s[mid - 1]! + s[mid]!) / 2;
}

const LEVEL_ENDS = ["filled", "cancel.owner", "cancel.system", "expired", "open", "censored"] as const;

function LevelsTab({ lifelines }: { lifelines: LifelinesT | undefined }) {
  if (!lifelines) return <p className="text-fg-dim">Reading the window's lifelines…</p>;
  const d = lifelines.tick_decimals;
  return (
    <div className="space-y-1">
      {lifelines.aggregated ? (
        <p className="text-halt">
          Over the lifeline cap the server sums orders per level (the list above); brush a shorter interval for each
          order's time at its levels.
        </p>
      ) : (
        <table aria-label="Price levels" className="w-full text-left">
          <thead className="text-fg-dim">
            <tr>
              <th className="font-normal">Side</th>
              <th className="font-normal">Price</th>
              <th className="font-normal">Orders</th>
              {LEVEL_ENDS.map((e) => (
                <th key={e} className="font-normal">
                  {END_MARKS[e].glyph} {END_MARKS[e].text}
                </th>
              ))}
              <th className="font-normal">Median time at level</th>
            </tr>
          </thead>
          <tbody className="font-mono">
            {levels(lifelines).map((l) => {
              const rest = median([...l.rest.values()]);
              return (
                <tr key={`${l.side}|${l.price}`} className="border-t border-line">
                  <td>{l.side ?? "?"}</td>
                  <td>{priceText(l.price, d)}</td>
                  <td>{l.orders.size}</td>
                  {LEVEL_ENDS.map((e) => (
                    <td key={e}>{l.ends[e] ?? 0}</td>
                  ))}
                  <td>{rest === null ? "—" : `${(rest / 1e9).toFixed(3)} s`}</td>
                </tr>
              );
            })}
          </tbody>
        </table>
      )}
      <p className="text-fg-dim">
        Orders of the lifeline filter above, at each level they rested on the book (an amendment moves an order to
        another level); an order's end is counted at its last level. Lifelines show displayed quantity; an iceberg's
        reserve is in its story. Queue entry points need a queue re-run, which is not in this release.
      </p>
    </div>
  );
}

// ── Events & checks ─────────────────────────────────────────────────────────

interface ChecksProps {
  snapshotId: string;
  symbol: string;
  from: string | null;
  to: string | null;
  heatmap: HeatmapT | undefined;
}

function ChecksTab({ snapshotId, symbol, from, to, heatmap }: ChecksProps) {
  const q = `symbol:${symbol}`;
  const findings = useFindingsPage(snapshotId, null, q, null);
  const scope = new URLSearchParams({ q });
  if (from) scope.set("from", from);
  if (to) scope.set("to", to);
  return (
    <div className="space-y-2">
      <div>
        <h3 className="text-fg-dim">Findings on {symbol}'s episodes</h3>
        <QueryState query={findings} isEmpty={(p) => p.findings.length === 0} emptyTitle={`No finding on ${symbol}`}>
          {(page) => (
            <ul>
              {page.findings.map((f, i) => (
                <li key={`${f.code}-${f.pos ?? i}`} className="flex flex-wrap gap-x-2 border-t border-line py-0.5">
                  <span className="font-mono">{f.code}</span>
                  <span className="text-fg-dim">{f.lane}</span>
                  <span className="min-w-0 flex-1 truncate text-fg-dim">{f.detail}</span>
                  {f.pos !== null && f.pos !== undefined && (
                    <Link to={`/findings?${new URLSearchParams({ q, finding: String(f.pos) })}`} className="underline">
                      Open card
                    </Link>
                  )}
                </li>
              ))}
            </ul>
          )}
        </QueryState>
      </div>
      <div>
        <h3 className="text-fg-dim">Gaps, halts and circuit breakers in this window</h3>
        {heatmap && heatmap.masks.length > 0 ? (
          <ul>
            {heatmap.masks.map((m, i) => (
              <li key={i}>▨ {maskText(m)}</li>
            ))}
          </ul>
        ) : (
          <p className="text-fg-faint">None.</p>
        )}
      </div>
      <ul className="space-y-0.5">
        <li>
          <Link to={`/explorer?${scope}`} className="underline">
            Episodes of {symbol} in this window
          </Link>
        </li>
        <li>
          <Link to={`/explorer?${scope}&tab=raw`} className="underline">
            Raw records of {symbol}
          </Link>
        </li>
        <li>
          <Link to="/integrity" className="underline">
            Integrity limitations
          </Link>
        </li>
      </ul>
    </div>
  );
}
