// @vitest-environment jsdom
/**
 * The sidebar highlights exactly the screen shown (found while taking the
 * participant guide's screenshots: on Trade History, "/orders/history", the
 * Active Orders entry, "/orders", was highlighted too).
 */
import { afterEach, describe, expect, it } from "vitest";
import { cleanup, render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { Sidebar } from "@/components/layout/Sidebar.js";
import { useAuthStore } from "@/store/useAuthStore.js";

afterEach(cleanup);

function active(path: string, role: "TRADER" | "MARKET_MAKER"): string[] {
  useAuthStore.setState({ role });
  render(
    <MemoryRouter initialEntries={[path]}>
      <Sidebar />
    </MemoryRouter>,
  );
  return screen.getAllByRole("link").filter((a) => a.getAttribute("aria-current") === "page").map((a) => a.textContent ?? "");  // prettier-ignore
}

describe("Sidebar", () => {
  it.each([
    ["/orders", "TRADER", ["Active Orders"]],
    ["/orders/history", "TRADER", ["Trade History"]],
    ["/orders/entry", "TRADER", ["Order Entry"]],
    ["/quotes", "MARKET_MAKER", ["Quote Management"]],
    ["/quotes/bootstrap", "MARKET_MAKER", ["Quote Bootstrap"]],
  ] as const)("%s highlights only its own entry", (path, role, expected) => {
    expect(active(path, role)).toEqual(expected);
  });
});
