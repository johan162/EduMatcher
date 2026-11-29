/** What the lane, the workbench and the Patterns tab share (AG32). */
import type { BehaviourT } from "@/api/schemas";
import { clockText, nsToMs } from "@/lib/ns";

/** The profile the lane's scan ran: its id and version, each detector's thresholds. */
export function profileOf(lane: BehaviourT): Record<string, unknown> | null {
  if (!lane.result) return null;
  return {
    id: lane.result.profile["id"],
    version: lane.result.profile["version"],
    detectors: Object.fromEntries(lane.detectors.map((d) => [String(d.detector["id"]), d.thresholds])),
  };
}

export function interval(c: { from_ns: string; to_ns: string }): string {
  return `${clockText(nsToMs(c.from_ns))}–${clockText(nsToMs(c.to_ns))}`;
}

/** What a detector tested: its scope and the windows it measured, and what it left out and why. */
export function scopeText(d: { scope: Record<string, unknown>; windows: Record<string, unknown> }): string {
  const sc = d.scope as { symbol?: string | null; from_ns?: string; to_ns?: string };
  const w = d.windows as { total?: number; eligible?: number; evaluated?: number; insufficient?: number; excluded?: { reason: string }[] };
  const where = `${sc.symbol ?? "every symbol"}, ${sc.from_ns && sc.to_ns ? interval({ from_ns: sc.from_ns, to_ns: sc.to_ns }) : "the snapshot"}`;
  const reasons = new Map<string, number>();
  for (const x of w.excluded ?? []) reasons.set(x.reason, (reasons.get(x.reason) ?? 0) + 1);
  const left = [...reasons].map(([r, n]) => `${n} ${r}`).join(", ");
  return `${where}; ${w.eligible ?? 0} of ${w.total ?? 0} window(s) eligible, ${w.evaluated ?? 0} measured, ${w.insufficient ?? 0} too sparse${left ? `; excluded: ${left}` : ""}`;
}

export const DETECTOR_STATES: Record<string, string> = {
  completed: "Completed",
  insufficient_data: "Insufficient data",
  unsupported: "Unsupported",
  failed: "Failed",
};
