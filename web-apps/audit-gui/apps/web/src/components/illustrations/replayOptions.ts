/**
 * Chart options of the replay illustrations (design §9.11.2), each from
 * `/frames` state: the queue ladder and layering (a price ladder), the
 * domino chain, the momentum path, the price corridor, the auction curves,
 * the SMP collision and the swimlane. Each draws recorded (or, for the
 * ladder's blocks, re-run) state only, and says how it draws it.
 */
import type { EChartsOption } from "echarts";
import type { FramesT } from "@/api/schemas";
import { clockText, nsToMs, priceText } from "@/lib/ns";
import type { Frame } from "./frames";

const BID = "rgb(56 132 255)";
const ASK = "rgb(245 158 11)";
const GREY = "rgba(148,163,184,0.6)";
const MINE = "rgb(244 63 94)";

type Rec = Record<string, unknown>;
interface Lv {
  price_ticks: number;
  qty: number;
  order_id?: string | null;
  gateway?: string;
}

const st = (f: Frame | undefined): Rec => (f?.state ?? {}) as Rec;
/** A state value as a number for a chart (null when it is not one). */
const n = (v: unknown): number | null => (typeof v === "number" ? v : null);
const base = (animate: boolean): EChartsOption => ({ animation: animate, animationDuration: 150, animationDurationUpdate: 150, tooltip: {} });  // prettier-ignore

/** A price ladder: bids left (negative), asks right; with *blocks*, one stacked segment per order in priority order. */
export function ladderOption(state: Rec, blocks: boolean, decimals: number | null, animate: boolean, grey = false): EChartsOption {  // prettier-ignore
  const bids = (state["bids"] as Lv[] | undefined) ?? [];
  const asks = (state["asks"] as Lv[] | undefined) ?? [];
  const prices = [...new Set([...bids, ...asks].map((l) => l.price_ticks))].sort((a, b) => b - a);
  const cat = prices.map((p) => priceText(p, decimals));
  const common = {
    ...base(animate),
    grid: { left: 70, right: 20, top: 10, bottom: 24 },
    xAxis: { type: "value" as const, name: "shares" },
    yAxis: { type: "category" as const, data: cat, inverse: false },
  };
  if (!blocks) {
    const at = (side: Lv[], sign: number) => prices.map((p) => sign * side.filter((l) => l.price_ticks === p).reduce((a, l) => a + l.qty, 0) || null);  // prettier-ignore
    return {
      ...common,
      series: [
        { id: "bids", type: "bar", stack: "bid", itemStyle: { color: grey ? GREY : BID }, data: at(bids, -1) },
        { id: "asks", type: "bar", stack: "ask", itemStyle: { color: grey ? GREY : ASK }, data: at(asks, 1) },
      ],
    };
  }
  const series = [];
  for (const [side, list, sign] of [["bid", bids, -1], ["ask", asks, 1]] as const) {
    const per = prices.map((p) => list.filter((l) => l.price_ticks === p));
    const depth = Math.max(0, ...per.map((x) => x.length));
    for (let i = 0; i < depth; i++) {
      series.push({
        id: `block-${side}-${i}`,
        type: "bar" as const,
        stack: side,
        itemStyle: { color: side === "bid" ? BID : ASK, borderColor: "rgb(15,23,42)", borderWidth: 1 },
        data: per.map((x) => (x[i] ? { value: sign * x[i]!.qty, name: `${x[i]!.gateway ?? "?"} ${x[i]!.qty}` } : null)),
      });
    }
  }
  return { ...common, series };
}

/** Layering: the recorded levels in grey, the followed gateway's live orders over them. */
export function layeringOption(f: Frame | undefined, decimals: number | null, animate: boolean): EChartsOption {
  const s = st(f);
  const levels = (s["levels"] as Rec | null) ?? { bids: [], asks: [] };
  const lad = ladderOption(levels, false, decimals, animate, true) as EChartsOption & { yAxis: { data: string[] } };
  const mine = (s["mine"] as (Lv & { side?: string })[] | undefined) ?? [];
  return {
    ...lad,
    series: [
      ...((lad.series as unknown[]) ?? []),
      {
        id: "mine",
        type: "scatter",
        symbolSize: 12,
        itemStyle: { color: MINE },
        data: mine.map((o) => [(o.side === "BUY" ? -1 : 1) * o.qty, priceText(o.price_ticks, decimals)]),
      },
    ] as never,
  };
}

