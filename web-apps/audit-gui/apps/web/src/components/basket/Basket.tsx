/**
 * The evidence basket's controls (design §9.1): a Pin button any drawer,
 * card or row uses (and which offers its item to the `b` shortcut while it
 * shows), the top-bar toggle, the right rail with the items and the deep
 * link, and the hooks that apply a deep link and the shortcut.
 */
import { useEffect, useMemo, useState } from "react";
import { Link, useLocation, useNavigate } from "react-router-dom";
import { X } from "lucide-react";
import { apiFetch } from "@/api/apiFetch";
import { FindingCard, Snapshot } from "@/api/schemas";
import { useAddCaseItem, useCases, useJob, useSnapshot, useSubmitJob } from "@/api/queries";
import { JobArchive } from "@/components/shared/JobArchive";
import { BASKET_PARAM, SNAPSHOT_PARAM, decodeBasket, deepLink } from "@/lib/deeplink";
import { useBasketStore, type BasketItem } from "@/store/useBasketStore";
import { useSnapshotStore } from "@/store/useSnapshotStore";

/** What a workspace pins: the rest (snapshot, collection, generation) comes from where it is. */
export interface Pinnable {
  kind: BasketItem["kind"];
  ref: string;
  label: string;
  /** The path and query that reopen it (the snapshot is added). */
  path: string;
  /** The generation it was read in; default the snapshot's current one. */
  generation?: number | null;
}

