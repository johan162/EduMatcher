"""The session debrief (workplan AG24, design §9.8, §9.11.3; journey 10.5).

A ``debrief`` job writes, into one archive like an export's:

* the session report (``report.md``, ``report.html``): the session timeline
  (phases, halts, gaps; simulator news on its own clock), per-symbol market
  quality, a section per gateway, and the notable episodes, each chosen by
  a documented rule (:data:`RULES`) and linking back into Market Replay;
* or, with ``gateway``, that gateway's own page alone (``gateway-<id>``):
  a reviewed extract for a student. Every other gateway is pseudonymised
  with a stable per-report alias ("Counterparty 1", ...); no iceberg
  reserve or refill data and no other gateway's records are included; the
  simulator's true value only when the instructor enables it, for a
  finished session, and on the simulator's clock;
* with ``clips``, teaching clips: an SVG frame strip of each notable move,
  with the snapshot id and the source badge, under the same aliases. A
  clip is teaching material, not evidence.

Rendering is a small document model (headings, paragraphs, lists, tables)
written as Markdown and as escaped HTML: no template engine, no script.
"""

from __future__ import annotations

import html
from collections import Counter
from collections.abc import Iterable, Mapping, Sequence
from typing import Any

from edumatcher.audit.service import metrics
from edumatcher.audit.service.flows import roles
from edumatcher.audit.service.market import Span
from edumatcher.audit.service.quality import Trade
from edumatcher.models.generated.system import PREFIX_BOOK_CHECKPOINT, TOPIC_STARTUP

#: The notable-episode rules, as the report states them.
RULES = {
    "largest_move": "Largest move: the largest relative price change between two consecutive executions of a symbol.",  # fmt: skip
    "longest_halt": "Longest halt: the longest halt of a symbol, from its halt to its resumption.",  # fmt: skip
    "deepest_cascade": "Deepest stop cascade: the most stops fired by one command's chain (one correlation id).",  # fmt: skip
}
#: The window a notable move is shown in, either side.
CONTEXT_NS = 10_000_000_000
NOT_FINISHED = "SESSION_NOT_FINISHED"
SHUTDOWN = "SHUTDOWN"

Block = tuple[str, Any]


# -- the document model ------------------------------------------------------


def markdown(blocks: Iterable[Block]) -> str:
    out: list[str] = []
    for kind, value in blocks:
        if kind in ("h1", "h2", "h3"):
            out += ["#" * int(kind[1]) + " " + str(value), ""]
        elif kind == "p":
            out += [str(value), ""]
        elif kind == "ul":
            out += [f"- {v}" for v in value] + [""]
        elif kind == "table":
            head, rows = value
            out.append("| " + " | ".join(head) + " |")
            out.append("|" + "---|" * len(head))
            out += ["| " + " | ".join(str(c) for c in r) + " |" for r in rows]
            out.append("")
    return "\n".join(out)


def to_html(title: str, blocks: Iterable[Block]) -> str:
    e = html.escape
    out = [f"<!doctype html>\n<html lang=\"en\"><head><meta charset=\"utf-8\"><title>{e(title)}</title></head><body>"]  # fmt: skip
    for kind, value in blocks:
        if kind in ("h1", "h2", "h3"):
            out.append(f"<{kind}>{e(str(value))}</{kind}>")
        elif kind == "p":
            out.append(f"<p>{e(str(value))}</p>")
        elif kind == "ul":
            out.append(
                "<ul>" + "".join(f"<li>{e(str(v))}</li>" for v in value) + "</ul>"
            )
        elif kind == "table":
            head, rows = value
            out.append(
                "<table><thead><tr>" + "".join(f"<th>{e(h)}</th>" for h in head) + "</tr></thead><tbody>"  # fmt: skip
                + "".join("<tr>" + "".join(f"<td>{e(str(c))}</td>" for c in r) + "</tr>" for r in rows)  # fmt: skip
                + "</tbody></table>"
            )
    out.append("</body></html>\n")
    return "\n".join(out)


# -- facts the report reads ---------------------------------------------------


def finished(records: Sequence[dict[str, Any]]) -> bool:
    """Whether the trail's last engine run ended with its shutdown: an
    ``SHUTDOWN`` book checkpoint after the last ``system.startup``."""
    last_start = max((int(r["receipt_ns"]) for r in records if r["topic"] == TOPIC_STARTUP), default=None)  # fmt: skip
    if last_start is None:
        return False
    return any(
        r["topic"].startswith(PREFIX_BOOK_CHECKPOINT) and (r.get("fields") or {}).get("reason") == SHUTDOWN and int(r["receipt_ns"]) > last_start  # fmt: skip
        for r in records
    )


