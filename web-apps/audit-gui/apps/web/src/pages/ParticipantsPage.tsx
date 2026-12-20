/**
 * Participants (design §9.5, §9.1 compare): how did this gateway behave?
 *
 * - `/participants`: every gateway, ranked by a chosen metric, each with
 *   its denominator.
 * - `/participants/:gateway?tab=&symbol=`: the deep-linkable profile with
 *   local tabs (activity, symbols, execution, counterparties, inventory &
 *   outcomes, findings & stories), a pin, and the link to clearing.
 * - `/participants?compare=A,B`: compare mode. Coverage differences come
 *   first (symbols one gateway has and the other has not are named, not
 *   compared), then the metrics side by side, the funnels on one scale and
 *   the inventory paths on shared axes, for a common symbol only.
 *
 * Descriptive metrics only: no strategy label is inferred.
 */
import { useMemo } from "react";
import { Link, useParams, useSearchParams } from "react-router-dom";
import { useFlows, useParticipant, useParticipants, useSnapshot } from "@/api/queries";
import type { MetricT, ParticipantDetailT, ParticipantT, ParticipantsT } from "@/api/schemas";
import { CompareGatewaysLink, PinButton } from "@/components/basket/Basket";
import { FlowIllustrations } from "@/components/illustrations/FlowIllustrations";
import { FlowMatrix, PairTable } from "@/components/participants/Counterparties";
import { Funnel } from "@/components/participants/Funnel";
import { InventoryPath } from "@/components/participants/InventoryPath";
import { EmptyState } from "@/components/shared/EmptyState";
import { MetricCard } from "@/components/shared/MetricCard";
import { QueryState } from "@/components/shared/QueryState";
import { Tabs, type TabDef } from "@/components/shared/Tabs";
import { clearingTradesLink } from "@/lib/clearing";
import { count, percent, seconds, tickMoney } from "@/lib/format";
import { useSnapshotStore } from "@/store/useSnapshotStore";

export function ParticipantsPage() {
  const snapshotId = useSnapshotStore((s) => s.snapshotId);
  const gateway = useParams()["gateway"];
  const [params] = useSearchParams();
  const compare = (params.get("compare") ?? "").split(",").filter(Boolean);
  if (!snapshotId) {
    return (
      <div className="space-y-3">
        <h1 className="text-lg font-semibold">Participants</h1>
        <EmptyState title="No snapshot pinned" hint="Choose an evidence collection in the top bar first." />
      </div>
    );
  }
  if (gateway) return <Profile snapshotId={snapshotId} gateway={gateway} />;
  if (compare.length >= 2) return <Compare snapshotId={snapshotId} gateways={compare.slice(0, 4)} />;
  return <List snapshotId={snapshotId} />;
}

// ── The list ────────────────────────────────────────────────────────────────

type RankKey = "executions" | "orders_admitted" | "quote_legs" | "owner_cancels" | "cancelled_order_rate" | "message_to_trade" | "lifetime";  // prettier-ignore

const RANKS: { key: RankKey; value: (p: ParticipantT) => number | null }[] = [
  { key: "executions", value: (p) => p.executions },
  { key: "orders_admitted", value: (p) => p.orders_admitted },
  { key: "quote_legs", value: (p) => p.quote_legs },
  { key: "owner_cancels", value: (p) => p.owner_cancels },
  { key: "cancelled_order_rate", value: (p) => p.cancelled_order_rate.value },
  { key: "message_to_trade", value: (p) => p.message_to_trade.value },
  { key: "lifetime", value: (p) => (p.lifetime.median_ns === null ? null : Number(BigInt(p.lifetime.median_ns))) },
];

