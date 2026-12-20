// @vitest-environment jsdom
/**
 * The evidence basket and deep links (AG13, design §9.1, §9.8): pins from
 * every workspace keep their snapshot and generation, another snapshot's are
 * flagged, `b` pins what is open, the basket survives in browser storage,
 * and a deep link restores snapshot, scope, cursor, drawer and basket in a
 * fresh session, with no credential in it.
 */
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, screen, waitFor, within } from "@testing-library/react";
import type { FindingCardT } from "@/api/schemas";
import { decodeBasket } from "@/lib/deeplink";
import { readStoredBasket, useBasketStore, type BasketItem } from "@/store/useBasketStore";
import { useAuthStore } from "@/store/useAuthStore";
import { useSnapshotStore } from "@/store/useSnapshotStore";
import { currentPath, example, renderApp, signIn } from "./helpers";
import { findingsApi } from "./findingsFixture";

const SID = "s-3f1c9a07be52d4e6a810";
const OTHER = "s-99999999999999999999";

function param(name: string): string | null {
  return new URL(currentPath(), "http://gui.test").searchParams.get(name);
}

async function openCard() {
  renderApp("/findings?finding=0&generation=1");
  const drawer = await screen.findByRole("dialog", { name: "Evidence card" });
  await within(drawer).findByRole("button", { name: "Pin to basket" });
  return drawer;
}

beforeEach(() => {
  useAuthStore.getState().logout();
  signIn();
  useSnapshotStore.getState().select("world", SID);
  useBasketStore.getState().clear();
  useBasketStore.setState({ open: false, current: null });
  try {
    window.localStorage.clear();
  } catch {
    // storage unavailable: the basket still works for the session
  }
});
afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

describe("Evidence basket", () => {
  it("a pin keeps its snapshot, generation and a link back", async () => {
    findingsApi();
    const drawer = await openCard();
    fireEvent.click(within(drawer).getByRole("button", { name: "Pin to basket" }));
    const [item] = useBasketStore.getState().items as [BasketItem];
    expect([item.kind, item.ref, item.snapshotId, item.collectionId, item.generation]).toEqual(["finding", "0", SID, "world", 1]);
    expect(item.link).toContain(`snapshot=${SID}`);
    expect(within(drawer).getByRole("button", { name: "Pinned" })).toBeTruthy();
    expect(readStoredBasket()).toEqual([item]);
  });

  it("b pins what is open", async () => {
    findingsApi();
    await openCard();
    fireEvent.keyDown(window, { key: "b" });
    expect(useBasketStore.getState().items.map((i) => i.kind)).toEqual(["finding"]);
    // Not while typing.
    useBasketStore.getState().clear();
    const input = screen.getByLabelText("Filter findings");
    fireEvent.keyDown(input, { key: "b" });
    expect(useBasketStore.getState().items).toEqual([]);
  });

  it("the rail lists the items, flagging another snapshot's", async () => {
    findingsApi();
    useBasketStore.getState().pin({ kind: "episode", ref: "7", label: "order 0123", snapshotId: OTHER, collectionId: "old", generation: 2, link: `/explorer?episode=7&snapshot=${OTHER}` });  // prettier-ignore
    useBasketStore.getState().pin({ kind: "episode", ref: "8", label: "trade 4567", snapshotId: SID, collectionId: "world", generation: 1, link: `/explorer?episode=8&snapshot=${SID}` });  // prettier-ignore
    renderApp("/findings");
    fireEvent.click(await screen.findByRole("button", { name: "Basket (2)" }));
    const rail = await screen.findByRole("complementary", { name: "Evidence basket" });
    const items = within(rail).getAllByRole("listitem");
    expect(items[0]!.textContent).toContain("another snapshot");
    expect(items[1]!.textContent).not.toContain("another snapshot");
    fireEvent.click(within(items[0]!).getByRole("button", { name: "Remove order 0123" }));
    expect(useBasketStore.getState().items.map((i) => i.ref)).toEqual(["8"]);
  });

  it("pins from Market, Explorer and Integrity too", async () => {
    // Explorer's drawer.
    const ep = example<{ episodes: { id: number }[] }>("/api/v1/audit/episodes");
    findingsApi({
      "/api/v1/audit/episodes": ep,
      [`/api/v1/audit/episodes/${ep.episodes[0]!.id}`]: { ...example<Record<string, unknown>>("/api/v1/audit/episodes/{episode_id}"), episode: ep.episodes[0] },
      "/api/v1/audit/graph": example("/api/v1/audit/graph"),
      [`/api/v1/audit/snapshots/${SID}/coverage`]: example("/api/v1/audit/snapshots/{snapshot_id}/coverage"),
    });
    renderApp(`/explorer?episode=${ep.episodes[0]!.id}`);
    const drawer = await screen.findByRole("dialog");
    fireEvent.click(await within(drawer).findByRole("button", { name: "Pin to basket" }));
    cleanup();
    // Integrity's gap map.
    renderApp("/integrity");
    const map = await screen.findByRole("table", { name: "Gap map" });
    fireEvent.click(within(map).getByRole("button", { name: "Pin to basket" }));
    const kinds = useBasketStore.getState().items.map((i) => [i.kind, i.snapshotId]);
    expect(kinds).toEqual([
      ["episode", SID],
      ["gap", SID],
    ]);
    expect(useBasketStore.getState().items[1]!.link).toContain("/integrity?");
  });
});

