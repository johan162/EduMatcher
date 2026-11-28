/**
 * Counterparties (design §9.5, §9.10): the R1 pair table and the directed
 * seller × buyer matrix of one symbol, from `/flows`: each trade once,
 * seller → buyer, with each pair's share of both sides, not just volume.
 */
import type { FlowsT } from "@/api/schemas";
import { count, percent } from "@/lib/format";

export function PairTable({ flows, gateway }: { flows: FlowsT; gateway: string }) {
  const rows = flows.pairs.filter((p) => p.seller === gateway || p.buyer === gateway);
  return (
    <table aria-label="Pairs" className="w-full text-left text-xs">
      <thead className="text-fg-dim">
        <tr>
          <th className="font-normal">Direction</th>
          <th className="font-normal">Trades</th>
          <th className="font-normal">Shares</th>
          <th className="font-normal">Value</th>
          <th className="font-normal" title="Of all the seller sold in the symbol">
            Seller's share
          </th>
          <th className="font-normal" title="Of all the buyer bought in the symbol">
            Buyer's share
          </th>
        </tr>
      </thead>
      <tbody>
        {rows.map((p) => (
          <tr key={`${p.seller}-${p.buyer}`} className="border-t border-line font-mono">
            <td>
              {p.seller} → {p.buyer}
              {p.seller === p.buyer && " (self-trade)"}
            </td>
            <td>{count(p.trades)}</td>
            <td>{count(p.volume)}</td>
            <td>{p.value.money ?? `${p.value.ticks} ticks`}</td>
            <td>{percent(p.seller_share)}</td>
            <td>{percent(p.buyer_share)}</td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}

/** Sellers as rows, buyers as columns, both sorted by volume; *gateway*'s row and column highlighted. */
export function FlowMatrix({ flows, gateway }: { flows: FlowsT; gateway: string | null }) {
  const sold = new Map<string, number>();
  const bought = new Map<string, number>();
  const cell = new Map<string, number>();
  for (const p of flows.pairs) {
    sold.set(p.seller, (sold.get(p.seller) ?? 0) + p.volume);
    bought.set(p.buyer, (bought.get(p.buyer) ?? 0) + p.volume);
    cell.set(`${p.seller}|${p.buyer}`, p.volume);
  }
  const names = [...new Set([...sold.keys(), ...bought.keys()])];
  const sellers = [...names].sort((a, b) => (sold.get(b) ?? 0) - (sold.get(a) ?? 0) || a.localeCompare(b));
  const buyers = [...names].sort((a, b) => (bought.get(b) ?? 0) - (bought.get(a) ?? 0) || a.localeCompare(b));
  const max = Math.max(1, ...cell.values());
  const mark = (g: string) => (g === gateway ? "bg-accent/20" : "");
  return (
    <table aria-label={`Seller × buyer, ${flows.symbol ?? "every symbol"}`} className="text-left text-xs">
      <thead className="text-fg-dim">
        <tr>
          <th className="font-normal">Seller \ buyer</th>
          {buyers.map((b) => (
            <th key={b} className={`px-1 font-mono font-normal ${mark(b)}`}>
              {b}
            </th>
          ))}
          <th className="font-normal">Sold</th>
        </tr>
      </thead>
      <tbody>
        {sellers.map((s) => (
          <tr key={s} className="border-t border-line font-mono">
            <th scope="row" className={`pr-1 text-left font-normal ${mark(s)}`}>
              {s}
            </th>
            {buyers.map((b) => {
              const v = cell.get(`${s}|${b}`) ?? 0;
              return (
                <td
                  key={b}
                  className="px-1 text-right"
                  style={{ background: v ? `rgba(56,132,255,${(0.1 + (0.5 * v) / max).toFixed(2)})` : undefined }}
                  title={v ? `${percent(v / (sold.get(s) ?? 1))} of ${s}'s sales, ${percent(v / (bought.get(b) ?? 1))} of ${b}'s buys` : undefined}  // prettier-ignore
                >
                  {v ? count(v) : "·"}
                </td>
              );
            })}
            <td className="px-1 text-right text-fg-dim">{count(sold.get(s) ?? 0)}</td>
          </tr>
        ))}
        <tr className="border-t border-line font-mono text-fg-dim">
          <th scope="row" className="pr-1 text-left font-normal">
            Bought
          </th>
          {buyers.map((b) => (
            <td key={b} className="px-1 text-right">
              {count(bought.get(b) ?? 0)}
            </td>
          ))}
          <td />
        </tr>
      </tbody>
    </table>
  );
}
