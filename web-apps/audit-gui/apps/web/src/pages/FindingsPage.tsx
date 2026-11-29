/**
 * Findings (design §9.6, §4.1): the replay's findings and imported checks in
 * their four lanes, the behavioural one said to be unavailable (never shown
 * as empty). A page is addressed by its cursor (`after`), a filter by `q`,
 * an open evidence card by `finding` and the generation it was read in.
 */
import { useCallback } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { X } from "lucide-react";
import { filterRefusal } from "@/api/errors";
import { useEpisode, useFindingCard, useFindingsPage } from "@/api/queries";
import type { FindingPageT } from "@/api/schemas";
import { PinButton } from "@/components/basket/Basket";
import { FilterBar } from "@/components/market/FilterBar";
import { DispositionPanel } from "@/components/review/DispositionPanel";
import { EmptyState } from "@/components/shared/EmptyState";
import { ErrorPanel, QueryState } from "@/components/shared/QueryState";
import { receiptTime } from "@/lib/time";
import { useSnapshotStore } from "@/store/useSnapshotStore";

const LANES = ["evidence", "consistency", "operations", "behaviour"] as const;
const FINDINGS = {
  label: "Filter findings",
  one: "finding matches",
  many: "findings match",
  example: "lane:consistency severity>=warn kind:order",
};
/** Market context around a finding, either side (ms). */
const AROUND_MS = 5_000;

export function FindingsPage() {
  const snapshotId = useSnapshotStore((s) => s.snapshotId);
  if (!snapshotId) {
    return (
      <div className="space-y-3">
        <h1 className="text-lg font-semibold">Findings</h1>
        <EmptyState title="No snapshot pinned" hint="Choose an evidence collection in the top bar first." />
      </div>
    );
  }
  return <Findings snapshotId={snapshotId} />;
}

function Findings({ snapshotId }: { snapshotId: string }) {
  const [params, setParams] = useSearchParams();
  const lane = (LANES as readonly string[]).includes(params.get("lane") ?? "") ? params.get("lane") : null;
  const q = params.get("q");
  const after = params.get("after");
  const raw = params.get("finding");
  const finding = raw && /^\d+$/.test(raw) ? Number(raw) : null;
  const gen = params.get("generation");
  const generation = gen && /^\d+$/.test(gen) ? Number(gen) : null;
  const behaviour = lane === "behaviour";
  const page = useFindingsPage(snapshotId, behaviour ? null : lane, q, after);

  const update = useCallback(
    (changes: Record<string, string | null>) =>
      setParams((prev) => {
        const next = new URLSearchParams(prev);
        for (const [k, v] of Object.entries(changes)) {
          if (v === null) next.delete(k);
          else next.set(k, v);
        }
        return next;
      }),
    [setParams],
  );

  const lanes = page.data?.lanes;
  return (
    <div className="flex h-full min-h-0 gap-3">
      <section aria-label="Findings" className="flex min-w-0 flex-1 flex-col gap-2 overflow-auto text-sm">
        <h1 className="text-lg font-semibold">Findings</h1>
        <FilterBar
          q={q}
          parsed={page.data?.filter ?? null}
          reproduce={page.data?.reproduce ?? null}
          total={page.data?.total.value ?? null}
          error={page.error}
          onFilter={(next) => update({ q: next, after: null })}
          what={FINDINGS}
        />
        <div role="tablist" aria-label="Lanes" className="flex gap-1 border-b border-line">
          {[null, ...LANES].map((l) => {
            const info = l ? lanes?.[l] : undefined;
            const label = l === null ? "All" : `${l[0]!.toUpperCase()}${l.slice(1)} (${info ? (info.available ? info.count : "not available") : "…"})`;
            return (
              <button
                key={l ?? "all"}
                type="button"
                role="tab"
                aria-selected={lane === l}
                onClick={() => update({ lane: l, after: null })}
                className={`px-2 py-1.5 text-xs ${lane === l ? "border-b-2 border-accent text-fg" : "text-fg-dim hover:text-fg"}`}
              >
                {label}
              </button>
            );
          })}
        </div>
        {page.data && (
          <p data-testid="finding-rules" className="text-xs text-fg-dim">
            Found by {page.data.rules.version ?? "?"} (detection {page.data.rules.detection ?? "?"}, index rules{" "}
            {page.data.rules.rules_version ?? "?"}) in read-model generation {page.data.generation}.
          </p>
        )}
        {behaviour ? (
          <p role="status" aria-label="Behaviour lane" className="rounded border border-line p-3 text-xs">
            The behavioural lane (detector candidates) is not available in this release ({lanes?.behaviour?.reason ?? "NOT_IN_RELEASE"}).
            It is never shown as empty: no detector has run.
          </p>
        ) : filterRefusal(page.error) ? null : page.isError ? (
          <ErrorPanel error={page.error} onRetry={() => void page.refetch()} />
        ) : (
          <QueryState query={page} isEmpty={(p) => p.findings.length === 0} emptyTitle="No finding matches" emptyHint="A measured zero for this lane and filter.">
            {(p) => <FindingTable page={p} onOpen={(pos) => update({ finding: String(pos), generation: String(p.generation) })} />}
          </QueryState>
        )}
        {page.data && !behaviour && (
          <div className="flex gap-2 text-xs">
            {after && (
              <button type="button" onClick={() => update({ after: null })} className="rounded bg-raised px-2 py-0.5 hover:bg-elevated">
                First page
              </button>
            )}
            {page.data.has_more && (
              <button type="button" onClick={() => update({ after: page.data.next_cursor })} className="rounded bg-raised px-2 py-0.5 hover:bg-elevated">
                Next page
              </button>
            )}
          </div>
        )}
      </section>
      {finding !== null && (
        <EvidenceCard key={`${finding}-${generation}`} snapshotId={snapshotId} pos={finding} generation={generation} onClose={() => update({ finding: null, generation: null })} />
      )}
    </div>
  );
}

