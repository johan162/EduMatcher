/**
 * The bounded causal graph of one episode (design §9.3 Causality), as lists:
 * the episodes by their distance from it, and the links among them, each
 * marked recorded (the records state it) or inferred (the replay's
 * CERTAIN/STRONG/HEURISTIC), never drawn alike. Depth 1-3 and "recorded
 * links only" re-ask the server; a node's `more` says what was left out.
 */
import { useState } from "react";
import { useGraph } from "@/api/queries";
import type { GraphT } from "@/api/schemas";
import { QueryState } from "@/components/shared/QueryState";

interface Props {
  snapshotId: string;
  root: number;
  onOpen?: (episodeId: number) => void;
}

function name(n: GraphT["nodes"][number]): string {
  return `${n.kind} ${n.anchor.slice(0, 8)}…${n.actor ? ` · ${n.actor}` : ""}`;
}

export function CausalityPanel({ snapshotId, root, onOpen }: Props) {
  const [depth, setDepth] = useState(1);
  const [recordedOnly, setRecordedOnly] = useState(false);
  const graph = useGraph(snapshotId, root, depth, recordedOnly);
  return (
    <div className="space-y-2">
      <div className="flex flex-wrap items-center gap-3">
        <label className="flex items-center gap-1">
          Depth
          <select value={depth} onChange={(e) => setDepth(Number(e.target.value))} className="rounded border border-line bg-raised px-1">
            {[1, 2, 3].map((d) => (
              <option key={d} value={d}>
                {d}
              </option>
            ))}
          </select>
        </label>
        <label className="flex items-center gap-1">
          <input type="checkbox" checked={recordedOnly} onChange={(e) => setRecordedOnly(e.target.checked)} />
          Recorded links only
        </label>
      </div>
      <QueryState query={graph}>
        {(g) => {
          const byId = new Map(g.nodes.map((n) => [n.id, n]));
          return (
            <div className="space-y-2">
              {g.truncated && (
                <p className="text-halt">
                  Only the nearest {g.node_cap} episodes are shown; {g.omitted} more are linked to them.
                </p>
              )}
              <ul aria-label="Episodes in the graph" className="space-y-0.5">
                {g.nodes.map((n) => (
                  <li key={n.id} style={{ paddingLeft: `${n.level * 1}rem` }}>
                    {n.id === root || !onOpen ? (
                      <span className={n.id === root ? "font-semibold" : ""}>{name(n)}</span>
                    ) : (
                      <button type="button" onClick={() => onOpen(n.id)} className="text-left underline decoration-dotted">
                        {name(n)}
                      </button>
                    )}
                    <span className="text-fg-dim"> · {n.outcome}</span>
                    {n.more > 0 && <span className="text-fg-faint"> · {n.more} more linked</span>}
                  </li>
                ))}
              </ul>
              {g.edges.length === 0 ? (
                <p className="text-fg-dim">No link{recordedOnly ? " the records state" : ""} among these episodes.</p>
              ) : (
                <ul aria-label="Links" className="space-y-0.5">
                  {g.edges.map((e) => (
                    <li key={`${e.from}-${e.to}-${e.relation}`}>
                      <span className={e.recorded ? "font-semibold" : "italic text-fg-dim"}>
                        {e.recorded ? "recorded" : `inferred (${e.confidence})`}
                      </span>{" "}
                      {byId.get(e.from) ? name(byId.get(e.from)!) : e.from} —{e.relation}→{" "}
                      {byId.get(e.to) ? name(byId.get(e.to)!) : e.to}
                      <span className="text-fg-faint"> · {e.evidence}</span>
                    </li>
                  ))}
                </ul>
              )}
            </div>
          );
        }}
      </QueryState>
    </div>
  );
}
