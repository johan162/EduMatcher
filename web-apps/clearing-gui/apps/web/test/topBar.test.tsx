// @vitest-environment jsdom
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, screen } from "@testing-library/react";
import { useAuthStore } from "@/store/useAuthStore";
import { renderApp, signIn, stubApi } from "./helpers";

beforeEach(() => {
  useAuthStore.getState().logout();
});

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

describe("top bar", () => {
  it("shows the wordmark, the session phase and who is logged in", async () => {
    signIn("TRADER", "TRADER01");
    stubApi({
      "/api/v1/session": {
        state: "CONTINUOUS",
        state_since: "2026-12-25T09:00:00Z",
        sessions_enabled: true,
        next: { state: "CLOSING_AUCTION", at: new Date(Date.now() + 90_000).toISOString() },
        last_trade_id: null,
        time_scale: 1,
        session_timezone: "Europe/Stockholm",
        session_date: "2026-12-25",
      },
    });
    renderApp("/me/positions");
    expect(screen.getByText("pm-clearing-ui")).toBeTruthy();
    expect(screen.getByText("Trader")).toBeTruthy();
    expect(await screen.findByText("Continuous")).toBeTruthy();
    expect(screen.getByLabelText("exchange clock").title).toBe("Europe/Stockholm");
  });

  it("the help button opens the help drawer; Escape closes it", async () => {
    signIn("ADMIN", "OPS01");
    stubApi({});
    renderApp("/overview");
    fireEvent.click(screen.getByRole("button", { name: "Help" }));
    const drawer = screen.getByRole("dialog", { name: "Help" });
    expect(drawer.textContent).toContain("Getting Started");
    fireEvent.click(screen.getByRole("button", { name: "Units" }));
    expect(drawer.textContent).toContain("minor units");
    fireEvent.keyDown(window, { key: "Escape" });
    expect(screen.queryByRole("dialog", { name: "Help" })).toBeNull();
  });
});
