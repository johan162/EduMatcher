/**
 * The replay illustrations (design §9.11.2, §9.11.3): the Illustrate layer
 * of Market Replay (queue ladder, layering, domino chain, momentum path,
 * price corridor, auction curves, SMP collision), on Replay's own cursor,
 * and the swimlane of one order for the Explorer drawer. Each is played by
 * the shared player and states its source rule beside it.
 */
import { useMemo } from "react";
import type { EChartsOption } from "echarts";
import { useFrames, useJob, useSubmitJob } from "@/api/queries";
import type { FramesT, SnapshotT } from "@/api/schemas";
import { QueryState } from "@/components/shared/QueryState";
import { frameNs, stateIndex, type Frame } from "./frames";
import { IllustrationPlayer, type BuildOptions } from "./IllustrationPlayer";
import {
  auctionOption,
  corridorOption,
  dominoOption,
  ladderOption,
  layeringOption,
  momentumOption,
  smpOption,
  swimlaneOption,
} from "./replayOptions";

export const REPLAY_KINDS = ["queue_ladder", "layering", "domino", "momentum", "corridor", "auction", "smp"] as const;
export type ReplayKind = (typeof REPLAY_KINDS)[number];
export const KIND_NAMES: Record<ReplayKind, string> = {
  queue_ladder: "Queue ladder",
  layering: "Layering",
  domino: "Domino chain",
  momentum: "Momentum path",
  corridor: "Price corridor",
  auction: "Auction curves",
  smp: "SMP collision",
};
const BY_GATEWAY = new Set<ReplayKind>(["layering", "momentum"]);

interface IllustrateProps {
  snapshotId: string;
  snapshot: SnapshotT | undefined;
  symbol: string;
  from: string | null;
  to: string | null;
  decimals: number | null;
  at: string | null;
  gateways: string[];
  params: URLSearchParams;
  update: (changes: Record<string, string | null>, replace?: boolean) => void;
}

/** The layer toggle and, when one is chosen, its illustration on Replay's cursor. */
export function Illustrate(props: IllustrateProps) {
  const { params, update, gateways } = props;
  const kind = (REPLAY_KINDS as readonly string[]).includes(params.get("ill") ?? "") ? (params.get("ill") as ReplayKind) : null;  // prettier-ignore
  const gateway = params.get("igw") ?? gateways[0] ?? null;
  return (
    <div className="space-y-1">
      <div className="flex flex-wrap items-center gap-2">
        <label htmlFor="replay-ill" className="text-fg-dim">
          Illustrate
        </label>
        <select id="replay-ill" value={kind ?? ""} onChange={(e) => update({ ill: e.target.value || null })} className="rounded border border-line bg-raised px-1">
          <option value="">none</option>
          {REPLAY_KINDS.map((k) => (
            <option key={k} value={k}>
              {KIND_NAMES[k]}
            </option>
          ))}
        </select>
        {kind && BY_GATEWAY.has(kind) && (
          <>
            <label htmlFor="replay-igw" className="text-fg-dim">
              Gateway
            </label>
            <select id="replay-igw" value={gateway ?? ""} onChange={(e) => update({ igw: e.target.value })} className="rounded border border-line bg-raised px-1 font-mono">
              {[...new Set([...(gateway ? [gateway] : []), ...gateways])].map((g) => (
                <option key={g}>{g}</option>
              ))}
            </select>
          </>
        )}
      </div>
      {kind && (!BY_GATEWAY.has(kind) || gateway) && <Illustration {...props} kind={kind} gateway={gateway} />}
    </div>
  );
}

const st = (f: Frame | undefined) => (f?.state ?? {}) as Record<string, unknown>;

function builder(kind: ReplayKind, body: FramesT, decimals: number | null) {
  return (state: number, o: BuildOptions): EChartsOption => {
    const upto = o.cursor ?? body.frames.length - 1;
    switch (kind) {
      case "queue_ladder":
        return ladderOption(st(body.frames[state]), body.context["blocks"] === true, decimals, o.animate);
      case "layering":
        return layeringOption(body.frames[state], decimals, o.animate);
      case "domino":
        return dominoOption(body, upto, o.animate);
      case "momentum":
        return momentumOption(body, upto, o.animate);
      case "corridor":
        return corridorOption(body, upto, o.animate);
      case "auction":
        return auctionOption(body, upto, o.animate);
      case "smp":
        return smpOption(body, upto, o.animate);
    }
  };
}

function Illustration({ snapshotId, snapshot, symbol, from, to, decimals, at, update, params, kind, gateway }: IllustrateProps & { kind: ReplayKind; gateway: string | null }) {  // prettier-ignore
  const ladderJob = kind === "queue_ladder" ? params.get("ljob") : null;
  const job = useJob(ladderJob);
  const ready = job.data?.state === "succeeded" ? ladderJob : null;
  const frames = useFrames(snapshotId, kind, symbol, { from, to, gateway: BY_GATEWAY.has(kind) ? gateway : null, job: ready });  // prettier-ignore
  const title = `${KIND_NAMES[kind]}, ${symbol}`;
  return (
    <section aria-label={title} className="space-y-1 rounded border border-line p-2">
      <h3 className="font-semibold">{title}</h3>
      <QueryState query={frames} isEmpty={(f) => f.frames.length === 0} emptyTitle="Nothing to illustrate in this window">
        {(f) => (
          <>
            <Rule kind={kind} body={f} snapshot={snapshot} snapshotId={snapshotId} symbol={symbol} jobState={job.data?.state ?? null} onJob={(id) => update({ ljob: id })} />
            <Played title={title} body={f} kind={kind} decimals={decimals} at={at} update={update} />
          </>
        )}
      </QueryState>
    </section>
  );
}

