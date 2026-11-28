import { useMemo } from "react";
import { useNetFrames } from "@/api/queries";
import { EChart } from "@/components/market/EChart";
import { QueryState } from "@/components/shared/QueryState";
import { count } from "@/lib/format";
import { clockText } from "@/lib/ns";
import { inventoryOption, steps } from "./inventory";

/** One gateway's (or, in compare mode, several gateways') net traded in window, as a step chart and a table. */
export function InventoryPath({ snapshotId, symbol, gateways }: { snapshotId: string; symbol: string; gateways: string[] }) {  // prettier-ignore
  const frames = useNetFrames(snapshotId, symbol);
  const title = `Net traded in window, ${symbol}`;
  const option = useMemo(() => (frames.data ? inventoryOption(frames.data, gateways) : null), [frames.data, gateways]);
  return (
    <section aria-label={title} className="space-y-1 text-xs">
      <h3 className="font-semibold">{title}</h3>
      <p className="text-fg-dim">
        Bought minus sold shares of {symbol} after each recorded execution, from 0 at the window start. This is not a
        position: what the gateway held before the window is not in the trail (clearing has durable positions).
      </p>
      <QueryState query={frames} skeletonColumns={4}>
        {(f) => (
          <>
            {option && (
              <EChart option={option} height={200} ariaLabel={`${gateways.join(" and ")} net traded in window, ${symbol}`} />
            )}
            {f.bucketed && (
              <p className="text-halt">
                More than {count(f.budget)} executions: the path is drawn per bucket. Narrow the window for each trade.
              </p>
            )}
            {gateways.length === 1 && (
              <div className="max-h-56 overflow-auto">
                <table aria-label={title} className="w-full text-left font-mono">
                  <thead className="font-sans text-fg-dim">
                    <tr>
                      <th className="font-normal">Time (UTC)</th>
                      <th className="font-normal">Trade</th>
                      <th className="font-normal">Net</th>
                    </tr>
                  </thead>
                  <tbody>
                    {steps(f, gateways[0]!).map((s, i) => (
                      <tr key={i} className="border-t border-line">
                        <td>{clockText(s.ms)}</td>
                        <td>{s.side ? `${s.side} ${s.qty} ${s.side === "bought" ? "from" : "to"} ${s.counterparty}` : "bucket"}</td>
                        <td>{s.net}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </>
        )}
      </QueryState>
    </section>
  );
}
