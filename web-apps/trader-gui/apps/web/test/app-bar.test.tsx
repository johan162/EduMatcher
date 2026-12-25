// @vitest-environment jsdom
/** The shared top bar and its parts. The master is web-apps/shared/test/app-bar.test.tsx. */

import { act, cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { AppBar } from "../src/shell/AppBar.js";
import { ConnectionBadge, type ConnectionBadgeState } from "../src/shell/ConnectionBadge.js";
import { FONT_SIZE_FACTOR, initialTheme, SIZE_KEY, startDisplay, THEME_KEY, useDisplayStore } from "../src/shell/display.js";
import { HelpButton } from "../src/shell/HelpButton.js";
import { formatCountdown, phaseMeta, SessionIndicator } from "../src/shell/SessionIndicator.js";

const TOPICS = [
  { id: "a", title: "First", blocks: [{ paragraphs: ["Text A"], terms: [{ term: "Bid", text: "To buy" }] }] },
  { id: "b", title: "Second", blocks: [{ paragraphs: ["Text B"], note: "Remember" }] },
];

const bar = (extra: Partial<Parameters<typeof AppBar>[0]> = {}) =>
  render(<AppBar app="pm-x" version="1.2.3" help={<HelpButton topics={TOPICS} />} {...extra} />);

function windowWidth(width: number) {
  vi.stubGlobal("innerWidth", width);
  act(() => void window.dispatchEvent(new Event("resize")));
}

beforeEach(() => {
  localStorage.clear();
  useDisplayStore.setState({ theme: "dark", fontSize: "XS" });
});
afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

describe("AppBar", () => {
  it("has one order in every application", () => {
    const { container } = bar({
      context: <span>CONTEXT</span>,
      session: <span>SESSION</span>,
      tools: <span>TOOLS</span>,
      connection: { state: "live", detail: "gw" },
      identity: { id: "OPS01", role: "ADMIN", onLogout: () => undefined },
    });
    const text = container.textContent ?? "";
    const order = ["MarketSim", "pm-x", "v1.2.3", "CONTEXT", "SESSION", "TOOLS", "LIVE", "gw", "OPS01", "Admin"];
    const at = order.map((word) => text.indexOf(word));
    expect(at).toEqual([...at].sort((a, b) => a - b));
    expect(at).not.toContain(-1);
    expect(screen.getAllByRole("button").map((b) => b.getAttribute("aria-label"))).toEqual([
      "About MarketSim",
      "Theme: dark",
      "Settings",
      "Help",
      "Log out",
    ]);
  });

  it("leaves out what the application has no function for", () => {
    bar();
    expect(screen.queryByTestId("connection-badge")).toBeNull();
    expect(screen.queryByRole("button", { name: "Log out" })).toBeNull();
  });

  it("logs out", () => {
    const onLogout = vi.fn();
    bar({ identity: { id: "T1", role: "TRADER", onLogout } });
    fireEvent.click(screen.getByRole("button", { name: "Log out" }));
    expect(onLogout).toHaveBeenCalledOnce();
  });

  it("drops text in steps as the window narrows or the size grows", () => {
    bar();
    const step = () => screen.getByRole("banner").dataset.narrow;
    windowWidth(1920);
    expect(step()).toBe("0");
    windowWidth(1300);
    expect(step()).toBe("1");
    windowWidth(1024);
    expect(step()).toBe("3");
    windowWidth(1920);
    act(() => useDisplayStore.getState().setFontSize("L"));
    expect(step()).toBe("1");
  });
});

describe("theme and size", () => {
  it("follows the operating system until a choice is stored", () => {
    vi.stubGlobal("matchMedia", (query: string) => ({ matches: query.includes("light") }));
    expect(initialTheme()).toBe("light");
    localStorage.setItem(THEME_KEY, "dark");
    expect(initialTheme()).toBe("dark");
  });

  it("stores both choices and applies them to the document", () => {
    document.body.insertAdjacentHTML("beforeend", '<div id="root"></div>');
    startDisplay();
    bar();
    fireEvent.click(screen.getByRole("button", { name: "Theme: dark" }));
    expect(localStorage.getItem(THEME_KEY)).toBe("light");
    expect(document.documentElement.classList.contains("dark")).toBe(false);

    fireEvent.click(screen.getByRole("button", { name: "Settings" }));
    expect(screen.getByRole("radio", { name: "XS" }).getAttribute("aria-checked")).toBe("true");
    fireEvent.click(screen.getByRole("radio", { name: "XL" }));
    expect(localStorage.getItem(SIZE_KEY)).toBe("XL");
    expect(document.getElementById("root")?.style.zoom).toBe(String(FONT_SIZE_FACTOR.XL));

    fireEvent.keyDown(window, { key: "Escape" });
    expect(screen.queryByRole("group", { name: "Settings" })).toBeNull();
    document.getElementById("root")?.remove();
  });
});

describe("HelpButton", () => {
  it("opens with the button or Ctrl+/, changes topic and closes with Escape", () => {
    render(<HelpButton topics={TOPICS} />);
    fireEvent.click(screen.getByRole("button", { name: "Help" }));
    expect(screen.getByRole("dialog", { name: "Help" }).textContent).toContain("To buy");
    fireEvent.click(screen.getByRole("button", { name: "Second" }));
    expect(screen.getByText("Remember")).toBeTruthy();
    fireEvent.keyDown(window, { key: "Escape" });
    expect(screen.queryByRole("dialog")).toBeNull();
    fireEvent.keyDown(window, { key: "/", ctrlKey: true });
    expect(screen.getByRole("dialog", { name: "Help" })).toBeTruthy();
    fireEvent.keyDown(window, { key: "/", ctrlKey: true });
    expect(screen.queryByRole("dialog")).toBeNull();
  });
});

describe("ConnectionBadge", () => {
  it.each<[ConnectionBadgeState, string]>([
    ["live", "LIVE"],
    ["connecting", "CONNECTING"],
    ["reconnecting", "RECONNECTING"],
    ["offline", "OFFLINE"],
  ])("says %s in words", (state, word) => {
    render(<ConnectionBadge state={state} detail="source" />);
    expect(screen.getByRole("status").textContent).toBe(`${word}source`);
  });
});

describe("SessionIndicator", () => {
  const inMs = (ms: number) => new Date(Date.now() + ms).toISOString();

  it("formats a countdown", () => {
    expect(formatCountdown(188_230)).toBe("03:08");
    expect(formatCountdown(3_862_000)).toBe("01:04:22");
    expect(formatCountdown(-5_000)).toBe("00:00");
  });

  it("names a phase, and Unknown for anything else", () => {
    expect(phaseMeta("CONTINUOUS").label).toBe("Continuous");
    expect(phaseMeta("NEW_PHASE").label).toBe("Unknown");
    expect(phaseMeta(null).label).toBe("Unknown");
  });

  it("counts down to a future transition", () => {
    render(<SessionIndicator state="OPENING_AUCTION" nextState="CONTINUOUS" nextAt={inMs(90_500)} timeZone="UTC" />);
    expect(screen.getByLabelText("session phase").textContent).toBe("Opening Auction");
    expect(screen.getByLabelText("time to next session phase").textContent).toMatch(/^in 01:(30|29)$/);
  });

  it("gives the time in the phase when no transition is known, or it has passed", () => {
    const since = Date.now() - 65_000;
    render(<SessionIndicator state="CONTINUOUS" nextState="CLOSED" nextAt={inMs(-1_000)} since={since} timeZone="UTC" />);
    expect(screen.queryByLabelText("time to next session phase")).toBeNull();
    expect(screen.getByLabelText("time elapsed in phase").textContent).toMatch(/^01:0[56] elapsed$/);
  });

  it("shows only Unknown and the clock before the phase is known", () => {
    render(<SessionIndicator state={null} nextState="CONTINUOUS" nextAt={inMs(60_000)} since={1} timeZone="UTC" />);
    expect(screen.queryByLabelText("time to next session phase")).toBeNull();
    expect(screen.queryByLabelText("time elapsed in phase")).toBeNull();
    expect(screen.getByLabelText("exchange clock").textContent).toMatch(/^\d\d:\d\d:\d\d$/);
  });

  it("shows the clock in the exchange's timezone", () => {
    vi.useFakeTimers({ toFake: ["Date"], now: new Date("2026-07-01T10:00:00Z") });
    render(<SessionIndicator state="CONTINUOUS" nextState={null} nextAt={null} timeZone="Europe/Stockholm" />);
    expect(screen.getByLabelText("exchange clock").textContent).toBe("12:00:00");
    vi.useRealTimers();
  });

  it("falls back to UTC for a zone the browser does not know", () => {
    render(<SessionIndicator state="CONTINUOUS" nextState={null} nextAt={null} timeZone="Not/AZone" />);
    expect(screen.getByLabelText("exchange clock").textContent).toMatch(/^\d\d:\d\d:\d\d UTC$/);
  });
});