def largest_move(trades: Mapping[str, Sequence[Trade]]) -> dict[str, Any] | None:
    best: dict[str, Any] | None = None
    for symbol in sorted(trades):
        seq = trades[symbol]
        for a, b in zip(seq, seq[1:], strict=False):
            if a.price_ticks <= 0:
                continue
            move = abs(b.price_ticks - a.price_ticks) / a.price_ticks
            if best is None or move > best["move"]:
                best = {"rule": "largest_move", "symbol": symbol, "move": move, "from_ticks": a.price_ticks, "to_ticks": b.price_ticks, "from_ns": a.t, "to_ns": b.t}  # fmt: skip
    return best


def longest_halt(halts: Mapping[str, Sequence[Span]]) -> dict[str, Any] | None:
    best: dict[str, Any] | None = None
    for symbol in sorted(halts):
        for h in halts[symbol]:
            if best is None or h.end - h.start > best["duration_ns"]:
                best = {"rule": "longest_halt", "symbol": symbol, "duration_ns": h.end - h.start, "from_ns": h.start, "to_ns": h.end, "detail": h.detail}  # fmt: skip
    return best


def deepest_cascade(triggers: Sequence[dict[str, Any]]) -> dict[str, Any] | None:
    chains: dict[str, list[dict[str, Any]]] = {}
    for t in triggers:
        chains.setdefault(str(t.get("correlation_id") or t["key"]), []).append(t)
    if not chains:
        return None
    chain = max(chains.values(), key=len)
    times = [int(t["receipt_ns"]) for t in chain]
    return {"rule": "deepest_cascade", "symbol": chain[0].get("symbol"), "stops": len(chain), "from_ns": min(times), "to_ns": max(times) + 1}  # fmt: skip


def link(n: dict[str, Any]) -> str:
    """Where the notable episode opens in the GUI: Market Replay, around it."""
    lo, hi = int(n["from_ns"]) - CONTEXT_NS, int(n["to_ns"]) + CONTEXT_NS
    return (
        f"/market?symbol={n['symbol']}&mode=replay&from={lo}&to={hi}&at={n['from_ns']}"
    )


class Aliases:
    """Stable per-report names for every gateway but the page's own."""

    def __init__(self, own: str | None, everyone: Iterable[str]) -> None:
        others = sorted(g for g in set(everyone) if g != own)
        self.own = own
        self.names = {g: f"Counterparty {i}" for i, g in enumerate(others, start=1)}

    def __call__(self, gateway: str | None) -> str:
        if gateway is None:
            return "?"
        if self.own is None or gateway == self.own:
            return gateway
        return self.names.get(gateway, "another participant")


# -- the report ---------------------------------------------------------------


def _money(ticks: float | None, decimals: int | None) -> str:
    if ticks is None:
        return "—"
    return (
        f"{ticks / 10**decimals:.{decimals + 2}f}"
        if decimals is not None
        else f"{ticks:.2f} ticks"
    )


