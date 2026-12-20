// @vitest-environment jsdom
/**
 * The illustration player and the first illustrations (AG19, design
 * §9.11): controls tied to the shared cursor, gaps that freeze the frame,
 * the time-compression label, the static equivalent by default for reduced
 * motion and keyboard-only users, the source badge, the flow ring (its pair
 * totals are the counterparty matrix's; no cycle lit without a completed scan), the
 * sliding-window Sankey and news absorption's unavailable state.
 */
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { act, cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import type { EChartsOption } from "echarts";
import type { FlowsT, FramesT } from "@/api/schemas";
import type { EChartProps } from "@/components/market/EChart";
import { IllustrationPlayer } from "@/components/illustrations/IllustrationPlayer";
import { windowPairs } from "@/components/illustrations/frames";
import { resetInputModality } from "@/lib/motion";
import { useSnapshotStore } from "@/store/useSnapshotStore";
import { apiError, currentPath, example, renderApp, signIn, snapshotExample, stubApi } from "./helpers";

const charts: EChartProps[] = [];

vi.mock("@/components/market/EChart", () => ({
  EChart: (props: EChartProps) => {
    charts.push(props);
    return <div data-testid="chart" aria-label={props.ariaLabel} />;
  },
}));

const SID = "s-3f1c9a07be52d4e6a810";
const T0 = 1781506800000000000n;
const S = 1_000_000_000n;
const at = (s: number) => String(T0 + BigInt(s) * S);

type Frame = FramesT["frames"][number];

/** Trades at 0 s, 1 s, a gap 2-3 s, a trade at 4 s, then an idle 60 s, a trade at 64 s. */
function frames(): FramesT {
  const body = example<FramesT>("/api/v1/audit/frames");
  const trade = (seq: number, s: number, seller: string, buyer: string, qty: number): Frame => ({
    seq,
    event: "trade",
    key: `k${seq}`,
    t_ns: at(s),
    seller,
    buyer,
    qty,
    price: { ticks: 10000, money: "100.00" },
    net: {},
    pairs: [],
  });
  const list: Frame[] = [
    trade(0, 0, "A", "B", 10),
    trade(1, 1, "B", "C", 20),
    { seq: 2, event: "gap", from_ns: at(2), to_ns: at(3), freeze: true, detail: "2 message(s) missing" },
    trade(3, 4, "C", "A", 30),
    trade(4, 64, "A", "B", 5),
  ];
  // The state each trade leaves: cumulative pairs, net traded.
  const pairs = new Map<string, { trades: number; volume: number }>();
  const net: Record<string, number> = {};
  for (const f of list) {
    if (f.event !== "trade") continue;
    const key = `${f.seller}|${f.buyer}`;
    const was = pairs.get(key) ?? { trades: 0, volume: 0 };
    pairs.set(key, { trades: was.trades + 1, volume: was.volume + f.qty! });
    net[f.buyer!] = (net[f.buyer!] ?? 0) + f.qty!;
    net[f.seller!] = (net[f.seller!] ?? 0) - f.qty!;
    f.net = { ...net };
    f.pairs = [...pairs].map(([k, v]) => ({ seller: k.split("|")[0]!, buyer: k.split("|")[1]!, ...v }));
  }
  return {
    ...body,
    from_ns: at(0),
    to_ns: at(65),
    bucketed: false,
    frames: list,
    skipped: [{ from_ns: at(4), to_ns: at(64), duration_ns: String(60n * S) }],
    skipped_ns: String(60n * S),
  };
}

/** The option the stub chart got last: the player builds it from the state index. */
function lastOption(): EChartsOption & { title?: { text?: string }; animation?: boolean } {
  return charts.at(-1)!.option as EChartsOption & { title?: { text?: string }; animation?: boolean };
}

function player(body: FramesT = frames()) {
  return render(
    <MemoryRouter>
      <IllustrationPlayer
        title="Test ring"
        frames={body}
        decimals={2}
        build={(state, { animate }) => ({ title: { text: String(state) }, animation: animate })}
      />
    </MemoryRouter>,
  );
}

function caption(): string {
  return screen.getByTestId("cursor").textContent ?? "";
}

function reducedMotion(on: boolean) {
  vi.stubGlobal("matchMedia", (q: string) => ({ matches: on && q.includes("reduce"), media: q, addEventListener() {}, removeEventListener() {} }));  // prettier-ignore
}

beforeEach(() => {
  charts.length = 0;
  resetInputModality();
  reducedMotion(false);
  fireEvent.pointerDown(document);
});

afterEach(() => {
  cleanup();
  vi.useRealTimers();
  vi.unstubAllGlobals();
});

describe("IllustrationPlayer", () => {
  it("play, pause, step and speed move the shared cursor", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    player();
    // It opens on the final state: the last frame under the cursor.
    expect(caption()).toContain("Frame 5 of 5");
    fireEvent.click(screen.getByRole("button", { name: "First frame" }));
    expect(caption()).toContain("Frame 1 of 5");
    fireEvent.click(screen.getByRole("button", { name: "Step forward" }));
    expect(caption()).toContain("Frame 2 of 5");
    expect(caption()).toContain("B sold 20 to C");
    fireEvent.click(screen.getByRole("button", { name: "Step back" }));
    expect(caption()).toContain("Frame 1 of 5");
    fireEvent.change(screen.getByLabelText("Speed"), { target: { value: "20" } });
    fireEvent.click(screen.getByRole("button", { name: "Play" }));
    await act(async () => vi.advanceTimersByTime(400));
    expect(caption()).not.toContain("Frame 1 of 5");
    fireEvent.click(screen.getByRole("button", { name: "Pause" }));
    const paused = caption();
    await act(async () => vi.advanceTimersByTime(5000));
    expect(caption()).toBe(paused);
    // The event table shares the cursor: a row moves it, and it marks it.
    const table = screen.getByRole("table", { name: "Test ring: frames" });
    fireEvent.click(within(table).getAllByRole("row")[4]!);
    expect(caption()).toContain("Frame 4 of 5");
    expect(within(table).getAllByRole("row")[4]!.getAttribute("aria-selected")).toBe("true");
    // Next trade skips the freeze frame's neighbours by event, not by time.
    fireEvent.click(screen.getByRole("button", { name: "First frame" }));
    fireEvent.click(screen.getByRole("button", { name: "Next trade" }));
    expect(caption()).toContain("Frame 2 of 5");
  });

  it("a gap freezes the frame under a no-data overlay, never tweened", () => {
    player();
    fireEvent.click(within(screen.getByRole("table", { name: "Test ring: frames" })).getAllByRole("row")[3]!);
    const overlay = screen.getByRole("status", { name: "No data" });
    expect(overlay.textContent).toContain("2 message(s) missing");
    // The state is the last trade's before the gap, drawn without easing.
    expect(lastOption().title?.text).toBe("1");
    expect(lastOption().animation).toBe(false);
  });

  it("the time-compression label lists the skipped spans", () => {
    player();
    const label = screen.getByText(/idle periods skipped \(1 min 0 s\)/);
    expect(label.textContent).toMatch(/^×\d+ speed/);
    const spans = screen.getByRole("list", { name: "Skipped idle spans" });
    expect(within(spans).getAllByRole("listitem")).toHaveLength(1);
    expect(spans.textContent).toContain("1 min 0 s");
  });

  it("reduced motion gets the static final state and the table by default", () => {
    reducedMotion(true);
    player();
    expect(screen.getByTestId("chart").getAttribute("aria-label")).toBe("Test ring: final state");
    expect(screen.queryByRole("button", { name: "Play" })).toBeNull();
    expect(screen.getByRole("table", { name: "Test ring: frames" })).toBeTruthy();
    expect(lastOption().animation).toBe(false);
    // Animation stays one click away.
    fireEvent.click(screen.getByRole("button", { name: "Animated" }));
    expect(screen.getByRole("button", { name: "Play" })).toBeTruthy();
  });

  it("a keyboard-only user gets the static equivalent by default", () => {
    resetInputModality();
    fireEvent.keyDown(document, { key: "Tab" });
    player();
    expect(screen.getByTestId("chart").getAttribute("aria-label")).toBe("Test ring: final state");
  });

  it("the source badge shows in both views", () => {
    player();
    expect(screen.getByTestId("source-badge").textContent).toBe("Recorded");
    fireEvent.click(screen.getByRole("button", { name: "Static" }));
    expect(screen.getByTestId("source-badge").textContent).toBe("Recorded");
  });

  it("bucketed frames say so", () => {
    const body = frames();
    body.bucketed = true;
    player(body);
    expect(screen.getByText(/each frame is a bucket/)).toBeTruthy();
  });
});

