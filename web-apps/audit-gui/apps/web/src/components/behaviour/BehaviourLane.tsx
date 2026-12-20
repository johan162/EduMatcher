/**
 * The behavioural lane of Findings (design §4.3, §9.6; AG32): the latest
 * `scan`'s state, its profile and each rule's version, and per detector its
 * state, comparisons and candidate groups. A candidate has a per-rule
 * strength and an escalation (review priority), never a severity: those are
 * the replay's. Without a succeeded scan it says so, never "none found".
 * A candidate opens its evidence card (the URL's `candidate`), with its
 * disposition; the threshold workbench is under the detectors.
 */
import { useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { X } from "lucide-react";
import { useBehaviour, useSubmitJob } from "@/api/queries";
import type { BehaviourDetectorT, BehaviourT, CandidateT } from "@/api/schemas";
import { PinButton } from "@/components/basket/Basket";
import { DispositionPanel, STATE_NAMES } from "@/components/review/DispositionPanel";
import { QueryState } from "@/components/shared/QueryState";
import { receiptTime } from "@/lib/time";
import { DETECTOR_STATES, interval, profileOf, scopeText } from "./profile";
import { Workbench } from "./Workbench";

const button = "rounded bg-raised px-2 py-0.5 hover:bg-elevated disabled:opacity-60";

function RunScan({ snapshotId, lane }: { snapshotId: string; lane: BehaviourT }) {
  const submit = useSubmitJob();
  const known = profileOf(lane);
  const [text, setText] = useState(known ? JSON.stringify(known, null, 2) : "");
  const [problem, setProblem] = useState<string | null>(null);
  const run = () => {
    let profile: unknown;
    try {
      profile = JSON.parse(text);
    } catch {
      setProblem("The profile is not JSON.");
      return;
    }
    setProblem(null);
    submit.mutate({ kind: "scan", snapshot_id: snapshotId, options: { profile } });
  };
  return (
    <details className="rounded border border-line p-2">
      <summary className="cursor-pointer font-semibold">Run a scan</summary>
      <p className="text-fg-dim">
        A profile names each detector and every one of its parameters: there is no default. An example is
        docs/examples/detector-profiles/classroom-r2.json. A new scan never changes an earlier one's result.
      </p>
      <label className="flex flex-col gap-0.5">
        <span className="text-fg-dim">Profile (JSON)</span>
        <textarea value={text} onChange={(e) => setText(e.target.value)} rows={6} className="rounded border border-line bg-raised px-1 font-mono text-[10px]" />
      </label>
      <label className="mt-1 flex items-center gap-1">
        <span className="text-fg-dim">Or load a file</span>
        <input
          type="file"
          accept="application/json,.json"
          aria-label="Profile file"
          onChange={(e) => void e.target.files?.[0]?.text().then(setText)}
        />
      </label>
      <button type="button" className={`${button} mt-1`} disabled={!text.trim() || submit.isPending} onClick={run}>
        Scan
      </button>
      {(problem ?? submit.error) && <p role="alert" className="text-ask">{problem ?? (submit.error as Error).message}</p>}
    </details>
  );
}

function ScanState({ lane }: { lane: BehaviourT }) {
  const s = lane.scan;
  if (!s) return <p>No scan has been queued for this snapshot: there are no candidates to show, which is not "none found".</p>;
  const newer = lane.result !== null && s.job_id !== lane.result.job_id;
  return (
    <p>
      Scan {s.job_id}: <strong>{s.state}</strong>
      {s.stage && ` (${s.stage})`}
      {s.reason && `, ${s.reason}: ${s.detail ?? ""}`}
      {newer && (s.state === "queued" || s.state === "running") && " · the result below is the previous scan's"}
    </p>
  );
}

function DetectorRows({ detectors, open, onOpen }: { detectors: BehaviourDetectorT[]; open: string | null; onOpen: (ref: string) => void }) {  // prettier-ignore
  return (
    <table aria-label="Detectors" className="w-full text-left [&_td]:pr-3 [&_th]:pr-3">
      <thead className="text-fg-dim">
        <tr>
          <th className="font-normal">Rule</th>
          <th className="font-normal">State</th>
          <th className="font-normal">Comparisons</th>
          <th className="font-normal">Candidates</th>
          <th className="font-normal">Escalated</th>
        </tr>
      </thead>
      {detectors.map((d) => {
        const id = String(d.detector["id"]);
        return (
          <tbody key={id} className="border-t border-line">
            <tr>
              <td>
                <span className="font-mono">{id}</span> v{String(d.detector["version"])}
              </td>
              <td title={d.detail}>
                {DETECTOR_STATES[d.state]}
                {d.reason && <span className="text-fg-dim"> ({d.reason})</span>}
              </td>
              <td>{d.comparisons}</td>
              <td>{d.state === "completed" ? (d.no_candidates ? "none" : d.groups) : "—"}</td>
              <td>{d.state === "completed" ? d.escalated : "—"}</td>
            </tr>
            <tr>
              <td colSpan={5} className="pb-1 text-fg-dim" data-testid="scope">
                Scope: {scopeText(d)}
              </td>
            </tr>
            {d.candidates.length < d.groups && (
              <tr>
                <td colSpan={5} className="pl-4 text-fg-dim">
                  The first {d.candidates.length} of {d.groups} candidates by time; the scan's result has them all.
                </td>
              </tr>
            )}
            {d.candidates.map((c) => (
              <tr key={c.id} className={c.ref === open ? "bg-raised" : ""}>
                <td colSpan={5} className="pl-4">
                  <button type="button" onClick={() => onOpen(c.ref)} className="w-full text-left hover:underline" aria-label={`Candidate ${c.key} ${interval(c)}`}>
                    <span className="font-mono">{c.key}</span> · {interval(c)} · strength {c.strength?.toFixed(2) ?? "—"}
                    {c.escalated && <strong className="ml-1 text-halt">escalated</strong>}
                    <span className="ml-1 text-fg-dim">· {STATE_NAMES[c.disposition ?? "unreviewed"]}</span>
                  </button>
                </td>
              </tr>
            ))}
          </tbody>
        );
      })}
    </table>
  );
}

/** Which rules the scan tested, and which it could not (scenario 7: never "nothing suspicious"). */
function Tested({ detectors }: { detectors: BehaviourDetectorT[] }) {
  const done = detectors.filter((d) => d.state === "completed").map((d) => String(d.detector["id"]));
  const not = detectors.filter((d) => d.state !== "completed");
  return (
    <p data-testid="tested-rules">
      {done.length === 0 ? (
        <strong>No rule completed, so nothing was tested: this is not "no candidates".</strong>
      ) : (
        <>
          Tested {done.length} of {detectors.length} rule(s): {done.join(", ")}.
        </>
      )}
      {not.length > 0 && ` Not tested: ${not.map((d) => `${String(d.detector["id"])} (${DETECTOR_STATES[d.state]?.toLowerCase()}${d.reason ? `, ${d.reason}` : ""})`).join(", ")}.`}
    </p>
  );
}

function Section({ title, children }: { title: string; children: React.ReactNode }) {
  return (
    <section aria-label={title} className="space-y-1">
      <h3 className="font-semibold">{title}</h3>
      {children}
    </section>
  );
}

/** Market Replay of the candidate's symbol, from one detector window before it to one after. */
export function replayLink(c: CandidateT, d: BehaviourDetectorT): string {
  const pad = BigInt(String(d.thresholds["window_ns"] ?? "0"));
  const from = BigInt(c.from_ns) - pad;
  const to = BigInt(c.to_ns) + pad;
  return `/market?symbol=${encodeURIComponent(c.symbols[0]!)}&mode=replay&from=${from}&to=${to}`;
}

/** A candidate's evidence card: the rule, its thresholds and measurements, the baseline, the counter-explanations, its review. */
export function CandidateCard({ snapshotId, detector, candidate, generation, onClose }: { snapshotId: string; detector: BehaviourDetectorT; candidate: CandidateT; generation: number; onClose: () => void }) {  // prettier-ignore
  const decl = detector.detector;
  const formulas = (decl["formulas"] as string[] | undefined) ?? [];
  const baseline = detector.baseline as { sources?: string[]; samples_min?: number | null; samples_max?: number | null };
  return (
    <div role="dialog" aria-label="Candidate card" className="flex h-full w-[36rem] max-w-full shrink-0 flex-col border-l border-line bg-panel">
      <header className="flex items-center gap-2 border-b border-line px-3 py-2">
        <h2 className="text-sm font-semibold">
          {String(decl["id"])} · {candidate.key}
        </h2>
        <span className="flex-1" />
        <PinButton item={{ kind: "candidate", ref: candidate.ref, label: `${String(decl["id"])} candidate: ${candidate.key}`.slice(0, 80), path: `/findings?lane=behaviour&candidate=${encodeURIComponent(candidate.ref)}`, generation }} />  {/* prettier-ignore */}
        <button type="button" onClick={onClose} aria-label="Close" className="text-fg-dim hover:text-fg">
          <X size={16} />
        </button>
      </header>
      <div className="min-h-0 flex-1 space-y-3 overflow-auto p-3 text-xs">
        <Section title="Claim">
          <p>{String(decl["rule"] ?? "")}</p>
          <p className="text-fg-dim">
            {interval(candidate)} · strength {candidate.strength?.toFixed(2) ?? "—"} (the rule's own measure, not a severity)
            {candidate.escalated ? " · escalated: the key recurs, review first" : " · not escalated: it has not recurred"}
          </p>
        </Section>
        <Section title="Does not establish">
          <p>
            A candidate is a rule's measurement of recorded events against a baseline. It is not proof of intent, of
            ownership or of misconduct, and the strength is not a probability.
          </p>
        </Section>
        <Section title="Rule and thresholds">
          <p>
            <span className="font-mono">{String(decl["id"])}</span> v{String(decl["version"])} · profile {detector.profile["id"]} {detector.profile["version"]}
          </p>
          <ul className="list-disc pl-4 font-mono">
            {formulas.map((f) => (
              <li key={f}>{f}</li>
            ))}
          </ul>
          <p className="font-mono">
            {Object.entries(detector.thresholds)
              .map(([k, v]) => `${k}=${String(v)}`)
              .join(" · ")}
          </p>
        </Section>
        <Section title="Baseline and comparisons">
          <p>
            {detector.comparisons} comparison(s) in this scan; each window against{" "}
            {baseline.samples_min ?? "?"}–{baseline.samples_max ?? "?"} earlier window(s) from {(baseline.sources ?? []).join(", ") || "this snapshot"}.
          </p>
        </Section>
        <Section title="Measurements">
          <ol className="space-y-1">
            {candidate.components.map((c, i) => (
              <li key={i} className="rounded border border-line p-1">
                <p>{String(c["explanation"] ?? "")}</p>
                <p className="font-mono text-fg-dim">{JSON.stringify(c["inputs"])}</p>
                <p className="font-mono text-fg-faint">evidence: {((c["evidence"] as string[] | undefined) ?? []).join(", ")}</p>
              </li>
            ))}
          </ol>
          {candidate.components_total > candidate.components.length && (
            <p className="text-fg-dim">
              {candidate.components.length} of {candidate.components_total} shown; the scan's result has them all.
            </p>
          )}
        </Section>
        <Section title="Counter-explanations">
          <ul className="list-disc pl-4">
            {detector.counter_explanations.map((x) => (
              <li key={x}>{x}</li>
            ))}
          </ul>
        </Section>
        {candidate.symbols[0] && (
          <Link to={replayLink(candidate, detector)} className="underline">
            Open in Market Replay (one window either side)
          </Link>
        )}
        <Section title="Disposition">
          <DispositionPanel snapshotId={snapshotId} kind="candidate" subjectRef={candidate.ref} />
        </Section>
      </div>
    </div>
  );
}

export function BehaviourLane({ snapshotId }: { snapshotId: string }) {
  const lane = useBehaviour(snapshotId);
  const [params, setParams] = useSearchParams();
  const open = params.get("candidate");
  const choose = (ref: string | null) =>
    setParams((prev) => {
      const next = new URLSearchParams(prev);
      if (ref === null) next.delete("candidate");
      else next.set("candidate", ref);
      return next;
    });
  return (
    <QueryState query={lane}>
      {(l) => {
        const found = l.detectors.flatMap((d) => d.candidates.map((c) => [d, c] as const)).find(([, c]) => c.ref === open);  // prettier-ignore
        return (
          <div className="flex min-h-0 gap-3">
            <section aria-label="Behaviour lane" className="min-w-0 flex-1 space-y-2 text-xs">
              <ScanState lane={l} />
              {l.result && (
                <p className="text-fg-dim">
                  Profile {l.result.profile["id"]} {l.result.profile["version"]} · read-model generation {l.result.generation} ·
                  finished {l.result.finished_at ? receiptTime(l.result.finished_at) : "?"}. Strength is each rule's own;
                  severity is the replay's and does not apply.
                </p>
              )}
              {l.detectors.length > 0 && <Tested detectors={l.detectors} />}
              {l.detectors.length > 0 && <DetectorRows detectors={l.detectors} open={open} onOpen={choose} />}
              <RunScan key={l.result?.job_id ?? "none"} snapshotId={snapshotId} lane={l} />
              {l.result && <Workbench snapshotId={snapshotId} lane={l} />}
            </section>
            {found && <CandidateCard snapshotId={snapshotId} detector={found[0]} candidate={found[1]} generation={l.result!.generation} onClose={() => choose(null)} />}
          </div>
        );
      }}
    </QueryState>
  );
}
