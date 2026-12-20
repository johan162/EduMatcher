/**
 * The flow illustrations of Participants › Counterparties (design §9.11.2,
 * §9.11.3): the animated flow ring and the time-windowed Sankey of one
 * symbol, played from `/frames`. The choice is the URL's `illustration`.
 */
import { useState } from "react";
import { useSearchParams } from "react-router-dom";
import { useBehaviour, useFrames } from "@/api/queries";
import type { BehaviourT } from "@/api/schemas";
import { seconds } from "@/lib/format";
import { QueryState } from "@/components/shared/QueryState";
import { IllustrationPlayer, type BuildOptions } from "./IllustrationPlayer";
import { ringOption, sankeyOption, type Cycle } from "./options";

/**
 * The cycles to light: only a completed `circular_ring` result's, with the
 * window and tolerance it ran with; otherwise why there are none.
 */
export function ringCycles(lane: BehaviourT | undefined, failed = false): { cycles: Cycle[]; note: string } {
  if (failed) return { cycles: [], note: "Cycle highlighting is unavailable: the behavioural lane could not be read." };  // prettier-ignore
  const ring = lane?.detectors.find((d) => d.detector["id"] === "circular_ring");
  if (!lane?.result) return { cycles: [], note: "Cycle highlighting needs a completed circular_ring scan: none has succeeded." };  // prettier-ignore
  if (!ring) return { cycles: [], note: "Cycle highlighting needs circular_ring: the last scan's profile does not run it." };  // prettier-ignore
  if (ring.state !== "completed") return { cycles: [], note: `Cycle highlighting needs a completed circular_ring result: it is ${ring.state} (${ring.reason ?? ""}).` };  // prettier-ignore
  const t = ring.thresholds;
  const rule = `within ${seconds(String(t["span_ns"]), 0)}, quantities within ${Number(t["qty_tolerance"]) * 100}% of the first leg`;  // prettier-ignore
  const cycles = ring.candidates.flatMap((c) =>
    c.components.flatMap((k) => {
      const inputs = k["inputs"] as { path?: string[]; span_ns?: string } | undefined;
      if (!inputs?.path) return [];
      const label = `${inputs.path.join(" → ")} in ${seconds(inputs.span_ns ?? null, 1)} (circular_ring, ${c.escalated ? "escalated" : "not escalated"})`;  // prettier-ignore
      return [{ path: inputs.path, from_ns: String(k["from_ns"]), to_ns: String(k["to_ns"]), escalated: c.escalated, label }];  // prettier-ignore
    }),
  );
  return { cycles, note: cycles.length ? `Dashed red: the ${cycles.length} cycle(s) circular_ring found, ${rule}, lit once their last leg has traded.` : `circular_ring found no cycle in this symbol (${rule}).` };  // prettier-ignore
}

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
  const lane = useBehaviour(snapshotId, symbol);
  const { cycles, note } = ringCycles(lane.data, lane.isError);
  const title = `Flow ring, ${symbol}`;
  return (
    <section aria-label={title} className="space-y-1 text-xs">
      <h3 className="font-semibold">{title}</h3>
      <p className="text-fg-dim">
        Each trade travels from seller to buyer; an edge is the pair's flow so far, a bar each gateway's net traded in
        window. Observed flow, not ownership or intent.
      </p>
      <p data-testid="ring-cycles" className="text-fg-dim">
        {note}
      </p>
      <QueryState query={frames} isEmpty={(f) => f.frames.length === 0} emptyTitle={`No execution of ${symbol}`}>
        {(f) => (
          <IllustrationPlayer
            title={title}
            frames={f}
            decimals={decimals}
            build={(state, o: BuildOptions) => ringOption(f, state, o.cursor, o.animate, cycles)}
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