describe("the sliding window", () => {
  it("is the flow of the trades inside it, from cumulative frames", () => {
    const body = frames();
    // At the last trade (64 s) a 10 s window holds that trade alone.
    expect(windowPairs(body, 4, 10_000)).toEqual([{ seller: "A", buyer: "B", trades: 1, volume: 5 }]);
    // At 4 s, a 5 s window holds the trades at 0, 1 and 4 s.
    const w = windowPairs(body, 3, 5_000);
    expect(Object.fromEntries(w.map((p) => [`${p.seller}>${p.buyer}`, p.volume]))).toEqual({ "A>B": 10, "B>C": 20, "C>A": 30 });
  });
});

/** Frames for the flow ring that agree with the contract's /flows example. */
function ringFrames(flows: FlowsT, kind: string): FramesT {
  const body = example<FramesT>("/api/v1/audit/frames");
  const pairs: Frame["pairs"] = [];
  const net: Record<string, number> = {};
  const list = flows.pairs.map((p, i): Frame => {
    pairs.push({ seller: p.seller, buyer: p.buyer, trades: p.trades, volume: p.volume });
    net[p.buyer] = (net[p.buyer] ?? 0) + p.volume;
    net[p.seller] = (net[p.seller] ?? 0) - p.volume;
    return {
      seq: i,
      event: "trade",
      key: `k${i}`,
      t_ns: at(i),
      seller: p.seller,
      buyer: p.buyer,
      qty: p.volume,
      price: { ticks: 25000, money: "2.5000" },
      net: kind === "flow_ring" ? { ...net } : null,
      pairs: [...pairs],
    };
  });
  return { ...body, kind, symbol: "BBB", frames: list, skipped: [], skipped_ns: "0", from_ns: at(0), to_ns: at(list.length) };
}

