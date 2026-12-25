// @vitest-environment jsdom
/** Every chart drawn with Lightweight Charts carries TradingView's notice and link (L054). */

import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";
import { ChartCredit } from "../src/components/ChartCredit.js";

afterEach(cleanup);

const SOURCES = Object.entries(
  import.meta.glob("../src/**/*.tsx", { eager: true, query: "?raw", import: "default" }) as Record<string, string>,
);

describe("chart attribution", () => {
  it("names TradingView and links to it", () => {
    render(<ChartCredit />);
    const link = screen.getByRole("link", { name: /TradingView, Inc\./ });
    expect(link.getAttribute("href")).toBe("https://www.tradingview.com/");
  });

  it("is part of every component that creates a chart", () => {
    const charts = SOURCES.filter(([, text]) => text.includes("createChart("));
    expect(charts.length).toBeGreaterThan(0);
    expect(charts.filter(([, text]) => !text.includes("<ChartCredit />")).map(([path]) => path)).toEqual([]);
  });
});
