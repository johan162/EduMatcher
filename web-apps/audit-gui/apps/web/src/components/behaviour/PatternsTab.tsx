/**
 * Market › Analyse › Patterns (design §9.4.1; AG32): the latest scan's
 * candidates of one symbol, rule by rule on one time axis, with each rule's
 * state, comparisons and baseline. There is no single "manipulation
 * probability" for a symbol: each rule speaks for itself. A candidate opens
 * its card in Findings' behavioural lane.
 */
import { Link } from "react-router-dom";
import { useBehaviour } from "@/api/queries";
import type { BehaviourDetectorT } from "@/api/schemas";
import { STATE_NAMES } from "@/components/review/DispositionPanel";
import { QueryState } from "@/components/shared/QueryState";
import { nsToMs } from "@/lib/ns";
import { DETECTOR_STATES, interval } from "./profile";

function Row({ d, start, end }: { d: BehaviourDetectorT; start: number; end: number }) {
  const span = Math.max(end - start, 1);
  const baseline = d.baseline as { samples_min?: number | null; samples_max?: number | null };
  const id = String(d.detector["id"]);
  return (
    <li className="space-y-0.5">
      <p>
        <span className="font-mono">{id}</span> v{String(d.detector["version"])} · {DETECTOR_STATES[d.state]}
        {d.reason && ` (${d.reason})`} · {d.comparisons} comparison(s) against {baseline.samples_min ?? "?"}–{baseline.samples_max ?? "?"} earlier window(s)
        {d.state === "completed" && ` · ${d.no_candidates ? "no candidate" : `${d.groups} candidate(s), ${d.escalated} escalated`}`}
      </p>
      <ul aria-label={`${id} timeline`} className="relative h-4 rounded bg-raised">
        {d.candidates.map((c) => {
          const left = Math.min(Math.max((nsToMs(c.from_ns) - start) / span, 0), 1);
          const width = Math.max((nsToMs(c.to_ns) - nsToMs(c.from_ns)) / span, 0.004);
          return (
            <li key={c.id} className="absolute top-0 h-4" style={{ left: `${left * 100}%`, width: `${Math.min(width, 1 - left) * 100}%` }}>
            <Link
              to={`/findings?lane=behaviour&candidate=${encodeURIComponent(c.ref)}`}
              aria-label={`${id} ${c.key} ${interval(c)}, strength ${c.strength?.toFixed(2) ?? "—"}${c.escalated ? ", escalated" : ""}, ${STATE_NAMES[c.disposition ?? "unreviewed"]}`}  // prettier-ignore
              title={`${c.key} · ${interval(c)} · strength ${c.strength?.toFixed(2) ?? "—"}`}
              className={`block h-4 w-full rounded-sm ${c.escalated ? "bg-halt" : "bg-accent"}`}
            />
            </li>
          );
        })}
      </ul>
    </li>
  );
}

export function PatternsTab({ snapshotId, symbol, from, to }: { snapshotId: string; symbol: string; from: string | null; to: string | null }) {  // prettier-ignore
  const lane = useBehaviour(snapshotId, symbol);
  return (
    <QueryState query={lane}>
      {(l) => {
        if (!l.result) {
          return (
            <p className="text-fg-dim">
              No scan has succeeded for this snapshot, so there are no candidates to show (not "none found"). Run one
              from Findings › Behaviour.
            </p>
          );
        }
        const scope = l.detectors[0]?.scope as { from_ns?: string; to_ns?: string } | undefined;
        const start = nsToMs(from ?? scope?.from_ns ?? "0");
        const end = nsToMs(to ?? scope?.to_ns ?? "0");
        return (
          <section aria-label="Patterns" className="space-y-2">
            <p className="text-fg-dim">
              Scan {l.result.job_id}, profile {l.result.profile["id"]} {l.result.profile["version"]}: each rule's
              candidates for {symbol} over this window, red when escalated. Strength is the rule's own; there is no single
              "manipulation probability" for a symbol.
            </p>
            <ul className="space-y-1.5">
              {l.detectors.map((d) => (
                <Row key={String(d.detector["id"])} d={d} start={start} end={end} />
              ))}
            </ul>
          </section>
        );
      }}
    </QueryState>
  );
}
