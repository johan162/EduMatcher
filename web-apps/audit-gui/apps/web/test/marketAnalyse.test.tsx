// @vitest-environment jsdom
/**
 * Market's Analyse tabs (AG18, design §9.4.1): Quality, Participants,
 * Levels and Events & checks read the window under the canvas; Patterns is
 * R2 and says so.
 */
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, screen, waitFor, within } from "@testing-library/react";
import type { FlowsT, HeatmapT, LifelinesT, QualityT } from "@/api/schemas";
import type { EChartProps } from "@/components/market/EChart";
import { useSnapshotStore } from "@/store/useSnapshotStore";
import { currentPath, example, renderApp, signIn, snapshotExample, stubApi, type ApiStub } from "./helpers";

vi.mock("@/components/market/EChart", () => ({
  EChart: (props: EChartProps) => <div data-testid="chart" aria-label={props.ariaLabel} />,
}));

const SID = "s-3f1c9a07be52d4e6a810";

function lifelines(): LifelinesT {
  const body = example<LifelinesT>("/api/v1/audit/market/{symbol}/lifelines");
  const first = body.lifelines[0]!;
  body.lifelines = [
    first,
    { ...first, order_id: "b".repeat(32), end: "filled", end_reason: null },
    { ...first, order_id: "c".repeat(32), end: "cancel.owner", end_reason: null },
  ];
  return body;
}

function api(extra: Record<string, unknown> = {}): ApiStub {
  return stubApi({
    "/api/v1/audit/collections": example("/api/v1/audit/collections"),
    [`/api/v1/audit/snapshots/${SID}`]: snapshotExample(),
    "/api/v1/audit/findings": example("/api/v1/audit/findings"),
    "/api/v1/audit/market/AAA/heatmap": example<HeatmapT>("/api/v1/audit/market/{symbol}/heatmap"),
    "/api/v1/audit/market/AAA/lifelines": lifelines(),
    "/api/v1/audit/market/AAA/quality": example<QualityT>("/api/v1/audit/market/{symbol}/quality"),
    "/api/v1/audit/events": example("/api/v1/audit/events"),
    "/api/v1/audit/flows": example("/api/v1/audit/flows"),
    ...extra,
  });
}

beforeEach(() => {
  signIn();
  useSnapshotStore.setState({ collectionId: "default", snapshotId: SID });
});

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

async function tab(name: string): Promise<HTMLElement> {
  fireEvent.click(await screen.findByRole("tab", { name }));
  return screen.findByRole("tabpanel", { name });
}

describe("Market Analyse", () => {
  it("Quality: time-weighted measures with covered and excluded time", async () => {
    api();
    renderApp("/market?symbol=AAA");
    const panel = await tab("Quality");
    const q = example<QualityT>("/api/v1/audit/market/{symbol}/quality");
    expect((await within(panel).findAllByText(q.quoted_spread.money!, { exact: false })).length).toBeGreaterThan(0);
    expect(within(panel).getByText(/time-weighted/i)).toBeTruthy();
    const excluded = within(panel).getByRole("table", { name: "Covered and excluded time" });
    expect(within(excluded).getByRole("row", { name: /^Halt/ })).toBeTruthy();
    const horizons = within(panel).getByRole("table", { name: "Benchmarks per horizon" });
    expect(within(horizons).getAllByRole("row")).toHaveLength(q.horizons.length + 1);
    expect(within(panel).getByRole("table", { name: "Per phase" })).toBeTruthy();
  });

  it("Participants: each gateway as maker, taker and in auctions", async () => {
    const stub = api();
    renderApp("/market?symbol=AAA&analyse=participants");
    const panel = await screen.findByRole("tabpanel", { name: "Participants" });
    const flows = example<FlowsT>("/api/v1/audit/flows");
    const table = await within(panel).findByRole("table", { name: /Contributions/ });
    for (const g of flows.gateways) {
      const row = within(table).getByRole("row", { name: new RegExp(`^${g.gateway}`) });
      const cells = within(row).getAllByRole("cell").map((c) => c.textContent);
      expect(cells.slice(0, 5)).toEqual([g.bought, g.sold, g.maker, g.taker, g.auction].map((n) => n.toLocaleString("en-US")));
      expect(within(row).getByRole("link", { name: g.gateway }).getAttribute("href")).toBe(`/participants/${g.gateway}?symbol=AAA`);
    }
    expect(stub.calls("/api/v1/audit/flows").some((r) => r.url.includes("symbol=AAA"))).toBe(true);
  });

  it("Levels: lifetimes and withdrawals per price level", async () => {
    api();
    renderApp("/market?symbol=AAA&analyse=levels");
    const panel = await screen.findByRole("tabpanel", { name: "Levels" });
    const table = await within(panel).findByRole("table", { name: "Price levels" });
    const row = within(table).getAllByRole("row")[1]!;
    // The three orders share the first's level: one filled, two withdrawn.
    expect(within(row).getByText("3")).toBeTruthy();
    expect(within(panel).getByText(/Queue entry points/)).toBeTruthy();
  });

  it("Patterns without a scan says so rather than an empty chart", async () => {
    api({ "/api/v1/audit/behaviour": { snapshot_id: SID, symbol: "AAA", scan: null, result: null, detectors: [] } });  // prettier-ignore
    renderApp("/market?symbol=AAA");
    const panel = await tab("Patterns");
    expect((await within(panel).findByText(/No scan has succeeded/)).textContent).toContain('not "none found"');
    expect(within(panel).queryByTestId("chart")).toBeNull();
  });

  it("Events & checks: the symbol's findings, masks and a way to its records", async () => {
    const stub = api();
    renderApp("/market?symbol=AAA&analyse=checks");
    const panel = await screen.findByRole("tabpanel", { name: "Events & checks" });
    await within(panel).findAllByRole("link", { name: /Open card/ });
    expect(stub.calls("/api/v1/audit/findings").some((r) => decodeURIComponent(r.url).includes("q=symbol:AAA"))).toBe(true);
    fireEvent.click(within(panel).getByRole("link", { name: /Episodes of AAA/ }));
    await waitFor(() => expect(currentPath().startsWith("/explorer?")).toBe(true));
  });

  it("the tab is in the URL", async () => {
    api();
    renderApp("/market?symbol=AAA");
    await tab("Levels");
    await waitFor(() => expect(currentPath()).toContain("analyse=levels"));
  });
});
