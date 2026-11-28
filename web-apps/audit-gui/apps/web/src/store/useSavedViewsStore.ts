/**
 * Saved views (design §9.1): a workspace with its filter and layout (the
 * address: path and query) saved by name, in this browser (R1). Built-in
 * starter views open the reviewer journeys of design section 10. A view is
 * a bookmark of this application's own pages only, never a credential.
 */
import { create } from "zustand";
import { z } from "zod";
import { BASKET_PARAM, SNAPSHOT_PARAM } from "@/lib/deeplink";

/** An address inside this application: a path, never another site. */
const Path = z.string().regex(/^\/(?!\/)[^\s]*$/);
const SavedView = z.object({ name: z.string().min(1).max(80), path: Path, savedAt: z.string() });
export type SavedView = z.infer<typeof SavedView>;

const KEY = "audit-gui.views";

export const STARTER_VIEWS: { name: string; path: string }[] = [
  { name: "10.1 My order should have filled", path: "/market?mode=replay&rmode=queue" },
  { name: "10.2 A strange price spike", path: "/market?analyse=participants" },
  { name: "10.3 Two gateways keep trading", path: "/participants?rank=executions" },
  { name: "10.4 Exchange or recorder failure", path: "/integrity" },
  { name: "10.5 Debrief the class session", path: "/overview" },
  { name: "10.6 Who reacted to the rumour", path: "/market?mode=replay&ill=momentum" },
];

/** The stored views; none when storage is unavailable or holds anything else. */
export function readStoredViews(): SavedView[] {
  try {
    const raw: unknown = JSON.parse(window.localStorage.getItem(KEY) ?? "[]");
    return Array.isArray(raw) ? raw.flatMap((v) => (SavedView.safeParse(v).success ? [SavedView.parse(v)] : [])) : [];  // prettier-ignore
  } catch {
    return [];
  }
}

function store(views: SavedView[]): void {
  try {
    window.localStorage.setItem(KEY, JSON.stringify(views));
  } catch {
    // Storage unavailable: the views last the session.
  }
}

/** The address without what a deep link adds (the snapshot and the basket). */
export function viewPath(pathname: string, search: string): string {
  const q = new URLSearchParams(search);
  q.delete(SNAPSHOT_PARAM);
  q.delete(BASKET_PARAM);
  const s = q.toString();
  return s ? `${pathname}?${s}` : pathname;
}

interface ViewsState {
  views: SavedView[];
  save: (name: string, path: string) => void;
  remove: (name: string) => void;
}

export const useSavedViewsStore = create<ViewsState>((set, get) => ({
  views: readStoredViews(),
  save: (name, path) => {
    const view = { name: name.trim(), path, savedAt: new Date().toISOString() };
    if (!SavedView.safeParse(view).success) return;
    const views = [...get().views.filter((v) => v.name !== view.name), view];
    store(views);
    set({ views });
  },
  remove: (name) => {
    const views = get().views.filter((v) => v.name !== name);
    store(views);
    set({ views });
  },
}));
