// @vitest-environment jsdom
/**
 * Participants (AG18, design §9.5, §9.1 compare): the ranked list, the
 * profile's tabs with definitions and sample counts, the outcome funnel
 * (its numbers are `/participants`'), the inventory path labelled "net
 * traded in window", counterparties from `/flows`, compare mode, and the
 * link to clearing that keeps gateway, symbol and date.
 */
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, screen, waitFor, within } from "@testing-library/react";
import type { FlowsT, FramesT, ParticipantDetailT, ParticipantsT } from "@/api/schemas";
import type { EChartProps } from "@/components/market/EChart";
import { useBasketStore } from "@/store/useBasketStore";
import { useSnapshotStore } from "@/store/useSnapshotStore";
import { currentPath, example, renderApp, signIn, snapshotExample, stubApi, type ApiStub } from "./helpers";

const charts: EChartProps[] = [];

vi.mock("@/components/market/EChart", () => ({
  EChart: (props: EChartProps) => {
    charts.push(props);
    return <div data-testid="chart" aria-label={props.ariaLabel} />;
  },
}));

const SID = "s-3f1c9a07be52d4e6a810";

/** How the funnel labels each end (system cancels by reason). */
const END_LABEL: Record<string, string> = {
  filled: "Filled",
  "cancel.owner": "Owner-cancelled",
  "cancel.system": "System-cancelled",
  expired: "Expired",
  open: "Still open",
};
const LIST = "/api/v1/audit/participants";
const DETAIL = "/api/v1/audit/participants/{gateway}";

function detail(gateway: string): ParticipantDetailT {
  const body = example<ParticipantDetailT>(DETAIL);
  body.participant = { ...body.participant, gateway };
  return body;
}

/** Two participants: the contract's TRADER02 row, and a TRADER01 with one symbol fewer. */
function list(): ParticipantsT {
  const body = example<ParticipantsT>(LIST);
  const t2 = body.participants.find((p) => p.gateway === "TRADER02")!;
  body.participants = [{ ...t2, gateway: "TRADER01", executions: 99, owner_cancels: 0, symbols: ["AAA"] }, t2];
  body.count = 2;
  return body;
}

function api(): ApiStub {
  const t1 = detail("TRADER01");
  t1.participant = list().participants[0]!;
  t1.symbols = t1.symbols.filter((s) => s.symbol === "AAA");
  return stubApi({
    "/api/v1/audit/collections": example("/api/v1/audit/collections"),
    [`/api/v1/audit/snapshots/${SID}`]: snapshotExample(),
    "/api/v1/audit/findings": example("/api/v1/audit/findings"),
    [LIST]: list(),
    "/api/v1/audit/participants/TRADER02": detail("TRADER02"),
    "/api/v1/audit/participants/TRADER01": t1,
    "/api/v1/audit/flows": example("/api/v1/audit/flows"),
    "/api/v1/audit/frames": example("/api/v1/audit/frames"),
  });
}

beforeEach(() => {
  signIn();
  useSnapshotStore.setState({ collectionId: "default", snapshotId: SID });
  useBasketStore.setState({ items: [], current: null, open: false });
  charts.length = 0;
});

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

describe("Participants list", () => {
  it("ranks gateways by the selected metric and opens a profile", async () => {
    api();
    renderApp("/participants");
    const table = await screen.findByRole("table", { name: "Participants" });
    const names = () => within(table).getAllByRole("link").map((a) => a.textContent);
    expect(names()).toEqual(["TRADER01", "TRADER02"]); // by executions, 99 first
    fireEvent.change(screen.getByLabelText("Rank by"), { target: { value: "owner_cancels" } });
    expect(names()[0]).toBe("TRADER02");
    fireEvent.click(within(table).getByRole("link", { name: "TRADER02" }));
    await waitFor(() => expect(currentPath()).toBe("/participants/TRADER02"));
  });
});

