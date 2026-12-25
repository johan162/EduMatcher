// @vitest-environment jsdom
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, cleanup, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { AuctionResultFrame, ClientFrame, ServerFrame } from "@edumatcher/terminal-types";

const sent: ClientFrame[] = [];
vi.mock("../src/lib/useTerminalStream.js", () => ({
  sendControl: (frame: ClientFrame) => sent.push(frame),
  useTerminalStream: () => undefined,
}));

// Lightweight Charts needs a real canvas, which jsdom has not got. The chart's
// data preparation is covered directly in bars.test.ts, so the panel itself is
// stubbed to a marker here. The `vwap` prop is surfaced as a data attribute so
// tests can assert on what SymbolDetail decided to pass down (T-H2) without
// needing a real chart render.
vi.mock("../src/components/PriceChart.js", () => ({
  PriceChart: ({ vwap }: { vwap?: number }) => <div data-testid="price-chart" data-vwap={vwap ?? ""} />,
}));

// Spies so a test can override the resolved/rejected value, unlike
// priceSnapshots below which no test needs to vary.
const dailyWindow = vi.fn();
const dailyForSymbol = vi.fn();
const trades = vi.fn();
const dailyRange = vi.fn();
vi.mock("../src/lib/api.js", () => ({
  api: {
    dailyForSymbol: () => dailyForSymbol(),
    trades: (...args: unknown[]) => trades(...args),
    dailyRange: () => dailyRange(),
    priceSnapshots: async () => ({ snapshots: [] }),
    // The lookback window the previous close is derived from: yesterday's
    // settled row plus the current session's, whose date marks "today".
    dailyWindow: () => dailyWindow(),
  },
}));

const { useLiveStore } = await import("../src/store/useLiveStore.js");
const { usePrefsStore } = await import("../src/store/usePrefsStore.js");
const { SymbolDetailView } = await import("../src/views/SymbolDetail.js");

const apply = (...frames: ServerFrame[]) => {
  for (const frame of frames) useLiveStore.getState().applyFrame(frame);
};

