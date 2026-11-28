/**
 * The Explorer's episode drawer (design §9.3): summary and coverage
 * qualifiers, then Story (for an entity), Causality, Market context, Checks
 * and Raw evidence, the episode's own records with their flags. URL-addressed
 * (`episode`, `dtab`), so a copied link reopens it.
 */
import { Swimlane } from "@/components/illustrations/ReplayIllustrations";
import { useEffect } from "react";
import { Link } from "react-router-dom";
import { X } from "lucide-react";
import { useEntityStory, useEpisode, useRawEvents } from "@/api/queries";
import type { EpisodeT } from "@/api/schemas";
import { PinButton } from "@/components/basket/Basket";
import { CausalityPanel } from "@/components/explorer/CausalityPanel";
import { QueryState } from "@/components/shared/QueryState";
import { receiptTime } from "@/lib/time";

export type EpisodeTab = "story" | "causality" | "market" | "messages" | "checks" | "raw";
export const EPISODE_TABS: EpisodeTab[] = ["story", "causality", "market", "messages", "checks", "raw"];
const LABELS: Record<EpisodeTab, string> = {
  story: "Story",
  causality: "Causality",
  market: "Market context",
  messages: "Messages",
  checks: "Checks",
  raw: "Raw evidence",
};
/** Episode kinds a story can be told of (the stories route). */
const ENTITIES = new Set(["order", "trade", "quote", "oco", "combo", "command"]);
/** Market context around an episode, either side. */
const CONTEXT_NS = 5_000_000_000n;

interface Props {
  snapshotId: string;
  episodeId: number;
  tab: EpisodeTab;
  onTab: (tab: EpisodeTab) => void;
  onOpen: (episodeId: number) => void;
  onClose: () => void;
}

export function Unknown({ codes }: { codes: string[] }) {
  if (codes.length === 0) return null;
  return (
    <span data-testid="unknown" className="ml-1 rounded bg-halt/20 px-1 font-mono text-[10px] text-halt" title="The replay could not name this">
      {codes.join(", ")}
    </span>
  );
}

export function Censoring({ e }: { e: EpisodeT }) {
  return (
    <>
      {e.start_censored && <span className="ml-1 text-fg-dim">◀ began before the window</span>}
      {e.end_censored && (
        <span className="ml-1 text-fg-dim">{e.closed === null ? "▶ still open when the records end" : "▶ continues after the window"}</span>
      )}
    </>
  );
}

