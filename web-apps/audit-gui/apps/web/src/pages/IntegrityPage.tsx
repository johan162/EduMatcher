/**
 * Integrity & Coverage (design §9.7): what can be trusted in the snapshot,
 * as the four kinds of confidence of design §2.2, each its own section and
 * never one badge: integrity (manifest, files, the latest verify), coverage
 * (runs, the gap map, what the replay could not read), link confidence and
 * behavioural strength (R2). Also clock warnings, re-run and queue
 * eligibility with the earliest missing prerequisite, and the read model.
 *
 * The page opens on one read-model generation and keeps it in the address
 * bar: a rebuild never changes what an open view shows. A newer generation
 * is offered, and switching to it is the reader's choice.
 */
import { useEffect, useState, type ReactNode } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { useSearchParams } from "react-router-dom";
import { useCoverage, useJob, useResult, useSubmitJob } from "@/api/queries";
import { RerunContent, type CoverageT, type EligibilityT, type GapT } from "@/api/schemas";
import { PinButton } from "@/components/basket/Basket";
import { EmptyState } from "@/components/shared/EmptyState";
import { ErrorPanel, describeError } from "@/components/shared/QueryState";
import { TableSkeleton } from "@/components/shared/Skeleton";
import { receiptTime } from "@/lib/time";
import { useSnapshotStore } from "@/store/useSnapshotStore";

const STATE_TEXT: Record<CoverageT["integrity"]["state"], string> = {
  absent: "No manifest",
  checked_unanchored: "Checked, unanchored",
  checked_anchored: "Checked, anchored",
  failed: "Failed",
};
const PREREQUISITE_MARK = { met: "✓", missing: "✗", unknown: "?" } as const;
const ACTIVE = new Set(["queued", "running"]);

export function IntegrityPage() {
  const snapshotId = useSnapshotStore((s) => s.snapshotId);
  if (!snapshotId) {
    return (
      <div className="space-y-3">
        <h1 className="text-lg font-semibold">Integrity &amp; Coverage</h1>
        <EmptyState title="No snapshot pinned" hint="Choose an evidence collection in the top bar first." />
      </div>
    );
  }
  return <Integrity snapshotId={snapshotId} />;
}

function Integrity({ snapshotId }: { snapshotId: string }) {
  const [params, setParams] = useSearchParams();
  const raw = params.get("generation");
  const generation = raw && /^\d+$/.test(raw) ? Number(raw) : null;
  const coverage = useCoverage(snapshotId, generation);
  const data = coverage.data;

  // Open on the current generation, then stay on it (design §9.7).
  useEffect(() => {
    if (generation === null && data) {
      setParams((prev) => new URLSearchParams({ ...Object.fromEntries(prev), generation: String(data.generation) }), { replace: true });  // prettier-ignore
    }
  }, [generation, data, setParams]);

  const show = (g: number) =>
    setParams((prev) => new URLSearchParams({ ...Object.fromEntries(prev), generation: String(g) }));

  return (
    <section aria-label="Integrity & Coverage" className="space-y-4 text-sm">
      <div className="flex flex-wrap items-center gap-3">
        <h1 className="text-lg font-semibold">Integrity &amp; Coverage</h1>
        <button type="button" onClick={() => void coverage.refetch()} className="rounded bg-raised px-2 py-0.5 text-xs hover:bg-elevated">
          Check for a newer read model
        </button>
      </div>
      <p className="text-xs text-fg-dim">
        Four kinds of confidence, each on its own: no single badge stands for them all. Integrity is about the bytes,
        coverage about what was recorded, link confidence about how the replay tied facts together, behavioural strength
        about detector rules.
      </p>
      {coverage.isError ? (
        <ErrorPanel error={coverage.error} onRetry={() => void coverage.refetch()} />
      ) : !data ? (
        <TableSkeleton rows={6} columns={4} />
      ) : (
        <>
          {data.current_generation !== null && data.current_generation > data.generation && (
            <div role="status" aria-label="Newer read model" className="flex items-center gap-2 rounded border border-halt/50 bg-halt/10 px-3 py-1.5 text-xs">
              A newer read model (generation {data.current_generation}) is published. This view stays on generation{" "}
              {data.generation} until you choose.
              <button type="button" onClick={() => show(data.current_generation!)} className="rounded bg-raised px-2 py-0.5 hover:bg-elevated">
                Show generation {data.current_generation}
              </button>
            </div>
          )}
          <IntegritySection snapshotId={snapshotId} data={data} />
          <CoverageSection data={data} />
          <LinksSection data={data} />
          <Section title="Behavioural strength">
            <p>
              {data.behaviour.available
                ? `${data.behaviour.detail}. Each rule's strength and escalation are in Findings › Behaviour.`
                : `Not available (${data.behaviour.reason}): ${data.behaviour.detail}.`}{" "}
              It is neither link confidence nor a probability of misconduct.
            </p>
          </Section>
          <ClocksSection data={data} />
          <EligibilitySection snapshotId={snapshotId} data={data} />
          <ReadModelSection snapshotId={snapshotId} data={data} />
        </>
      )}
    </section>
  );
}

