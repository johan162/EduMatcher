// @vitest-environment jsdom
/**
 * The Overview (AG18, design §9.2): tiles that state their scope and
 * counting basis, behavioural tiles only after a completed scan, the
 * activity strip whose brush opens Market, Needs review, and "What
 * changed?" unavailable until comparison analytics exist.
 */
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, screen, waitFor, within } from "@testing-library/react";
import type { ActivityT, SummaryT, SymbolsT } from "@/api/schemas";
import type { EChartProps } from "@/components/market/EChart";
import { msToNs, nsToMs } from "@/lib/ns";
import { useSnapshotStore } from "@/store/useSnapshotStore";
import { currentPath, example, renderApp, signIn, snapshotExample, stubApi, type ApiStub } from "./helpers";

const chart: { props: EChartProps | null } = { props: null };

vi.mock("@/components/market/EChart", () => ({
  EChart: (props: EChartProps) => {
    chart.props = props;
    return <div data-testid="chart" aria-label={props.ariaLabel} />;
  },
}));

const SID = "s-3f1c9a07be52d4e6a810";

function api(summary: SummaryT = example<SummaryT>("/api/v1/audit/summary")): ApiStub {
  return stubApi({
    "/api/v1/audit/collections": example("/api/v1/audit/collections"),
    [`/api/v1/audit/snapshots/${SID}`]: snapshotExample(),
    "/api/v1/audit/findings": example("/api/v1/audit/findings"),
    "/api/v1/audit/summary": summary,
    "/api/v1/audit/symbols": example("/api/v1/audit/symbols"),
    "/api/v1/audit/activity": example("/api/v1/audit/activity"),
  });
}

beforeEach(() => {
  signIn();
  useSnapshotStore.setState({ collectionId: "default", snapshotId: SID });
  chart.props = null;
});

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

describe("Overview", () => {
  it("each tile states its scope and its counting basis", async () => {
    api();
    renderApp("/overview");
    const summary = example<SummaryT>("/api/v1/audit/summary");
    const tile = await screen.findByRole("region", { name: "Executions" });
    expect(within(tile).getByText(String(summary.activity.executions))).toBeTruthy();
    expect(within(tile).getByText(/Scope: whole snapshot/)).toBeTruthy();
    expect(within(tile).getByText(summary.metrics["executions"]!.definition)).toBeTruthy();
    for (const name of ["Admitted orders", "Active gateways", "Consistency findings"]) {
      expect(within(screen.getByRole("region", { name })).getByText(/Scope:/)).toBeTruthy();
    }
    // Executions and shares by selected symbol, never summed across symbols.
    const symbols = example<SymbolsT>("/api/v1/audit/symbols");
    const first = symbols.symbols[0]!;
    const per = screen.getByRole("region", { name: `Traded shares in ${first.symbol}` });
    expect(within(per).getByText(first.volume.toLocaleString("en-US"))).toBeTruthy();
    expect(within(per).getByText(/shares of the symbol/)).toBeTruthy();
  });

  it("behavioural candidates appear only after a completed eligible scan", async () => {
    api();
    renderApp("/overview");
    await screen.findByRole("region", { name: "Executions" });
    expect(screen.queryByRole("region", { name: "Behavioural candidates" })).toBeNull();
    cleanup();
    const scanned = example<SummaryT>("/api/v1/audit/summary");
    scanned.findings["behaviour"] = { available: true, reason: null, count: 3 };
    api(scanned);
    renderApp("/overview");
    const tile = await screen.findByRole("region", { name: "Behavioural candidates" });
    expect(within(tile).getByText("3")).toBeTruthy();
  });

  it("a brush on the activity strip opens the same interval in Market", async () => {
    const stub = api();
    renderApp("/overview");
    await waitFor(() => expect(chart.props).not.toBeNull());
    const activity = example<ActivityT>("/api/v1/audit/activity");
    const a = nsToMs(activity.from_ns) + 1000;
    const b = a + 5000;
    chart.props!.onBrush!(a, b);
    await waitFor(() => expect(currentPath().startsWith("/market?")).toBe(true));
    const url = new URL(currentPath(), "http://gui.test");
    expect(url.searchParams.get("from")).toBe(msToNs(a));
    expect(url.searchParams.get("to")).toBe(msToNs(b));
    // The symbol the tiles show: the first of /symbols until one is chosen.
    expect(url.searchParams.get("symbol")).toBe(example<SymbolsT>("/api/v1/audit/symbols").symbols[0]!.symbol);
    expect(stub.calls("/api/v1/audit/activity").length).toBeGreaterThan(0);
  });

  it("the strip has a table equivalent and says why news is not marked", async () => {
    api();
    renderApp("/overview");
    const table = await screen.findByRole("table", { name: "Activity per bin" });
    const activity = example<ActivityT>("/api/v1/audit/activity");
    expect(within(table).getAllByRole("row")).toHaveLength(activity.bins.length + 1);
    expect(screen.getByText(/News markers are not shown/)).toBeTruthy();
  });

  it("What changed? is unavailable until comparison analytics exist", async () => {
    api();
    renderApp("/overview");
    const region = await screen.findByRole("region", { name: "What changed?" });
    expect(within(region).getByText(/Unavailable/)).toBeTruthy();
  });

  it("Needs review lists findings per lane, each linking to its card", async () => {
    api();
    renderApp("/overview");
    const region = await screen.findByRole("region", { name: "Needs review" });
    const link = (await within(region).findAllByRole("link", { name: /Open card/ }))[0]!;
    fireEvent.click(link);
    await waitFor(() => expect(currentPath().startsWith("/findings?")).toBe(true));
    expect(currentPath()).toContain("finding=");
  });
});
