// @vitest-environment jsdom
/**
 * The halt badge (found while taking the participant guide's screenshots: an
 * operator's halt read "HALT ADMIN_SYMBOL", the engine's code).
 */
import { afterEach, describe, expect, it } from "vitest";
import { cleanup, render, screen } from "@testing-library/react";
import { HaltBadge, haltLevel } from "@/components/market/Badges.js";

afterEach(cleanup);

describe("HaltBadge", () => {
  it.each([
    [null, "HALT", "Administrative halt"],
    ["ADMIN_SYMBOL", "HALT", "Administrative halt"],
    ["ADMIN_ALL", "HALT", "Administrative halt of the whole market"],
    ["L2", "HALT L2", "Circuit breaker level L2"],
  ])("level %s reads %s", (level, text, title) => {
    render(<HaltBadge level={level} />);
    const badge = screen.getByText(text);
    expect(badge.getAttribute("title")).toBe(title);
  });

  it("an operator's halt has no circuit-breaker level (the Circuit Breakers table shows —)", () => {
    expect([haltLevel("ADMIN_SYMBOL"), haltLevel("ADMIN_ALL"), haltLevel(null), haltLevel("L1")]).toEqual([null, null, null, "L1"]);  // prettier-ignore
  });
});
