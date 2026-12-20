// @vitest-environment jsdom
/**
 * Replay illustrations (AG22, design §9.11.2-§9.11.3): the Illustrate layer
 * in Market Replay and the swimlane in the Explorer drawer. For each kind
 * the frame table is its frame list and a gap freezes it; and each keeps
 * its source rule (ladder blocks only from a re-run, dashed heuristic
 * links, the auction's indicative fallback, no cross-clock latency,
 * thresholds from the recorded configuration).
 */
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, screen, waitFor, within } from "@testing-library/react";
import type { FramesT, HeatmapT, JobT } from "@/api/schemas";
import type { EChartProps } from "@/components/market/EChart";
import { useSnapshotStore } from "@/store/useSnapshotStore";
import { currentPath, example, renderApp, signIn, snapshotExample, stubApi } from "./helpers";

const charts: EChartProps[] = [];
vi.mock("@/components/market/EChart", () => ({
  EChart: (props: EChartProps) => {
    charts.push(props);
    return <div data-testid="chart" aria-label={props.ariaLabel} />;
  },
}));

const SID = "s-3f1c9a07be52d4e6a810";
const T0 = 1781506800000000000n;
const ns = (s: number) => String(T0 + BigInt(Math.round(s * 1000)) * 1_000_000n);
const ORDER = "a".repeat(32);
type Frame = FramesT["frames"][number];

const level = (p: number, q: number) => ({ price_ticks: p, qty: q });
const GAP: Frame = { seq: 0, event: "gap", from_ns: ns(5), to_ns: ns(6), freeze: true, detail: "2 message(s) missing" };

/** Each kind's frames: a recorded one, the gap, another; and its context. */
const FIXTURES: Record<string, { frames: Frame[]; context: Record<string, unknown>; extra?: string }> = {
  queue_ladder: {
    frames: [
      { seq: 0, event: "book", t_ns: ns(1), state: { bids: [level(9990, 100)], asks: [level(10010, 200)] } },
      { seq: 0, event: "book", t_ns: ns(8), state: { bids: [level(9990, 50)], asks: [level(10010, 200)] } },
    ],
    context: { blocks: false, reason: "QUEUE_ORDER_NOT_DETERMINABLE", detail: "SEQUENCE_GAP: the engine-wide sequence jumps" },
  },
  layering: {
    frames: [
      { seq: 0, event: "order", t_ns: ns(1), state: { levels: { bids: [level(9990, 100)], asks: [level(10020, 500)] }, mine: [{ order_id: ORDER, gateway: "TRADER02", side: "SELL", price_ticks: 10020, qty: 500, state: "book" }] } },  // prettier-ignore
      { seq: 0, event: "trade", key: "k2", t_ns: ns(8), state: { levels: null, mine: [], trade_id: "t1", price_ticks: 10010, qty: 50, buyer: "TRADER02", seller: "MM01", aggressor: "BUY" } },  // prettier-ignore
    ],
    context: { gateway: "TRADER02", aggregated: false },
  },
  domino: {
    frames: [
      { seq: 0, event: "trigger", key: "k1", t_ns: ns(1), state: { order_id: ORDER, gateway: "TRADER03", stop_price_ticks: 9990, trigger_price_ticks: 9990, becomes: "MARKET", link: { from_key: "k3", confidence: "RECORDED" } } },  // prettier-ignore
      { seq: 0, event: "trigger", key: "k2", t_ns: ns(6.5), state: { order_id: "b".repeat(32), gateway: "TRADER02", stop_price_ticks: 9985, trigger_price_ticks: 9985, becomes: "MARKET", link: { from_key: "k3", confidence: "HEURISTIC" } } },  // prettier-ignore
      { seq: 0, event: "trade", key: "k3", t_ns: ns(8), state: { trade_id: "t1", price_ticks: 9990, qty: 200, buyer: "MM01", seller: "TRADER02", aggressor: "SELL" } },  // prettier-ignore
    ],
    context: {},
  },
  momentum: {
    frames: [
      { seq: 0, event: "trade", key: "k1", t_ns: ns(1), state: { trade_id: "t1", price_ticks: 10000, qty: 10, aggressor: "BUY", mine: [] } },  // prettier-ignore
      { seq: 0, event: "trade", key: "k2", t_ns: ns(8), state: { trade_id: "t2", price_ticks: 10010, qty: 10, aggressor: "SELL", mine: [] } },  // prettier-ignore
    ],
    context: { gateway: "TRADER02", aggregated: false },
  },
  corridor: {
    frames: [
      { seq: 0, event: "trade", key: "k1", t_ns: ns(1), state: { trade_id: "t1", price_ticks: 10000, qty: 10, aggressor: "BUY" } },  // prettier-ignore
      { seq: 0, event: "halted", key: "k2", t_ns: ns(8), state: { source: "OPERATOR", level: null, reference_ticks: null, corridor_low_ticks: null, corridor_high_ticks: null, trigger_ticks: null } },  // prettier-ignore
    ],
    context: { config: { source: "recorded configuration", enforce_circuit_breakers: false, enforce_collars: false, levels: [{ name: "L1", price_shift_pct: 0.05, halt_duration_ns: "300000000000" }], collar: null } },  // prettier-ignore
  },
  auction: {
    frames: [
      { seq: 0, event: "indicative", key: "k1", t_ns: ns(1), state: { price_ticks: 10000, qty: 100, imbalance_qty: 0, imbalance_side: null } },  // prettier-ignore
      { seq: 0, event: "uncross", key: "k2", t_ns: ns(8), state: { price_ticks: 10000, volume: 100, trades: 2, reason: null } },  // prettier-ignore
    ],
    context: { curves: false, reason: "no book was observed during the call: only the recorded indicative price and imbalance are drawn" },  // prettier-ignore
  },
  smp: {
    frames: [
      { seq: 0, event: "resting", t_ns: ns(1), state: { gateway: "TRADER01", orders: [{ order_id: "b".repeat(32), gateway: "TRADER01", side: "BUY", price_ticks: 9985, qty: 50, state: "book" }] } },  // prettier-ignore
      { seq: 0, event: "smp", key: "k2", t_ns: ns(8), state: { cancelled: ORDER, reason: "SELF_MATCH_PREVENTED", gateway: "TRADER01" } },  // prettier-ignore
    ],
    context: { policies: { TRADER01: "CANCEL_AGGRESSOR" } },
  },
};

