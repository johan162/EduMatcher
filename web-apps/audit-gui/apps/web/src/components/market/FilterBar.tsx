/**
 * The typed filter bar (design §8.1, §9.4): the text goes to the server as
 * `q`; the server parses it and returns its clauses, shown as chips. A
 * filter it refuses is shown with its reason and suggestions; picking one
 * replaces the refused term in that clause. The GUI never parses a filter.
 */
import { useEffect, useState } from "react";
import type { FilterBodyT } from "@/api/schemas";
import { filterRefusal, type FilterRefusal } from "@/api/errors";
import { CopyAsApi, type ReproduceT } from "@/components/shared/CopyAsApi";

interface FilterBarProps {
  /** The filter in the address bar, as typed. */
  q: string | null;
  /** The server's parse of it (null while none has answered). */
  parsed: FilterBodyT | null;
  /** How many orders it passes. */
  total: number | null;
  /** The lifelines request's error, if any. */
  error: unknown;
  onFilter: (q: string | null) => void;
  /** What is filtered: the label's noun, and the count's (singular, plural). */
  what?: { label: string; one: string; many: string; example: string };
  /** The answer's reproduce block: Copy as API/CLI. */
  reproduce?: ReproduceT | null;
}

const LIFELINES = {
  label: "Filter lifelines",
  one: "order matches",
  many: "orders match",
  example: "gateway:TRADER01 end:cancel.owner lifetime<500ms",
};

const OP = /^([^:<>=]+)(<=|>=|<|>|:)(.*)$/;

/** *clause* with *term* (its field name, or one of its values) replaced. */
function fixed(clause: string, term: string, replacement: string): string {
  const m = OP.exec(clause);
  if (!m) return clause;
  const [, field, op, value] = m as unknown as [string, string, string, string];
  if (field === term) return `${replacement}${op}${value}`;
  return `${field}${op}${value
    .split(",")
    .map((v) => (v === term ? replacement : v))
    .join(",")}`;
}

export function FilterBar({ q, parsed, total, error, onFilter, what = LIFELINES, reproduce }: FilterBarProps) {
  const [draft, setDraft] = useState(q ?? "");
  useEffect(() => setDraft(q ?? ""), [q]);
  const refusal = filterRefusal(error);
  const clauses = refusal ? [] : (parsed?.clauses ?? []);

  const remove = (text: string) => {
    const rest = clauses.filter((c) => c.text !== text).map((c) => c.text);
    onFilter(rest.length ? rest.join(" ") : null);
  };

  return (
    <div className="space-y-1 text-xs">
      <form
        role="search"
        onSubmit={(e) => {
          e.preventDefault();
          onFilter(draft.trim() ? draft : null);
        }}
        className="flex items-center gap-2"
      >
        <label htmlFor="filter-bar" className="text-fg-dim">
          {what.label}
        </label>
        <input
          id="filter-bar"
          value={draft}
          onChange={(e) => setDraft(e.target.value)}
          placeholder={what.example}
          spellCheck={false}
          className="min-w-0 flex-1 rounded border border-line bg-raised px-1.5 py-0.5 font-mono"
        />
        <button type="submit" className="rounded bg-raised px-2 py-0.5 text-fg hover:bg-elevated">
          Apply
        </button>
      </form>
      {refusal && <Refusal refusal={refusal} q={q} onFilter={onFilter} />}
      {clauses.length > 0 && (
        <div className="flex flex-wrap items-center gap-1.5">
          <ul aria-label="Filter clauses" className="flex flex-wrap gap-1.5">
            {clauses.map((c) => (
              <li key={c.text} className="flex items-center gap-1 rounded bg-elevated px-1.5 py-0.5 font-mono">
                {c.text}
                <button type="button" aria-label={`Remove ${c.text}`} onClick={() => remove(c.text)} className="text-fg-dim hover:text-fg">
                  ×
                </button>
              </li>
            ))}
          </ul>
          {total !== null && (
            <span className="text-fg-dim">
              {total.toLocaleString("en-US")} {total === 1 ? what.one : what.many}
            </span>
          )}
        </div>
      )}
      {reproduce && <CopyAsApi reproduce={reproduce} />}
    </div>
  );
}

function Refusal({ refusal, q, onFilter }: { refusal: FilterRefusal; q: string | null; onFilter: (q: string | null) => void }) {
  const { clause, term } = refusal;
  const fixable = q !== null && clause !== null && term !== null && q.includes(clause);
  return (
    <div role="alert" className="flex flex-wrap items-center gap-1.5 text-ask">
      <span>{refusal.message}</span>
      {fixable && refusal.suggestions.length > 0 && (
        <>
          <span className="text-fg-dim">Did you mean</span>
          {refusal.suggestions.map((s) => (
            <button
              key={s}
              type="button"
              onClick={() => onFilter(q.replace(clause, fixed(clause, term, s)))}
              className="rounded bg-raised px-1.5 py-0.5 font-mono text-fg hover:bg-elevated"
            >
              {s}
            </button>
          ))}
        </>
      )}
    </div>
  );
}