def gateway_page(
    gateway: str,
    agg: dict[str, Any],
    trades: Mapping[str, Sequence[Trade]],
    findings: Sequence[dict[str, Any]],
    aliases: Aliases,
    true_value: Sequence[dict[str, Any]] | None,
) -> list[Block]:
    """One gateway's section: outcomes, maker and taker mix, net traded in
    window, VWAP against the session's, findings by lane; everyone else
    under *aliases*."""
    g = agg["gateways"][gateway]
    p = metrics.participant(gateway, g)
    o = p["outcomes"]
    blocks: list[Block] = [("h3", gateway)]
    blocks.append(("p", "Order outcomes: " + f"{o['submitted']} submitted, {o['rejected']} rejected, {o['admitted']} admitted; " + ", ".join(f"{e['orders']} {e['end']}{' ' + e['reason'] if e['reason'] else ''}" for e in o["ends"] if e["orders"]) + "."))  # fmt: skip
    mix = []
    for symbol in sorted(g["symbols"]):
        for r in roles(trades.get(symbol, ()), symbol):
            if r["gateway"] == gateway:
                mix.append([symbol, f"{r['bought']:,}", f"{r['sold']:,}", f"{r['maker']:,}", f"{r['taker']:,}", f"{r['auction']:,}"])  # fmt: skip
    blocks.append(("p", "Maker and taker (shares of each symbol):"))
    blocks.append(("table", (["Symbol", "Bought", "Sold", "As maker", "As taker", "In auctions"], mix)))  # fmt: skip
    paths = []
    for symbol in sorted(g["symbols"]):
        net = low = high = 0
        for t in trades.get(symbol, ()):
            if gateway in (t.buyer, t.seller):
                net += t.qty if t.buyer == gateway else -t.qty
                low, high = min(low, net), max(high, net)
        counter = Counter(aliases(t.seller if t.buyer == gateway else t.buyer) for t in trades.get(symbol, ()) if gateway in (t.buyer, t.seller))  # fmt: skip
        paths.append([symbol, f"{net:,}", f"{low:,}", f"{high:,}", ", ".join(f"{n} ({c})" for n, c in counter.most_common())])  # fmt: skip
    blocks.append(("p", "Net traded in window (bought less sold since the session start; not a position):"))  # fmt: skip
    blocks.append(("table", (["Symbol", "At the end", "Lowest", "Highest", "Counterparties (trades)"], paths)))  # fmt: skip
    vwap = []
    for row in metrics.participant_symbols(g, agg["scales"]):
        s = agg["symbols"].get(row["symbol"], {})
        d = row["tick_decimals"]
        session = s["value_ticks"] / s["volume"] if s.get("volume") else None
        vwap.append([
            row["symbol"],
            _money(row["bought_value"]["ticks"] / row["bought_qty"] if row["bought_qty"] else None, d),
            _money(row["sold_value"]["ticks"] / row["sold_qty"] if row["sold_qty"] else None, d),
            _money(session, d),
            f"{row['bought_qty']:,} / {row['sold_qty']:,}",
        ])  # fmt: skip
    blocks.append(("p", "VWAP against the session VWAP:"))
    blocks.append(("table", (["Symbol", "Bought VWAP", "Sold VWAP", "Session VWAP", "Bought / sold shares"], vwap)))  # fmt: skip
    lanes = Counter(f["lane"] for f in findings if f.get("gateway") == gateway)
    blocks.append(("p", "Findings by lane: " + (", ".join(f"{lane} {n}" for lane, n in sorted(lanes.items())) or "none") + "."))  # fmt: skip
    if true_value is not None:
        blocks.append(("p", "Simulator true value (context, not audit evidence; on the simulator's clock, whose offset to the engine's is not measured):"))  # fmt: skip
        blocks.append(("ul", [f"{j['symbol']}: {j['value']} at {j['ts_ns']} (simulator's clock)" for j in true_value]))  # fmt: skip
    return blocks


def notable_blocks(
    notable: Sequence[dict[str, Any]], decimals: dict[str, int]
) -> list[Block]:
    items = []
    for n in notable:
        rule = RULES[n["rule"]]
        if n["rule"] == "largest_move":
            d = decimals.get(n["symbol"])
            what = f"{n['symbol']} from {_money(n['from_ticks'], d)} to {_money(n['to_ticks'], d)} ({n['move'] * 100:.2f}%)"  # fmt: skip
        elif n["rule"] == "longest_halt":
            what = f"{n['symbol']} halted {int(n['duration_ns']) / 1e9:.1f} s"
        else:
            what = f"{n['symbol']}: {n['stops']} stops in one chain"
        items.append(f"{rule} {what}. Open: {link(n)}")
    return [("h2", "Notable episodes"), ("ul", items or ["None of the rules found an episode."])]  # fmt: skip


# -- clips --------------------------------------------------------------------