function body(kind: string, change: (b: FramesT) => void = () => {}): FramesT {
  const f = FIXTURES[kind]!;
  const frames = [f.frames[0]!, GAP, ...f.frames.slice(1)].map((x, i) => ({ ...x, seq: i }));
  const b: FramesT = {
    ...example<FramesT>("/api/v1/audit/frames"),
    kind,
    symbol: "AAA",
    source: "recorded",
    from_ns: ns(0),
    to_ns: ns(10),
    frames,
    skipped: [],
    skipped_ns: "0",
    context: f.context,
  };
  change(b);
  return b;
}

function heatmap(): HeatmapT {
  return { ...example<HeatmapT>("/api/v1/audit/market/{symbol}/heatmap"), from_ns: ns(0), to_ns: ns(10) };
}

function api(frames: (url: URL) => unknown, extra: Record<string, unknown> = {}) {
  return stubApi({
    "/api/v1/audit/collections": example("/api/v1/audit/collections"),
    [`/api/v1/audit/snapshots/${SID}`]: snapshotExample(),
    "/api/v1/audit/findings": example("/api/v1/audit/findings"),
    "/api/v1/audit/episodes": example("/api/v1/audit/episodes"),
    "/api/v1/audit/market/AAA/heatmap": heatmap(),
    "/api/v1/audit/market/AAA/lifelines": example("/api/v1/audit/market/{symbol}/lifelines"),
    "/api/v1/audit/market/AAA/book": example("/api/v1/audit/market/{symbol}/book"),
    "/api/v1/audit/events": example("/api/v1/audit/events"),
    "/api/v1/audit/frames": frames,
    ...extra,
  });
}

const TITLES: Record<string, string> = {
  queue_ladder: "Queue ladder, AAA",
  layering: "Layering, AAA",
  domino: "Domino chain, AAA",
  momentum: "Momentum path, AAA",
  corridor: "Price corridor, AAA",
  auction: "Auction curves, AAA",
  smp: "SMP collision, AAA",
};

