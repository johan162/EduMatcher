/**
 * A finding's or candidate's review disposition (design §4.3, AG31): its
 * current state in words, every earlier one (superseded, never deleted),
 * and a form to set a new one with its reason. "Explained" changes no
 * threshold and removes nothing: it is a reviewer's statement.
 */
import { useState } from "react";
import { DISPOSITION_STATES } from "@/api/schemas";
import { useDisposition, useSetDisposition } from "@/api/queries";
import { receiptTime } from "@/lib/time";

export const STATE_NAMES: Record<string, string> = {
  unreviewed: "Unreviewed",
  in_review: "In review",
  explained: "Explained",
  needs_follow_up: "Needs follow-up",
  escalated: "Escalated",
};

interface Props {
  snapshotId: string;
  kind: "finding" | "candidate";
  subjectRef: string;
}

export function DispositionPanel({ snapshotId, kind, subjectRef }: Props) {
  const current = useDisposition(snapshotId, kind, subjectRef);
  const save = useSetDisposition();
  const [state, setState] = useState<string>("in_review");
  const [reason, setReason] = useState("");
  const history = current.data?.history ?? [];
  return (
    <section aria-label="Review" className="space-y-1.5">
      <p>
        State: <strong>{STATE_NAMES[current.data?.state ?? "unreviewed"]}</strong>
        {history[0] && (
          <span className="text-fg-dim">
            {" "}
            · {history[0].reviewer}, {receiptTime(history[0].at)}
          </span>
        )}
      </p>
      <form
        className="flex flex-col gap-1"
        onSubmit={(e) => {
          e.preventDefault();
          save.mutate(
            { snapshot_id: snapshotId, subject: { kind, ref: subjectRef }, state, reason: reason.trim() },
            { onSuccess: () => setReason("") },
          );
        }}
      >
        <label className="flex items-center gap-1">
          <span className="text-fg-dim">New state</span>
          <select value={state} onChange={(e) => setState(e.target.value)} className="rounded border border-line bg-raised px-1">
            {DISPOSITION_STATES.map((s) => (
              <option key={s} value={s}>
                {STATE_NAMES[s]}
              </option>
            ))}
          </select>
        </label>
        <label className="flex flex-col gap-0.5">
          <span className="text-fg-dim">Reason (required)</span>
          <textarea value={reason} onChange={(e) => setReason(e.target.value)} rows={2} className="rounded border border-line bg-raised px-1" />
        </label>
        <span>
          <button type="submit" disabled={!reason.trim() || save.isPending} className="rounded bg-raised px-2 py-0.5 hover:bg-elevated disabled:opacity-60">
            Set disposition
          </button>
          {save.isError && <span role="alert" className="ml-2 text-ask">{String((save.error as Error).message)}</span>}
        </span>
      </form>
      {history.length > 0 && (
        <ol aria-label="Disposition history" className="space-y-0.5 text-fg-dim">
          {history.map((h) => (
            <li key={h.id} className={h.superseded_by ? "line-through decoration-fg-faint" : ""}>
              {STATE_NAMES[h.state]} · {h.reviewer} · {receiptTime(h.at)}: {h.reason}
              {h.superseded_by && <span className="sr-only"> (superseded)</span>}
            </li>
          ))}
        </ol>
      )}
    </section>
  );
}