def clip_svg(
    title: str,
    snapshot_id: str,
    trades: Sequence[Trade],
    masks: Sequence[Span],
    decimals: int | None,
    aliases: Aliases,
    panels: int = 8,
) -> str:
    """A frame strip of a price path: up to *panels* recorded frames (and
    every gap or halt as a hatched "no data" panel), with the snapshot id
    and the source badge. Teaching material, not evidence."""
    e = html.escape
    frames: list[tuple[str, Any]] = [("trade", t) for t in trades]
    frames += [("mask", m) for m in masks]
    frames.sort(key=lambda f: f[1].t if f[0] == "trade" else f[1].start)
    if len([f for f in frames if f[0] == "trade"]) > panels:
        step = len(trades) / panels
        keep = {id(trades[int(i * step)]) for i in range(panels)} | {id(trades[-1])}
        frames = [f for f in frames if f[0] == "mask" or id(f[1]) in keep]
    w, h, pad = 150, 110, 8
    prices = [t.price_ticks for t in trades] or [0]
    lo, hi = min(prices), max(prices)
    span = max(hi - lo, 1)
    out = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{len(frames) * (w + pad) + pad}" height="{h + 60}" font-family="sans-serif" font-size="10">',  # fmt: skip
        '<defs><pattern id="hatch" width="6" height="6" patternUnits="userSpaceOnUse" patternTransform="rotate(45)"><line x1="0" y1="0" x2="0" y2="6" stroke="#999"/></pattern></defs>',  # fmt: skip
        f'<text x="{pad}" y="14" font-size="12">{e(title)}</text>',
        f'<text x="{pad}" y="28">Snapshot {e(snapshot_id)} · <tspan font-weight="bold">Recorded</tspan> · Teaching clip: not evidence</text>',  # fmt: skip
    ]
    seen: list[Trade] = []
    for i, (kind, f) in enumerate(frames):
        x, y = pad + i * (w + pad), 36
        out.append(
            f'<rect x="{x}" y="{y}" width="{w}" height="{h}" fill="none" stroke="#888"/>'
        )
        if kind == "mask":
            out.append(
                f'<rect x="{x}" y="{y}" width="{w}" height="{h}" fill="url(#hatch)"/>'
            )
            out.append(
                f'<text x="{x + 4}" y="{y + 14}">No data ({e(str(f.kind))})</text>'
            )
            continue
        seen.append(f)
        pts = " ".join(
            f"{x + 4 + j * (w - 8) / max(len(seen) - 1, 1):.1f},{y + h - 20 - (t.price_ticks - lo) * (h - 40) / span:.1f}"  # fmt: skip
            for j, t in enumerate(seen)
        )
        out.append(
            f'<polyline points="{pts}" fill="none" stroke="#3884ff" stroke-width="1.5"/>'
        )
        label = f"{aliases(f.seller)} → {aliases(f.buyer)} {f.qty} @ {_money(f.price_ticks, decimals)}"
        out.append(f'<text x="{x + 4}" y="{y + h - 6}">{e(label)}</text>')
    out.append("</svg>\n")
    return "\n".join(out)