function List({ snapshotId }: { snapshotId: string }) {
  const participants = useParticipants(snapshotId);
  const [params, setParams] = useSearchParams();
  const rank = (RANKS.find((r) => r.key === params.get("rank")) ?? RANKS[0])!;
  return (
    <div className="space-y-3">
      <h1 className="text-lg font-semibold">Participants</h1>
      <QueryState query={participants} isEmpty={(d) => d.participants.length === 0} emptyTitle="No gateway in this snapshot">
        {(d) => {
          const rows = [...d.participants].sort((a, b) => {
            const x = rank.value(a);
            const y = rank.value(b);
            if (x === null || y === null) return x === y ? a.gateway.localeCompare(b.gateway) : x === null ? 1 : -1;
            return y - x || a.gateway.localeCompare(b.gateway);
          });
          const m = d.metrics;
          return (
            <>
              <div className="flex flex-wrap items-center gap-3 text-xs">
                <label htmlFor="rank" className="text-fg-dim">
                  Rank by
                </label>
                <select
                    id="rank"
                    value={rank.key}
                    onChange={(e) => setParams({ rank: e.target.value }, { replace: true })}
                    className="rounded border border-line bg-raised px-1.5 py-0.5 text-fg"
                  >
                    {RANKS.map((r) => (
                      <option key={r.key} value={r.key}>
                        {m[r.key]?.label ?? r.key}
                      </option>
                    ))}
                  </select>
                <span className="text-fg-dim">{m[rank.key]?.definition}</span>
                <CompareGatewaysLink />
              </div>
              <ParticipantTable rows={rows} metrics={m} />
            </>
          );
        }}
      </QueryState>
    </div>
  );
}

