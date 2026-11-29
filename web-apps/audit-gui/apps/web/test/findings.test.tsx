// @vitest-environment jsdom
/**
 * Findings and the evidence card (AG13, design §9.6, §4.1): four lanes, the
 * behavioural one said to be unavailable, never empty; a card with the
 * claim, what it does not establish, counter-explanations and raw sources;
 * a page and an open card addressed by the URL.
 */
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, screen, waitFor, within } from "@testing-library/react";
import { card, findingsApi, page } from "./findingsFixture";
import { useAuthStore } from "@/store/useAuthStore";
import { useSnapshotStore } from "@/store/useSnapshotStore";
import { currentPath, renderApp, signIn } from "./helpers";

const SID = "s-3f1c9a07be52d4e6a810";

function param(name: string): string | null {
  return new URL(currentPath(), "http://gui.test").searchParams.get(name);
}

beforeEach(() => {
  useAuthStore.getState().logout();
  signIn();
  useSnapshotStore.getState().select("world", SID);
});
afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

describe("Findings", () => {
  it("shows the four lanes, the behavioural one as not available before a scan", async () => {
    findingsApi({ "/api/v1/audit/behaviour": { snapshot_id: SID, symbol: null, scan: null, result: null, detectors: [] } });  // prettier-ignore
    renderApp("/findings");
    const lanes = await screen.findByRole("tablist", { name: "Lanes" });
    await waitFor(() =>
      expect(within(lanes).getAllByRole("tab").map((t) => t.textContent)).toEqual([
        "All",
        "Evidence (1)",
        "Consistency (2)",
        "Operations (0)",
        "Behaviour (not available)",
      ]),
    );
    fireEvent.click(within(lanes).getByRole("tab", { name: /Behaviour/ }));
    expect((await screen.findByRole("region", { name: "Behaviour lane" })).textContent).toContain(
      'there are no candidates to show, which is not "none found"',
    );
    expect(screen.queryByRole("table", { name: "Findings" })).toBeNull();
  });

  it("each row names code, severity, lane, scope, time, recurrence and source; the rules are stated", async () => {
    findingsApi();
    renderApp("/findings");
    const table = await screen.findByRole("table", { name: "Findings" });
    const first = within(table).getAllByRole("row")[1]!.textContent!;
    for (const part of ["ESEQ_GAP", "error", "evidence", "AAA", "TRADER03", "audit.log:152"]) expect(first).toContain(part);
    expect(screen.getByTestId("finding-rules").textContent).toContain(page().rules.detection!);
  });

  it("a row opens its evidence card: claim, limits, counters, rule, events and raw sources", async () => {
    findingsApi();
    renderApp("/findings");
    const table = await screen.findByRole("table", { name: "Findings" });
    fireEvent.click(within(within(table).getAllByRole("row")[1]!).getByRole("button"));
    await waitFor(() => expect(param("finding")).toBe("0"));
    expect(param("generation")).toBe(String(page().generation));
    const drawer = await screen.findByRole("dialog", { name: "Evidence card" });
    const c = card();
    for (const heading of ["Claim", "Does not establish", "Rule and measurement", "Events", "Counter-explanations", "Raw sources and link confidence"]) {
      expect(within(drawer).getByRole("heading", { name: heading })).toBeTruthy();
    }
    expect(drawer.textContent).toContain(c.card.claim);
    expect(drawer.textContent).toContain(c.card.not_established);
    for (const counter of c.card.counter_explanations) expect(drawer.textContent).toContain(counter);
    expect(drawer.textContent).toContain(`link confidence: weakest ${c.episode!.weakest_link}`);
    expect(await within(drawer).findByText(/order\.new/)).toBeTruthy();
    expect(within(drawer).getByRole("link", { name: "Open in Explorer" }).getAttribute("href")).toContain(`episode=${c.episode!.id}`);
  });

  it("a forensics card shows its check and has no episode", async () => {
    findingsApi();
    renderApp("/findings?finding=1&generation=1");
    const drawer = await screen.findByRole("dialog", { name: "Evidence card" });
    expect(await within(drawer).findByText(/E2 FAIL/)).toBeTruthy();
    expect(drawer.textContent).toContain("No episode: an imported check");
  });

  it("the page is addressed by its cursor", async () => {
    const p = page();
    p.has_more = true;
    p.next_cursor = "CURSOR-2";
    const stub = findingsApi({ "/api/v1/audit/findings": p });
    renderApp("/findings");
    fireEvent.click(await screen.findByRole("button", { name: "Next page" }));
    await waitFor(() => expect(param("after")).toBe("CURSOR-2"));
    await waitFor(() =>
      expect(stub.calls("/api/v1/audit/findings").some((r) => r.url.includes("after=CURSOR-2"))).toBe(true),
    );
    fireEvent.click(screen.getByRole("button", { name: "First page" }));
    await waitFor(() => expect(param("after")).toBeNull());
  });
});
