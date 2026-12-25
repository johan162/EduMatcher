// @vitest-environment jsdom
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, cleanup, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { ServerFrame } from "@edumatcher/terminal-types";

// Lightweight Charts needs a real canvas; the series logic is in index-series.test.ts.
vi.mock("../src/components/IndexChart.js", () => ({ IndexChart: () => <div data-testid="index-chart" /> }));

const indexSnapshots = vi.fn();
const indexEvents = vi.fn();
vi.mock("../src/lib/api.js", () => ({
  api: {
    indexSnapshots: (...args: unknown[]) => indexSnapshots(...args),
    indexDaily: async () => ({ daily: [] }),
    indexEvents: () => indexEvents(),
  },
}));

const { useLiveStore } = await import("../src/store/useLiveStore.js");
const { IndexView } = await import("../src/views/IndexView.js");

const apply = (...frames: ServerFrame[]) => {
  for (const frame of frames) useLiveStore.getState().applyFrame(frame);
};

function show() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={client}>
      <IndexView />
    </QueryClientProvider>,
  );
}

beforeEach(() => {
  indexSnapshots.mockReset().mockResolvedValue({ snapshots: [] });
  indexEvents.mockReset().mockResolvedValue({ events: [] });
  useLiveStore.getState().reset();
  apply(
    {
      type: "hello",
      symbols: [],
      tickDecimals: {},
      indexes: ["EDU"],
      sessionTimezone: "UTC",
      calf: "ACTIVE",
      gateway: "gw",
    },
    { type: "index", sym: "EDU", seq: 1, ts: "t", level: 1010, open: 1000, high: 1020.5, low: 990.25 },
  );
});
afterEach(() => {
  cleanup();
  vi.useRealTimers();
});

describe("Index view (L060)", () => {
  it("shows the live open, high and low on the intraday default (M2)", () => {
    show();
    const value = (label: string) => screen.getByText(label, { selector: "dt" }).nextElementSibling?.textContent;
    expect(value("Open")).toBe("1000.00");
    expect(value("High")).toBe("1020.50");
    expect(value("Low")).toBe("990.25");
  });

  it("says when the history service does not answer, and keeps the live level (M1)", async () => {
    indexSnapshots.mockRejectedValue(new Error("503"));
    show();
    expect((await screen.findByRole("status")).textContent).toMatch(/chart history is unavailable/i);
    expect(screen.getByText("1010.00")).toBeDefined();
  });

  it("says when the list of changes could not be read (M1)", async () => {
    indexEvents.mockRejectedValue(new Error("503"));
    show();
    expect((await screen.findByRole("status")).textContent).toMatch(/recent changes are unavailable/i);
  });

  it("moves the chart window at midnight UTC (M7)", async () => {
    vi.useFakeTimers({ toFake: ["Date", "setInterval", "clearInterval"] });
    vi.setSystemTime(new Date("2026-07-30T23:59:30Z"));
    show();
    await waitFor(() => expect(indexSnapshots).toHaveBeenLastCalledWith("EDU", "2026-07-30", "1m"));
    act(() => void vi.advanceTimersByTime(120_000));
    await waitFor(() => expect(indexSnapshots).toHaveBeenLastCalledWith("EDU", "2026-07-31", "1m"));
  });
});