function Played({ title, body, kind, decimals, at, update }: { title: string; body: FramesT; kind: ReplayKind; decimals: number | null; at: string | null; update: IllustrateProps["update"] }) {  // prettier-ignore
  const build = useMemo(() => builder(kind, body, decimals), [kind, body, decimals]);
  // Replay's cursor: the last frame at or before it.
  const cursor = useMemo(() => {
    if (!at) return undefined;
    let found = 0;
    body.frames.forEach((f, i) => {
      const t = frameNs(f);
      if (t !== null && BigInt(t) <= BigInt(at)) found = i;
    });
    return found;
  }, [body, at]);
  return (
    <IllustrationPlayer
      title={title}
      frames={body}
      decimals={decimals}
      build={build}
      cursor={cursor}
      onMove={(i) => {
        const f = body.frames[i]!;
        const t = frameNs(f);
        if (t) update({ at: t, key: f.key ?? null });
      }}
    />
  );
}

/** What the illustration draws from, and what it cannot. */
function Rule({ kind, body, snapshot, snapshotId, symbol, jobState, onJob }: { kind: ReplayKind; body: FramesT; snapshot: SnapshotT | undefined; snapshotId: string; symbol: string; jobState: string | null; onJob: (id: string) => void }) {  // prettier-ignore
  const submit = useSubmitJob();
  const c = body.context;
  if (kind === "queue_ladder") {
    const queue = snapshot?.capabilities["queue"];
    return (
      <div className="space-y-1 text-fg-dim">
        {c["blocks"] === true ? (
          <>
            <p>A block per order in the engine's priority order, read from the re-run's book (not the recording).</p>
            {(c["validity"] as { state?: string } | undefined)?.state === "invalidated" && (
              <p role="alert" className="text-ask">
                The re-run diverged: no block is drawn past the first divergence, where the queue order is not
                determinable.
              </p>
            )}
          </>
        ) : (
          <p className="text-halt">
            Queue order not determinable: {String(c["detail"] ?? c["reason"])}. The recorded level bars are drawn; a
            re-run gives each order's place.
          </p>
        )}
        {c["blocks"] !== true && (
          <p className="flex items-center gap-2">
            <button
              type="button"
              disabled={!queue?.available || submit.isPending || jobState === "queued" || jobState === "running"}
              onClick={() => submit.mutate({ kind: "queue", snapshot_id: snapshotId, options: { symbol } }, { onSuccess: (j) => onJob(j.job_id) })}  // prettier-ignore
              className="rounded bg-raised px-2 py-0.5 hover:bg-elevated disabled:opacity-60"
            >
              Reproduce the queue order
            </button>
            {jobState && jobState !== "succeeded" && <span>queue job {jobState}</span>}
          </p>
        )}
      </div>
    );
  }
  if (kind === "domino") {
    return <p className="text-fg-dim">Trades and the stops they fired. Links: solid: recorded (the trigger names its trade); dashed: inferred (the trade before it).</p>;  // prettier-ignore
  }
  if (kind === "auction") {
    return <p className={c["curves"] ? "text-fg-dim" : "text-halt"}>{c["curves"] ? "Cumulative demand and supply from the call's recorded book; the indicative price where they cross." : String(c["reason"])}</p>;  // prettier-ignore
  }
  if (kind === "corridor") {
    const cfg = (c["config"] ?? {}) as { source?: string; enforce_circuit_breakers?: boolean; levels?: { name: string; price_shift_pct: number; halt_duration_ns: string | null }[] };  // prettier-ignore
    return (
      <p className="text-fg-dim">
        Thresholds from the {cfg.source ?? "recorded configuration"}: circuit breakers{" "}
        {cfg.enforce_circuit_breakers ? "enforced" : "not enforced in this run"}
        {cfg.levels?.length ? `; ${cfg.levels.map((l) => `${l.name}: ${(l.price_shift_pct * 100).toFixed(1)}%`).join(", ")}` : "; no level configured"}.
        The corridor at a halt is the engine's own, as it recorded it.
      </p>
    );
  }
  if (kind === "smp") {
    const p = (c["policies"] ?? {}) as Record<string, string>;
    return <p className="text-fg-dim">Configured SMP policy: {Object.entries(p).map(([g, a]) => `${g} ${a}`).join(", ") || "none recorded"}. An order may carry its own.</p>;  // prettier-ignore
  }
  return (
    <p className="text-fg-dim">
      Following {String(c["gateway"])}'s orders (red); everyone else's are the grey levels.
      {c["aggregated"] ? " Over the lifeline cap: narrow the window to see each order." : ""}
    </p>
  );
}

/** One order's messages between lanes, for the Explorer drawer. */
export function Swimlane({ snapshotId, order }: { snapshotId: string; order: string }) {
  const frames = useFrames(snapshotId, "swimlane", null, { order });
  const title = `Messages of ${order.slice(0, 8)}`;
  return (
    <section aria-label={title} className="space-y-1 text-xs">
      <h3 className="font-semibold">{title}</h3>
      <p className="text-fg-dim">
        Each record between its lanes in canonical order, with each clock's own stamps; a time difference is only ever
        between two stamps of one clock. A missing message is marked with its finding.
      </p>
      <QueryState query={frames}>
        {(f) => <IllustrationPlayer title={title} frames={f} decimals={null} build={(_s, o) => swimlaneOption(f, o.cursor ?? stateIndex(f, f.frames.length - 1), o.animate)} />}
      </QueryState>
    </section>
  );
}
