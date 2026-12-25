/**
 * Net traded in window (design §3.2, §9.10 inventory path): a gateway's
 * bought minus sold shares in one symbol after each recorded execution of
 * the window, from the flow-ring frames. Not a position: what it held
 * before the window is not in the trail.
 */
import type { EChartsOption } from "echarts";
import type { FramesT } from "@/api/schemas";
import { clockText, nsToMs } from "@/lib/ns";

export interface Step {
  ms: number;
  /** The frame's own trade (none for a bucket). */
  side: "bought" | "sold" | null;
  qty: number | null;
  counterparty: string | null;
  net: number;
}

/** The steps of *gateway*'s path: frames where its net changes, from 0 at the window start. */
export function steps(frames: FramesT, gateway: string): Step[] {
  const out: Step[] = [];
  let last = 0;
  for (const f of frames.frames) {
    if (!f.net) continue;
    const net = f.net[gateway] ?? 0;
    const mine = f.event === "trade" && (f.buyer === gateway || f.seller === gateway);
    if (!mine && net === last) continue;
    const at = f.t_ns ?? f.to_ns ?? frames.from_ns;
    out.push({
      ms: nsToMs(at),
      side: mine ? (f.buyer === gateway ? "bought" : "sold") : null,
      qty: mine ? (f.qty ?? null) : null,
      counterparty: mine ? (f.buyer === gateway ? f.seller : f.buyer) ?? null : null,
      net,
    });
    last = net;
  }
  return out;
}

/** One step line per gateway, on one time axis and one quantity axis. */
export function inventoryOption(frames: FramesT, gateways: string[]): EChartsOption {
  const start = nsToMs(frames.from_ns);
  const end = nsToMs(frames.to_ns);
  return {
    animation: false,
    grid: { left: 48, right: 12, top: 24, bottom: 28 },
    legend: { top: 0, textStyle: { fontSize: 10, color: "#6e7079" } }, // the axis labels' grey, legible in both themes
    tooltip: { trigger: "axis" },
    xAxis: { type: "time", min: start, max: end, axisLabel: { formatter: (v: number) => clockText(v).slice(0, 8) } },
    yAxis: { type: "value", name: "net shares" },
    series: gateways.map((g) => {
      const path = steps(frames, g);
      return {
        type: "line" as const,
        name: g,
        step: "end" as const,
        showSymbol: false,
        data: [[start, 0], ...path.map((s) => [s.ms, s.net]), [end, path.at(-1)?.net ?? 0]],
      };
    }),
  };
}