export function EpisodeDrawer({ snapshotId, episodeId, tab, onTab, onOpen, onClose }: Props) {
  const detail = useEpisode(snapshotId, episodeId);
  const e = detail.data?.episode;
  const entity = e && ENTITIES.has(e.kind) ? e.kind : null;
  // The swimlane follows one order: an order episode, by its anchor (AG22).
  const order = e?.kind === "order" && e.anchor && /^[0-9a-f]{32}$/.test(e.anchor) ? e.anchor : null;
  const tabs = EPISODE_TABS.filter((t) => (t !== "story" || entity) && (t !== "market" || e?.symbol) && (t !== "messages" || order));  // prettier-ignore
  const shown = e && !tabs.includes(tab) ? (entity ? "story" : "causality") : tab;

  useEffect(() => {
    const onKey = (ev: KeyboardEvent) => ev.key === "Escape" && onClose();
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [onClose]);

  return (
    <aside role="dialog" aria-label={`Episode ${episodeId}`} className="flex h-full w-[36rem] max-w-full shrink-0 flex-col border-l border-line bg-panel">
      <header className="flex items-center gap-2 border-b border-line px-3 py-2">
        <h2 className="text-sm font-semibold">
          {e ? `${e.kind} ${e.anchor.slice(0, 8)}…` : `Episode ${episodeId}`}
        </h2>
        {e && <span className="text-xs text-fg-dim">run {e.run}</span>}
        <span className="flex-1" />
        {e && detail.data && (
          <PinButton
            item={{
              kind: "episode",
              ref: String(e.id),
              label: `${e.kind} ${e.anchor.slice(0, 8)}… ${e.outcome}`,
              path: `/explorer?episode=${e.id}`,
              generation: detail.data.generation,
            }}
          />
        )}
        <button type="button" onClick={onClose} aria-label="Close" className="text-fg-dim hover:text-fg">
          <X size={16} />
        </button>
      </header>
      {e && (
        <p className="border-b border-line px-3 py-2 text-xs">
          {e.summary} <span className="text-fg-dim">· {e.outcome}</span>
          <Censoring e={e} />
          <Unknown codes={e.unknown} />
        </p>
      )}
      <div role="tablist" aria-label="Episode evidence" className="flex gap-1 border-b border-line px-3">
        {tabs.map((t) => (
          <button
            key={t}
            type="button"
            role="tab"
            aria-selected={shown === t}
            onClick={() => onTab(t)}
            className={`px-2 py-1.5 text-xs ${shown === t ? "border-b-2 border-accent text-fg" : "text-fg-dim hover:text-fg"}`}
          >
            {LABELS[t]}
          </button>
        ))}
      </div>
      <div role="tabpanel" className="min-h-0 flex-1 overflow-auto p-3 text-xs">
        <QueryState query={detail}>
          {(d) => (
            <>
              {shown === "story" && <StoryTab snapshotId={snapshotId} e={d.episode} />}
              {shown === "causality" && <CausalityPanel snapshotId={snapshotId} root={episodeId} onOpen={onOpen} />}
              {shown === "market" && <MarketContext snapshotId={snapshotId} e={d.episode} />}
              {shown === "messages" && order && <Swimlane snapshotId={snapshotId} order={order} />}
              {shown === "checks" &&
                (d.findings.length === 0 ? (
                  <p>No finding on this episode.</p>
                ) : (
                  <ul className="space-y-1.5">
                    {d.findings.map((f, i) => (
                      <li key={i}>
                        <span className="font-mono font-semibold">{f.code}</span> · {f.severity} · {f.lane} lane — {f.detail}{" "}
                        <span className="font-mono text-fg-faint">
                          {f.source.file}:{f.source.line}
                        </span>
                      </li>
                    ))}
                  </ul>
                ))}
              {shown === "raw" && (
                <table className="w-full border-collapse text-left">
                  <caption className="sr-only">Raw evidence</caption>
                  <tbody>
                    {d.events.map((r) => (
                      <tr key={r.key} className="border-t border-line align-top">
                        <td className="pr-2 font-mono">{receiptTime(r.receipt_ts).slice(11)}</td>
                        <td className="pr-2">
                          <span className="font-mono">{r.topic}</span> <span className="text-fg-faint">({r.role})</span>
                          <Unknown codes={r.flags} />
                          <pre className="mt-1 whitespace-pre-wrap break-all text-[10px] text-fg-dim">{JSON.stringify(r.fields)}</pre>
                        </td>
                        <td className="font-mono">{`${r.source.file ?? "?"}:${r.source.line}`}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              )}
            </>
          )}
        </QueryState>
      </div>
    </aside>
  );
}

function StoryTab({ snapshotId, e }: { snapshotId: string; e: EpisodeT }) {
  const story = useEntityStory(snapshotId, e.kind, e.anchor, e.run);
  return (
    <QueryState query={story}>
      {(s) => (
        <ol className="space-y-1.5">
          {s.beats.map((b) => (
            <li key={`${b.episode}-${b.seq}`} className="grid grid-cols-[auto_1fr] gap-x-2">
              <span className="font-mono text-fg-faint">{receiptTime(b.receipt_ts).slice(11)}</span>
              <span>{b.text}</span>
            </li>
          ))}
        </ol>
      )}
    </QueryState>
  );
}

function MarketContext({ snapshotId, e }: { snapshotId: string; e: EpisodeT }) {
  const from = BigInt(e.opened_ns) - CONTEXT_NS;
  const to = BigInt(e.closed_ns ?? e.opened_ns) + CONTEXT_NS;
  const q = `symbol:${e.symbol} topic:trade.executed time>=${from} time<${to}`;
  const trades = useRawEvents(snapshotId, q);
  const rows = trades.data?.pages.flatMap((p) => p.events) ?? [];
  return (
    <div className="space-y-2">
      <p>
        {e.phase && <>Admitted in {e.phase}. </>}
        Trades in {e.symbol} from 5 s before to 5 s after the episode:{" "}
        <Link to={`/market?symbol=${encodeURIComponent(e.symbol ?? "")}&from=${from}&to=${to}`} className="underline">
          Open in Market
        </Link>
      </p>
      <QueryState query={trades} isEmpty={() => rows.length === 0} emptyTitle="No trade in that interval">
        {() => (
          <ul className="space-y-0.5 font-mono">
            {rows.slice(0, 50).map((t) => (
              <li key={t.key}>
                {receiptTime(t.receipt_ts).slice(11)} · {String(t.fields["quantity"] ?? "?")} @{" "}
                {t.prices.find((p) => p.name === "price")?.display ?? "?"} · {String(t.fields["buy_gateway_id"] ?? "?")} ←{" "}
                {String(t.fields["sell_gateway_id"] ?? "?")}
              </li>
            ))}
          </ul>
        )}
      </QueryState>
    </div>
  );
}