/** The full item for *p* in the current snapshot. */
export function usePinItem(p: Pinnable | null): BasketItem | null {
  const snapshotId = useSnapshotStore((s) => s.snapshotId);
  const collectionId = useSnapshotStore((s) => s.collectionId);
  const snapshot = useSnapshot(snapshotId ?? "");
  const current = snapshot.data?.generation ?? null;
  const key = p ? `${p.kind}|${p.ref}|${p.label}|${p.path}|${p.generation ?? ""}` : "";
  return useMemo(() => {
    if (!p || !snapshotId) return null;
    const url = new URL(p.path, "http://gui.local");
    url.searchParams.set(SNAPSHOT_PARAM, snapshotId);
    return {
      kind: p.kind,
      ref: p.ref,
      label: p.label,
      snapshotId,
      collectionId,
      generation: p.generation ?? current,
      link: url.pathname + url.search,
    };
    // `key` stands for p's fields.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [key, snapshotId, collectionId, current]);
}

/** Pin *p*; while it shows, `b` pins it too (unless *offer* is false: a row among many). */
export function PinButton({ item: p, offer = true }: { item: Pinnable; offer?: boolean }) {
  const item = usePinItem(p);
  const pinned = useBasketStore((s) => (item ? s.items.some((i) => i.kind === item.kind && i.ref === item.ref && i.snapshotId === item.snapshotId) : false));  // prettier-ignore
  const pin = useBasketStore((s) => s.pin);
  const setCurrent = useBasketStore((s) => s.setCurrent);
  useEffect(() => {
    if (!offer || !item) return;
    setCurrent(item);
    return () => setCurrent(null);
  }, [offer, item, setCurrent]);
  if (!item) return null;
  return (
    <button
      type="button"
      onClick={() => pin(item)}
      disabled={pinned}
      title="Pin to the evidence basket (b)"
      className="rounded bg-raised px-2 py-0.5 text-xs hover:bg-elevated disabled:opacity-60"
    >
      {pinned ? "Pinned" : "Pin to basket"}
    </button>
  );
}

export function BasketToggle() {
  const count = useBasketStore((s) => s.items.length);
  const toggle = useBasketStore((s) => s.toggle);
  return (
    <button type="button" onClick={toggle} className="text-fg-dim hover:text-fg">
      Basket ({count})
    </button>
  );
}

export function BasketRail() {
  const { items, open, remove, clear, toggle } = useBasketStore();
  const snapshotId = useSnapshotStore((s) => s.snapshotId);
  const location = useLocation();
  if (!open) return null;
  const link = deepLink(window.location.origin, location.pathname + location.search, snapshotId, items);
  return (
    <aside aria-label="Evidence basket" className="flex w-72 shrink-0 flex-col gap-2 overflow-auto border-l border-line bg-panel p-3 text-xs">
      <div className="flex items-center gap-2">
        <h2 className="font-semibold">Evidence basket</h2>
        <span className="flex-1" />
        <button type="button" onClick={toggle} aria-label="Close the basket" className="text-fg-dim hover:text-fg">
          <X size={14} />
        </button>
      </div>
      {items.length === 0 ? (
        <p className="text-fg-dim">Nothing pinned yet: use Pin to basket, or press b on an open item.</p>
      ) : (
        <ul className="space-y-1.5">
          {items.map((i) => (
            <li key={`${i.kind}|${i.ref}|${i.snapshotId}`} className="rounded border border-line p-1.5">
              <div className="flex items-start gap-1">
                <Link to={i.link} className="flex-1 underline decoration-dotted">
                  {i.label}
                </Link>
                <button type="button" onClick={() => remove(i)} aria-label={`Remove ${i.label}`} className="text-fg-dim hover:text-fg">
                  <X size={12} />
                </button>
              </div>
              <div className="text-fg-faint">
                {i.kind} · generation {i.generation ?? "?"}
                {i.snapshotId !== snapshotId && <span className="ml-1 font-semibold text-halt">another snapshot ({i.snapshotId})</span>}
              </div>
            </li>
          ))}
        </ul>
      )}
      <label className="flex flex-col gap-1">
        <span className="text-fg-dim">A link to this view, its snapshot and the basket (no key):</span>
        <input aria-label="Deep link" readOnly value={link} onFocus={(e) => e.target.select()} className="rounded border border-line bg-raised px-1 font-mono text-[10px]" />
      </label>
      <div className="flex gap-2">
        <button type="button" onClick={() => void navigator.clipboard?.writeText(link)} className="rounded bg-raised px-2 py-0.5 hover:bg-elevated">
          Copy link
        </button>
        {items.length > 0 && (
          <button type="button" onClick={clear} className="rounded bg-raised px-2 py-0.5 hover:bg-elevated">
            Clear
          </button>
        )}
      </div>
      <CompareGatewaysLink />
      {snapshotId && <ExportPanel snapshotId={snapshotId} items={items.filter((i) => i.snapshotId === snapshotId)} others={items.filter((i) => i.snapshotId !== snapshotId).length} />}
      {items.length > 0 && <AddToCase items={items} />}
    </aside>
  );
}

/** Apply a deep link's snapshot and basket, then drop them from the address. */
export function useDeepLink() {
  const location = useLocation();
  const navigate = useNavigate();
  const select = useSnapshotStore((s) => s.select);
  const current = useSnapshotStore((s) => s.snapshotId);
  const merge = useBasketStore((s) => s.merge);
  useEffect(() => {
    const params = new URLSearchParams(location.search);
    const snapshot = params.get(SNAPSHOT_PARAM);
    const basket = params.get(BASKET_PARAM);
    if (!snapshot && !basket) return;
    if (basket) merge(decodeBasket(basket));
    const done = () => {
      params.delete(SNAPSHOT_PARAM);
      params.delete(BASKET_PARAM);
      const search = params.toString();
      navigate({ pathname: location.pathname, search: search ? `?${search}` : "" }, { replace: true });
    };
    if (!snapshot || snapshot === current) {
      done();
      return;
    }
    const controller = new AbortController();
    apiFetch(`/api/v1/audit/snapshots/${encodeURIComponent(snapshot)}`, Snapshot, { signal: controller.signal })
      .then((d) => {
        select(d.collection_id, d.snapshot_id);
        done();
      })
      .catch(() => done());
    return () => controller.abort();
  }, [location.pathname, location.search, current, merge, select, navigate]);
}

/** `b` pins what the open drawer or card offers (not while typing). */
export function usePinShortcut() {
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.key !== "b" || e.ctrlKey || e.metaKey || e.altKey) return;
      const t = e.target as HTMLElement | null;
      if (t && (t.tagName === "INPUT" || t.tagName === "TEXTAREA" || t.tagName === "SELECT" || t.isContentEditable)) return;
      const { current, pin } = useBasketStore.getState();
      if (current) pin(current);
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, []);
}

/**
 * Compare mode's entry (design §9.1): two to four gateways pinned from this
 * snapshot open side by side. Nothing when fewer are pinned.
 */
export function CompareGatewaysLink() {
  const snapshotId = useSnapshotStore((s) => s.snapshotId);
  const refs = useBasketStore((s) => s.items)
    .filter((i) => i.kind === "gateway" && i.snapshotId === snapshotId)
    .map((i) => i.ref)
    .slice(0, 4);
  if (refs.length < 2) return null;
  return (
    <Link to={`/participants?${new URLSearchParams({ compare: refs.join(",") })}`} className="underline">
      Compare pinned gateways ({refs.join(", ")})
    </Link>
  );
}

