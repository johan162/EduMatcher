/**
 * Investigations (design §9.1 Conclude, §9.8; AG31): review cases. A case
 * has a title, a question and an owner; it holds evidence-basket items and
 * candidates with the snapshots they come from, each finding's and
 * candidate's current disposition, notes, and its change log. Nothing is
 * deleted: a removed item stays, marked. The open case is in the address
 * (`case`), so a link reopens it.
 */
import { useState } from "react";
import { useSearchParams } from "react-router-dom";
import { useAddCaseNote, useCase, useCases, useCreateCase, useRemoveCaseItem, useReviewLog, useUpdateCase } from "@/api/queries";
import { QueryState } from "@/components/shared/QueryState";
import { STATE_NAMES } from "@/components/review/DispositionPanel";
import { receiptTime } from "@/lib/time";

const ACTIONS: Record<string, string> = {
  "disposition.set": "set a disposition",
  "case.create": "opened the case",
  "case.update": "changed the case",
  "case.item_add": "added an item",
  "case.item_remove": "removed an item",
  "case.note": "added a note",
};

const button = "rounded bg-raised px-2 py-0.5 hover:bg-elevated disabled:opacity-60";
const field = "rounded border border-line bg-raised px-1";

function NewCase({ onCreated }: { onCreated: (caseId: string) => void }) {
  const create = useCreateCase();
  const [title, setTitle] = useState("");
  const [question, setQuestion] = useState("");
  return (
    <form
      aria-label="New case"
      className="flex flex-col gap-1 rounded border border-line p-2 text-xs"
      onSubmit={(e) => {
        e.preventDefault();
        create.mutate({ title: title.trim(), question: question.trim() }, { onSuccess: (c) => onCreated(c.case_id) });
      }}
    >
      <label className="flex flex-col gap-0.5">
        <span className="text-fg-dim">Title</span>
        <input value={title} onChange={(e) => setTitle(e.target.value)} className={field} />
      </label>
      <label className="flex flex-col gap-0.5">
        <span className="text-fg-dim">Question</span>
        <textarea value={question} onChange={(e) => setQuestion(e.target.value)} rows={2} className={field} />
      </label>
      <span>
        <button type="submit" disabled={!title.trim() || !question.trim() || create.isPending} className={button}>
          Open case
        </button>
      </span>
    </form>
  );
}