describe("Deep links", () => {
  it("a deep link restores snapshot, scope, cursor, drawer and basket in a fresh session", async () => {
    const c = example<FindingCardT>("/api/v1/audit/findings/{pos}");
    findingsApi();
    renderApp("/findings?q=lane%3Aevidence&after=CURSOR-2&finding=0&generation=1");
    const drawer = await screen.findByRole("dialog", { name: "Evidence card" });
    fireEvent.click(await within(drawer).findByRole("button", { name: "Pin to basket" }));
    fireEvent.click(screen.getByRole("button", { name: /Basket/ }));
    const rail = await screen.findByRole("complementary", { name: "Evidence basket" });
    const link = (within(rail).getByLabelText("Deep link") as HTMLInputElement).value;
    const url = new URL(link);
    expect(url.pathname).toBe("/findings");
    expect(url.searchParams.get("snapshot")).toBe(SID);
    expect(url.searchParams.get("q")).toBe("lane:evidence");
    expect(url.searchParams.get("after")).toBe("CURSOR-2");
    expect(url.searchParams.get("finding")).toBe("0");
    expect(decodeBasket(url.searchParams.get("basket")!)).toEqual(useBasketStore.getState().items);
    expect(link).not.toContain(useAuthStore.getState().apiKey!);
    cleanup();

    // A fresh session: no key, no snapshot, an empty basket.
    useAuthStore.getState().logout();
    useSnapshotStore.getState().clear();
    useBasketStore.getState().clear();
    const stub = findingsApi();
    renderApp(url.pathname + url.search);
    expect(currentPath()).toBe("/login");
    signIn();
    const restored = await screen.findByRole("dialog", { name: "Evidence card" });
    expect(await within(restored).findByText(c.card.claim)).toBeTruthy();
    expect(useSnapshotStore.getState()).toMatchObject({ snapshotId: SID, collectionId: "default" });
    expect(useBasketStore.getState().items.map((i) => i.ref)).toEqual(["0"]);
    await waitFor(() => expect(param("snapshot")).toBeNull());
    expect(param("q")).toBe("lane:evidence");
    const asked = stub.calls("/api/v1/audit/findings").map((r) => new URL(r.url, "http://gui.test").searchParams);
    expect(asked.some((p) => p.get("after") === "CURSOR-2" && p.get("q") === "lane:evidence")).toBe(true);
  });
});