/** The domino chain: trades and triggers by canonical position and price, linked; inferred links dashed. */
export function dominoOption(body: FramesT, upto: number, animate: boolean): EChartsOption {
  const shown = body.frames.slice(0, upto + 1).filter((f) => !f.freeze);
  const where = new Map(body.frames.map((f, i) => [f.key, [i, Number(st(f)["price_ticks"] ?? st(f)["trigger_price_ticks"] ?? 0)]]));  // prettier-ignore
  const point = (f: Frame) => where.get(f.key)!;
  return {
    ...base(animate),
    grid: { left: 60, right: 20, top: 16, bottom: 30 },
    xAxis: { type: "value", name: "record", min: 0, max: Math.max(1, body.frames.length - 1) },
    yAxis: { type: "value", name: "price ticks", scale: true },
    series: [
      { id: "trades", type: "scatter", itemStyle: { color: BID }, data: shown.filter((f) => f.event === "trade").map(point) },
      { id: "triggers", type: "scatter", symbol: "diamond", symbolSize: 12, itemStyle: { color: MINE }, data: shown.filter((f) => f.event === "trigger").map(point) },  // prettier-ignore
      {
        id: "links",
        type: "lines",
        coordinateSystem: "cartesian2d",
        data: shown
          .filter((f) => f.event === "trigger")
          .flatMap((f) => {
            const link = st(f)["link"] as { from_key: string | null; confidence: string } | undefined;
            const from = link?.from_key ? where.get(link.from_key) : undefined;
            if (!from || !link) return [];
            return [{ coords: [from, point(f)], confidence: link.confidence, lineStyle: { type: link.confidence === "RECORDED" ? "solid" : "dashed", width: 1.5 } }];  // prettier-ignore
          }) as never,
      },
    ],
  };
}

const timeAxis = (body: FramesT) => ({
  type: "time" as const,
  min: nsToMs(body.from_ns),
  max: nsToMs(body.to_ns),
  axisLabel: { formatter: (v: number) => clockText(v).slice(0, 8) },
});

const trades = (frames: Frame[]) => frames.filter((f) => f.event === "trade" && f.t_ns);

/** The momentum path: the trade price over time, arrows by aggressor, the gateway's live orders pinned. */
export function momentumOption(body: FramesT, upto: number, animate: boolean): EChartsOption {
  const shown = trades(body.frames.slice(0, upto + 1));
  const mine = (st(body.frames[upto])["mine"] as Lv[] | undefined) ?? [];
  return {
    ...base(animate),
    grid: { left: 60, right: 20, top: 16, bottom: 30 },
    xAxis: timeAxis(body),
    yAxis: { type: "value", name: "price ticks", scale: true },
    series: [
      { id: "path", type: "line", step: "end", showSymbol: false, data: shown.map((f) => [nsToMs(f.t_ns!), n(st(f)["price_ticks"])]) },  // prettier-ignore
      {
        id: "aggressors",
        type: "scatter",
        symbol: "triangle",
        data: shown.map((f) => ({ value: [nsToMs(f.t_ns!), n(st(f)["price_ticks"])], symbolRotate: st(f)["aggressor"] === "SELL" ? 180 : 0, itemStyle: { color: st(f)["aggressor"] === "SELL" ? ASK : st(f)["aggressor"] === "BUY" ? BID : GREY } })),  // prettier-ignore
      },
      { id: "mine", type: "line", data: [], markLine: { silent: true, symbol: "none", lineStyle: { color: MINE, type: "dashed" }, data: mine.map((o) => ({ yAxis: o.price_ticks })) } },  // prettier-ignore
    ],
  };
}

/** The corridor: the trade price, the engine's recorded reference and corridor at each halt, the collar's configured band. */
export function corridorOption(body: FramesT, upto: number, animate: boolean): EChartsOption {
  const shown = body.frames.slice(0, upto + 1);
  const cfg = (body.context["config"] ?? {}) as { collar?: { reference_ticks: number | null; static_band_pct: number } | null };  // prettier-ignore
  const halts = shown.filter((f) => f.event === "halted");
  const bands = halts
    .filter((f) => st(f)["corridor_low_ticks"] != null && st(f)["corridor_high_ticks"] != null)
    .map((f) => [{ yAxis: n(st(f)["corridor_low_ticks"]), xAxis: nsToMs(f.t_ns!) }, { yAxis: n(st(f)["corridor_high_ticks"]), xAxis: nsToMs(body.to_ns) }]);  // prettier-ignore
  const collar = cfg.collar?.reference_ticks
    ? [{ yAxis: cfg.collar.reference_ticks * (1 - cfg.collar.static_band_pct) }, { yAxis: cfg.collar.reference_ticks * (1 + cfg.collar.static_band_pct) }]  // prettier-ignore
    : [];
  return {
    ...base(animate),
    grid: { left: 60, right: 20, top: 16, bottom: 30 },
    xAxis: timeAxis(body),
    yAxis: { type: "value", name: "price ticks", scale: true },
    series: [
      { id: "price", type: "line", step: "end", showSymbol: false, data: trades(shown).map((f) => [nsToMs(f.t_ns!), n(st(f)["price_ticks"])]) },  // prettier-ignore
      { id: "halts", type: "line", data: [], markLine: { symbol: "none", lineStyle: { color: MINE }, data: halts.map((f) => ({ xAxis: nsToMs(f.t_ns!) })) }, markArea: { itemStyle: { color: "rgba(244,63,94,0.1)" }, data: bands as never } },  // prettier-ignore
      ...(collar.length ? [{ id: "collar", type: "line" as const, data: [], markLine: { symbol: "none", lineStyle: { type: "dashed" as const, color: GREY }, data: collar } }] : []),  // prettier-ignore
    ],
  };
}