function Section({ title, children }: { title: string; children: ReactNode }) {
  return (
    <section aria-label={title} className="space-y-2 rounded border border-line bg-panel p-3">
      <h2 className="font-semibold">{title}</h2>
      {children}
    </section>
  );
}

function where(file: string | null | undefined, line: number | null | undefined): string {
  return file ? `${file}:${line ?? "?"}` : "";
}

/** A job the page started, followed until it ends; then the page's data is re-read. */
function useFollowedJob(snapshotId: string) {
  const [jobId, setJobId] = useState<string | null>(null);
  const job = useJob(jobId);
  const client = useQueryClient();
  const state = jobId ? job.data?.state : undefined;
  useEffect(() => {
    if (state && !ACTIVE.has(state)) {
      void client.invalidateQueries({ queryKey: ["audit", "coverage", snapshotId] });
    }
  }, [state, client, snapshotId]);
  return { jobId, setJobId, job: jobId ? job : null };
}

function JobLine({ job }: { job: ReturnType<typeof useJob> | null }) {
  if (!job) return null;
  if (job.isError) return <span role="alert" className="text-ask">{describeError(job.error)}</span>;
  const d = job.data;
  if (!d) return null;
  return (
    <span className={d.state === "failed" || d.state === "unavailable" ? "text-ask" : "text-fg-dim"}>
      {d.kind} {d.state}
      {d.stage ? `: ${d.stage}` : ""}
      {d.reason ? ` (${d.reason})` : ""}
    </span>
  );
}

