/**
 * C1 (config-gui review 2026-12): import read only values already of the
 * expected YAML type and put a default in place of anything else, silently.
 * The engine's loaders (config_coerce.as_int / as_float) accept a quoted
 * number, so a valid file opened and saved again changed meaning.
 */

import { describe, expect, it } from "vitest";
import { parseYamlToDraft } from "../src/index.js";

const BASE = `
symbols:
  AAPL: {tick_decimals: 2, last_buy_price: 150.0}
participants:
  - id: TRADER01
    role: TRADER
`;

describe("import reads every value the engine would read", () => {
  it("takes a quoted number as the number", () => {
    const { draft, notes } = parseYamlToDraft(
      BASE +
        `engine_tuning:
  snapshot_interval_sec: "7"
  recent_trades_maxlen: "250"
auction_indicative_interval_sec: "2"
`,
    );
    expect(draft.snapshotIntervalSec).toBe(7);
    expect(draft.recentTradesMaxlen).toBe(250);
    expect(draft.auctionIndicativeIntervalSec).toBe(2);
    expect(notes).toEqual([]);
  });

  it("says which value it could not read, and what it holds instead", () => {
    const { draft, notes } = parseYamlToDraft(
      BASE +
        `engine_tuning:
  recent_trades_maxlen: lots
enforce_collars: "false"
`,
    );
    expect(draft.recentTradesMaxlen).toBe(20);
    expect(draft.enforceCollars).toBe(true);
    expect(notes).toHaveLength(2);
    expect(notes.join("\n")).toContain("engine_tuning.recent_trades_maxlen");
    expect(notes.join("\n")).toContain("lots");
    expect(notes.join("\n")).toContain("enforce_collars");
  });

  it("numbers and booleans written as such are read as before", () => {
    const { draft, notes } = parseYamlToDraft(BASE + "engine_tuning: {recent_trades_maxlen: 30}\nenforce_collars: false\n");
    expect(draft.recentTradesMaxlen).toBe(30);
    expect(draft.enforceCollars).toBe(false);
    expect(notes).toEqual([]);
  });
});
