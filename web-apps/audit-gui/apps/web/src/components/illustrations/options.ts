/**
 * Chart options of the flow illustrations (design §9.11.2), from a state
 * frame of `/frames`: the flow ring and the time-windowed Sankey. Both draw
 * recorded trades only, each once, seller → buyer.
 */
import type { EChartsOption } from "echarts";
import type { FramesT } from "@/api/schemas";
import { windowPairs, type Frame } from "./frames";

/** Every gateway in the frames, so the ring keeps its places while it plays. */
export function gatewaysOf(body: FramesT): string[] {
  const names = new Set<string>();
  for (const f of body.frames) {
    for (const p of f.pairs ?? []) names.add(p.seller).add(p.buyer);
    if (f.seller) names.add(f.seller);
    if (f.buyer) names.add(f.buyer);
  }
  return [...names].sort();
}

const R = 1;

function place(names: string[]): Map<string, [number, number]> {
  return new Map(
    names.map((g, i) => {
      const a = Math.PI / 2 - (2 * Math.PI * i) / Math.max(names.length, 1);
      return [g, [R * Math.cos(a), R * Math.sin(a)]];
    }),
  );
}

/** A cycle a completed `circular_ring` detector found: its gateways in order, back to the first. */
export interface Cycle {
  path: string[];
  from_ns: string;
  to_ns: string;
  escalated: boolean;
  label: string;
}

/** The frame's time: its trade's, else its span's end. */
function frameTime(frame: Frame | undefined): bigint | null {
  const t = frame?.t_ns ?? frame?.to_ns ?? null;
  return t === null ? null : BigInt(t);
}

/**
 * The flow ring: gateways on a circle, one directed edge per pair (width by
 * cumulative volume), a particle from seller to buyer for the trade under
 * the cursor, and each gateway's net traded in window as a bar. *cycles*
 * (only ever a completed detector's) light up, path and elapsed time, once
 * the state has reached their last leg.
 */
export function ringOption(body: FramesT, state: number, cursor: number | null, animate: boolean, cycles: Cycle[] = []): EChartsOption {  // prettier-ignore
  const names = gatewaysOf(body);
  const at = place(names);
  const frame: Frame | undefined = state >= 0 ? body.frames[state] : undefined;
  const pairs = frame?.pairs ?? [];
  const net = frame?.net ?? {};
  const max = Math.max(1, ...pairs.map((p) => p.volume));
  const current = cursor !== null ? body.frames[cursor] : undefined;
  const moving = animate && current?.event === "trade" && current.seller && current.buyer ? current : null;
  const now = frameTime(frame);
  const lit = now === null ? [] : cycles.filter((c) => BigInt(c.to_ns) <= now && c.path.every((g) => at.has(g)));  // prettier-ignore
  return {
    animation: animate,
    animationDuration: 150,
    animationDurationUpdate: 150,
    tooltip: {},
    grid: [
      { left: "2%", width: "56%", top: 16, bottom: 16 },
      { left: "66%", right: 12, top: 24, bottom: 40 },
    ],
    xAxis: [
      { gridIndex: 0, type: "value", min: -1.35, max: 1.35, show: false },
      { gridIndex: 1, type: "category", data: names, axisLabel: { fontSize: 9, rotate: 30 } },
    ],
    yAxis: [
      { gridIndex: 0, type: "value", min: -1.35, max: 1.35, show: false },
      { gridIndex: 1, type: "value", name: "net traded", nameTextStyle: { fontSize: 9 } },
    ],
    series: [
      {
        id: "edges",
        type: "lines",
        coordinateSystem: "cartesian2d",
        xAxisIndex: 0,
        yAxisIndex: 0,
        symbol: ["none", "arrow"],
        symbolSize: 8,
        lineStyle: { curveness: 0.2, opacity: 0.7, color: "rgb(56 132 255)" },
        data: pairs.map((p) => ({
          seller: p.seller,
          buyer: p.buyer,
          volume: p.volume,
          trades: p.trades,
          name: `${p.seller} → ${p.buyer}: ${p.volume} shares, ${p.trades} trades`,
          coords: [at.get(p.seller)!, at.get(p.buyer)!],
          lineStyle: { width: 1 + (7 * p.volume) / max },
        })) as never,
      },
      ...(moving
        ? [
            {
              id: "current",
              type: "lines" as const,
              coordinateSystem: "cartesian2d",
              xAxisIndex: 0,
              yAxisIndex: 0,
              lineStyle: { curveness: 0.2, width: 0, opacity: 0 },
              effect: { show: true, period: 0.8, symbol: "circle", symbolSize: 7, trailLength: 0.3, loop: true },
              data: [{ coords: [at.get(moving.seller!)!, at.get(moving.buyer!)!] }] as never,
            },
          ]
        : []),
      {
        id: "cycles",
        type: "lines",
        coordinateSystem: "cartesian2d",
        xAxisIndex: 0,
        yAxisIndex: 0,
        symbol: ["none", "arrow"],
        symbolSize: 10,
        lineStyle: { curveness: 0.35, width: 3, opacity: 0.9, type: "dashed", color: "rgb(220 38 38)" },
        data: lit.flatMap((c) =>
          c.path.slice(1).map((to, i) => ({ name: c.label, coords: [at.get(c.path[i]!)!, at.get(to)!] })),
        ) as never,
      },
      {
        id: "nodes",
        type: "scatter",
        xAxisIndex: 0,
        yAxisIndex: 0,
        symbolSize: 14,
        itemStyle: { color: "rgb(245 158 11)" },
        label: { show: true, position: "top", fontSize: 10, formatter: "{b}" },
        data: names.map((g) => ({ name: g, value: at.get(g)! })),
      },
      {
        id: "net",
        type: "bar",
        xAxisIndex: 1,
        yAxisIndex: 1,
        itemStyle: { color: "rgb(34 160 107)" },
        data: names.map((g) => net[g] ?? 0),
      },
    ],
  };
}

/** The Sankey of the trades in the window before the state: sellers left, buyers right. */
export function sankeyOption(body: FramesT, state: number, windowMs: number | null, animate: boolean): EChartsOption {
  const pairs = state >= 0 ? windowPairs(body, state, windowMs) : [];
  const sellers = [...new Set(pairs.map((p) => p.seller))];
  const buyers = [...new Set(pairs.map((p) => p.buyer))];
  return {
    animation: animate,
    animationDuration: 150,
    animationDurationUpdate: 150,
    tooltip: {},
    series: [
      {
        id: "sankey",
        type: "sankey",
        left: 80,
        right: 80,
        nodeAlign: "justify",
        label: { fontSize: 10 },
        data: [...sellers.map((g) => ({ name: `${g} sells` })), ...buyers.map((g) => ({ name: `${g} buys` }))],
        links: pairs.map((p) => ({ source: `${p.seller} sells`, target: `${p.buyer} buys`, value: p.volume, trades: p.trades })),
      },
    ],
  };
}