describe("Participant profile", () => {
  it("the Activity tab shows each metric's definition and sample counts", async () => {
    api();
    renderApp("/participants/TRADER02");
    const body = detail("TRADER02");
    const rate = await screen.findByRole("region", { name: "Cancelled-order rate" });
    const r = body.participant.cancelled_order_rate;
    expect(within(rate).getByText(`${r.numerator} of ${r.denominator}`, { exact: false })).toBeTruthy();
    expect(within(rate).getByText(body.metrics["cancelled_order_rate"]!.definition)).toBeTruthy();
    const life = screen.getByRole("region", { name: "Order lifetime" });
    expect(within(life).getByText(`n = ${body.participant.lifetime.n}`, { exact: false })).toBeTruthy();
    expect(within(life).getByText(`${body.participant.lifetime.censored} censored`, { exact: false })).toBeTruthy();
    for (const tab of ["Activity", "Symbols", "Execution", "Counterparties", "Inventory & outcomes", "Findings & stories"]) {
      expect(screen.getByRole("tab", { name: tab })).toBeTruthy();
    }
  });

  it("the outcome funnel's numbers are the participant's outcomes", async () => {
    api();
    renderApp("/participants/TRADER02?tab=inventory");
    const funnel = await screen.findByRole("region", { name: "Order outcomes" });
    const o = detail("TRADER02").participant.outcomes;
    const bar = (label: RegExp) => within(funnel).getByRole("row", { name: label });
    expect(within(bar(/^Submitted/)).getByText(String(o.submitted))).toBeTruthy();
    expect(within(bar(/^Rejected/)).getByText(String(o.rejected))).toBeTruthy();
    expect(within(bar(/^Admitted/)).getByText(String(o.admitted))).toBeTruthy();
    for (const end of o.ends) {
      const label = `${END_LABEL[end.end]}${end.reason ? `: ${end.reason}` : ""}`;
      const row = within(funnel).getByRole("row", { name: new RegExp(`^${label}`) });
      expect(within(row).getByText(String(end.orders))).toBeTruthy();
      if (end.partially_filled) expect(within(row).getByText(`${end.partially_filled} partially filled`)).toBeTruthy();
    }
    // Left-to-right bars, not a pie: each bar is a width share of submitted.
    expect(funnel.querySelectorAll("[data-bar]").length).toBe(3 + o.ends.length);
  });

  it("the inventory path is labelled net traded in window", async () => {
    api();
    renderApp("/participants/TRADER02?tab=inventory&symbol=AAA");
    const region = await screen.findByRole("region", { name: /Net traded in window/ });
    expect(within(region).getByText(/not a position/)).toBeTruthy();
    const frames = example<FramesT>("/api/v1/audit/frames");
    const net = frames.frames.find((f) => f.event === "trade")!.net!;
    const table = await within(region).findByRole("table", { name: /Net traded in window/ });
    expect(within(table).getByText(String(net["TRADER02"] ?? 0))).toBeTruthy();
    await waitFor(() => expect(charts.some((c) => c.ariaLabel.includes("net traded in window"))).toBe(true));
  });

  it("counterparties: the pair table and the directed seller x buyer matrix", async () => {
    const stub = api();
    renderApp("/participants/TRADER02?tab=counterparties&symbol=BBB");
    const matrix = await screen.findByRole("table", { name: /Seller × buyer/ });
    const flows = example<FlowsT>("/api/v1/audit/flows");
    for (const p of flows.pairs) {
      const row = within(matrix).getByRole("row", { name: new RegExp(`^${p.seller}`) });
      expect(within(row).getByText(p.volume.toLocaleString("en-US"), { exact: false })).toBeTruthy();
    }
    const pairs = screen.getByRole("table", { name: "Pairs" });
    const involving = flows.pairs.filter((p) => p.seller === "TRADER02" || p.buyer === "TRADER02");
    expect(within(pairs).getAllByRole("row")).toHaveLength(involving.length + 1);
    expect(stub.calls("/api/v1/audit/flows").some((r) => r.url.includes("symbol=BBB"))).toBe(true);
  });

  it("links to clearing with the gateway, symbol and date", async () => {
    api();
    renderApp("/participants/TRADER02?symbol=AAA");
    const link = await screen.findByRole("link", { name: /Open in clearing/ });
    const url = new URL(link.getAttribute("href")!);
    const days = snapshotExample() as unknown as { days: { day: string }[] };
    expect(url.port).toBe("8096");
    expect(url.pathname).toBe("/participants/TRADER02/trades");
    expect(url.searchParams.get("symbol")).toBe("AAA");
    expect(url.searchParams.get("from")).toBe(days.days[0]!.day);
    expect(url.searchParams.get("to")).toBe(days.days.at(-1)!.day);
  });

  it("pins the gateway to the basket", async () => {
    api();
    renderApp("/participants/TRADER02");
    fireEvent.click(await screen.findByRole("button", { name: /Pin to basket/ }));
    expect(useBasketStore.getState().items.map((i) => [i.kind, i.ref])).toEqual([["gateway", "TRADER02"]]);
  });
});

describe("Compare mode", () => {
  it("shows coverage differences first, then the metrics on shared axes", async () => {
    api();
    renderApp("/participants?compare=TRADER01,TRADER02");
    const coverage = await screen.findByRole("region", { name: "Coverage differences" });
    const metrics = await screen.findByRole("region", { name: "Metrics side by side" });
    expect(coverage.compareDocumentPosition(metrics) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
    // TRADER02 has BBB, TRADER01 not: shown as a difference, not compared.
    expect(within(coverage).getByText(/BBB/)).toBeTruthy();
    expect(within(coverage).getByText(/only TRADER02/)).toBeTruthy();
    const row = within(metrics).getByRole("row", { name: /^Executions/ });
    expect(within(row).getByText("99")).toBeTruthy();
    // One chart, both gateways, one time axis and one quantity axis.
    await waitFor(() => expect(charts.some((c) => c.ariaLabel.includes("TRADER01 and TRADER02"))).toBe(true));
    const option = charts.filter((c) => c.ariaLabel.includes("TRADER01 and TRADER02")).at(-1)!.option as {
      series: unknown[];
      xAxis: unknown;
      yAxis: unknown;
    };
    expect(option.series).toHaveLength(2);
    expect(Array.isArray(option.xAxis) ? option.xAxis.length : 1).toBe(1);
    expect(Array.isArray(option.yAxis) ? option.yAxis.length : 1).toBe(1);
  });

  it("opens from two gateways pinned in the basket", async () => {
    api();
    renderApp("/participants");
    const pin = (ref: string) =>
      useBasketStore.getState().pin({ kind: "gateway", ref, label: ref, snapshotId: SID, collectionId: "default", generation: 1, link: `/participants/${ref}` });  // prettier-ignore
    pin("TRADER01");
    pin("TRADER02");
    fireEvent.click(await screen.findByRole("link", { name: /Compare pinned gateways/ }));
    await waitFor(() => expect(currentPath()).toBe("/participants?compare=TRADER01%2CTRADER02"));
  });
});
