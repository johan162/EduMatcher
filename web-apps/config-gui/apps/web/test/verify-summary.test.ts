/**
 * C3 (config-gui review 2026-12): Verify showed "reported issues (exit N).
 * See server-side report." and nothing else, though the server returns the
 * report; warnings (exit 1) and deploy-blocking errors (exit 2) read the same.
 * Report shape: pm-cverifier --format json (cverifier/cli.py).
 */

import { describe, expect, it } from "vitest";
import { verifySummary } from "../src/lib/verifySummary";

const report = (verdict: string, checks: { code: string; severity: string; message: string; path?: string }[]) => ({
  verdict,
  summary: {},
  checks: checks.map((c) => ({ suggestion: "", path: "", file: "", ...c })),
});

describe("what Verify shows", () => {
  it("an error: what it is, and that pm-config-deploy will refuse the file", () => {
    const s = verifySummary({
      available: true,
      exitCode: 2,
      raw: "",
      report: report("ERROR", [
        { code: "M018", severity: "ERROR", message: "market_data_gateway port 5565 conflicts with alf_gateway", path: "market_data_gateway.port" },
        { code: "C007", severity: "INFO", message: "snapshot_interval_sec is at the default" },
      ]),
    });
    expect(s.headline).toContain("1 error");
    expect(s.headline).toContain("pm-config-deploy will refuse");
    expect(s.findings).toEqual([
      { code: "M018", severity: "ERROR", message: "market_data_gateway port 5565 conflicts with alf_gateway", path: "market_data_gateway.port" },
    ]);
  });

  it("warnings only: each of them, and that deploy will accept the file", () => {
    const s = verifySummary({
      available: true,
      exitCode: 1,
      raw: "",
      report: report("WARN", [
        { code: "M005", severity: "WARN", message: "A schedule section is present but sessions_enabled is false." },
        { code: "C001", severity: "WARN", message: "No symbol has a reference price" },
      ]),
    });
    expect(s.headline).toContain("2 warnings");
    expect(s.headline).toContain("will accept");
    expect(s.findings.map((f) => f.code)).toEqual(["M005", "C001"]);
  });

  it("no issues", () => {
    const s = verifySummary({ available: true, exitCode: 0, raw: "", report: report("OK", []) });
    expect(s.headline).toBe("pm-cverifier: no issues found.");
    expect(s.findings).toEqual([]);
  });

  it("a report it cannot read still says what the exit code means", () => {
    const s = verifySummary({ available: true, exitCode: 2, raw: "Traceback ...", report: null });
    expect(s.headline).toContain("pm-config-deploy will refuse");
    expect(s.findings).toEqual([]);
  });
});