function IntegritySection({ snapshotId, data }: { snapshotId: string; data: CoverageT }) {
  const { integrity } = data;
  const m = integrity.manifest;
  const submit = useSubmitJob();
  const followed = useFollowedJob(snapshotId);
  const verify = integrity.verify;
  return (
    <Section title="Integrity">
      <p>
        <span data-testid="integrity-state" className={`font-semibold ${integrity.state === "failed" ? "text-ask" : ""}`}>
          {STATE_TEXT[integrity.state]}
        </span>
      </p>
      <ul className="list-disc pl-5 text-xs">
        {m.chain_ok === null ? (
          <li>No evidence manifest: no day has been archived yet.</li>
        ) : (
          <>
            <li>Hash chain: {m.chain_ok ? "every entry links to the one before" : "broken"}</li>
            <li>Archives: {m.content_ok ? "every current day matches its archive" : "an archive differs from its entry"}</li>
            <li>
              Anchor: {m.anchored ? `checked against ${m.anchor ?? "a kept copy"}` : "none: no copy of the head hash is kept off this host, so a rewritten chain would not show"}
              {m.head_sha256 && <span className="font-mono"> (head {m.head_sha256.slice(0, 12)}…)</span>}
            </li>
            {m.checked_at && <li>Checked {receiptTime(m.checked_at)} (when pinned)</li>}
          </>
        )}
        {m.problems.map((p, i) => (
          <li key={i} className="text-ask">
            {p.kind} problem{p.day ? ` on ${p.day}` : ""}: {p.message}
          </li>
        ))}
        <li className={integrity.sources.state === "failed" ? "text-ask" : ""}>
          Retained files now:{" "}
          {integrity.sources.state === "ok" ? "as pinned (size and time)" : `${integrity.sources.reason}: ${integrity.sources.detail}`}
        </li>
      </ul>
      <div className="flex flex-wrap items-center gap-2 text-xs">
        <span>
          {verify === null
            ? "No verify has run since the snapshot was pinned."
            : verify.state !== "succeeded"
              ? `Last verify ${verify.state}${verify.reason ? ` (${verify.reason})` : ""}.`
              : verify.changed.length || verify.missing.length
                ? `Last verify at ${receiptTime(verify.checked_at ?? "")}: changed ${verify.changed.join(", ") || "none"}; missing ${verify.missing.join(", ") || "none"}.`
                : `Last verify at ${receiptTime(verify.checked_at ?? "")}: every pinned file matches its pinned hash.`}
        </span>
        <button
          type="button"
          disabled={submit.isPending}
          onClick={() =>
            submit.mutate({ kind: "verify", snapshot_id: snapshotId }, { onSuccess: (job) => followed.setJobId(job.job_id) })
          }
          className="rounded bg-raised px-2 py-0.5 hover:bg-elevated"
        >
          Verify now
        </button>
        <JobLine job={followed.job} />
      </div>
      <table aria-label="Pinned files" className="w-full text-xs">
        <thead>
          <tr className="text-left text-fg-dim">
            <th>File</th>
            <th>Kind</th>
            <th>Day</th>
            <th>Bytes read</th>
            <th>SHA-256</th>
          </tr>
        </thead>
        <tbody>
          {integrity.files.map((f) => (
            <tr key={f.name}>
              <td className="font-mono">{f.name}</td>
              <td>{f.kind}</td>
              <td>{f.day ?? "—"}</td>
              <td>
                {f.cutoff.toLocaleString("en-US")}
                {f.torn_bytes > 0 && ` (+${f.torn_bytes} torn)`}
              </td>
              <td className="font-mono">{f.sha256.slice(0, 16)}…</td>
            </tr>
          ))}
        </tbody>
      </table>
      {integrity.days.length > 0 && (
        <table aria-label="Days" className="w-full text-xs">
          <thead>
            <tr className="text-left text-fg-dim">
              <th>Day</th>
              <th>State</th>
              <th>Archive matches</th>
            </tr>
          </thead>
          <tbody>
            {integrity.days.map((d) => (
              <tr key={d.day}>
                <td>{d.day}</td>
                <td>{d.state}</td>
                <td>{d.content_ok === null ? "—" : d.content_ok ? "yes" : "no"}</td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </Section>
  );
}

function scope(g: GapT): string {
  if (g.topics === null) return "unknown: a lost message's topic never spoke again";
  return Object.entries(g.topics)
    .map(([t, n]) => `${t} ${n}`)
    .join(", ");
}

function CoverageSection({ data }: { data: CoverageT }) {
  const c = data.coverage;
  const evidence = Object.entries(c.evidence);
  return (
    <Section title="Coverage">
      <p className="text-xs">
        {c.first_ts && c.last_ts ? `${receiptTime(c.first_ts)} – ${receiptTime(c.last_ts)}` : "no records"} (receipt
        clock) · {c.entries.toLocaleString("en-US")} records
        {c.torn_bytes > 0 && ` · a partial last line (${c.torn_bytes} bytes) left out`}
      </p>
      <table aria-label="Engine runs" className="w-full text-xs">
        <thead>
          <tr className="text-left text-fg-dim">
            <th>Run</th>
            <th>Started</th>
            <th>Records</th>
            <th>Ordering</th>
            <th>Configuration</th>
          </tr>
        </thead>
        <tbody>
          {c.runs.map((r) => (
            <tr key={r.run}>
              <td>
                {r.run}
                {r.run_seq !== null && ` (run_seq ${r.run_seq})`}
              </td>
              <td>{r.started_ts ? receiptTime(r.started_ts) : "before the trail (no startup)"}</td>
              <td>{r.records.toLocaleString("en-US")}</td>
              <td>{r.ordering}</td>
              <td className="font-mono">{r.config_sha256 ? `${r.config_sha256.slice(0, 12)}…` : "not recorded"}</td>
            </tr>
          ))}
        </tbody>
      </table>
      {c.gaps.length === 0 ? (
        <p className="text-xs">Gap map: no break in the engine-wide sequence.</p>
      ) : (
        <table aria-label="Gap map" className="w-full text-xs">
          <thead>
            <tr className="text-left text-fg-dim">
              <th>Run</th>
              <th>Sequence</th>
              <th>Lost</th>
              <th>Between</th>
              <th>At</th>
              <th>Scope</th>
              <th>Affects</th>
              <th>
                <span className="sr-only">Pin</span>
              </th>
            </tr>
          </thead>
          <tbody>
            {c.gaps.map((g) => (
              <tr key={`${g.run}-${g.after_eseq}`} className="align-top">
                <td>{g.run}</td>
                <td>
                  {g.kind === "gap" ? `${g.after_eseq} → ${g.next_eseq}` : `${g.after_eseq} then ${g.next_eseq} (goes back)`}
                </td>
                <td>{g.missing}</td>
                <td>
                  {receiptTime(g.before_ts)} – {receiptTime(g.after_ts)}
                </td>
                <td className="font-mono">{where(g.file, g.line)}</td>
                <td className={g.topics === null ? "text-ask" : ""}>{scope(g)}</td>
                <td>{g.affects.join(", ")}</td>
                <td>
                  <PinButton
                    offer={false}
                    item={{
                      kind: "gap",
                      ref: `${g.run}:${g.after_eseq}`,
                      label: `Gap ${g.after_eseq} → ${g.next_eseq} (run ${g.run}, ${g.missing} lost)`,
                      path: `/integrity?generation=${data.generation}`,
                      generation: data.generation,
                    }}
                  />
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
      <EvidenceTable label="Evidence findings" rows={evidence} />
    </Section>
  );
}

function EvidenceTable({ label, rows }: { label: string; rows: [string, CoverageT["clocks"][string]][] }) {
  return (
    <table aria-label={label} className="w-full text-xs">
      <thead>
        <tr className="text-left text-fg-dim">
          <th>Code</th>
          <th>Count</th>
          <th>First</th>
        </tr>
      </thead>
      <tbody>
        {rows.map(([code, e]) => (
          <tr key={code} className={e.count ? "" : "text-fg-dim"}>
            <td className="font-mono">{code}</td>
            <td>{e.count}</td>
            <td>
              {e.first
                ? `${receiptTime(e.first.receipt_ts)} · ${e.first.detail} · ${where(e.first.source.file, e.first.source.line)}`
                : "—"}
            </td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}

function LinksSection({ data }: { data: CoverageT }) {
  const l = data.links;
  return (
    <Section title="Link confidence">
      <p className="text-xs">
        How the replay tied facts together, as it states each link. {l.with_envelope.toLocaleString("en-US")} of{" "}
        {l.records.toLocaleString("en-US")} records carry a causal envelope.
      </p>
      <table aria-label="Links by confidence" className="text-xs">
        <tbody>
          {Object.entries(l.by_confidence).map(([confidence, n]) => (
            <tr key={confidence}>
              <th scope="row" className="pr-3 text-left font-mono">
                {confidence}
              </th>
              <td>{n.toLocaleString("en-US")}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </Section>
  );
}

function ClocksSection({ data }: { data: CoverageT }) {
  return (
    <Section title="Clocks">
      <EvidenceTable label="Clock warnings" rows={Object.entries(data.clocks)} />
    </Section>
  );
}

function Prerequisites({ name, e }: { name: string; e: EligibilityT }) {
  const earliest = e.prerequisites.find((p) => p.id === e.earliest_missing);
  return (
    <div className="space-y-1 text-xs">
      <p>
        <span className="font-semibold">{name}:</span> {e.eligible ? "eligible" : "not eligible"}
      </p>
      {earliest && (
        <p data-testid={`${name === "Re-run" ? "rerun" : "queue"}-earliest`} className="text-ask">
          Earliest missing: {earliest.label}. {earliest.detail}
          {earliest.at && ` (${receiptTime(earliest.at)}${earliest.file ? `, ${where(earliest.file, earliest.line)}` : ""})`}
        </p>
      )}
      <ul className="pl-1">
        {e.prerequisites.map((p) => (
          <li key={p.id} className={p.state === "met" ? "" : "text-ask"}>
            <span aria-hidden="true">{PREREQUISITE_MARK[p.state]}</span> {p.label}
            <span className="sr-only"> ({p.state})</span>
            {p.state !== "met" && p.detail && <span className="text-fg-dim"> — {p.detail}</span>}
          </li>
        ))}
      </ul>
    </div>
  );
}

function EligibilitySection({ snapshotId, data }: { snapshotId: string; data: CoverageT }) {
  const rerun = data.eligibility["rerun"];
  const queue = data.eligibility["queue"];
  const earliest = rerun?.prerequisites.find((p) => p.id === rerun.earliest_missing);
  const submit = useSubmitJob();
  const followed = useFollowedJob(snapshotId);
  return (
    <Section title="Re-run and queue">
      {rerun && <Prerequisites name="Re-run" e={rerun} />}
      {queue && <Prerequisites name="Exact queue" e={queue} />}
      <div className="flex flex-wrap items-center gap-2 text-xs">
        <button
          type="button"
          disabled={!rerun?.eligible || submit.isPending || (followed.job?.data ? ACTIVE.has(followed.job.data.state) : false)}
          title={rerun?.eligible ? "Re-execute the snapshot's commands through a fresh engine, in the worker" : `Not eligible: ${earliest?.detail ?? "unknown"}`}  // prettier-ignore
          onClick={() => submit.mutate({ kind: "rerun", snapshot_id: snapshotId }, { onSuccess: (job) => followed.setJobId(job.job_id) })}  // prettier-ignore
          className="rounded bg-raised px-2 py-0.5 hover:bg-elevated disabled:opacity-60"
        >
          Request re-run
        </button>
        <JobLine job={followed.job} />
        {followed.job?.data?.detail && followed.job.data.state !== "succeeded" && (
          <span className="text-fg-dim">{followed.job.data.detail}</span>
        )}
      </div>
      {followed.job?.data?.state === "succeeded" && <RerunVerdict jobId={followed.job.data.job_id} />}
      <p className="text-xs text-fg-dim">
        {rerun?.eligible
          ? "A re-run feeds every recorded command to a fresh engine and compares what it publishes with what was recorded. Agreement is with this engine build and the recorded inputs, not proof of no exchange bug."
          : "A re-run needs every prerequisite above; the first missing one is named."}
      </p>
    </Section>
  );
}

/** A succeeded re-run's verdict, its first divergence, and its versions. */
function RerunVerdict({ jobId }: { jobId: string }) {
  const result = useResult(jobId);
  if (result.isError) return <ErrorPanel error={result.error} />;
  if (!result.data) return null;
  const parsed = RerunContent.safeParse(result.data.content);
  if (!parsed.success) return <p className="text-ask">The re-run's result does not match this version of the audit GUI.</p>;  // prettier-ignore
  const r = parsed.data;
  const first = r.first_divergence;
  return (
    <div data-testid="rerun-verdict" className={`space-y-0.5 text-xs ${r.verdict === "agree" ? "" : "text-ask"}`}>
      <p>
        {r.verdict === "agree"
          ? `The re-run agrees with the recording: ${r.commands} commands, every output the same.`
          : `The re-run differs from the recording (${Object.entries(r.checks).filter(([, c]) => c.count).map(([id, c]) => `${id} ${c.count}`).join(", ")}).`}
      </p>
      {first && (
        <p>
          First divergence: {first.check} at {receiptTime(first.ts)}
          {first.symbols ? ` on ${first.symbols.join(", ")}` : " (every symbol)"}, input {first.step}.
        </p>
      )}
      <p className="text-fg-dim">
        {r.book.checked ? "The persisted book compared." : `The persisted book not compared: ${r.book.reason}.`} Run made with{" "}
        {r.versions.run}, re-run with {r.versions.rerun}.
      </p>
    </div>
  );
}

function ReadModelSection({ snapshotId, data }: { snapshotId: string; data: CoverageT }) {
  const i = data.index;
  const submit = useSubmitJob();
  const followed = useFollowedJob(snapshotId);
  return (
    <Section title="Read model">
      <ul className="text-xs">
        <li>
          Generation <span data-testid="generation">{i.generation}</span>
          {i.built_at && `, built ${receiptTime(i.built_at)}`}
          {i.records !== null && ` from ${i.records.toLocaleString("en-US")} records`}
        </li>
        <li>
          Built by {i.version ?? "?"} (index rules {i.rules_version ?? "?"}, detection{" "}
          <span className="font-mono">{i.detection ?? "?"}</span>)
        </li>
        <li className={i.stale ? "text-ask" : ""}>
          {i.stale ? `Stale: ${i.stale_reason}` : "Current for this gateway's version, rules and detection."}
        </li>
      </ul>
      <div className="flex items-center gap-2 text-xs">
        <button
          type="button"
          disabled={submit.isPending}
          onClick={() =>
            submit.mutate(
              { kind: "prepare", snapshot_id: snapshotId, options: { force: true } },
              { onSuccess: (job) => followed.setJobId(job.job_id) },
            )
          }
          className="rounded bg-raised px-2 py-0.5 hover:bg-elevated"
        >
          Rebuild
        </button>
        <span className="text-fg-dim">A rebuild publishes a new generation; this view stays on its own.</span>
        <JobLine job={followed.job} />
      </div>
    </Section>
  );
}