/**
 * Exports (design §9.8): the evidence bundle of this snapshot's basket
 * items, or the snapshot's tables as CSV or Parquet, run as an `export`
 * job. The archive is fetched with the key in a header, never in a URL.
 */
function ExportPanel({ snapshotId, items, others }: { snapshotId: string; items: BasketItem[]; others: number }) {
  const submit = useSubmitJob();
  const [jobId, setJobId] = useState<string | null>(null);
  const job = useJob(jobId);
  const run = (options: Record<string, unknown>) =>
    submit.mutate({ kind: "export", snapshot_id: snapshotId, options }, { onSuccess: (j) => setJobId(j.job_id) });
  const generations = [...new Set(items.map((i) => i.generation))];
  const bundle = () =>
    run({
      format: "bundle",
      items: items.map((i) => ({ kind: i.kind, ref: i.ref })),
      ...(generations.length === 1 && generations[0] !== null ? { generation: generations[0] } : {}),
    });
  const busy = submit.isPending || job.data?.state === "queued" || job.data?.state === "running";
  const button = "rounded bg-raised px-2 py-0.5 hover:bg-elevated disabled:opacity-60";
  return (
    <section aria-label="Export" className="space-y-1 border-t border-line pt-2">
      <h3 className="font-semibold">Export</h3>
      <div className="flex flex-wrap gap-1">
        <button type="button" disabled={busy || items.length === 0} onClick={bundle} className={button}>
          Evidence bundle
        </button>
        <button type="button" disabled={busy} onClick={() => run({ format: "csv" })} className={button}>
          Tables (CSV)
        </button>
        <button type="button" disabled={busy} onClick={() => run({ format: "parquet" })} className={button}>
          Notebook (Parquet)
        </button>
      </div>
      {others > 0 && (
        <p className="text-fg-dim">
          {others} item{others === 1 ? "" : "s"} of another snapshot {others === 1 ? "is" : "are"} not exported.
        </p>
      )}
      <JobArchive jobId={jobId} />
      <p className="text-fg-faint">Every archive holds inventory.json: each file's hash, the redactions and the cuts.</p>
    </section>
  );
}

/**
 * Add the basket to an open review case (AG31). A case names a finding by
 * its stable reference, the basket by its position: each finding's card
 * gives the one for the other. Every item keeps the snapshot it came from.
 */
function AddToCase({ items }: { items: BasketItem[] }) {
  const cases = useCases();
  const add = useAddCaseItem();
  const open = (cases.data?.cases ?? []).filter((c) => c.status === "open");
  const [caseId, setCaseId] = useState("");
  const [done, setDone] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  if (open.length === 0) return <p className="text-fg-dim">Open a case in Investigations to add the basket to it.</p>;
  const chosen = caseId || open[0]!.case_id;
  const run = async () => {
    setBusy(true);
    let added = 0;
    try {
      for (const i of items) {
        let ref = i.ref;
        if (i.kind === "finding") {
          const card = await apiFetch(`/api/v1/audit/findings/${encodeURIComponent(i.ref)}?snapshot_id=${encodeURIComponent(i.snapshotId)}&generation=${i.generation ?? ""}`, FindingCard);  // prettier-ignore
          ref = card.finding.ref ?? i.ref;
        }
        await add.mutateAsync({ caseId: chosen, item: { snapshot_id: i.snapshotId, kind: i.kind, ref } });
        added += 1;
      }
      setDone(`${added} item(s) added to the case.`);
    } catch (err) {
      setDone(`${added} added; then: ${(err as Error).message}`);
    } finally {
      setBusy(false);
    }
  };
  return (
    <section aria-label="Add to case" className="space-y-1 border-t border-line pt-2">
      <h3 className="font-semibold">Add to a case</h3>
      <label className="flex items-center gap-1">
        <span className="text-fg-dim">Case</span>
        <select value={chosen} onChange={(e) => setCaseId(e.target.value)} className="min-w-0 flex-1 rounded border border-line bg-raised px-1">
          {open.map((c) => (
            <option key={c.case_id} value={c.case_id}>
              {c.title}
            </option>
          ))}
        </select>
      </label>
      <button type="button" disabled={busy} onClick={() => void run()} className="rounded bg-raised px-2 py-0.5 hover:bg-elevated disabled:opacity-60">
        Add the basket ({items.length})
      </button>
      {done && <p role="status">{done}</p>}
    </section>
  );
}

