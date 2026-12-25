/**
 * The Overview's activity/phase strip (design §9.2 point 3): one bar stack
 * per time bin, a layer per kind of event, gap and halt shading, and the
 * phases as labelled bands. Counts are events, never shares: a burst of
 * book snapshots is not on it at all.
 */
import type { EChartsOption } from "echarts";
import type { ActivityT } from "@/api/schemas";
import { clockText, nsToMs } from "@/lib/ns";

export const LAYERS = [
  { key: "orders", name: "Orders admitted", color: "rgb(56 132 255)" },
  { key: "executions", name: "Executions", color: "rgb(34 160 107)" },
  { key: "owner_cancels", name: "Owner cancels", color: "rgb(245 158 11)" },
  { key: "system_cancels", name: "System cancels", color: "rgb(168 85 247)" },
  { key: "rejects", name: "Rejected entries", color: "rgb(239 68 68)" },
] as const;

export type LayerKey = (typeof LAYERS)[number]["key"];

export function stripOption(a: ActivityT): EChartsOption {
  const masks = a.masks.map((m) => [
    { xAxis: nsToMs(m.from_ns), name: m.kind, itemStyle: { color: m.kind === "gap" ? "rgba(120,120,120,0.45)" : "rgba(245,158,11,0.18)" } },  // prettier-ignore
    { xAxis: nsToMs(m.to_ns) },
  ]);
  const phases = a.phases.map((p, i) => [
    { xAxis: nsToMs(p.from_ns), name: p.phase, itemStyle: { color: i % 2 ? "rgba(127,127,127,0.06)" : "rgba(127,127,127,0.12)" } },  // prettier-ignore
    { xAxis: nsToMs(p.to_ns) },
  ]);
  return {
    animation: false,
    grid: { left: 40, right: 12, top: 28, bottom: 28 },
    legend: { top: 0, textStyle: { fontSize: 10, color: "#6e7079" } }, // the axis labels' grey, legible in both themes
    tooltip: { trigger: "axis" },
    brush: { toolbox: [], xAxisIndex: 0, brushType: "lineX", brushMode: "single", transformable: false },
    xAxis: {
      type: "time",
      min: nsToMs(a.from_ns),
      max: nsToMs(a.to_ns),
      axisLabel: { formatter: (v: number) => clockText(v).slice(0, 8) },
    },
    yAxis: { type: "value", name: "events", minInterval: 1 },
    series: [
      ...LAYERS.map((l) => ({
        type: "bar" as const,
        name: l.name,
        stack: "events",
        barCategoryGap: "0%",
        itemStyle: { color: l.color },
        data: a.bins.map((b) => [(nsToMs(b.from_ns) + nsToMs(b.to_ns)) / 2, b[l.key]]),
      })),
      {
        type: "line" as const,
        name: "Phases and masks",
        data: [],
        markArea: { silent: true, label: { fontSize: 9, position: "insideTop" }, data: [...phases, ...masks] as never },
      },
    ],
  };
}
