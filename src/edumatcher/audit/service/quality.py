"""Market quality of one symbol over a window (workplan AG15, design §3.1
market quality, §3.2 time weighting, §3.3 benchmarks).

From the market model's recorded book observations (each valid until the
next one, a phase change, an uncross, lost records or the end of its run),
the gap and halt masks, the phases and the symbol's trades:

* the window is cut at every boundary and each piece is counted once, as
  ``gap``, ``halt``, ``unobserved`` (no valid observation), ``other_phase``
  (not continuous trading), ``one_sided`` or eligible, in that order. The
  excluded durations and the eligible one add up to the window;
* the quoted spread and the depth within N ticks of the best price are
  weighted by the eligible time each observation covered, never per event;
  presence is the two-sided share of the observed continuous time;
* each trade is benchmarked from the taker's side (``aggressor_side``; BUY
  +1, SELL -1) against ``mid(t-)``, the last eligible observation that began
  strictly before it and was still valid. In integer ticks (``2 * mid`` is
  ``bid + ask``): effective spread ``sign * (2p - bid - ask)``, price impact
  ``sign * ((bid' + ask') - (bid + ask))`` and realized spread
  ``sign * (2p - bid' - ask')`` with ``bid'``, ``ask'`` the eligible
  observation valid at ``t + horizon``. Auction prints have no aggressor:
  counted, never benchmarked against the continuous market. A trade with no
  eligible mid before (or after its horizon, or a horizon past the
  evidence) is excluded and counted.
"""

from __future__ import annotations

from bisect import bisect_right
from collections.abc import Sequence
from dataclasses import dataclass, field
from decimal import Decimal
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from edumatcher.audit.service.market import Observation, Span

CONTINUOUS = "CONTINUOUS"
_SIGNS = {"BUY": 1, "SELL": -1}
_EXCLUDED = ("gap_ns", "halt_ns", "unobserved_ns", "other_phase_ns", "one_sided_ns")


@dataclass(frozen=True)
class Trade:
    """One venue execution of the symbol (once per trade id within its run)."""

    run: int
    t: int
    price_ticks: int
    qty: int
    aggressor: str | None
    trade_id: str
    #: Its canonical key (as ``/events`` names the record), and its gateways.
    key: str = ""
    buyer: str | None = None
    seller: str | None = None


@dataclass
class _Horizon:
    impact: list[tuple[int, int]] = field(default_factory=list)
    realized: list[tuple[int, int]] = field(default_factory=list)
    no_mid_after: int = 0
    not_covered: int = 0


def _money(ticks: float | None, decimals: int | None) -> str | None:
    if ticks is None or decimals is None:
        return None
    return str(Decimal(str(round(ticks, 6))).scaleb(-decimals).normalize())


def _price(ticks: float | None, decimals: int | None) -> dict[str, Any] | None:
    return None if ticks is None else {"ticks": ticks, "money": _money(ticks, decimals)}


def _averages(values: list[tuple[int, int]], decimals: int | None) -> dict[str, Any]:
    """Share-weighted and trade-weighted means of (value, shares), labelled."""
    if not values:
        return {"share_weighted": None, "trade_weighted": None}
    shares = sum(q for _, q in values)
    return {
        "share_weighted": _price(sum(v * q for v, q in values) / shares, decimals),
        "trade_weighted": _price(sum(v for v, _ in values) / len(values), decimals),
    }


def _best(obs: Observation) -> tuple[int, int] | None:
    if not obs.bids or not obs.asks:
        return None
    return max(p for p, _ in obs.bids), min(p for p, _ in obs.asks)


def _within(levels: Sequence[tuple[int, int]], best: int, n: int, bids: bool) -> int:
    return sum(q for p, q in levels if (best - p if bids else p - best) < n)


class _Timeline:
    def __init__(self, observations: Sequence[Observation], gaps: Sequence[Span], halts: Sequence[Span], phases: Sequence[Span], last: int) -> None:  # fmt: skip
        self.obs = list(observations)
        self.starts = [o.start for o in self.obs]
        self.gaps = gaps
        self.halts = halts
        self.phases = sorted(phases, key=lambda p: p.start)
        self.phase_starts = [p.start for p in self.phases]
        self.last = last

    def end_of(self, span: Observation | Span) -> int:
        return span.end if span.end >= 0 else self.last

    def masked(self, spans: Sequence[Span], t: int) -> bool:
        return any(s.start <= t < self.end_of(s) for s in spans)

    def phase(self, t: int) -> str | None:
        i = bisect_right(self.phase_starts, t) - 1
        if i < 0:
            return None
        p = self.phases[i]
        return p.kind if t < self.end_of(p) else None

    def covering(self, t: int) -> Observation | None:
        """The observation valid at *t* (it began at or before it)."""
        i = bisect_right(self.starts, t) - 1
        if i < 0:
            return None
        o = self.obs[i]
        return o if t < self.end_of(o) else None

    def before(self, t: int) -> Observation | None:
        """The last observation that began strictly before *t* and was still
        valid at it: what the market showed before the event."""
        i = bisect_right(self.starts, t - 1) - 1
        if i < 0:
            return None
        o = self.obs[i]
        return o if t <= self.end_of(o) else None

    def eligible(self, o: Observation | None, t: int) -> tuple[int, int] | None:
        if o is None or self.masked(self.gaps, t) or self.masked(self.halts, t):
            return None
        if self.phase(t) != CONTINUOUS:
            return None
        return _best(o)


