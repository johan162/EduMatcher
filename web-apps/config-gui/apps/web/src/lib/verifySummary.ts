/**
 * What the Review tab shows after Verify: pm-cverifier's verdict in words and
 * the findings behind it (config-gui review 2026-12, C3). The server returns
 * the report of `pm-cverifier --format json`; its exit code is 0 for no
 * issues, 1 for warnings only (pm-config-deploy accepts the file), 2 for
 * errors (pm-config-deploy refuses it), as `cverifier/cli.py` defines them.
 */

import type { VerifyResponse } from "../api/client";

export interface VerifyFinding {
  code: string;
  severity: "ERROR" | "WARN";
  message: string;
  path?: string;
}

export interface VerifySummary {
  headline: string;
  /** Errors first, then warnings, in the report's order. */
  findings: VerifyFinding[];
}

const plural = (n: number, word: string) => `${n} ${word}${n === 1 ? "" : "s"}`;

export function verifySummary(result: VerifyResponse): VerifySummary {
  const checks = (result.report as { checks?: unknown } | null)?.checks;
  const findings: VerifyFinding[] = [];
  if (Array.isArray(checks)) {
    for (const severity of ["ERROR", "WARN"] as const) {
      for (const c of checks as Record<string, unknown>[]) {
        if (c.severity !== severity) continue;
        const finding: VerifyFinding = { code: String(c.code ?? ""), severity, message: String(c.message ?? "") };
        if (typeof c.path === "string" && c.path !== "") finding.path = c.path;
        findings.push(finding);
      }
    }
  }
  const errors = findings.filter((f) => f.severity === "ERROR").length;
  const warnings = findings.length - errors;
  let headline: string;
  if (result.exitCode === 0) headline = "pm-cverifier: no issues found.";
  else if (result.exitCode === 1) {
    headline = `pm-cverifier: ${plural(warnings, "warning")}. pm-config-deploy will accept the file.`;
  } else {
    headline = `pm-cverifier: ${plural(errors, "error")}${warnings ? `, ${plural(warnings, "warning")}` : ""}. pm-config-deploy will refuse the file.`;
  }
  return { headline, findings };
}
