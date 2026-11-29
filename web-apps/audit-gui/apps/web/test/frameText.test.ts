/**
 * A frame's words in the frame table (found while taking the operator
 * guide's screenshots: every trade of the Layering illustration read
 * "undefined sold undefined to undefined at ?").
 */
import { describe, expect, it } from "vitest";
import { frameText, type Frame } from "@/components/illustrations/frames";

describe("frameText", () => {
  it("names a flow frame's trade, carried at the top level", () => {
    const f = { seq: 0, event: "trade", seller: "S01", buyer: "N02", qty: 200, price: { ticks: 9991, money: "99.91" } };  // prettier-ignore
    expect(frameText(f as unknown as Frame, 2)).toBe("S01 sold 200 to N02 at 99.91");
  });

  it("names an illustration's trade, carried in its state, at the symbol's scale", () => {
    const f = { seq: 0, event: "trade", state: { trade_id: "AAA-T1", price_ticks: 9991, qty: 200, buyer: "N02", seller: "S01", aggressor: "SELL" } };  // prettier-ignore
    expect(frameText(f as unknown as Frame, 2)).toBe("S01 sold 200 to N02 at 99.91");
  });
});
