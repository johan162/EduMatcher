// @vitest-environment jsdom
import { beforeEach, describe, expect, it } from "vitest";
import { DENSITY_ORDER, STALE_AFTER_CHOICES, usePrefsStore } from "../src/store/usePrefsStore.js";

beforeEach(() => {
  localStorage.clear();
  usePrefsStore.setState({ density: "standard" });
});

describe("density", () => {
  it("defaults to standard", () => {
    expect(usePrefsStore.getState().density).toBe("standard");
  });

  it("cycles through every preset and wraps", () => {
    const seen = DENSITY_ORDER.map(() => {
      const current = usePrefsStore.getState().density;
      usePrefsStore.getState().cycleDensity();
      return current;
    });

    expect(new Set(seen).size).toBe(DENSITY_ORDER.length);
    expect(usePrefsStore.getState().density).toBe("standard");
  });

  it("survives a reload", () => {
    usePrefsStore.getState().setDensity("dense");
    expect(localStorage.getItem("terminal-prefs")).toContain("dense");
  });
});

describe("fade threshold (L060 M8)", () => {
  it("offers only values that survive being stored as JSON", () => {
    expect(JSON.parse(JSON.stringify(STALE_AFTER_CHOICES))).toEqual([...STALE_AFTER_CHOICES]);
  });
});