describe("illustrations in Participants › Counterparties", () => {
  beforeEach(() => {
    signIn();
    useSnapshotStore.setState({ collectionId: "default", snapshotId: SID });
  });

  function api() {
    const flows = example<FlowsT>("/api/v1/audit/flows");
    return stubApi({
      "/api/v1/audit/collections": example("/api/v1/audit/collections"),
      [`/api/v1/audit/snapshots/${SID}`]: snapshotExample(),
      "/api/v1/audit/participants/TRADER02": example("/api/v1/audit/participants/{gateway}"),
      "/api/v1/audit/flows": flows,
      "/api/v1/audit/frames": (url: URL) => ringFrames(flows, url.searchParams.get("kind")!),
    });
  }

  it("the flow ring's pair totals are the counterparty matrix's, with no cycle highlighting", async () => {
    api();
    renderApp("/participants/TRADER02?tab=counterparties&symbol=BBB");
    await screen.findByRole("region", { name: "Flow ring, BBB" });
    await waitFor(() => expect(charts.some((c) => c.ariaLabel.startsWith("Flow ring, BBB"))).toBe(true));
    const ring = charts.filter((c) => c.ariaLabel.startsWith("Flow ring, BBB")).at(-1)!.option as {
      series: { id?: string; data?: { seller: string; buyer: string; volume: number; trades: number }[] }[];
    };
    const edges = ring.series.find((s) => s.id === "edges")!.data!;
    const flows = example<FlowsT>("/api/v1/audit/flows");
    const totals = (rows: { seller: string; buyer: string; volume: number; trades: number }[]) =>
      Object.fromEntries(rows.map((p) => [`${p.seller}>${p.buyer}`, [p.volume, p.trades]]));
    expect(totals(edges)).toEqual(totals(flows.pairs));
    // And the matrix on the same tab shows the same volumes.
    const matrix = screen.getByRole("table", { name: /Seller × buyer/ });
    for (const p of flows.pairs) {
      const row = within(matrix).getByRole("row", { name: new RegExp(`^${p.seller}`) });
      expect(row.textContent).toContain(p.volume.toLocaleString("en-US"));
    }
    // Without a completed circular_ring result nothing lights, and it says why.
    expect(ring.series.find((s) => s.id === "cycles")!.data).toEqual([]);
    expect(screen.getByTestId("ring-cycles").textContent).toMatch(/needs a completed circular_ring scan|could not be read/);
  });

  it("the Sankey plays the same flows in a sliding window", async () => {
    const stub = api();
    renderApp("/participants/TRADER02?tab=counterparties&symbol=BBB&illustration=sankey");
    await screen.findByRole("region", { name: "Flow Sankey, BBB" });
    expect(await screen.findByLabelText("Window")).toBeTruthy();
    await waitFor(() => expect(stub.calls("/api/v1/audit/frames").some((r) => r.url.includes("kind=sankey"))).toBe(true));
    expect(currentPath()).toContain("illustration=sankey");
  });
});

describe("news absorption", () => {
  beforeEach(() => {
    signIn();
    useSnapshotStore.setState({ collectionId: "default", snapshotId: SID });
  });

  it("says why it cannot be drawn while the clock offset is not measured", async () => {
    stubApi({
      "/api/v1/audit/collections": example("/api/v1/audit/collections"),
      [`/api/v1/audit/snapshots/${SID}`]: { ...snapshotExample(), sim_context: simContext() },
      "/api/v1/audit/findings": example("/api/v1/audit/findings"),
      "/api/v1/audit/market/AAA/heatmap": example("/api/v1/audit/market/{symbol}/heatmap"),
      "/api/v1/audit/market/AAA/lifelines": example("/api/v1/audit/market/{symbol}/lifelines"),
      "/api/v1/audit/market/AAA/quality": example("/api/v1/audit/market/{symbol}/quality"),
      "/api/v1/audit/events": example("/api/v1/audit/events"),
      "/api/v1/audit/frames": () =>
        apiError(409, "CAPABILITY_UNAVAILABLE", "the simulator's clock offset is not measured", { reason: "CLOCK_OFFSET_UNKNOWN" }),
    });
    renderApp("/market?symbol=AAA");
    const panel = await screen.findByRole("region", { name: "News absorption, AAA" });
    expect(await within(panel).findByText(/clock offset/)).toBeTruthy();
    expect(within(panel).getByText(/CLOCK_OFFSET_UNKNOWN/)).toBeTruthy();
  });
});

function simContext() {
  return {
    source: "market_sim_news.db",
    sha256: "0".repeat(64),
    news_events: 4,
    value_jumps: 1,
    first_ns: null,
    last_ns: null,
    offset: { measured: false, offset_ns: null, uncertainty_ns: null, reason: "NO_CO_OBSERVED_EVENTS", detail: "" },
    clock: "simulator",
    evidence: false,
  };
}