def run_debrief(store: Any, snapshot: Any, job_id: str, options: dict[str, Any], scratch: Any, report: Any) -> dict[str, Any]:  # fmt: skip
    """Write the debrief's archive under ``exports/<job_id>`` (as an export's)."""
    import shutil
    from datetime import datetime, timezone

    from edumatcher.audit.service import exports, generations
    from edumatcher.audit.service.errors import CapabilityUnavailable
    from edumatcher.audit.service.rerunjob import JobUnavailable
    from edumatcher.audit.service.session import GenerationView
    from edumatcher.models.generated.order import PREFIX_ORDER_TRIGGERED

    snapshot.check_sources(set())
    current = generations.current(snapshot.directory)
    if current is None:
        raise JobUnavailable(
            "NOT_PREPARED", "the snapshot's read models are not built yet"
        )
    view = GenerationView(snapshot.descriptor, snapshot.directory, current)
    d = snapshot.descriptor
    sid = d.snapshot_id
    gateway = options.get("gateway")
    agg = view.aggregates()
    if gateway is not None and gateway not in agg["gateways"]:
        raise JobUnavailable("UNKNOWN_ENTITY", f"no activity of gateway {gateway!r} in this snapshot")  # fmt: skip
    true_value = None
    if options.get("true_value"):
        if d.sim_context is None:
            raise JobUnavailable("NOT_ATTACHED", "no simulator context is attached: there is no true value")  # fmt: skip
        ends, _ = exports.records(view, f"topic:{TOPIC_STARTUP}", 10_000)
        checkpoints, _ = exports.records(
            view, f"topic:{PREFIX_BOOK_CHECKPOINT}", 100_000
        )
        if not finished([*ends, *checkpoints]):
            raise JobUnavailable(NOT_FINISHED, "the true value is shown only for a finished session (a shutdown after the last start)")  # fmt: skip
        true_value = view.context("value", None, None, None)
    report("collecting")
    model = view.market_model()
    symbols = model.symbol_names()
    trades = {s: model.symbol_trades(s, None, None)[0] for s in symbols}
    first, last = model.first, model.last + 1
    halts = {s: [m for m in model.masks(s, first, last) if m.kind == "halt"] for s in symbols}  # fmt: skip
    triggers, _ = exports.records(view, f"topic:{PREFIX_ORDER_TRIGGERED}", 100_000)
    notable = [n for n in (largest_move(trades), longest_halt(halts), deepest_cascade(triggers)) if n is not None]  # fmt: skip
    for n in notable:
        n["link"] = link(n)
    findings = view.findings()
    scales = agg["scales"]
    archive = exports.Archive()
    stamp = datetime.now(timezone.utc).isoformat(timespec="milliseconds")
    head: list[Block] = [("p", f"Snapshot {sid} of collection {d.collection_id}, read-model generation {view.generation}; made {stamp}. Every figure is recorded evidence unless it says otherwise.")]  # fmt: skip
    if gateway is None:
        aliases = Aliases(None, agg["gateways"])
        blocks: list[Block] = [
            ("h1", "Session debrief"),
            *head,
            ("h2", "Session timeline"),
        ]
        phases = view.activity(None, None, None, 10)["phases"]
        blocks.append(("table", (["Phase", "From (ns)", "To (ns)"], [[p["phase"], p["from_ns"], p["to_ns"]] for p in phases])))  # fmt: skip
        stops = [f"{s}: halted {(h.end - h.start) / 1e9:.1f} s from {h.start}" for s in symbols for h in halts[s]]  # fmt: skip
        gaps = [f"lost records from {g.start} to {g.end}: {g.detail}" for g in model.masks(symbols[0], first, last) if g.kind == "gap"] if symbols else []  # fmt: skip
        blocks.append(("ul", stops + gaps or ["No halt and no gap."]))
        if d.sim_context is not None:
            news = view.context("news", None, None, None)
            blocks.append(("p", "Simulator news, on the simulator's clock (its offset to the engine's is not measured):"))  # fmt: skip
            blocks.append(("ul", [f"{n['ts_ns']}: {n.get('headline', n.get('id'))}" for n in news] or ["none"]))  # fmt: skip
        blocks.append(("h2", "Market quality"))
        rows = []
        for s in symbols:
            try:
                q = view.quality(s, None, None, (1_000_000_000,), 5)
                rows.append([s, q["quoted_spread"]["money"] or "—", f"{q['depth']['bid'] or 0:.1f} / {q['depth']['ask'] or 0:.1f}", f"{(q['presence']['two_sided_share'] or 0) * 100:.1f}%", (q["effective_spread"]["share_weighted"] or {}).get("money") or "—"])  # fmt: skip
            except CapabilityUnavailable as exc:
                rows.append([s, f"not available: {exc}", "", "", ""])
        blocks.append(("table", (["Symbol", "Quoted spread (time-weighted)", "Depth bid / ask (5 ticks)", "Two-sided", "Effective spread"], rows)))  # fmt: skip
        blocks += notable_blocks(notable, scales)
        blocks.append(("h2", "Gateways"))
        for g in sorted(agg["gateways"]):
            blocks += gateway_page(g, agg, trades, findings, aliases, None)
        name, title = "report", "Session debrief"
    else:
        aliases = Aliases(gateway, agg["gateways"])
        blocks = [("h1", f"Debrief: {gateway}"), *head, ("p", "Other participants are shown under stable aliases for this report.")]  # fmt: skip
        blocks += notable_blocks(notable, scales)
        blocks.append(("h2", "Your activity"))
        blocks += gateway_page(gateway, agg, trades, findings, aliases, true_value)
        name, title = f"gateway-{gateway}", f"Debrief {gateway}"
    archive.add(f"{name}.md", markdown(blocks))
    archive.add(f"{name}.html", to_html(title, blocks))
    archive.json("notable.json", notable)
    if options.get("clips"):
        report("clips")
        for n in notable:
            s = str(n["symbol"])
            lo, hi = int(n["from_ns"]) - CONTEXT_NS, int(n["to_ns"]) + CONTEXT_NS
            window = [t for t in trades.get(s, ()) if lo <= t.t < hi]
            masks = model.masks(s, max(lo, first), min(hi, last))
            archive.add(f"clips/{n['rule']}.svg", clip_svg(f"{RULES[n['rule']].split(':')[0]}, {s}", sid, window, masks, scales.get(s), aliases))  # fmt: skip
    built = scratch / exports.ARCHIVE
    result = archive.write(built, {"snapshot_id": sid, "generation": view.generation, "format": "debrief", "created_at": stamp})  # fmt: skip
    final = store / exports.EXPORTS / job_id
    final.mkdir(parents=True, exist_ok=True)
    shutil.move(str(built), final / exports.ARCHIVE)
    return {
        "snapshot_id": sid,
        "generation": view.generation,
        "format": "debrief",
        "created_at": stamp,
        **result,
    }


__all__ = [
    "CONTEXT_NS",
    "NOT_FINISHED",
    "RULES",
    "Aliases",
    "clip_svg",
    "deepest_cascade",
    "finished",
    "gateway_page",
    "largest_move",
    "link",
    "longest_halt",
    "markdown",
    "notable_blocks",
    "run_debrief",
    "to_html",
]
