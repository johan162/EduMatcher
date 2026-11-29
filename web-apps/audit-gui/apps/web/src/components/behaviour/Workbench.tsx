/**
 * The threshold workbench (design §4.4; AG32): re-run one detector of the
 * lane's profile over this and other pinned snapshots at several values of
 * one parameter (a `threshold_sweep` job), and show the candidate counts
 * beside the labelled hit/miss counts. Every value is a new profile
 * version; nothing is rewritten. "Scan with this version" runs a new scan
 * with the whole profile at that value.
 */
import { useState } from "react";
import { useJob, useResult, useSubmitJob } from "@/api/queries";
import { SweepResult, type BehaviourT, type SweepResultT } from "@/api/schemas";
import { profileOf } from "./profile";

const button = "rounded bg-raised px-2 py-0.5 hover:bg-elevated disabled:opacity-60";
const field = "rounded border border-line bg-raised px-1";

function parse(raw: string, like: unknown): (string | number)[] {
  return raw
    .split(",")
    .map((x) => x.trim())
    .filter(Boolean)
    .map((x) => (typeof like === "string" ? x : Number(x)));
}

const dash = (n: number | null) => (n === null ? "—" : String(n));

function Table({ sweep, onScan }: { sweep: SweepResultT; onScan: (version: SweepResultT["values"][number]) => void }) {
  return (
    <table aria-label="Sweep" className="w-full text-left">
      <thead className="text-fg-dim">
        <tr>
          <th className="font-normal">{sweep.parameter}</th>
          <th className="font-normal">Version</th>
          <th className="font-normal">Candidates</th>
          <th className="font-normal">Escalated</th>
          <th className="font-normal">Labels found</th>
          <th className="font-normal">Missed</th>
          <th className="font-normal">False groups</th>
          <th className="font-normal">Not completed</th>
          <th>
            <span className="sr-only">Scan</span>
          </th>
        </tr>
      </thead>
      <tbody>
        {sweep.values.map((v) => {
          const t = v.totals;
          const base = JSON.stringify(v.value) === JSON.stringify(sweep.base.value);
          return (
            <tr key={v.profile.version} className="border-t border-line align-top">
              <td className="font-mono">
                {String(v.value)}
                {base && <span className="text-fg-dim"> (base)</span>}
              </td>
              <td className="font-mono">{v.profile.version}</td>
              <td>{dash(t.groups)}</td>
              <td>{dash(t.escalated)}</td>
              <td>{t.labels === null ? "unlabelled" : `${t.found} of ${t.labels}`}</td>
              <td>{dash(t.missed)}</td>
              <td>{dash(t.false_groups)}</td>
              <td>{t.sessions_not_completed}</td>
              <td>
                <button type="button" className={button} onClick={() => onScan(v)}>
                  Scan with this version
                </button>
                <details>
                  <summary className="cursor-pointer text-fg-dim">Per snapshot</summary>
                  <ul>
                    {v.snapshots.map((s) => (
                      <li key={s.snapshot_id}>
                        <span className="font-mono">{s.snapshot_id}</span>
                        {s.scenario && <strong className="ml-1">labelled scenario {s.scenario}</strong>}: {s.state}
                        {s.reason && ` (${s.reason})`}, {dash(s.groups)} candidate(s)
                        {s.labels !== null && `, ${s.found} of ${s.labels} label(s) found, ${s.false_groups} false`}
                      </li>
                    ))}
                  </ul>
                </details>
              </td>
            </tr>
          );
        })}
      </tbody>
    </table>
  );
}

export function Workbench({ snapshotId, lane }: { snapshotId: string; lane: BehaviourT }) {
  const profile = profileOf(lane)!;
  const detectors = profile["detectors"] as Record<string, Record<string, unknown>>;
  const ids = Object.keys(detectors).sort();
  const [detector, setDetector] = useState(ids[0] ?? "");
  const params = Object.keys(detectors[detector] ?? {});
  const [parameter, setParameter] = useState(params[0] ?? "");
  const current = detectors[detector]?.[parameter];
  const [values, setValues] = useState("");
  const [others, setOthers] = useState("");
  const [jobId, setJobId] = useState<string | null>(null);
  const submit = useSubmitJob();
  const scan = useSubmitJob();
  const job = useJob(jobId);
  const result = useResult(job.data?.state === "succeeded" ? jobId : null);
  const parsed = result.data ? SweepResult.safeParse(result.data.content) : null;
  const run = () =>
    submit.mutate(
      {
        kind: "threshold_sweep",
        snapshot_id: snapshotId,
        options: {
          profile,
          detector,
          parameter,
          values: parse(values, current),
          snapshots: others.split(",").map((x) => x.trim()).filter(Boolean),  // prettier-ignore
        },
      },
      { onSuccess: (j) => setJobId(j.job_id) },
    );
  const scanWith = (v: SweepResultT["values"][number]) =>
    scan.mutate({
      kind: "scan",
      snapshot_id: snapshotId,
      options: { profile: { ...profile, version: v.profile.version, detectors: { ...detectors, ...v.profile.detectors } } },
    });
  return (
    <section aria-label="Threshold workbench" className="space-y-1 rounded border border-line p-2">
      <h2 className="font-semibold">Threshold workbench</h2>
      <p className="text-fg-dim">
        Re-runs one detector of this profile at several values of one parameter, over this snapshot and any others you
        name (labelled scenario sessions are scored against their labels). Each value is a new profile version; no
        result is rewritten.
      </p>
      <div className="flex flex-wrap items-end gap-2">
        <label className="flex flex-col gap-0.5">
          <span className="text-fg-dim">Detector</span>
          <select
            value={detector}
            onChange={(e) => {
              setDetector(e.target.value);
              setParameter(Object.keys(detectors[e.target.value] ?? {})[0] ?? "");
            }}
            className={field}
          >
            {ids.map((d) => (
              <option key={d}>{d}</option>
            ))}
          </select>
        </label>
        <label className="flex flex-col gap-0.5">
          <span className="text-fg-dim">Parameter</span>
          <select value={parameter} onChange={(e) => setParameter(e.target.value)} className={field}>
            {params.map((p) => (
              <option key={p}>{p}</option>
            ))}
          </select>
        </label>
        <label className="flex flex-col gap-0.5">
          <span className="text-fg-dim">Values (comma-separated; now {String(current)})</span>
          <input value={values} onChange={(e) => setValues(e.target.value)} className={`${field} font-mono`} />
        </label>
        <label className="flex flex-col gap-0.5">
          <span className="text-fg-dim">Other snapshots (ids)</span>
          <input value={others} onChange={(e) => setOthers(e.target.value)} className={`${field} font-mono`} />
        </label>
        <button type="button" className={button} disabled={parse(values, current).length < 2 || submit.isPending} onClick={run}>
          Sweep
        </button>
      </div>
      {submit.error && <p role="alert" className="text-ask">{(submit.error as Error).message}</p>}
      {job.data && job.data.state !== "succeeded" && (
        <p role="status">
          Sweep {job.data.job_id}: {job.data.state}
          {job.data.stage && ` (${job.data.stage})`}
          {job.data.reason && `, ${job.data.reason}: ${job.data.detail ?? ""}`}
        </p>
      )}
      {parsed && !parsed.success && <p role="alert">The sweep's result has an unexpected shape.</p>}
      {parsed?.success && <Table sweep={parsed.data} onScan={scanWith} />}
      {scan.data && <p role="status">Scan {scan.data.job_id} queued with the new version; the lane shows it when it finishes.</p>}
    </section>
  );
}