/** Auction curves: cumulative demand and supply from the call's recorded book; else the indicative price alone. */
export function auctionOption(body: FramesT, upto: number, animate: boolean): EChartsOption {
  const shown = body.frames.slice(0, upto + 1);
  const curves = body.context["curves"] === true;
  const indicatives = shown.filter((f) => f.event === "indicative" || f.event === "uncross");
  if (!curves) {
    return {
      ...base(animate),
      grid: { left: 60, right: 20, top: 16, bottom: 30 },
      xAxis: timeAxis(body),
      yAxis: { type: "value", name: "price ticks", scale: true },
      series: [{ id: "indicative", type: "line", step: "end", data: indicatives.map((f) => [nsToMs(f.t_ns!), n(st(f)["price_ticks"])]) }],  // prettier-ignore
    };
  }
  const book = [...shown].reverse().find((f) => f.event === "book");
  const s = st(book);
  const bids = (s["bids"] as Lv[] | undefined) ?? [];
  const asks = (s["asks"] as Lv[] | undefined) ?? [];
  const prices = [...new Set([...bids, ...asks].map((l) => l.price_ticks))].sort((a, b) => a - b);
  const last = [...indicatives].reverse()[0];
  return {
    ...base(animate),
    grid: { left: 60, right: 20, top: 16, bottom: 30 },
    xAxis: { type: "value", name: "price ticks", scale: true },
    yAxis: { type: "value", name: "shares" },
    series: [
      { id: "demand", type: "line", step: "end", itemStyle: { color: BID }, data: prices.map((p) => [p, bids.filter((l) => l.price_ticks >= p).reduce((a, l) => a + l.qty, 0)]) },  // prettier-ignore
      { id: "supply", type: "line", step: "start", itemStyle: { color: ASK }, data: prices.map((p) => [p, asks.filter((l) => l.price_ticks <= p).reduce((a, l) => a + l.qty, 0)]) },  // prettier-ignore
      { id: "indicative", type: "line", data: [], markLine: { symbol: "none", data: last && n(st(last)["price_ticks"]) !== null ? [{ xAxis: n(st(last)["price_ticks"])! }] : [] } },  // prettier-ignore
    ],
  };
}

/** SMP: the gateway's resting orders and the incoming one on the price axis; the cancelled one crossed out. */
export function smpOption(body: FramesT, upto: number, animate: boolean): EChartsOption {
  const shown = body.frames.slice(0, upto + 1);
  const resting = [...shown].reverse().find((f) => f.event === "resting");
  const incoming = [...shown].reverse().find((f) => f.event === "incoming");
  const cancelled = [...shown].reverse().find((f) => f.event === "smp");
  const orders = (st(resting)["orders"] as (Lv & { side?: string })[] | undefined) ?? [];
  const inc = st(incoming);
  return {
    ...base(animate),
    grid: { left: 60, right: 20, top: 16, bottom: 30 },
    xAxis: { type: "category", data: ["resting", "incoming"] },
    yAxis: { type: "value", name: "price ticks", scale: true },
    series: [
      { id: "resting", type: "scatter", symbolSize: 16, itemStyle: { color: BID }, data: orders.map((o) => ["resting", o.price_ticks]) },  // prettier-ignore
      { id: "incoming", type: "scatter", symbolSize: 16, symbol: cancelled ? "path://M0,0 L10,10 M10,0 L0,10" : "circle", itemStyle: { color: cancelled ? MINE : ASK }, data: n(inc["price_ticks"]) !== null ? [["incoming", n(inc["price_ticks"])!]] : [] },  // prettier-ignore
    ],
  };
}

/** The swimlane: lanes as rows, one arrow per record in canonical order; a missing message marked on the recorder's lane. */
export function swimlaneOption(body: FramesT, upto: number, animate: boolean): EChartsOption {
  const lanes = (body.context["lanes"] as string[] | undefined) ?? [];
  const shown = body.frames.slice(0, upto + 1);
  return {
    ...base(animate),
    grid: { left: 90, right: 20, top: 16, bottom: 30 },
    xAxis: { type: "value", name: "record", min: 0, max: Math.max(1, body.frames.length - 1) },
    yAxis: { type: "category", data: lanes, inverse: true },
    series: [
      {
        id: "messages",
        type: "lines",
        coordinateSystem: "cartesian2d",
        symbol: ["none", "arrow"],
        data: shown
          .map((f, i) => [f, i] as const)
          .filter(([f]) => f.event === "message")
          .map(([f, i]) => ({ coords: [[i, st(f)["from_lane"]], [i, st(f)["to_lane"]]], name: String(st(f)["topic"]) })) as never,  // prettier-ignore
      },
      { id: "missing", type: "scatter", symbol: "path://M0,0 L10,10 M10,0 L0,10", symbolSize: 12, itemStyle: { color: MINE }, data: shown.map((f, i) => [f, i] as const).filter(([f]) => f.event === "missing").map(([, i]) => [i, "recorder"]) },  // prettier-ignore
    ],
  };
}