def compute(
    observations: Sequence[Observation],
    *,
    gaps: Sequence[Span],
    halts: Sequence[Span],
    phases: Sequence[Span],
    trades: Sequence[Trade],
    start: int,
    end: int,
    horizons: Sequence[int],
    depth_ticks: int,
    last: int,
    decimals: int | None = None,
) -> dict[str, Any]:
    """The measures over [*start*, *end*); horizons in ns."""
    tl = _Timeline(observations, gaps, halts, phases, last)
    points = {start, end}
    for ob in tl.obs:
        points.update((ob.start, tl.end_of(ob)))
    for s in (*gaps, *halts, *phases):
        points.update((s.start, tl.end_of(s)))
    cuts = sorted(p for p in points if start <= p <= end)

    excluded = dict.fromkeys(_EXCLUDED, 0)
    eligible = spread_ns = bid_depth = ask_depth = 0
    per_phase: dict[str, dict[str, int]] = {}
    for a, b in zip(cuts, cuts[1:], strict=False):
        dt = b - a
        if dt <= 0:
            continue
        if tl.masked(gaps, a):
            excluded["gap_ns"] += dt
            continue
        if tl.masked(halts, a):
            excluded["halt_ns"] += dt
            continue
        o = tl.covering(a)
        if o is None:
            excluded["unobserved_ns"] += dt
            continue
        phase = tl.phase(a) or "UNKNOWN"
        best = _best(o)
        row = per_phase.setdefault(
            phase, {"observed_ns": 0, "two_sided_ns": 0, "spread_ns": 0}
        )
        row["observed_ns"] += dt
        if best is not None:
            row["two_sided_ns"] += dt
            row["spread_ns"] += (best[1] - best[0]) * dt
        if phase != CONTINUOUS:
            excluded["other_phase_ns"] += dt
            continue
        if best is None:
            excluded["one_sided_ns"] += dt
            continue
        eligible += dt
        spread_ns += (best[1] - best[0]) * dt
        bid_depth += _within(o.bids, best[0], depth_ticks, True) * dt
        ask_depth += _within(o.asks, best[1], depth_ticks, False) * dt

    counts = {"total": 0, "auction_prints": 0, "outside_continuous": 0, "no_mid_before": 0, "benchmarked": 0}  # fmt: skip
    effective: list[tuple[int, int]] = []
    per_horizon = [_Horizon() for _ in horizons]
    for tr in trades:
        if not start <= tr.t < end:
            continue
        counts["total"] += 1
        sign = _SIGNS.get(tr.aggressor or "")
        if sign is None:
            counts["auction_prints"] += 1
            continue
        if tl.phase(tr.t) != CONTINUOUS:
            counts["outside_continuous"] += 1
            continue
        before = tl.eligible(tl.before(tr.t), tr.t)
        if before is None:
            counts["no_mid_before"] += 1
            continue
        counts["benchmarked"] += 1
        bid, ask = before
        effective.append((sign * (2 * tr.price_ticks - bid - ask), tr.qty))
        for h, acc in zip(horizons, per_horizon, strict=True):
            at = tr.t + h
            if at > last:
                acc.not_covered += 1
                continue
            after = tl.eligible(tl.covering(at), at)
            if after is None:
                acc.no_mid_after += 1
                continue
            acc.impact.append((sign * (after[0] + after[1] - bid - ask), tr.qty))
            acc.realized.append(
                (sign * (2 * tr.price_ticks - after[0] - after[1]), tr.qty)
            )

    two_sided = eligible
    one_sided = excluded["one_sided_ns"]
    return {
        "coverage": {
            "window_ns": end - start,
            "eligible_ns": eligible,
            "excluded": excluded,
        },
        "quoted_spread": {
            "ticks": spread_ns / eligible if eligible else None,
            "money": _money(spread_ns / eligible, decimals) if eligible else None,
            "weighting": "time",
            "reason": None if eligible else "no eligible two-sided continuous time",
        },
        "depth": {
            "within_ticks": depth_ticks,
            "bid": bid_depth / eligible if eligible else None,
            "ask": ask_depth / eligible if eligible else None,
            "weighting": "time",
        },
        "presence": {
            "two_sided_ns": two_sided,
            "one_sided_ns": one_sided,
            "two_sided_share": two_sided / (two_sided + one_sided) if two_sided + one_sided else None,  # fmt: skip
        },
        "phases": [
            {
                "phase": phase,
                "observed_ns": row["observed_ns"],
                "two_sided_ns": row["two_sided_ns"],
                "quoted_spread": _price(row["spread_ns"] / row["two_sided_ns"], decimals) if row["two_sided_ns"] else None,  # fmt: skip
            }
            for phase, row in sorted(per_phase.items())
        ],
        "trades": counts,
        "effective_spread": {**_averages(effective, decimals), "n": len(effective)},
        "horizons": [
            {
                "horizon_ns": h,
                "n": len(acc.impact),
                "price_impact": _averages(acc.impact, decimals),
                "realized_spread": _averages(acc.realized, decimals),
                "excluded": {"no_mid_after": acc.no_mid_after, "not_covered": acc.not_covered},  # fmt: skip
            }
            for h, acc in zip(horizons, per_horizon, strict=True)
        ],
    }


__all__ = ["CONTINUOUS", "Trade", "compute"]
