/** Every text colour is readable on every surface it is used on, in both themes (WCAG AA, 4.5:1). */

import { describe, expect, it } from "vitest";
import css from "../src/index.css?raw";

const TEXT = ["fg", "fg-soft", "fg-dim", "fg-mute", "fg-faint", "link", "bid", "ask", "halt", "accent"];
const SURFACES = ["app", "panel"];

function palette(selector: string): Record<string, number[]> {
  const block = css.slice(css.indexOf(selector)).split("}")[0]!;
  return Object.fromEntries(
    [...block.matchAll(/--([a-z0-9-]+): (\d+) (\d+) (\d+);/g)].map((m) => [m[1]!, [+m[2]!, +m[3]!, +m[4]!]]),
  );
}

function luminance(rgb: number[]): number {
  const [r, g, b] = rgb.map((v) => (v / 255 <= 0.04045 ? v / 255 / 12.92 : ((v / 255 + 0.055) / 1.055) ** 2.4));
  return 0.2126 * r! + 0.7152 * g! + 0.0722 * b!;
}

function ratio(a: number[], b: number[]): number {
  const [hi, lo] = [luminance(a), luminance(b)].sort((x, y) => y - x);
  return (hi! + 0.05) / (lo! + 0.05);
}

describe.each([
  ["dark", "html.dark {"],
  ["light", "html:not(.dark) {"],
])("%s theme", (_name, selector) => {
  const colours = palette(selector);
  it.each(SURFACES.flatMap((surface) => TEXT.map((text) => [text, surface])))("%s on %s", (text, surface) => {
    expect(ratio(colours[text]!, colours[surface]!)).toBeGreaterThanOrEqual(4.5);
  });
  it("text on the accent colour", () => {
    expect(ratio(colours["accent-fg"]!, colours["accent"]!)).toBeGreaterThanOrEqual(4.5);
  });
});
