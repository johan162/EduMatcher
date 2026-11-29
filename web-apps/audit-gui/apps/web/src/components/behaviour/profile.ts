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

export const DETECTOR_STATES: Record<string, string> = {
  completed: "Completed",
  insufficient_data: "Insufficient data",
  unsupported: "Unsupported",
  failed: "Failed",
};