function illustrate(kind: string, extra = "") {
  renderApp(`/market?symbol=AAA&mode=replay&at=${ns(1)}&ill=${kind}${kind === "layering" || kind === "momentum" ? "&igw=TRADER02" : ""}${extra}`);  // prettier-ignore
  return screen.findByRole("region", { name: TITLES[kind] });
}

/** The option the illustration's chart got last. */
function option(title: string) {
  return charts.filter((c) => c.ariaLabel.startsWith(title)).at(-1)!.option as {
    series: { id?: string; type?: string; data?: unknown[]; lineStyle?: { type?: string } }[];
    yAxis?: unknown;
  };
}

beforeEach(() => {
  signIn();
  useSnapshotStore.setState({ collectionId: "default", snapshotId: SID });
  charts.length = 0;
});
afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

describe("every replay illustration", () => {
  it.each(Object.keys(FIXTURES))("%s: its frame table is its frame list, and a gap freezes it", async (kind) => {
    api(() => body(kind));
    const region = await illustrate(kind);
    const table = await within(region).findByRole("table", { name: `${TITLES[kind]}: frames` });
    expect(within(table).getAllByRole("row")).toHaveLength(body(kind).frames.length + 1);
    expect(within(region).getByTestId("source-badge").textContent).toBe("Recorded");
    fireEvent.click(within(table).getAllByRole("row")[2]!); // the gap
    expect(within(region).getByRole("status", { name: "No data" }).textContent).toContain("2 message(s) missing");
  });
});

describe("source rules", () => {
  it("the queue ladder without a re-run: level bars and not determinable", async () => {
    api(() => body("queue_ladder"));
    const region = await illustrate("queue_ladder");
    await within(region).findByRole("table", { name: /frames/ });
    expect(region.textContent).toContain("Queue order not determinable");
    expect(region.textContent).toContain("SEQUENCE_GAP");
    const ids = option(TITLES["queue_ladder"]!).series.map((s) => s.id);
    expect(ids.some((id) => id?.startsWith("block-"))).toBe(false);
    expect(ids).toEqual(expect.arrayContaining(["bids", "asks"]));
  });

  it("the queue ladder from a re-run: a block per order, badged Reproduced", async () => {
    const job: JobT = { ...example<JobT>("/api/v1/audit/jobs/{job_id}"), job_id: "j-ladder", kind: "queue", state: "succeeded", result_id: "j-ladder" };  // prettier-ignore
    const stub = api(
      (url) =>
        url.searchParams.get("job")
          ? body("queue_ladder", (b) => {
              b.source = "reproduced";
              b.context = { blocks: true, reason: null, validity: { state: "exact", invalid_from: null, withheld: 0 } };
              b.frames = [{ seq: 0, event: "book", t_ns: ns(1), state: { bids: [{ order_id: ORDER, gateway: "TRADER01", price_ticks: 9990, qty: 60 }, { order_id: "b".repeat(32), gateway: "TRADER02", price_ticks: 9990, qty: 40 }], asks: [] } }];  // prettier-ignore
            })
          : body("queue_ladder"),
      { "POST /api/v1/audit/jobs": { ...job, state: "queued", result_id: null }, "/api/v1/audit/jobs/j-ladder": job },
    );
    const region = await illustrate("queue_ladder");
    fireEvent.click(await within(region).findByRole("button", { name: "Reproduce the queue order" }));
    await waitFor(() => expect(within(region).getByTestId("source-badge").textContent).toBe("Reproduced"));
    const blocks = option(TITLES["queue_ladder"]!).series.filter((s) => s.id?.startsWith("block-"));
    expect(blocks.length).toBe(2);
    expect(stub.calls("/api/v1/audit/jobs").map((r) => r.body)).toEqual([{ kind: "queue", snapshot_id: SID, options: { symbol: "AAA" } }]);  // prettier-ignore
  });

  it("the domino chain draws heuristic links dashed, recorded ones solid", async () => {
    api(() => body("domino"));
    const region = await illustrate("domino");
    await within(region).findByRole("table", { name: /frames/ });
    fireEvent.click(within(region).getByRole("button", { name: "Static" }));
    const links = option(TITLES["domino"]!).series.find((s) => s.id === "links")!.data as { lineStyle: { type: string }; confidence: string }[];  // prettier-ignore
    expect(links.map((l) => [l.confidence, l.lineStyle.type])).toEqual([["RECORDED", "solid"], ["HEURISTIC", "dashed"]]);
    expect(region.textContent).toContain("dashed: inferred");
  });

  it("auction curves fall back to the indicative price without the call's book", async () => {
    api(() => body("auction"));
    const region = await illustrate("auction");
    await within(region).findByRole("table", { name: /frames/ });
    expect(region.textContent).toContain("only the recorded indicative price");
    const ids = option(TITLES["auction"]!).series.map((s) => s.id);
    expect(ids).not.toContain("demand");
    expect(ids).toContain("indicative");
  });

  it("the corridor shows the thresholds of the recorded configuration", async () => {
    api(() => body("corridor"));
    const region = await illustrate("corridor");
    await within(region).findByRole("table", { name: /frames/ });
    expect(region.textContent).toContain("recorded configuration");
    expect(region.textContent).toContain("L1: 5.0%");
    expect(region.textContent).toContain("not enforced in this run");
  });

  it("the illustration and Replay share the cursor", async () => {
    api(() => body("momentum"));
    const region = await illustrate("momentum");
    const table = await within(region).findByRole("table", { name: /frames/ });
    fireEvent.click(within(table).getAllByRole("row")[3]!);
    await waitFor(() => expect(new URL(currentPath(), "http://gui.test").searchParams.get("at")).toBe(ns(8)));
  });
});