function show(path = "/symbol/AAPL") {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={client}>
      <MemoryRouter initialEntries={[path]}>
        <Routes>
          <Route path="/symbol" element={<SymbolDetailView />} />
          <Route path="/symbol/:sym" element={<SymbolDetailView />} />
        </Routes>
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

beforeEach(() => {
  sent.length = 0;
  useLiveStore.getState().reset();
  usePrefsStore.setState({ lastSymbol: null });
  trades.mockClear();
  dailyForSymbol.mockResolvedValue({
    daily: [
      {
        date: "2026-07-30",
        symbol: "AAPL",
        open_price: 149.7,
        high_price: 152.05,
        low_price: 148.1,
        close_price: 149.7,
        vwap: 149.94,
        volume: 184300,
        trade_count: 1204,
      },
    ],
  });
  dailyWindow.mockResolvedValue({
    daily: [
      {
        date: "2026-07-29",
        symbol: "AAPL",
        open_price: 147.0,
        high_price: 149.0,
        low_price: 146.5,
        close_price: 148.0,
        vwap: 147.8,
        volume: 150000,
        trade_count: 900,
      },
      {
        date: "2026-07-30",
        symbol: "AAPL",
        open_price: 149.7,
        high_price: 152.05,
        low_price: 148.1,
        close_price: 149.7,
        vwap: 149.94,
        volume: 184300,
        trade_count: 1204,
      },
    ],
  });
  trades.mockResolvedValue({
    trades: [
      {
        ts: "2026-07-30T14:00:00Z",
        trade_id: "T1",
        symbol: "AAPL",
        price: 150.0,
        quantity: 100,
        buy_gateway_id: "GW01",
        sell_gateway_id: "GW02",
      },
    ],
  });
  dailyRange.mockResolvedValue({
    daily: [
      {
        date: "2026-07-30",
        symbol: "AAPL",
        open_price: 149.7,
        high_price: 152.05,
        low_price: 148.1,
        close_price: 149.7,
        vwap: 149.94,
        volume: 184300,
        trade_count: 1204,
      },
    ],
  });
});
afterEach(cleanup);

describe("subscription lifetimes", () => {
  it("subscribes to CB for as long as the view is open", () => {
    // Halt detail is relevant to the instrument generally, not just its ladder.
    show();
    expect(sent).toEqual([{ t: "subscribe", ch: "CB", sym: "AAPL" }]);
  });

  it("releases CB on unmount", () => {
    show().unmount();
    expect(sent).toContainEqual({ t: "unsubscribe", ch: "CB", sym: "AAPL" });
  });

  it("does not subscribe to DEPTH until asked", async () => {
    // DEPTH is the heaviest channel and costs a real upstream subscription.
    show();
    expect(sent.filter((f) => "ch" in f && f.ch === "DEPTH")).toEqual([]);
  });

  it("subscribes to DEPTH when the toggle goes on", async () => {
    const user = userEvent.setup();
    show();

    await user.click(screen.getByLabelText("Depth"));

    expect(sent).toContainEqual({ t: "subscribe", ch: "DEPTH", sym: "AAPL" });
  });

  it("releases DEPTH when the toggle goes off again, keeping CB", async () => {
    const user = userEvent.setup();
    show();

    await user.click(screen.getByLabelText("Depth"));
    await user.click(screen.getByLabelText("Depth"));

    expect(sent).toContainEqual({ t: "unsubscribe", ch: "DEPTH", sym: "AAPL" });
    expect(sent).not.toContainEqual({ t: "unsubscribe", ch: "CB", sym: "AAPL" });
  });

  it("swaps subscriptions when the symbol changes", () => {
    const view = show("/symbol/AAPL");
    view.unmount();
    show("/symbol/MSFT");

    expect(sent).toContainEqual({ t: "unsubscribe", ch: "CB", sym: "AAPL" });
    expect(sent).toContainEqual({ t: "subscribe", ch: "CB", sym: "MSFT" });
  });
});

describe("symbol picker", () => {
  it("redirects to the alphabetically-first symbol when none was chosen before", async () => {
    apply({
      type: "hello",
      symbols: ["MSFT", "AAPL"],
      tickDecimals: {},
      indexes: [],
      sessionTimezone: "Europe/Stockholm",
      calf: "ACTIVE",
      gateway: "gw",
    });
    show("/symbol");

    await waitFor(() => expect(screen.getByRole("button", { name: "Symbol" })).toBeDefined());
    expect(screen.getByRole("button", { name: "Symbol" }).textContent).toContain("AAPL");
  });

  it("redirects to the last symbol viewed", async () => {
    usePrefsStore.getState().setLastSymbol("MSFT");
    apply({
      type: "hello",
      symbols: ["AAPL", "MSFT"],
      tickDecimals: {},
      indexes: [],
      sessionTimezone: "Europe/Stockholm",
      calf: "ACTIVE",
      gateway: "gw",
    });
    show("/symbol");

    await waitFor(() => expect(screen.getByRole("button", { name: "Symbol" })).toBeDefined());
    expect(screen.getByRole("button", { name: "Symbol" }).textContent).toContain("MSFT");
  });

  it("falls back to the alphabetically-first symbol when the last one is no longer listed", async () => {
    usePrefsStore.getState().setLastSymbol("ZZZZ");
    apply({
      type: "hello",
      symbols: ["AAPL", "MSFT"],
      tickDecimals: {},
      indexes: [],
      sessionTimezone: "Europe/Stockholm",
      calf: "ACTIVE",
      gateway: "gw",
    });
    show("/symbol");

    await waitFor(() => expect(screen.getByRole("button", { name: "Symbol" })).toBeDefined());
    expect(screen.getByRole("button", { name: "Symbol" }).textContent).toContain("AAPL");
  });

  it("says so before the symbol list has arrived", () => {
    show("/symbol");
    expect(screen.getByText(/Awaiting the symbol list/)).toBeDefined();
  });

  it("takes out no subscription while still picking", () => {
    show("/symbol");
    expect(sent).toEqual([]);
  });

  it("remembers the symbol switched to from the header picker", async () => {
    const user = userEvent.setup();
    apply({
      type: "hello",
      symbols: ["AAPL", "MSFT"],
      tickDecimals: {},
      indexes: [],
      sessionTimezone: "Europe/Stockholm",
      calf: "ACTIVE",
      gateway: "gw",
    });
    show("/symbol/AAPL");

    await user.click(screen.getByRole("button", { name: "Symbol" }));
    await user.click(await screen.findByRole("option", { name: "MSFT" }));

    await waitFor(() => expect(usePrefsStore.getState().lastSymbol).toBe("MSFT"));
  });
});

describe("header", () => {
  it("shows the last price and change against the previous close", async () => {
    // Previous close 148.00; the session open of 149.70 would give +0.42.
    apply({ type: "top", sym: "AAPL", seq: 1, ts: "t", last: 150.12, bid: 150.1, ask: 150.14 });
    show();

    expect(await screen.findByText("+2.12 (+1.43%)")).toBeDefined();
    expect(screen.getByText("vs prev close")).toBeDefined();
  });

  it("dashes the change before any price is known", () => {
    show();
    expect(screen.getAllByText("—").length).toBeGreaterThan(0);
  });

  it("banners when the previous-close window fails, instead of silently reading as vs-open", async () => {
    // Regression for T-H1: this view had no banner at all for this outage —
    // the header would fall back to "vs today's open" indistinguishably from
    // a symbol simply having no history on record.
    dailyWindow.mockRejectedValue(new Error("upstream unavailable"));
    apply({ type: "top", sym: "AAPL", seq: 1, ts: "t", last: 150.12 });
    show();

    expect((await screen.findAllByText("150.12")).length).toBeGreaterThan(0);
    await waitFor(() => expect(screen.getByText(/measured from today/)).toBeDefined());
  });
});

describe("values table", () => {
  it("reads live quote fields from the book and session fields from history", async () => {
    apply({ type: "top", sym: "AAPL", seq: 1, ts: "t", last: 150.12, bid: 150.1, ask: 150.14 });
    show();

    // Wait on the value, not the cell: the row renders a dash immediately and
    // only fills once the history query settles.
    await screen.findByText("149.94");
    expect(screen.getByTestId("value-VWAP").textContent).toBe("149.94");
    expect(screen.getByTestId("value-Bid").textContent).toBe("150.10");
    expect(screen.getByTestId("value-Ask").textContent).toBe("150.14");
    expect(screen.getByTestId("value-Mid (live)").textContent).toBe("150.12");
  });

  it("shows the spread between the two touch prices", async () => {
    apply({ type: "top", sym: "AAPL", seq: 1, ts: "t", last: 150.12, bid: 150.1, ask: 150.14 });
    show();

    expect((await screen.findByTestId("value-Spread")).textContent).toBe("0.04");
    expect(screen.getByText("3 bps")).toBeDefined();
  });

  it("takes the previous close from the day before, not from today's row", async () => {
    // `close_price` on the current session's rollup is its *running* close —
    // the last price under a second name. Today's row closes at 149.70.
    apply({ type: "top", sym: "AAPL", seq: 1, ts: "t", last: 150.12 });
    show();

    // The cell exists immediately with a dash and fills once the window query
    // settles, so this waits on the content rather than on the cell.
    await waitFor(() => expect(screen.getByTestId("value-Prev close").textContent).toBe("148.00"));
  });

  it("groups the figures rather than listing them flat", async () => {
    show();

    expect(await screen.findByText("Quote")).toBeDefined();
    for (const group of ["Session", "Activity"]) {
      expect(screen.getByText(group)).toBeDefined();
    }
    // The session phase lives in the header badge, not in the values.
    expect(screen.queryByText("Status")).toBeNull();
    expect(screen.queryByTestId("value-Phase")).toBeNull();
  });

  it("places the last price within the session range", async () => {
    apply({ type: "top", sym: "AAPL", seq: 1, ts: "t", last: 150.12 });
    show();

    // Low 148.10, high 152.05 — a shade over half way.
    const marker = await screen.findByTestId("range-marker");
    expect(marker.getAttribute("style")).toContain("51.");
  });

  it("dashes the midpoint when only one side is quoted", async () => {
    apply({ type: "top", sym: "AAPL", seq: 1, ts: "t", bid: 150.1 });
    show();

    expect((await screen.findByTestId("value-Mid (live)")).textContent).toBe("—");
  });
});

describe("halt context", () => {
  it("shows circuit-breaker detail for a halted symbol", async () => {
    apply(
      { type: "state", sym: "AAPL", seq: 1, ts: "t", session: "HALTED" },
      {
        type: "halt_context",
        sym: "AAPL",
        seq: 2,
        ts: "t",
        status: "HALTED",
        level: "L2",
        triggerPrice: 261.4,
      },
    );
    show();

    expect(await screen.findByText("Halted")).toBeDefined();
    expect(screen.getByText("Level L2")).toBeDefined();
    expect(screen.getByText(/Trigger 261.40/)).toBeDefined();
  });

  it("shows nothing extra for a symbol trading normally", () => {
    show();
    expect(screen.queryByText("Halted")).toBeNull();
  });
});

describe("auction banner", () => {
  const uncross = (sym: string): AuctionResultFrame => ({
    type: "auction_result",
    sym,
    seq: 1,
    ts: "2026-07-30T09:30:02.000Z",
    eqPrice: 149.85,
    eqQty: 12400,
    tradesCount: 38,
    imbalanceSide: "BUY",
    imbalanceQty: 1400,
  });

  it("announces this symbol's uncross", async () => {
    apply(uncross("AAPL"));
    show();

    expect(await screen.findByText("Auction uncrossed")).toBeDefined();
    expect(screen.getByText(/149.85 · 12,400 sh/)).toBeDefined();
  });

  it("shows the uncross time in the session timezone, not UTC", async () => {
    apply({
      type: "hello",
      symbols: ["AAPL"],
      tickDecimals: {},
      indexes: [],
      sessionTimezone: "Europe/Stockholm",
      calf: "ACTIVE",
      gateway: "gw",
    });
    apply(uncross("AAPL"));
    show();

    // 09:30:02Z is 11:30:02 in Stockholm (CEST) on 2026-07-30.
    expect(await screen.findByText("11:30:02")).toBeDefined();
  });

  it("names a circuit-breaker reopening rather than calling it a plain auction", async () => {
    // A reopening uncross and the scheduled closing uncross carry identical
    // fields; REASON is the only thing that distinguishes them.
    apply({ ...uncross("AAPL"), reason: "REOPEN" });
    show();

    expect(await screen.findByText("Reopening auction")).toBeDefined();
  });

  it("names the startup pass over restored GTC orders", async () => {
    apply({ ...uncross("AAPL"), reason: "RECOVERY" });
    show();

    expect(await screen.findByText("Startup uncross")).toBeDefined();
  });

  it("falls back to the generic wording when the gateway sends no reason", async () => {
    // An older gateway omits REASON entirely; the banner must still render.
    apply(uncross("AAPL"));
    show();

    expect(await screen.findByText("Auction uncrossed")).toBeDefined();
  });

  it("ignores an uncross for a different symbol", () => {
    apply(uncross("MSFT"));
    show();
    expect(screen.queryByText("Auction uncrossed")).toBeNull();
  });

  it("can be dismissed", async () => {
    const user = userEvent.setup();
    apply(uncross("AAPL"));
    show();

    await user.click(await screen.findByLabelText("Dismiss auction result"));
    expect(screen.queryByText("Auction uncrossed")).toBeNull();
  });
});

describe("depth panel", () => {
  it("explains the cost before the toggle is used", () => {
    show();
    expect(screen.getByText(/Enable the Depth toggle/)).toBeDefined();
  });

  it("waits for the first snapshot once subscribed", async () => {
    const user = userEvent.setup();
    show();

    await user.click(screen.getByLabelText("Depth"));

    expect(screen.getByText(/Awaiting the first depth snapshot/)).toBeDefined();
  });

  it("renders the ladder with per-level order counts", async () => {
    const user = userEvent.setup();
    show();
    await user.click(screen.getByLabelText("Depth"));

    apply({
      type: "depth",
      sym: "AAPL",
      seq: 1,
      ts: "t",
      levels: 10,
      bids: [
        [150.1, 1400, 4],
        [150.09, 800, 2],
      ],
      asks: [[150.12, 900, 2]],
    });

    expect(await screen.findByText("150.10")).toBeDefined();
    // 1,400 appears twice on the touch row — as the level's own size and as
    // the running total, which at the first level are the same number.
    expect(screen.getAllByText("1,400")).toHaveLength(2);
    // Then the running total pulls ahead: 1,400 + 800, echoed in the footer's
    // bid depth.
    expect(screen.getAllByText("2,200")).toHaveLength(2);
    expect(screen.getByText(/Imbalance/)).toBeDefined();
  });

  it("does not show another symbol's ladder", async () => {
    const user = userEvent.setup();
    show();
    await user.click(screen.getByLabelText("Depth"));

    apply({ type: "depth", sym: "MSFT", seq: 1, ts: "t", levels: 10, bids: [[421, 300, 1]], asks: [] });

    expect(screen.queryByText("421.00")).toBeNull();
  });
});

describe("chart presets", () => {
  it("defaults to the intraday window", () => {
    show();
    expect(screen.getByRole("button", { name: "1D" })).toBeDefined();
  });

  it("offers every preset from the design", () => {
    show();
    for (const preset of ["1D", "5D", "1M", "3M", "YTD", "All", "Live"]) {
      expect(screen.getByRole("button", { name: preset })).toBeDefined();
    }
  });

  it("keeps series toggles independent of the timeframe", async () => {
    const user = userEvent.setup();
    show();

    await user.click(screen.getByLabelText("OHLC"));
    await user.click(screen.getByRole("button", { name: "5D" }));

    expect((screen.getByLabelText("OHLC") as HTMLInputElement).checked).toBe(false);
  });

  it("draws today's VWAP on the presets that stay within today", async () => {
    // Regression for T-H2: only 1D and Live never scroll past the current
    // session, so only they can draw today's VWAP as a real benchmark.
    const user = userEvent.setup();
    show();

    await waitFor(() => expect(screen.getByTestId("price-chart").dataset.vwap).toBe("149.94"));

    await user.click(screen.getByRole("button", { name: "Live" }));
    expect(screen.getByTestId("price-chart").dataset.vwap).toBe("149.94");
  });

  it("suppresses the VWAP line on any preset spanning more than today", async () => {
    // 5D is still trade-bucketed like 1D, but it spans five sessions, not
    // one — a flat line at today's VWAP would be a real benchmark for only
    // the last of those five days and a coincidence for the rest, the same
    // failure the 1M/3M/YTD/All daily-bar presets have at a larger scale.
    const user = userEvent.setup();
    show();
    await waitFor(() => expect(screen.getByTestId("price-chart").dataset.vwap).toBe("149.94"));

    for (const preset of ["5D", "1M", "3M", "YTD", "All"]) {
      await user.click(screen.getByRole("button", { name: preset }));
      expect(screen.getByTestId("price-chart").dataset.vwap).toBe("");
    }
  });
});

describe("session statistics (L060 M6)", () => {
  it("says so when the history service does not answer", async () => {
    dailyForSymbol.mockRejectedValue(new Error("503"));
    show();
    expect(await screen.findByText(/Open, high, low, VWAP and volume are unavailable/)).toBeDefined();
  });

  it("gives the age of the statistics", async () => {
    show();
    expect(await screen.findByText(/^session totals \d+s old$/)).toBeDefined();
  });
});

describe("midnight UTC (L060 M7)", () => {
  afterEach(() => vi.useRealTimers());

  it("moves the chart window to the new day", async () => {
    vi.useFakeTimers({ toFake: ["Date", "setInterval", "clearInterval"] });
    vi.setSystemTime(new Date("2026-07-30T23:59:30Z"));
    show();
    await waitFor(() => expect(trades).toHaveBeenLastCalledWith("AAPL", "2026-07-30T00:00:00.000Z"));
    act(() => void vi.advanceTimersByTime(120_000));
    await waitFor(() => expect(trades).toHaveBeenLastCalledWith("AAPL", "2026-07-31T00:00:00.000Z"));
  });
});
