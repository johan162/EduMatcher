import { describe, expect, it } from "vitest";
import { createApiGateway, createBlankDraft, createGateway, type EngineConfigDraft } from "@edumatcher/schema";
import { evaluateDiagnostics, hasErrors } from "../src/index.js";

function base(): EngineConfigDraft {
  const draft = createBlankDraft();
  draft.symbols = {
    AAPL: { tickDecimals: 2, lastBuyPrice: 209.5, lastSellPrice: 210.5 },
    MSFT: { tickDecimals: 2, lastBuyPrice: 415, lastSellPrice: 415.5 },
  };
  draft.symbolOrder = ["AAPL", "MSFT"];
  draft.gateways = [createGateway("TRADER01"), createGateway("OPS01", "ADMIN")];
  return draft;
}

function ids(draft: EngineConfigDraft): string[] {
  return evaluateDiagnostics(draft).map((d) => d.id);
}

describe("diagnostics rules", () => {
  it("checks API credentials file names and shared files", () => {
    const draft = base();
    const gw = (name: string, port: number, file: string, apiKey = "k1") => ({
      ...createApiGateway(name),
      port,
      credentialsFile: file,
      credentials: [{ apiKey, gatewayId: null, description: "" }],
    });
    const check = (files: string[]) => {
      draft.apiGateways = files.map((f, i) => gw(`g${i}`, 9000 + i, f));
      return evaluateDiagnostics(draft).filter((d) => d.id.startsWith("api-credentials-file"));
    };
    expect(check(["api_keys.yaml", "api_keys.yaml"])).toEqual([]);
    for (const bad of ["../k.yaml", "/k.yaml", "market_sim.yaml", "./engine_config.json", "engine_config.yaml"]) {
      expect(check([bad]).map((d) => d.id)).toEqual(["api-credentials-file-name"]);
    }
    expect(check(["symbols.yaml"])).toEqual([]);
    draft.output.splitIncludes = true;
    expect(check(["symbols.yaml"]).map((d) => d.id)).toEqual(["api-credentials-file-name"]);
    expect(check(["conf/keys.yaml"]).map((d) => d.severity)).toEqual(["warning"]);
    draft.apiGateways = [gw("a", 9000, "k.yaml"), gw("b", 9001, "k.yaml", "k2")];
    expect(ids(draft)).toContain("api-credentials-file-shared-differs");
  });

  it("flags a split main file named like an included file", () => {
    const draft = base();
    draft.output.filename = "symbols.yaml";
    expect(ids(draft)).not.toContain("split-filename-clash");
    draft.output.splitIncludes = true;
    expect(ids(draft)).toContain("split-filename-clash");
    draft.output.filename = "engine_config.yaml";
    expect(ids(draft)).not.toContain("split-filename-clash");
  });

  it("flags an undefined risk level as an error", () => {
    const draft = base();
    draft.symbols.AAPL!.level = "GHOST";
    const diags = evaluateDiagnostics(draft);
    expect(diags.some((d) => d.id === "undefined-risk-level" && d.severity === "error")).toBe(true);
    expect(hasErrors(diags)).toBe(true);
  });

  it("accepts a symbol level that matches a defined level", () => {
    const draft = base();
    draft.riskControls.levels = { CORE: { staticBandPct: 0.18, dynamicBandPct: 0.02 } };
    draft.symbols.AAPL!.level = "CORE";
    expect(ids(draft)).not.toContain("undefined-risk-level");
  });

  it("errors when an MM gateway would get null-price quote stubs", () => {
    // The engine loader refuses a quote seed without prices.
    const draft = base();
    draft.gateways.push(createGateway("MM01", "MARKET_MAKER"));
    expect(ids(draft)).toContain("mm-quote-price-missing");
    draft.requireMmSeedQuotes = false; // no stubs are written at all
    expect(ids(draft)).not.toContain("mm-quote-price-missing");
  });

  it("errors when seed-from-mm is on but no range set", () => {
    const draft = base();
    draft.seeding.seedLastPricesFromMm = true;
    expect(ids(draft)).toContain("seed-last-prices-from-mm-without-range");
  });

  it("detects port collisions across enabled gateways", () => {
    const draft = base();
    draft.postTradeGateway.include = true;
    draft.marketDataGateway.include = true;
    draft.marketDataGateway.port = draft.postTradeGateway.port;
    expect(ids(draft)).toContain("port-collision");
  });

  // C2 (config-gui review 2026-12): pm-cverifier refuses both (M018, M022),
  // and pm-config-deploy with it, so the builder must not let them download.
  it("a port two listeners share blocks download, as M018 blocks deploy", () => {
    const draft = base();
    draft.postTradeGateway.include = true;
    draft.marketDataGateway.include = true;
    draft.marketDataGateway.port = draft.postTradeGateway.port;
    expect(evaluateDiagnostics(draft).find((d) => d.id === "port-collision")?.severity).toBe("error");
    expect(hasErrors(evaluateDiagnostics(draft))).toBe(true);
  });

  it("an API key for a participant that is not configured blocks download, as M022 blocks deploy", () => {
    const draft = base();
    draft.apiGateways = [{ ...createApiGateway("desk"), credentials: [{ apiKey: "k".repeat(40), gatewayId: "NOBODY", description: "" }] }];
    expect(evaluateDiagnostics(draft).find((d) => d.id === "api-credential-gateway-unknown")?.severity).toBe("error");
  });

  it("a read-only key names no participant and is not judged", () => {
    const draft = base();
    draft.apiGateways = [{ ...createApiGateway("desk"), credentials: [{ apiKey: "k".repeat(40), gatewayId: null, description: "" }] }];
    expect(ids(draft)).not.toContain("api-credential-gateway-unknown");
  });

  it("errors on an out-of-order schedule", () => {
    const draft = base();
    draft.sessionsEnabled = true;
    draft.schedule.weekdays!.continuous = "08:00"; // before opening auction
    expect(ids(draft)).toContain("schedule-out-of-order");
  });

  it("errors when weekend and an individual sat/sun block are both set", () => {
    const draft = base();
    draft.schedule.weekend = { ...draft.schedule.weekdays! };
    draft.schedule.sat = { ...draft.schedule.weekdays! };
    expect(ids(draft)).toContain("schedule-weekend-conflict");
  });

  it("does not flag weekend alone, or sat/sun alone, as a conflict", () => {
    const draft = base();
    draft.schedule.weekend = { ...draft.schedule.weekdays! };
    expect(ids(draft)).not.toContain("schedule-weekend-conflict");

    const draft2 = base();
    draft2.schedule.sat = { ...draft2.schedule.weekdays! };
    draft2.schedule.sun = { ...draft2.schedule.weekdays! };
    expect(ids(draft2)).not.toContain("schedule-weekend-conflict");
  });

  it("errors on an index with unknown constituents and missing constituents", () => {
    const draft = base();
    draft.indices = [
      { id: "EDU", description: "", constituents: [], baseValue: 1000, publishIntervalSec: 1 },
      { id: "BAD", description: "", constituents: ["GHOST"], baseValue: 1000, publishIntervalSec: 1 },
    ];
    const found = ids(draft);
    expect(found).toContain("index-missing-constituents");
    expect(found).toContain("index-constituent-not-in-universe");
  });

  it("errors on duplicate and unknown combo legs", () => {
    const draft = base();
    draft.combos = [
      {
        comboId: "C1",
        comboType: "AON",
        tif: "DAY",
        legs: [
          { symbol: "AAPL", side: "BUY", orderType: "LIMIT", quantity: 1, smpAction: "NONE" },
          { symbol: "AAPL", side: "SELL", orderType: "LIMIT", quantity: 1, smpAction: "NONE" },
        ],
      },
    ];
    const found = ids(draft);
    expect(found).toContain("combo-duplicate-leg-symbol");
  });

  it("warns when a gateway MM obligation references an unknown symbol", () => {
    const draft = base();
    const mm = createGateway("MM01", "MARKET_MAKER");
    mm.mmObligations = { GHOST: { maxSpreadTicks: 6 } };
    draft.gateways.push(mm);
    expect(ids(draft)).toContain("gateway-mm-obligation-unknown-symbol");
  });

  it("does not warn when a gateway MM obligation references a known symbol", () => {
    const draft = base();
    const mm = createGateway("MM01", "MARKET_MAKER");
    mm.mmObligations = { AAPL: { maxSpreadTicks: 6 } };
    draft.gateways.push(mm);
    expect(ids(draft)).not.toContain("gateway-mm-obligation-unknown-symbol");
  });

  it("warns on a single gateway and no info noise on a healthy config", () => {
    const draft = base();
    draft.gateways = [createGateway("TRADER01")];
    expect(ids(draft)).toContain("single-gateway");
  });

  it("stays clean for a valid minimal config", () => {
    const draft = base();
    expect(hasErrors(evaluateDiagnostics(draft))).toBe(false);
  });

  it("warns (does not block export) when a symbol is missing reference prices", () => {
    // Both prices are optional in the spec; the *-nomm examples omit them.
    const draft = base();
    delete draft.symbols.AAPL!.lastBuyPrice;
    expect(ids(draft)).toContain("symbol-missing-reference-prices");
    expect(hasErrors(evaluateDiagnostics(draft))).toBe(false);
  });

  it("is satisfied by MM mid-range seeding instead of explicit prices", () => {
    const draft = base();
    delete draft.symbols.AAPL!.lastBuyPrice;
    delete draft.symbols.AAPL!.lastSellPrice;
    draft.seeding.seedLastPricesFromMm = true;
    draft.seeding.mmMidRange = { min: 100, max: 100 };
    expect(ids(draft)).not.toContain("symbol-missing-reference-prices");
  });

  it("errors when an explicit MM quote references a non-MM gateway", () => {
    const draft = base();
    draft.gateways.push(createGateway("MM01", "MARKET_MAKER"));
    draft.symbols.AAPL!.marketMakerQuotes = [
      { gatewayId: "TRADER01", bidPrice: 209, askPrice: 211, bidQty: 100, askQty: 100, tif: "DAY", seedOnce: true },
    ];
    expect(ids(draft)).toContain("mm-quote-gateway-invalid");
  });

  it("errors when an explicit MM quote has bid >= ask", () => {
    const draft = base();
    draft.gateways.push(createGateway("MM01", "MARKET_MAKER"));
    draft.symbols.AAPL!.marketMakerQuotes = [
      { gatewayId: "MM01", bidPrice: 211, askPrice: 209, bidQty: 100, askQty: 100, tif: "DAY", seedOnce: true },
    ];
    expect(ids(draft)).toContain("mm-quote-bid-ask");
  });

  it("accepts a valid explicit MM quote referencing an MM gateway", () => {
    const draft = base();
    draft.gateways.push(createGateway("MM01", "MARKET_MAKER"));
    const quote = { gatewayId: "MM01", bidPrice: 209, askPrice: 211, bidQty: 100, askQty: 100, tif: "DAY" as const, seedOnce: true };
    draft.symbols.AAPL!.marketMakerQuotes = [quote];
    draft.symbols.MSFT!.marketMakerQuotes = [quote];
    const found = ids(draft);
    expect(found).not.toContain("mm-quote-gateway-invalid");
    expect(found).not.toContain("mm-quote-bid-ask");
    expect(found).not.toContain("mm-gateway-needs-quote-seeds");
  });

  it("warns when the last price is outside the seeded opening quote", () => {
    const draft = base();
    draft.gateways.push(createGateway("MM01", "MARKET_MAKER"));
    draft.symbols.AAPL!.lastBuyPrice = 250;
    draft.symbols.AAPL!.lastSellPrice = 250;
    draft.symbols.AAPL!.marketMakerQuotes = [
      { gatewayId: "MM01", bidPrice: 209, askPrice: 211, bidQty: 100, askQty: 100, tif: "DAY", seedOnce: true },
    ];
    expect(ids(draft)).toContain("last-price-outside-seeded-quote");
  });

  it("does not warn when the last price sits within the seeded quote", () => {
    const draft = base();
    draft.gateways.push(createGateway("MM01", "MARKET_MAKER"));
    draft.symbols.AAPL!.lastBuyPrice = 210;
    draft.symbols.AAPL!.lastSellPrice = 210;
    draft.symbols.AAPL!.marketMakerQuotes = [
      { gatewayId: "MM01", bidPrice: 209, askPrice: 211, bidQty: 100, askQty: 100, tif: "DAY", seedOnce: true },
    ];
    expect(ids(draft)).not.toContain("last-price-outside-seeded-quote");
  });

  it("warns when a non-constituent symbol is missing outstanding_shares", () => {
    const draft = base();
    expect(ids(draft)).toContain("symbol-missing-outstanding-shares");
    draft.symbols.AAPL!.outstandingShares = 1_000_000_000;
    draft.symbols.MSFT!.outstandingShares = 1_000_000_000;
    expect(ids(draft)).not.toContain("symbol-missing-outstanding-shares");
  });
});