describe("the swimlane in the Explorer drawer", () => {
  it("shows the order's messages between lanes, each delta on one clock", async () => {
    const swim = body("smp", (b) => {
      b.kind = "swimlane";
      b.context = { lanes: ["gateway", "engine", "book", "counterparty", "drop copy", "recorder"], order: ORDER, symbol: "AAA" };
      b.frames = [
        { seq: 0, event: "message", key: "k1", t_ns: ns(1), state: { topic: "order.new", from_lane: "gateway", to_lane: "engine", clocks: { receipt_ns: ns(1) }, deltas: [] } },  // prettier-ignore
        { seq: 1, event: "message", key: "k2", t_ns: ns(1.002), state: { topic: "order.ack.TRADER01", from_lane: "engine", to_lane: "gateway", clocks: { receipt_ns: ns(1.002), engine_ns: ns(0.9) }, deltas: [{ clock: "receipt", delta_ns: "2000000", since_key: "k1" }] } },  // prettier-ignore
        { seq: 2, event: "missing", t_ns: ns(3), state: { code: "TERMINAL_MISSING", detail: "no terminal event" } },
      ];
    });
    const ep = example<{ episodes: Record<string, unknown>[] }>("/api/v1/audit/episodes").episodes[0]!;
    const detail = example<Record<string, unknown>>("/api/v1/audit/episodes/{episode_id}");
    stubApi({
      "/api/v1/audit/collections": example("/api/v1/audit/collections"),
      [`/api/v1/audit/snapshots/${SID}`]: snapshotExample(),
      "/api/v1/audit/episodes": example("/api/v1/audit/episodes"),
      [`/api/v1/audit/episodes/${ep["id"]}`]: { ...detail, episode: { ...(detail["episode"] as object), kind: "order", anchor: ORDER } },  // prettier-ignore
      "/api/v1/audit/frames": swim,
      [`/api/v1/audit/stories/order/${ORDER}`]: example("/api/v1/audit/stories/{entity_kind}/{entity_id}"),
    });
    renderApp(`/explorer?episode=${ep["id"]}&dtab=messages`);
    const region = await screen.findByRole("region", { name: `Messages of ${ORDER.slice(0, 8)}` });
    const table = await within(region).findByRole("table", { name: /frames/ });
    expect(within(table).getAllByRole("row")).toHaveLength(4);
    expect(region.textContent).toContain("TERMINAL_MISSING");
    expect(region.textContent).toContain("receipt +2.000 ms");
    expect(region.textContent).not.toMatch(/latency/i);
    const lanes = (option(`Messages of ${ORDER.slice(0, 8)}`).yAxis as { data: string[] }).data;
    expect(lanes).toEqual(swim.context["lanes"]);
  });
});
