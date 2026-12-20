/**
 * Reading `/frames` (design §9.11.1): which frame holds the state at a
 * cursor, the flow inside a sliding window, how a frame reads in words, and
 * how long the player holds each one.
 */
import type { FramesT } from "@/api/schemas";
import { clockText, nsToMs, priceText } from "@/lib/ns";

export type Frame = FramesT["frames"][number];
export type Pair = NonNullable<Frame["pairs"]>[number];

/** When a frame happens: a trade's time, a freeze's or a bucket's start. */
export function frameNs(f: Frame): string | null {
  return f.t_ns ?? f.from_ns ?? null;
}

/** The time a frame's state holds from: a bucket's end, a trade's time. */
function stateNs(f: Frame): string | null {
  return f.event === "bucket" ? (f.to_ns ?? null) : (f.t_ns ?? null);
}

/** The last frame at or before *i* that carries a state (anything but a freeze); -1 before any. */
export function stateIndex(body: FramesT, i: number): number {
  for (let j = Math.min(i, body.frames.length - 1); j >= 0; j--) {
    if (!body.frames[j]!.freeze) return j;
  }
  return -1;
}

/**
 * The pair flows of the trades in (t - window, t], t the state's time at
 * *i*: the cumulative flows there less those of the last state at or before
 * t - window.
 */
export function windowPairs(body: FramesT, i: number, windowMs: number | null): Pair[] {
  const at = stateIndex(body, i);
  if (at < 0) return [];
  const now = body.frames[at]!.pairs ?? [];
  if (windowMs === null) return now.filter((p) => p.volume > 0);
  const edge = nsToMs(stateNs(body.frames[at]!)!) - windowMs;
  let before: Pair[] = [];
  for (let j = at - 1; j >= 0; j--) {
    const f = body.frames[j]!;
    const t = stateNs(f);
    if ((f.event === "trade" || f.event === "bucket") && t !== null && nsToMs(t) <= edge) {
      before = f.pairs ?? [];
      break;
    }
  }
  const was = new Map(before.map((p) => [`${p.seller}|${p.buyer}`, p]));
  return now
    .map((p) => {
      const b = was.get(`${p.seller}|${p.buyer}`);
      return { ...p, trades: p.trades - (b?.trades ?? 0), volume: p.volume - (b?.volume ?? 0) };
    })
    .filter((p) => p.volume > 0);
}

/** "4 min 12 s", "12.5 s". */
export function duration(ns: string): string {
  const s = Number(BigInt(ns)) / 1e9;
  if (s < 60) return `${s.toFixed(1)} s`;
  return `${Math.floor(s / 60)} min ${Math.round(s % 60)} s`;
}

export function frameText(f: Frame, decimals: number | null): string {
  const span = () => `${clockText(nsToMs(f.from_ns!))}–${clockText(nsToMs(f.to_ns!))} UTC`;
  const st = (f.state ?? {}) as Record<string, unknown>;
  const px = (v: unknown) => (typeof v === "number" ? priceText(v, decimals) : "?");
  if (f.event === "trade") {
    // A flow frame carries the trade at the top level; an illustration's, in its state.
    const price = f.price?.money ?? (f.price?.ticks !== null && f.price?.ticks !== undefined ? `${f.price.ticks} ticks` : px(st["price_ticks"]));  // prettier-ignore
    const seller = f.seller ?? st["seller"] ?? "?";
    const buyer = f.buyer ?? st["buyer"] ?? "?";
    const qty = f.qty ?? st["qty"] ?? "?";
    return `${String(seller)} sold ${String(qty)} to ${String(buyer)} at ${price}`;
  }
  const short = (v: unknown) => (typeof v === "string" ? v.slice(0, 8) : "?");
  switch (f.event) {
    case "book":
      return `book: ${(st["bids"] as unknown[] | undefined)?.length ?? 0} bid and ${(st["asks"] as unknown[] | undefined)?.length ?? 0} ask entries`;  // prettier-ignore
    case "order":
      return `${(st["mine"] as unknown[] | undefined)?.length ?? 0} live orders of the gateway`;
    case "trigger": {
      const link = st["link"] as { confidence?: string } | undefined;
      return `stop ${short(st["order_id"])} fired at ${px(st["trigger_price_ticks"])} (${link?.confidence ?? "?"} link)`;
    }
    case "halted":
      return `halted (${String(st["source"] ?? "?")}${st["level"] ? `, ${String(st["level"])}` : ""})`;
    case "resumed":
      return "trading resumed";
    case "indicative":
      return `indicative ${px(st["price_ticks"])} x ${String(st["qty"] ?? "?")}, imbalance ${String(st["imbalance_qty"] ?? 0)}`;  // prettier-ignore
    case "uncross":
      return `uncross ${px(st["price_ticks"])} x ${String(st["volume"] ?? "?")}`;
    case "resting":
      return `${String(st["gateway"])} resting: ${(st["orders"] as unknown[] | undefined)?.length ?? 0} orders`;
    case "incoming":
      return `${String(st["gateway"])} sends ${String(st["side"])} ${String(st["qty"])} at ${px(st["price_ticks"])}`;
    case "smp":
      return `${short(st["cancelled"])} cancelled: ${String(st["reason"])}`;
    case "message": {
      const deltas = (st["deltas"] as { clock: string; delta_ns: string }[] | undefined) ?? [];
      const d = deltas.map((x) => `${x.clock} +${(Number(BigInt(x.delta_ns)) / 1e6).toFixed(3)} ms`).join(", ");
      return `${String(st["topic"])}: ${String(st["from_lane"])} → ${String(st["to_lane"])}${d ? ` (${d})` : ""}`;
    }
    case "missing":
      return `missing: ${String(st["code"])} ${String(st["detail"] ?? "")}`;
  }
  if (f.event === "bucket") return `${f.trades} trades, ${f.volume} shares, ${span()}${f.masks?.length ? ` (${f.masks.join(", ")} inside)` : ""}`;  // prettier-ignore
  return `No data (${f.event}) ${span()}${f.detail ? `: ${f.detail}` : ""}`;
}

/** Holding a freeze frame long enough to be read. */
export const FREEZE_MS = 800;
/** A skipped idle span plays in this long, whatever the speed. */
export const SKIP_MS = 400;

/** How long the player stays on frame *i* before the next, at *speed*. */
export function delayMs(body: FramesT, i: number, speed: number): number {
  const f = body.frames[i]!;
  const next = body.frames[i + 1];
  if (f.freeze) return FREEZE_MS;
  if (!next) return 0;
  const a = frameNs(f);
  const b = frameNs(next);
  if (a === null || b === null) return SKIP_MS;
  if (body.skipped.some((s) => s.from_ns === a)) return SKIP_MS;
  const dt = (nsToMs(b) - nsToMs(a)) / speed;
  return Math.max(60, Math.min(1500, dt));
}
