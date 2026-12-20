/**
 * An archive-producing job (an `export` or a `debrief`), followed: its
 * state, its reason when it did not succeed, and once done the archive's
 * hash, redactions and cuts, with Download. The archive is fetched with the
 * key in a header, never in a URL.
 */
import { useState } from "react";
import { apiDownload } from "@/api/apiFetch";
import { useJob, useResult } from "@/api/queries";
import { ExportContent } from "@/api/schemas";

export function JobArchive({ jobId }: { jobId: string | null }) {
  const job = useJob(jobId);
  const result = useResult(job.data?.state === "succeeded" ? jobId : null);
  const [failed, setFailed] = useState<string | null>(null);
  const parsed = result.data ? ExportContent.safeParse(result.data.content) : null;
  const done = parsed?.success ? parsed.data : null;
  const d = job.data;
  const download = async () => {
    if (!jobId || !done) return;
    try {
      const blob = await apiDownload(`/api/v1/audit/exports/${encodeURIComponent(jobId)}`);
      const url = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = url;
      a.download = `${done.snapshot_id}-${jobId}-${done.format}.zip`;
      a.click();
      URL.revokeObjectURL(url);
    } catch (err) {
      setFailed(err instanceof Error ? err.message : String(err));
    }
  };
  return (
    <>
      {d && (d.state === "queued" || d.state === "running") && (
        <p className="text-fg-dim">
          {d.kind} {d.state}
          {d.stage ? `: ${d.stage}` : ""}
        </p>
      )}
      {d && (d.state === "failed" || d.state === "unavailable" || d.state === "cancelled") && (
        <p role="alert" className="text-ask">
          The {d.kind} is {d.state}
          {d.reason ? ` (${d.reason})` : ""}
          {d.detail ? `: ${d.detail}` : ""}.
        </p>
      )}
      {done && (
        <div data-testid="export-done" className="space-y-0.5">
          <p>
            {done.format} of generation {done.generation}: {done.members.length} files,{" "}
            {done.archive.bytes.toLocaleString("en-US")} bytes, SHA-256{" "}
            <span className="font-mono">{done.archive.sha256.slice(0, 12)}…</span>
          </p>
          <p className="text-fg-dim">
            Redacted: {done.redactions.length ? done.redactions.map((r) => `${r.rule} ${r.count}`).join(", ") : "nothing"}.
          </p>
          {done.truncations.length > 0 && (
            <p className="text-halt">Cut: {done.truncations.map((t) => `${t.what}, ${t.kept} of ${t.total}`).join("; ")}.</p>
          )}
          <button type="button" onClick={() => void download()} className="rounded bg-raised px-2 py-0.5 hover:bg-elevated">
            Download
          </button>
        </div>
      )}
      {failed && (
        <p role="alert" className="text-ask">
          {failed}
        </p>
      )}
    </>
  );
}
