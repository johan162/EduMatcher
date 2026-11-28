/**
 * The Replay cursor (design §9.4.2): a receipt time (`at`, epoch ns as a
 * decimal string) and, when it sits on a record, that record's canonical
 * key. Stepping moves it to the next or previous record, trade, phase
 * start, episode opening or finding of the window.
 */
import type { EventT } from "@/api/schemas";

export type Unit = "event" | "trade" | "phase" | "episode" | "finding";
export const UNITS: Unit[] = ["event", "trade", "phase", "episode", "finding"];

export interface Cursor {
  at: string;
  key: string | null;
}

/** A gap between two steps longer than this is labelled as skipped. */
export const IDLE_NS = 5_000_000_000n;

/** The record under the cursor: its key's, else the last at or before it. */
export function currentIndex(events: EventT[], cursor: Cursor): number {
  if (cursor.key) {
    const i = events.findIndex((e) => e.key === cursor.key);
    if (i >= 0) return i;
  }
  const at = BigInt(cursor.at);
  let found = -1;
  events.forEach((e, i) => {
    if (BigInt(e.receipt_ns) <= at) found = i;
  });
  return found;
}

/** The cursor on *at*, keyed to the last record at or before it. */
export function cursorAt(events: EventT[], at: string): Cursor {
  const i = currentIndex(events, { at, key: null });
  return { at, key: i >= 0 ? events[i]!.key : null };
}

/** The next (or previous) cursor by *unit*; null at the end. *times* are a unit's instants (ns strings). */
export function stepCursor(
  unit: Unit,
  direction: 1 | -1,
  cursor: Cursor,
  events: EventT[],
  times: Record<Exclude<Unit, "event">, string[]>,
): Cursor | null {
  if (unit === "event") {
    const i = currentIndex(events, cursor) + direction;
    const e = events[i];
    return e ? { at: e.receipt_ns, key: e.key } : null;
  }
  const at = BigInt(cursor.at);
  const sorted = [...new Set(times[unit])].map(BigInt).sort((a, b) => (a < b ? -1 : a > b ? 1 : 0));
  const target = direction === 1 ? sorted.find((t) => t > at) : [...sorted].reverse().find((t) => t < at);
  return target === undefined ? null : cursorAt(events, String(target));
}

/** An ISO receipt time (millisecond precision) as epoch ns. */
export function isoToNs(ts: string): string {
  return String(BigInt(Date.parse(ts)) * 1_000_000n);
}
