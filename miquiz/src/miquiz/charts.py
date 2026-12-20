"""Server-rendered SVG charts (design §10.3; workplan MQ12).

Charts are inline SVG built here, with colours from the theme through CSS
classes (``chart-bar``, ``chart-pass``, …), never ``style=`` attributes (the
CSP forbids inline styles, §5.4). The SVG scales with its container through
``viewBox``; every label is escaped. Each chart carries a ``<title>`` and a
text description, and the page shows the same numbers in a table, so no one
depends on seeing the picture.
"""

from __future__ import annotations

from collections.abc import Sequence

from markupsafe import Markup, escape

from miquiz.stats import floor_tenth

WIDTH = 600
HEIGHT = 220
PAD_LEFT = 40
PAD_BOTTOM = 28
PAD_TOP = 12


def _num(value: float) -> str:
    return f"{value:.1f}".rstrip("0").rstrip(".")


def histogram(counts: Sequence[int], *, pass_percent: int | None, title: str) -> Markup:
    """Bars for equal percent bins from 0 to 100, with the pass mark as a line."""
    if not counts:
        return Markup("")
    plot_w = WIDTH - PAD_LEFT - 8
    plot_h = HEIGHT - PAD_BOTTOM - PAD_TOP
    top = max(max(counts), 1)
    bar_w = plot_w / len(counts)
    parts = [
        f'<svg class="chart" viewBox="0 0 {WIDTH} {HEIGHT}" role="img" aria-labelledby="hist-t">',
        f'<title id="hist-t">{escape(title)}</title>',
        f'<line class="chart-axis" x1="{PAD_LEFT}" y1="{PAD_TOP + plot_h}" x2="{WIDTH - 8}" y2="{PAD_TOP + plot_h}"/>',
    ]
    for step in (0, top):
        y = PAD_TOP + plot_h - plot_h * step / top
        parts.append(
            f'<text class="chart-label" x="{PAD_LEFT - 6}" y="{_num(y + 4)}" text-anchor="end">{step}</text>'
        )
    for k, n in enumerate(counts):
        h = plot_h * n / top
        x = PAD_LEFT + k * bar_w
        parts.append(
            f'<rect class="chart-bar" x="{_num(x + 1)}" y="{_num(PAD_TOP + plot_h - h)}"'
            f' width="{_num(bar_w - 2)}" height="{_num(h)}">'
            f"<title>{k * 100 // len(counts)}–{(k + 1) * 100 // len(counts)} %: {n}</title></rect>"
        )
    for pct in (0, 25, 50, 75, 100):
        x = PAD_LEFT + plot_w * pct / 100
        parts.append(
            f'<text class="chart-label" x="{_num(x)}" y="{HEIGHT - 8}" text-anchor="middle">{pct} %</text>'
        )
    if pass_percent is not None and 0 <= pass_percent <= 100:
        x = PAD_LEFT + plot_w * pass_percent / 100
        parts.append(
            f'<line class="chart-pass" x1="{_num(x)}" y1="{PAD_TOP}" x2="{_num(x)}" y2="{PAD_TOP + plot_h}"/>'
            f'<text class="chart-pass-label" x="{_num(x + 4)}" y="{PAD_TOP + 10}">pass {pass_percent} %</text>'
        )
    parts.append("</svg>")
    return Markup("".join(parts))


def bars(
    rows: Sequence[tuple[str, float]], *, marker: int | None, title: str
) -> Markup:
    """Horizontal bars of 0–100 % values, one per labelled row."""
    if not rows:
        return Markup("")
    row_h = 26
    label_w = 190
    plot_w = WIDTH - label_w - 50
    height = row_h * len(rows) + 10
    parts = [
        f'<svg class="chart" viewBox="0 0 {WIDTH} {height}" role="img" aria-labelledby="bars-t">',
        f'<title id="bars-t">{escape(title)}</title>',
    ]
    for k, (label, value) in enumerate(rows):
        y = 5 + k * row_h
        w = plot_w * max(0.0, min(100.0, value)) / 100
        short = label if len(label) <= 28 else label[:27] + "…"
        parts.append(
            f'<text class="chart-label" x="{label_w - 8}" y="{y + 17}" text-anchor="end">{escape(short)}</text>'
            f'<rect class="chart-track" x="{label_w}" y="{y + 4}" width="{plot_w}" height="{row_h - 10}" rx="3"/>'
            f'<rect class="chart-bar" x="{label_w}" y="{y + 4}" width="{_num(w)}" height="{row_h - 10}" rx="3"/>'
            f'<text class="chart-value" x="{_num(label_w + plot_w + 6)}" y="{y + 17}">{floor_tenth(value)} %</text>'
        )
    if marker is not None and 0 <= marker <= 100:
        x = label_w + plot_w * marker / 100
        parts.append(
            f'<line class="chart-pass" x1="{_num(x)}" y1="2" x2="{_num(x)}" y2="{height - 2}"/>'
        )
    parts.append("</svg>")
    return Markup("".join(parts))