function FindingTable({ page, onOpen }: { page: FindingPageT; onOpen: (pos: number) => void }) {
  return (
    <table aria-label="Findings" className="w-full border-collapse text-left text-xs">
      <thead className="text-fg-dim">
        <tr>
          <th className="pr-2 font-normal">Code</th>
          <th className="pr-2 font-normal">Severity</th>
          <th className="pr-2 font-normal">Lane</th>
          <th className="pr-2 font-normal">Symbol</th>
          <th className="pr-2 font-normal">Gateway</th>
          <th className="pr-2 font-normal">Receipt (UTC)</th>
          <th className="pr-2 font-normal">Recurs</th>
          <th className="pr-2 font-normal">Detail</th>
          <th className="font-normal">Source</th>
        </tr>
      </thead>
      <tbody>
        {page.findings.map((f) => (
          <tr key={f.pos ?? f.detail} className="border-t border-line align-top">
            <td className="pr-2 font-mono">
              <button type="button" onClick={() => f.pos != null && onOpen(f.pos)} className="underline decoration-dotted">
                {f.code}
              </button>
            </td>
            <td className={`pr-2 ${f.severity === "error" ? "text-ask" : ""}`}>{f.severity}</td>
            <td className="pr-2">{f.lane}</td>
            <td className="pr-2 font-mono">{f.symbol ?? "—"}</td>
            <td className="pr-2 font-mono">{f.gateway ?? "—"}</td>
            <td className="pr-2 font-mono">{f.receipt_ts ? receiptTime(f.receipt_ts).slice(11) : "—"}</td>
            <td className="pr-2">{f.recurrence ?? "—"}</td>
            <td className="pr-2">{f.detail}</td>
            <td className="font-mono">{f.source ? `${f.source.file ?? "?"}:${f.source.line}` : "—"}</td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}

function Section({ title, children }: { title: string; children: React.ReactNode }) {
  return (
    <section className="space-y-1">
      <h3 className="font-semibold">{title}</h3>
      {children}
    </section>
  );
}

/** The evidence card (design §9.6), the same for a code wherever it is shown. */
function EvidenceCard({ snapshotId, pos, generation, onClose }: { snapshotId: string; pos: number; generation: number | null; onClose: () => void }) {
  const card = useFindingCard(snapshotId, pos, generation);
  const episodeId = card.data?.episode?.id ?? null;
  const episode = useEpisode(snapshotId, episodeId);
  return (
    <div role="dialog" aria-label="Evidence card" className="flex h-full w-[36rem] max-w-full shrink-0 flex-col border-l border-line bg-panel">
      <header className="flex items-center gap-2 border-b border-line px-3 py-2">
        <h2 className="text-sm font-semibold">{card.data ? `${card.data.finding.code} · ${card.data.finding.lane}` : `Finding ${pos}`}</h2>
        <span className="flex-1" />
        {card.data && (
          <PinButton item={{ kind: "finding", ref: String(pos), label: `${card.data.finding.code}: ${card.data.finding.detail}`.slice(0, 80), path: `/findings?finding=${pos}&generation=${card.data.generation}`, generation: card.data.generation }} />  // prettier-ignore
        )}
        <button type="button" onClick={onClose} aria-label="Close" className="text-fg-dim hover:text-fg">
          <X size={16} />
        </button>
      </header>
      <div className="min-h-0 flex-1 space-y-3 overflow-auto p-3 text-xs">
        <QueryState query={card}>
          {(d) => {
            const f = d.finding;
            const c = d.card;
            const at = f.receipt_ts ? Date.parse(f.receipt_ts) : null;
            return (
              <>
                <Section title="Claim">
                  <p>{c.claim}</p>
                  <p className="text-fg-dim">{f.detail}</p>
                </Section>
                {f.ref && (
                  <Section title="Review">
                    <DispositionPanel snapshotId={snapshotId} kind="finding" subjectRef={f.ref} />
                  </Section>
                )}
                <Section title="Does not establish">
                  <p>{c.not_established}</p>
                </Section>
                <Section title="Rule and measurement">
                  <p>
                    <span className="font-mono">{c.rule.code}</span> · {c.rule.severity} · {c.rule.lane} lane · measured: {c.rule.measured}
                  </p>
                  {c.rule.check && (
                    <p>
                      Check {c.rule.check.id} {c.rule.check.status}: {c.rule.check.title} ({c.rule.check.violations ?? "?"} violations;{" "}
                      {c.rule.check.note}). Stores: {c.rule.check.scope.stores.join(", ") || "none"}.
                    </p>
                  )}
                  <p className="text-fg-faint">
                    {c.rule.version} · detection {c.rule.detection} · index rules {c.rule.rules_version} · generation {d.generation}
                  </p>
                </Section>
                <Section title="Events">
                  {d.episode === null ? (
                    <p>No episode: an imported check states an invariant across stores, not one entity's events.</p>
                  ) : (
                    <QueryState query={episode}>
                      {(e) => (
                        <ol className="space-y-0.5 font-mono">
                          {e.events.map((r) => {
                            const own = d.sources.some((s) => s.file === r.source.file && s.line === r.source.line);
                            return (
                              <li key={r.key} className={own ? "font-semibold text-ask" : ""}>
                                {receiptTime(r.receipt_ts).slice(11)} {r.topic} ({r.role}) {r.source.file}:{r.source.line}
                                {own && " ← this finding"}
                              </li>
                            );
                          })}
                        </ol>
                      )}
                    </QueryState>
                  )}
                </Section>
                <Section title="Counter-explanations">
                  <ul className="list-disc pl-4">
                    {c.counter_explanations.map((x) => (
                      <li key={x}>{x}</li>
                    ))}
                  </ul>
                </Section>
                <Section title="Raw sources and link confidence">
                  {d.sources.length === 0 ? (
                    <p>No source line: an imported check.</p>
                  ) : (
                    <ul className="font-mono">
                      {d.sources.map((s) => (
                        <li key={`${s.file}:${s.line}`}>
                          {s.file}:{s.line}
                        </li>
                      ))}
                    </ul>
                  )}
                  {d.episode && (
                    <p>
                      Episode {d.episode.kind} {d.episode.anchor.slice(0, 8)}… ({d.episode.summary}) · link confidence: weakest{" "}
                      {d.episode.weakest_link ?? "no link"}
                    </p>
                  )}
                </Section>
                <div className="flex flex-wrap gap-3">
                  {d.episode && (
                    <Link to={`/explorer?episode=${d.episode.id}`} className="underline">
                      Open in Explorer
                    </Link>
                  )}
                  {f.symbol && at !== null && (
                    <Link to={`/market?symbol=${encodeURIComponent(f.symbol)}&from=${BigInt(at - AROUND_MS) * 1_000_000n}&to=${BigInt(at + AROUND_MS) * 1_000_000n}`} className="underline">
                      Open in Market
                    </Link>
                  )}
                </div>
              </>
            );
          }}
        </QueryState>
      </div>
    </div>
  );
}