function CaseDetail({ caseId }: { caseId: string }) {
  const one = useCase(caseId);
  const log = useReviewLog(caseId);
  const update = useUpdateCase();
  const remove = useRemoveCaseItem();
  const addNote = useAddCaseNote();
  const [note, setNote] = useState("");
  return (
    <QueryState query={one}>
      {(c) => (
        <section aria-label={`Case ${c.title}`} className="space-y-3 text-xs">
          <header className="space-y-0.5">
            <h2 className="text-sm font-semibold">{c.title}</h2>
            <p>{c.question}</p>
            <p className="text-fg-dim">
              {c.status === "open" ? "Open" : "Closed"} · owner {c.owner} · opened {receiptTime(c.created_at)} · changed {receiptTime(c.updated_at)}
            </p>
            <button type="button" className={button} onClick={() => update.mutate({ caseId, changes: { status: c.status === "open" ? "closed" : "open" } })}>
              {c.status === "open" ? "Close the case" : "Reopen the case"}
            </button>
          </header>
          <section aria-label="Items" className="space-y-1">
            <h3 className="font-semibold">Items</h3>
            {c.items.length === 0 ? (
              <p className="text-fg-dim">None yet: add the evidence basket from its rail.</p>
            ) : (
              <table aria-label="Case items" className="w-full text-left">
                <thead className="text-fg-dim">
                  <tr>
                    <th className="font-normal">Kind</th>
                    <th className="font-normal">Item</th>
                    <th className="font-normal">Snapshot</th>
                    <th className="font-normal">Review</th>
                    <th className="font-normal">Added</th>
                    <th>
                      <span className="sr-only">Remove</span>
                    </th>
                  </tr>
                </thead>
                <tbody>
                  {c.items.map((i) => (
                    <tr key={i.item_id} className={`border-t border-line ${i.removed_at ? "text-fg-faint line-through" : ""}`}>
                      <td>{i.kind}</td>
                      <td className="font-mono">{i.ref}</td>
                      <td className="font-mono">{i.snapshot_id}</td>
                      <td>{i.disposition ? STATE_NAMES[i.disposition.state] : "-"}</td>
                      <td>
                        {i.added_by}
                        {i.removed_at && <span className="no-underline"> · removed by {i.removed_by}</span>}
                      </td>
                      <td>
                        {!i.removed_at && c.status === "open" && (
                          <button type="button" className={button} onClick={() => remove.mutate({ caseId, itemId: i.item_id })} aria-label={`Remove ${i.kind} ${i.ref}`}>
                            Remove
                          </button>
                        )}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            )}
            <p className="text-fg-dim">Snapshots: {c.snapshots.length ? c.snapshots.join(", ") : "none"}</p>
          </section>
          <section aria-label="Notes" className="space-y-1">
            <h3 className="font-semibold">Notes</h3>
            <ul className="space-y-0.5">
              {c.notes.map((n) => (
                <li key={n.note_id}>
                  <span className="text-fg-dim">
                    {n.author}, {receiptTime(n.at)}:
                  </span>{" "}
                  {n.body}
                </li>
              ))}
            </ul>
            {c.status === "open" && (
              <form
                className="flex flex-col gap-1"
                onSubmit={(e) => {
                  e.preventDefault();
                  addNote.mutate({ caseId, body: note.trim() }, { onSuccess: () => setNote("") });
                }}
              >
                <label className="flex flex-col gap-0.5">
                  <span className="text-fg-dim">Add a note</span>
                  <textarea value={note} onChange={(e) => setNote(e.target.value)} rows={2} className={field} />
                </label>
                <span>
                  <button type="submit" disabled={!note.trim()} className={button}>
                    Add note
                  </button>
                </span>
              </form>
            )}
          </section>
          <section aria-label="Change log" className="space-y-1">
            <h3 className="font-semibold">Change log</h3>
            <QueryState query={log}>
              {(l) => (
                <ol className="space-y-0.5 text-fg-dim">
                  {l.entries.map((e) => (
                    <li key={e.seq}>
                      {receiptTime(e.at)} · {e.actor} {ACTIONS[e.action] ?? e.action} ({e.target})
                    </li>
                  ))}
                </ol>
              )}
            </QueryState>
          </section>
        </section>
      )}
    </QueryState>
  );
}

export function InvestigationsPage() {
  const [params, setParams] = useSearchParams();
  const cases = useCases();
  const open = params.get("case");
  const choose = (caseId: string) => setParams((p) => ({ ...Object.fromEntries(p), case: caseId }));
  return (
    <div className="flex min-h-0 flex-1 gap-4 overflow-auto p-4">
      <section aria-label="Investigations" className="flex w-80 shrink-0 flex-col gap-2 text-sm">
        <h1 className="text-lg font-semibold">Investigations</h1>
        <QueryState query={cases}>
          {(d) =>
            d.cases.length === 0 ? (
              <p className="text-xs text-fg-dim">No case yet.</p>
            ) : (
              <ul aria-label="Cases" className="space-y-1 text-xs">
                {d.cases.map((c) => (
                  <li key={c.case_id}>
                    <button type="button" onClick={() => choose(c.case_id)} aria-current={c.case_id === open} className="w-full rounded border border-line p-1.5 text-left hover:bg-raised aria-[current=true]:bg-raised">
                      <span className="font-semibold">{c.title}</span>
                      <span className="block text-fg-dim">
                        {c.status === "open" ? "Open" : "Closed"} · {c.items} item(s) · {c.owner}
                      </span>
                    </button>
                  </li>
                ))}
              </ul>
            )
          }
        </QueryState>
        <NewCase onCreated={choose} />
        <p className="text-xs text-fg-faint">A case is a review record, not a legal hold: preserving its evidence needs a retention policy.</p>
      </section>
      <div className="min-w-0 flex-1">{open ? <CaseDetail key={open} caseId={open} /> : <p className="text-xs text-fg-dim">Choose a case, or open one.</p>}</div>
    </div>
  );
}
