/**
 * The flow illustrations of Participants › Counterparties (design §9.11.2,
 * §9.11.3): the animated flow ring and the time-windowed Sankey of one
 * symbol, played from `/frames`. The choice is the URL's `illustration`.
 */
import { useState } from "react";
import { useSearchParams } from "react-router-dom";
import { useFrames } from "@/api/queries";
import { QueryState } from "@/components/shared/QueryState";
import { IllustrationPlayer, type BuildOptions } from "./IllustrationPlayer";
import { ringOption, sankeyOption } from "./options";

const WINDOWS: { label: string; ms: number | null }[] = [
  { label: "10 s", ms: 10_000 },
  { label: "1 min", ms: 60_000 },
  { label: "5 min", ms: 300_000 },
  { label: "Whole window", ms: null },
];

export function FlowIllustrations({ snapshotId, symbol, decimals }: { snapshotId: string; symbol: string; decimals: number | null }) {  // prettier-ignore
  const [params, setParams] = useSearchParams();
  const kind = params.get("illustration") === "sankey" ? "sankey" : "flow_ring";
  const choose = (next: string) =>
    setParams((prev) => {
      const q = new URLSearchParams(prev);
      q.set("illustration", next);
      q.delete("frame");
      return q;
    });
  return (
    <div className="space-y-2">
      <div role="group" aria-label="Illustration" className="flex gap-1 text-xs">
        {[
          ["flow_ring", "Flow ring"],
          ["sankey", "Sankey"],
        ].map(([k, name]) => (
          <button
            key={k}
            type="button"
            aria-pressed={kind === k}
            onClick={() => choose(k!)}
            className={`rounded bg-raised px-2 py-0.5 hover:bg-elevated ${kind === k ? "text-fg" : "text-fg-dim"}`}
          >
            {name}
          </button>
        ))}
      </div>
      {kind === "flow_ring" ? (
        <Ring snapshotId={snapshotId} symbol={symbol} decimals={decimals} />
      ) : (
        <Sankey snapshotId={snapshotId} symbol={symbol} decimals={decimals} />
      )}
    </div>
  );
}

function Ring({ snapshotId, symbol, decimals }: { snapshotId: string; symbol: string; decimals: number | null }) {
  const frames = useFrames(snapshotId, "flow_ring", symbol);
  const title = `Flow ring, ${symbol}`;
  return (
    <section aria-label={title} className="space-y-1 text-xs">
      <h3 className="font-semibold">{title}</h3>
      <p className="text-fg-dim">
        Each trade travels from seller to buyer; an edge is the pair's flow so far, a bar each gateway's net traded in
        window. Observed flow, not ownership or intent. Cycle highlighting is R2: it is the detector's, with its window
        and tolerance.
      </p>
      <QueryState query={frames} isEmpty={(f) => f.frames.length === 0} emptyTitle={`No execution of ${symbol}`}>
        {(f) => (
          <IllustrationPlayer
            title={title}
            frames={f}
            decimals={decimals}
            build={(state, o: BuildOptions) => ringOption(f, state, o.cursor, o.animate)}
          />
        )}
      </QueryState>
    </section>
  );
}

function Sankey({ snapshotId, symbol, decimals }: { snapshotId: string; symbol: string; decimals: number | null }) {
  const frames = useFrames(snapshotId, "sankey", symbol);
  const [windowMs, setWindowMs] = useState<number | null>(60_000);
  const title = `Flow Sankey, ${symbol}`;
  return (
    <section aria-label={title} className="space-y-1 text-xs">
      <h3 className="font-semibold">{title}</h3>
      <p className="text-fg-dim">
        Sellers on the left, buyers on the right: the trades inside the window that ends at the cursor, recorded trades
        only. The pair table above gives each pair's share of both sides.
      </p>
      <QueryState query={frames} isEmpty={(f) => f.frames.length === 0} emptyTitle={`No execution of ${symbol}`}>
        {(f) => (
          <IllustrationPlayer title={title} frames={f} decimals={decimals} build={(state, o: BuildOptions) => sankeyOption(f, state, windowMs, o.animate)}>
            <label htmlFor="sankey-window" className="text-fg-dim">
              Window
            </label>
            <select
              id="sankey-window"
              value={windowMs === null ? "" : String(windowMs)}
              onChange={(e) => setWindowMs(e.target.value === "" ? null : Number(e.target.value))}
              className="rounded border border-line bg-raised px-1"
            >
              {WINDOWS.map((w) => (
                <option key={w.label} value={w.ms === null ? "" : String(w.ms)}>
                  {w.label}
                </option>
              ))}
            </select>
          </IllustrationPlayer>
        )}
      </QueryState>
    </section>
  );
}
