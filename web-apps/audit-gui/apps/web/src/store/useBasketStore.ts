/**
 * The evidence basket (design §9.1): orders, episodes, findings, gaps and
 * gateways pinned from any workspace, each with the snapshot and read-model
 * generation it was seen in and a link back to it. In R1 it lives in browser
 * storage and in deep links (lib/deeplink); an item from another snapshot is
 * kept, and the rail flags it.
 *
 * `current` is what the open drawer or card would pin, for the `b` shortcut.
 */
import { create } from "zustand";
import { z } from "zod";

export const BasketItemSchema = z.object({
  kind: z.enum(["order", "episode", "finding", "gap", "gateway", "candidate"]),
  ref: z.string(),
  label: z.string(),
  snapshotId: z.string(),
  collectionId: z.string().nullable(),
  generation: z.number().int().nullable(),
  link: z.string(),
});
export type BasketItem = z.infer<typeof BasketItemSchema>;

const KEY = "audit-gui.basket";

function same(a: BasketItem, b: BasketItem): boolean {
  return a.kind === b.kind && a.ref === b.ref && a.snapshotId === b.snapshotId;
}

/** The basket in browser storage; empty when storage is unavailable or holds something else. */
export function readStoredBasket(): BasketItem[] {
  try {
    const parsed = z.array(BasketItemSchema).safeParse(JSON.parse(window.localStorage.getItem(KEY) ?? "[]"));
    return parsed.success ? parsed.data : [];
  } catch {
    return [];
  }
}

function store(items: BasketItem[]): void {
  try {
    window.localStorage.setItem(KEY, JSON.stringify(items));
  } catch {
    // Storage unavailable (private window, blocked): the basket lasts the session.
  }
}

interface BasketState {
  items: BasketItem[];
  current: BasketItem | null;
  open: boolean;
  pin: (item: BasketItem) => void;
  remove: (item: BasketItem) => void;
  merge: (items: BasketItem[]) => void;
  clear: () => void;
  setCurrent: (item: BasketItem | null) => void;
  toggle: () => void;
  has: (item: BasketItem) => boolean;
}

export const useBasketStore = create<BasketState>((set, get) => {
  const save = (items: BasketItem[]) => {
    store(items);
    set({ items });
  };
  return {
    items: readStoredBasket(),
    current: null,
    open: false,
    pin: (item) => {
      if (!get().has(item)) save([...get().items, item]);
    },
    remove: (item) => save(get().items.filter((i) => !same(i, item))),
    merge: (items) => save([...get().items, ...items.filter((i) => !get().items.some((j) => same(i, j)))]),
    clear: () => save([]),
    setCurrent: (current) => set({ current }),
    toggle: () => set({ open: !get().open }),
    has: (item) => get().items.some((i) => same(i, item)),
  };
});