function ParticipantTable({ rows, metrics }: { rows: ParticipantT[]; metrics: Record<string, MetricT> }) {
  const head = (id: string, text?: string) => (
    <th className="font-normal" title={metrics[id]?.definition}>
      {text ?? metrics[id]?.label ?? id}
    </th>
  );
  return (
    <table aria-label="Participants" className="w-full text-left text-xs">
      <thead className="text-fg-dim">
        <tr>
          <th className="font-normal">Gateway</th>
          {head("executions")}
          {head("orders_admitted")}
          {head("quote_legs")}
          {head("owner_cancels")}
          {head("cancelled_order_rate")}
          {head("message_to_trade")}
          {head("lifetime", "Median lifetime")}
          <th className="font-normal">Rejected</th>
          <th className="font-normal">Symbols</th>
        </tr>
      </thead>
      <tbody>
        {rows.map((p) => (
          <tr key={p.gateway} className="border-t border-line font-mono">
            <td>
              <Link to={`/participants/${encodeURIComponent(p.gateway)}`} className="underline">
                {p.gateway}
              </Link>
            </td>
            <td>{count(p.executions)}</td>
            <td>{count(p.orders_admitted)}</td>
            <td>{count(p.quote_legs)}</td>
            <td>{count(p.owner_cancels)}</td>
            <td title={`${p.cancelled_order_rate.numerator} of ${p.cancelled_order_rate.denominator}`}>
              {percent(p.cancelled_order_rate.value)} ({p.cancelled_order_rate.numerator}/{p.cancelled_order_rate.denominator})
            </td>
            <td title={`${p.message_to_trade.numerator} messages / ${p.message_to_trade.denominator} executions`}>
              {p.message_to_trade.value === null ? "—" : p.message_to_trade.value.toFixed(2)}
            </td>
            <td>
              {seconds(p.lifetime.median_ns)} (n {p.lifetime.n}
              {p.lifetime.censored ? `, ${p.lifetime.censored} open` : ""})
            </td>
            <td>{count(p.outcomes.rejected)}</td>
            <td>{p.symbols.join(", ")}</td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}

// ── The profile ─────────────────────────────────────────────────────────────

type TabKey = "activity" | "symbols" | "execution" | "counterparties" | "inventory" | "findings";

const TABS: TabDef<TabKey>[] = [
  { key: "activity", name: "Activity" },
  { key: "symbols", name: "Symbols" },
  { key: "execution", name: "Execution" },
  { key: "counterparties", name: "Counterparties" },
  { key: "inventory", name: "Inventory & outcomes" },
  { key: "findings", name: "Findings & stories" },
];

function Profile({ snapshotId, gateway }: { snapshotId: string; gateway: string }) {
  const detail = useParticipant(snapshotId, gateway);
  const snapshot = useSnapshot(snapshotId);
  const [params, setParams] = useSearchParams();
  const tab = (TABS.find((t) => t.key === params.get("tab"))?.key ?? "activity") as TabKey;
  const symbols = detail.data?.participant.symbols ?? [];
  const symbol = params.get("symbol") ?? symbols[0] ?? null;
  const set = (changes: Record<string, string>) =>
    setParams((prev) => {
      const next = new URLSearchParams(prev);
      for (const [k, v] of Object.entries(changes)) next.set(k, v);
      return next;
    });
  const days = (snapshot.data?.days ?? []).map((d) => d.day);
  return (
    <div className="space-y-3">
      <div className="flex flex-wrap items-center gap-3">
        <h1 className="font-mono text-lg font-semibold">{gateway}</h1>
        <Link to="/participants" className="text-xs underline">
          All participants
        </Link>
        <PinButton item={{ kind: "gateway", ref: gateway, label: `Gateway ${gateway}`, path: `/participants/${encodeURIComponent(gateway)}` }} />
        {snapshot.data && (
          <a href={clearingTradesLink(gateway, symbol, days)} target="_blank" rel="noreferrer" className="text-xs underline">
            Open in clearing{symbol ? ` (${symbol})` : ""}
          </a>
        )}
        {symbols.length > 0 && (
          <label className="flex items-center gap-1 text-xs text-fg-dim">
            Symbol
            <select
              value={symbol ?? ""}
              onChange={(e) => set({ symbol: e.target.value })}
              className="rounded border border-line bg-raised px-1.5 py-0.5 font-mono text-fg"
            >
              {symbols.map((s) => (
                <option key={s}>{s}</option>
              ))}
            </select>
          </label>
        )}
      </div>
      <p className="text-xs text-fg-dim">
        Descriptive metrics over the whole snapshot. Durable positions and P&L are in clearing; behaviour labels are not
        inferred from these figures.
      </p>
      <QueryState query={detail}>
        {(d) => (
          <Tabs label="Profile" tabs={TABS} active={tab} onSelect={(key) => set({ tab: key })}>
            <h2 className="sr-only">{TABS.find((t) => t.key === tab)?.name}</h2>
            {tab === "activity" && <ActivityTab d={d} />}
            {tab === "symbols" && <SymbolsTab d={d} />}
            {tab === "execution" && <ExecutionTab d={d} />}
            {tab === "counterparties" && symbol && <CounterpartiesTab snapshotId={snapshotId} gateway={gateway} symbol={symbol} decimals={d.symbols.find((s) => s.symbol === symbol)?.tick_decimals ?? null} />}
            {tab === "inventory" && (
              <div className="space-y-4">
                <Funnel outcomes={d.participant.outcomes} />
                {symbol && <InventoryPath snapshotId={snapshotId} symbol={symbol} gateways={[gateway]} />}
              </div>
            )}
            {tab === "findings" && <FindingsTab gateway={gateway} />}
          </Tabs>
        )}
      </QueryState>
    </div>
  );
}

function ActivityTab({ d }: { d: ParticipantDetailT }) {
  const p = d.participant;
  const m = d.metrics;
  const scope = "Scope: whole snapshot.";
  return (
    <div className="flex flex-wrap gap-2">
      <MetricCard metric={m["executions"]} value={count(p.executions)} scope={scope} />
      <MetricCard metric={m["orders_admitted"]} value={count(p.orders_admitted)} sample={`and ${count(p.quote_legs)} quote legs`} scope={scope} />
      <MetricCard
        metric={m["cancelled_order_rate"]}
        value={percent(p.cancelled_order_rate.value)}
        sample={`${p.cancelled_order_rate.numerator} of ${p.cancelled_order_rate.denominator} admitted; ${p.cancelled_order_rate.censored} still open (censored)`}  // prettier-ignore
        scope={scope}
      />
      <MetricCard
        metric={m["message_to_trade"]}
        value={p.message_to_trade.value === null ? "—" : p.message_to_trade.value.toFixed(2)}
        sample={`${p.message_to_trade.numerator} of ${p.message_to_trade.denominator}${p.message_to_trade.reason ? `: ${p.message_to_trade.reason}` : ""}`}  // prettier-ignore
        scope={scope}
      />
      <MetricCard
        metric={m["lifetime"]}
        value={seconds(p.lifetime.median_ns)}
        sample={`n = ${p.lifetime.n} ended orders, ${p.lifetime.censored} censored`}
        scope={scope}
      />
      <MetricCard
        metric={m["system_cancels"]}
        value={count(Object.values(p.system_cancels).reduce((a, b) => a + b, 0))}
        sample={Object.entries(p.system_cancels).map(([r, n]) => `${n} ${r}`).join(", ") || "none"}
        scope={scope}
      />
      <MetricCard metric={m["commands"]} value={count(Object.values(p.commands).reduce((a, b) => a + b, 0))} scope={scope}>
        <ul className="font-mono">
          {Object.entries(p.commands).map(([kind, n]) => (
            <li key={kind}>
              {kind}: {n}
            </li>
          ))}
        </ul>
      </MetricCard>
    </div>
  );
}

function SymbolsTab({ d }: { d: ParticipantDetailT }) {
  return (
    <div className="space-y-1 text-xs">
      <p className="text-fg-dim">Per symbol, in that symbol's shares and price scale; nothing is summed across symbols.</p>
      <table aria-label="Per symbol" className="w-full text-left">
        <thead className="text-fg-dim">
          <tr>
            <th className="font-normal">Symbol</th>
            <th className="font-normal">Orders</th>
            <th className="font-normal">Bought</th>
            <th className="font-normal">Sold</th>
            <th className="font-normal">Bought value</th>
            <th className="font-normal">Sold value</th>
            <th className="font-normal" title={d.metrics["fill_ratio"]?.definition}>
              Fill ratio
            </th>
          </tr>
        </thead>
        <tbody>
          {d.symbols.map((s) => (
            <tr key={s.symbol} className="border-t border-line font-mono">
              <td>
                <Link to={`/market?symbol=${encodeURIComponent(s.symbol)}`} className="underline">
                  {s.symbol}
                </Link>
              </td>
              <td>{count(s.orders)}</td>
              <td>{count(s.bought_qty)}</td>
              <td>{count(s.sold_qty)}</td>
              <td>{s.bought_value.money ?? `${s.bought_value.ticks} ticks`}</td>
              <td>{s.sold_value.money ?? `${s.sold_value.ticks} ticks`}</td>
              <td>
                {percent(s.fill_ratio.value)} ({count(s.fill_ratio.numerator)}/{count(s.fill_ratio.denominator)})
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function ExecutionTab({ d }: { d: ParticipantDetailT }) {
  const fill = d.metrics["fill_ratio"];
  return (
    <div className="space-y-2 text-xs">
      <table aria-label="Execution per symbol" className="w-full text-left">
        <thead className="text-fg-dim">
          <tr>
            <th className="font-normal">Symbol</th>
            <th className="font-normal">Bought VWAP</th>
            <th className="font-normal">Sold VWAP</th>
            <th className="font-normal">Executed / admitted shares</th>
            <th className="font-normal">Fill ratio</th>
          </tr>
        </thead>
        <tbody>
          {d.symbols.map((s) => (
            <tr key={s.symbol} className="border-t border-line font-mono">
              <td>{s.symbol}</td>
              <td>{s.bought_qty ? tickMoney(s.bought_value.ticks / s.bought_qty, s.tick_decimals) : "—"}</td>
              <td>{s.sold_qty ? tickMoney(s.sold_value.ticks / s.sold_qty, s.tick_decimals) : "—"}</td>
              <td>
                {count(s.executed_qty)} / {count(s.admitted_qty)}
              </td>
              <td>{percent(s.fill_ratio.value)}</td>
            </tr>
          ))}
        </tbody>
      </table>
      {fill && (
        <p className="text-fg-dim">
          {fill.definition} Policy: <span className="font-mono">{fill.policy}</span>. VWAP is traded value over traded
          shares, per side.
        </p>
      )}
      <p className="text-fg-dim">
        Benchmark-qualified markouts and spreads are per symbol on Market › Quality, with their sample and exclusion
        counts; per-gateway markouts and queue examples are not in this release.
      </p>
    </div>
  );
}

function CounterpartiesTab({ snapshotId, gateway, symbol, decimals }: { snapshotId: string; gateway: string; symbol: string; decimals: number | null }) {  // prettier-ignore
  const flows = useFlows(snapshotId, symbol);
  return (
    <QueryState query={flows} isEmpty={(f) => f.pairs.length === 0} emptyTitle={`No execution in ${symbol}`}>
      {(f) => (
        <div className="space-y-3 text-xs">
          <p className="text-fg-dim">
            Each execution once, seller → buyer, in {symbol}'s shares. A pair's share is of all its seller sold and of all
            its buyer bought there.
          </p>
          <PairTable flows={f} gateway={gateway} />
          <FlowMatrix flows={f} gateway={gateway} />
          <FlowIllustrations snapshotId={snapshotId} symbol={symbol} decimals={decimals} />
        </div>
      )}
    </QueryState>
  );
}

function FindingsTab({ gateway }: { gateway: string }) {
  const q = `gateway:${gateway}`;
  return (
    <ul className="space-y-1 text-xs">
      <li>
        <Link to={`/findings?${new URLSearchParams({ q })}`} className="underline">
          Findings on {gateway}'s episodes
        </Link>
      </li>
      <li>
        <Link to={`/explorer?${new URLSearchParams({ q })}`} className="underline">
          {gateway}'s episodes and stories
        </Link>
      </li>
      <li className="text-fg-faint">Recurring behavioural patterns are R2.</li>
    </ul>
  );
}

// ── Compare mode ────────────────────────────────────────────────────────────

const COMPARED: { label: string; id: string; text: (p: ParticipantT) => string }[] = [
  { label: "Executions", id: "executions", text: (p) => count(p.executions) },
  { label: "Admitted orders", id: "orders_admitted", text: (p) => count(p.orders_admitted) },
  { label: "Quote legs", id: "quote_legs", text: (p) => count(p.quote_legs) },
  { label: "Owner cancellations", id: "owner_cancels", text: (p) => count(p.owner_cancels) },
  {
    label: "Cancelled-order rate",
    id: "cancelled_order_rate",
    text: (p) => `${percent(p.cancelled_order_rate.value)} (${p.cancelled_order_rate.numerator}/${p.cancelled_order_rate.denominator})`,
  },
  {
    label: "Message-to-trade ratio",
    id: "message_to_trade",
    text: (p) => (p.message_to_trade.value === null ? "—" : `${p.message_to_trade.value.toFixed(2)} (${p.message_to_trade.numerator}/${p.message_to_trade.denominator})`),  // prettier-ignore
  },
  { label: "Median lifetime", id: "lifetime", text: (p) => `${seconds(p.lifetime.median_ns)} (n ${p.lifetime.n}, ${p.lifetime.censored} censored)` },  // prettier-ignore
  { label: "Rejected entries", id: "outcomes", text: (p) => count(p.outcomes.rejected) },
];

function Compare({ snapshotId, gateways }: { snapshotId: string; gateways: string[] }) {
  const participants = useParticipants(snapshotId);
  const [params, setParams] = useSearchParams();
  return (
    <div className="space-y-3">
      <h1 className="text-lg font-semibold">Compare {gateways.join(", ")}</h1>
      <Link to="/participants" className="text-xs underline">
        All participants
      </Link>
      <QueryState query={participants}>
        {(d) => <Compared d={d} gateways={gateways} snapshotId={snapshotId} symbol={params.get("symbol")} onSymbol={(s) => setParams((prev) => { const n = new URLSearchParams(prev); n.set("symbol", s); return n; })} />}
      </QueryState>
    </div>
  );
}

interface ComparedProps {
  d: ParticipantsT;
  gateways: string[];
  snapshotId: string;
  symbol: string | null;
  onSymbol: (symbol: string) => void;
}

function Compared({ d, gateways, snapshotId, symbol, onSymbol }: ComparedProps) {
  const rows = gateways.map((g) => d.participants.find((p) => p.gateway === g) ?? null);
  const found = rows.filter((r): r is ParticipantT => r !== null);
  const missing = gateways.filter((_, i) => rows[i] === null);
  const all = useMemo(() => [...new Set(found.flatMap((p) => p.symbols))].sort(), [found]);
  const common = all.filter((s) => found.every((p) => p.symbols.includes(s)));
  const chosen = symbol && common.includes(symbol) ? symbol : (common[0] ?? null);
  const scale = Math.max(1, ...found.map((p) => p.outcomes.submitted));
  return (
    <>
      <section aria-label="Coverage differences" className="space-y-1 rounded border border-line p-3 text-xs">
        <h2 className="text-sm font-semibold">Coverage differences</h2>
        {missing.length > 0 && <p className="text-ask">Not in this snapshot: {missing.join(", ")}.</p>}
        <p>Common symbols (compared below): {common.length ? common.join(", ") : "none"}.</p>
        <ul>
          {all
            .filter((s) => !common.includes(s))
            .map((s) => (
              <li key={s}>
                <span className="font-mono">{s}</span>: only {found.filter((p) => p.symbols.includes(s)).map((p) => p.gateway).join(", ")}; not compared
              </li>
            ))}
        </ul>
        <p className="text-fg-dim">
          Every figure below is over the whole snapshot; a gateway with no order or no execution has no rate, not a zero
          one.
        </p>
      </section>
      <section aria-label="Metrics side by side" className="space-y-1 text-xs">
        <h2 className="text-sm font-semibold">Metrics side by side</h2>
        <table className="w-full text-left">
          <caption className="sr-only">Metrics side by side</caption>
          <thead className="text-fg-dim">
            <tr>
              <th className="font-normal">Metric</th>
              {found.map((p) => (
                <th key={p.gateway} className="font-mono font-normal">
                  {p.gateway}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {COMPARED.map((c) => (
              <tr key={c.id} className="border-t border-line">
                <th scope="row" className="text-left font-normal" title={d.metrics[c.id]?.definition}>
                  {c.label}
                </th>
                {found.map((p) => (
                  <td key={p.gateway} className="font-mono">
                    {c.text(p)}
                  </td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
        <div className="grid gap-3 lg:grid-cols-2">
          {found.map((p) => (
            <Funnel key={p.gateway} outcomes={p.outcomes} label={`Order outcomes, ${p.gateway}`} scale={scale} />
          ))}
        </div>
      </section>
      {chosen && (
        <section aria-label="Inventory paths" className="space-y-1 text-xs">
          <label className="flex items-center gap-1 text-fg-dim">
            Common symbol
            <select value={chosen} onChange={(e) => onSymbol(e.target.value)} className="rounded border border-line bg-raised px-1.5 py-0.5 font-mono text-fg">
              {common.map((s) => (
                <option key={s}>{s}</option>
              ))}
            </select>
          </label>
          <InventoryPath snapshotId={snapshotId} symbol={chosen} gateways={found.map((p) => p.gateway)} />
        </section>
      )}
    </>
  );
}
