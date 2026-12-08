#!/usr/bin/env python3
"""Generate the figures for the stop-avalanche chapter.

Writes to assets/:
  avalanche-cop-day.png        COP's simulated trading day: prices, halts and auctions
  avalanche-reopen-cascade.png the reopening of 16:59:42: one auction print, three stops, a new halt

Used in src/03-risk-and-compliance/09-when-simple-rules-collide-anatomy-of-a-stop-avalanche.md.
The data is COP's trades on one simulated day of a 300-trader soak run of the
reference exchange (wp11, 7 December 2026), taken from its audit trail.
Builds an SVG and renders it to PNG with headless Google Chrome.

Usage: python3 scripts/gen_stop_avalanche_figures.py [--chrome PATH]
"""
from __future__ import annotations

import argparse
import subprocess
import tempfile
from pathlib import Path

DEFAULT_CHROME = "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"
ASSETS = Path(__file__).resolve().parent.parent / "assets"

BLUE, ORANGE, RED, GREEN, DARK, MUTED, GREY = "#2b6cb0", "#dd6b20", "#c53030", "#2f855a", "#1a202c", "#4a5568", "#cbd5e0"
LIGHT = "#f7fafc"
FONT = 'font-family="Helvetica, Arial, sans-serif"'

# Seconds after the opening auction (16:48:57.451 engine time), price, and
# kind: O opening auction, C continuous, R reopening auction, B closing backstop.
TRADES = [
    (0.0, 168.47, 'O'), (0.001, 168.47, 'O'), (1.104, 171.83, 'C'), (1.104, 175.36, 'C'), (1.104, 175.45, 'C'),
    (5.035, 175.15, 'C'), (5.743, 175.49, 'C'), (5.819, 175.49, 'C'), (5.911, 178.47, 'C'), (212.98, 176.71, 'R'),
    (214.478, 176.7, 'C'), (216.784, 176.71, 'C'), (216.825, 176.71, 'C'), (217.887, 176.7, 'C'), (217.887, 176.69, 'C'),
    (219.524, 176.69, 'C'), (219.524, 176.67, 'C'), (220.393, 176.04, 'C'), (221.098, 171.94, 'C'), (222.142, 171.94, 'C'),
    (222.142, 171.95, 'C'), (223.16, 176.02, 'C'), (223.234, 176.02, 'C'), (223.933, 176.11, 'C'), (225.817, 176.11, 'C'),
    (226.772, 176.11, 'C'), (226.772, 176.1, 'C'), (230.063, 176.17, 'C'), (231.268, 176.17, 'C'), (233.275, 176.17, 'C'),
    (233.844, 176.17, 'C'), (233.844, 176.16, 'C'), (235.963, 171.92, 'C'), (236.014, 167.64, 'C'), (236.791, 167.64, 'C'),
    (238.234, 171.94, 'C'), (238.574, 171.94, 'C'), (238.636, 171.94, 'C'), (238.704, 171.94, 'C'), (238.749, 167.51, 'C'),
    (239.016, 171.94, 'C'), (239.017, 171.94, 'C'), (239.923, 171.94, 'C'), (240.477, 167.51, 'C'), (241.008, 167.51, 'C'),
    (241.009, 167.5, 'C'), (241.072, 167.3, 'C'), (242.31, 167.3, 'C'), (248.321, 176.11, 'C'), (260.411, 176.3, 'C'),
    (260.427, 176.34, 'C'), (260.427, 176.35, 'C'), (260.427, 176.47, 'C'), (265.697, 178.03, 'C'), (265.697, 178.02, 'C'),
    (265.697, 176.61, 'C'), (272.5, 176.62, 'C'), (272.763, 176.69, 'C'), (277.571, 176.76, 'C'), (277.571, 176.77, 'C'),
    (284.579, 176.9, 'C'), (296.698, 177.3, 'C'), (297.21, 177.22, 'C'), (299.702, 177.3, 'C'), (299.703, 177.3, 'C'),
    (300.289, 177.09, 'C'), (300.668, 177.3, 'C'), (300.668, 177.31, 'C'), (300.669, 177.31, 'C'), (303.731, 177.34, 'C'),
    (306.749, 177.74, 'C'), (315.993, 178.3, 'C'), (319.672, 178.33, 'C'), (319.672, 178.34, 'C'), (319.672, 178.45, 'C'),
    (327.654, 178.44, 'C'), (331.253, 178.42, 'C'), (336.724, 178.47, 'C'), (338.616, 178.49, 'C'), (338.616, 178.5, 'C'),
    (340.354, 178.42, 'C'), (350.972, 178.54, 'C'), (350.972, 178.55, 'C'), (353.251, 178.42, 'C'), (353.251, 178.41, 'C'),
    (353.252, 178.41, 'C'), (353.252, 178.4, 'C'), (354.654, 178.56, 'C'), (356.347, 178.4, 'C'), (356.347, 178.39, 'C'),
    (356.347, 178.3, 'C'), (358.847, 178.21, 'C'), (365.508, 178.21, 'C'), (368.513, 178.21, 'C'), (368.891, 178.23, 'C'),
    (375.058, 178.11, 'C'), (381.914, 178.2, 'C'), (385.615, 178.26, 'C'), (385.615, 178.27, 'C'), (386.396, 178.2, 'C'),
    (388.791, 178.2, 'C'), (388.791, 178.19, 'C'), (388.791, 178.18, 'C'), (388.791, 178.13, 'C'), (388.791, 178.11, 'C'),
    (393.837, 178.11, 'C'), (396.181, 178.28, 'C'), (398.898, 178.28, 'C'), (398.898, 178.09, 'C'), (398.898, 177.98, 'C'),
    (402.377, 177.07, 'C'), (402.378, 177.07, 'C'), (408.219, 177.93, 'C'), (408.624, 177.73, 'C'), (408.952, 177.69, 'C'),
    (409.069, 177.62, 'C'), (409.069, 177.61, 'C'), (411.646, 177.61, 'C'), (412.656, 177.53, 'C'), (412.783, 177.52, 'C'),
    (413.167, 177.52, 'C'), (416.958, 177.52, 'C'), (417.163, 177.52, 'C'), (418.354, 177.52, 'C'), (418.355, 177.52, 'C'),
    (420.73, 177.49, 'C'), (427.581, 177.15, 'C'), (428.48, 177.33, 'C'), (430.257, 177.33, 'C'), (430.257, 177.15, 'C'),
    (447.006, 177.08, 'C'), (447.007, 177.08, 'C'), (451.991, 174.0, 'C'), (451.991, 174.01, 'C'), (451.991, 176.5, 'C'),
    (451.991, 173.49, 'C'), (451.991, 173.48, 'C'), (451.991, 167.27, 'C'), (645.142, 165.24, 'R'), (645.143, 165.24, 'R'),
    (645.144, 167.26, 'C'), (645.145, 171.85, 'C'), (842.543, 171.88, 'R'), (842.761, 171.92, 'C'), (846.393, 176.01, 'C'),
    (846.394, 176.01, 'C'), (846.394, 176.0, 'C'), (846.394, 175.82, 'C'), (846.394, 176.1, 'C'), (846.394, 176.56, 'C'),
    (987.538, 176.57, 'B'), (987.539, 176.57, 'B'),
]
# Halts: start and end (seconds after the open), trigger price, reference price.
HALTS = [(5.911, 212.980, 178.47, 170.19), (451.990, 645.140, 167.27, 176.27),
         (645.144, 842.539, 167.26, 175.52), (846.389, 987.529, 176.01, 167.44)]
CLOSING_AUCTION = 974.97  # 17:05:12.42
DAY_END = 988.0
CLOCK0 = 16 * 3600 + 48 * 60 + 57.451


def text(x: float, y: float, s: str, size: int = 20, weight: str = "normal",
         fill: str = DARK, anchor: str = "middle", style: str = "normal") -> str:
    return (f'<text x="{x:.1f}" y="{y:.1f}" {FONT} font-size="{size}" font-weight="{weight}" '
            f'font-style="{style}" fill="{fill}" text-anchor="{anchor}">{s}</text>')


def line(x1: float, y1: float, x2: float, y2: float, colour: str, width: float = 2, dash: str = "") -> str:
    d = f' stroke-dasharray="{dash}"' if dash else ""
    return (f'<line x1="{x1:.1f}" y1="{y1:.1f}" x2="{x2:.1f}" y2="{y2:.1f}" stroke="{colour}" '
            f'stroke-width="{width}"{d}/>')


def svg(w: int, h: int, body: list[str]) -> str:
    return "\n".join([f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}">',
                      f'<rect width="{w}" height="{h}" fill="white"/>', *body, "</svg>"])


def clock(s: float) -> str:
    t = int(CLOCK0 + s)
    return f"{t // 3600:02d}:{t % 3600 // 60:02d}:{t % 60:02d}"


def day() -> tuple[str, int, int]:
    w, h = 1200, 760
    x0, x1, y0, y1 = 110, 1150, 150, 600
    lo, hi = 162.0, 181.0

    def px(s: float) -> float:
        return x0 + (x1 - x0) * s / DAY_END

    def py(p: float) -> float:
        return y1 - (y1 - y0) * (p - lo) / (hi - lo)

    body = [text(600, 44, "One simulated trading day of COP: four halts in sixteen minutes", 27, "bold"),
            text(600, 78, "Every trade of the day; shaded: halted (no continuous trading). Engine clock; the simulation runs 24× faster.",
                 18, fill=MUTED)]
    for n, (a, b, trig, ref) in enumerate(HALTS, 1):
        body.append(f'<rect x="{px(a):.1f}" y="{y0}" width="{px(b) - px(a):.1f}" height="{y1 - y0}" '
                    f'fill="{RED}" fill-opacity="0.10"/>')
        pct = (trig - ref) / ref * 100
        body.append(text((px(a) + px(b)) / 2, y0 - 34, f"Halt {n}", 18, "bold", RED))
        body.append(text((px(a) + px(b)) / 2, y0 - 12, f"{trig:.2f} vs {ref:.2f} ({pct:+.1f} %)", 15, fill=RED))
    body.append(f'<rect x="{px(CLOSING_AUCTION):.1f}" y="{y0}" width="{px(DAY_END) - px(CLOSING_AUCTION):.1f}" '
                f'height="{y1 - y0}" fill="{BLUE}" fill-opacity="0.15"/>')
    # Axes and grid.
    for p in range(164, 182, 2):
        body.append(line(x0, py(p), x1, py(p), GREY, 1))
        body.append(text(x0 - 12, py(p) + 6, f"{p}", 16, fill=MUTED, anchor="end"))
    body.append(line(x0, y1, x1, y1, DARK, 2))
    body.append(line(x0, y0, x0, y1, DARK, 2))
    for s in range(0, 1000, 120):
        body.append(line(px(s), y1, px(s), y1 + 8, DARK, 2))
        body.append(text(px(s), y1 + 30, clock(s), 15, fill=MUTED))
    body.append(text(30, (y0 + y1) / 2, "Price", 17, fill=MUTED, anchor="middle"))
    # The price path: continuous trades joined, but never across a halt.
    halted = [(a, b) for a, b, *_ in HALTS]
    path: list[str] = []
    prev = None
    for s, p, kind in TRADES:
        gap = prev is not None and any(prev[0] < b <= s for _, b in halted)
        cmd = "M" if prev is None or gap else "L"
        path.append(f"{cmd}{px(s):.1f},{py(p):.1f}")
        prev = (s, p)
    body.append(f'<path d="{" ".join(path)}" fill="none" stroke="{DARK}" stroke-width="2"/>')
    colours = {"O": GREEN, "R": BLUE, "B": BLUE}
    seen = set()
    for s, p, kind in TRADES:
        if kind in colours and (s, p) not in seen:
            seen.add((s, p))
            body.append(f'<circle cx="{px(s):.1f}" cy="{py(p):.1f}" r="7" fill="{colours[kind]}" stroke="white" stroke-width="2"/>')
    # The second halt starts 4 ms after the reopening print at 165.24.
    body.append(text(px(645) + 12, py(165.24) + 30, "reopen at 165.24, halted again 4 ms later", 16, "bold", BLUE, "start"))
    body.append(text(px(CLOSING_AUCTION) - 6, y1 - 12, "close", 15, "bold", BLUE, "end"))
    ly = h - 70
    for i, (colour, label) in enumerate([(GREEN, "opening auction"), (BLUE, "reopening / closing auction"),
                                         (DARK, "continuous trade")]):
        x = 220 + i * 290
        if colour == DARK:
            body.append(line(x - 14, ly - 6, x + 14, ly - 6, DARK, 3))
        else:
            body.append(f'<circle cx="{x}" cy="{ly - 6}" r="7" fill="{colour}"/>')
        body.append(text(x + 24, ly, label, 17, anchor="start"))
    return svg(w, h, body), w, h


STEPS = [
    ("16:59:42.591", "Reopening auction", BLUE,
     ["995 shares cross at 165.24: every price from 165.24 to 167.26 trades 995,",
      "the surplus ties too, so the lowest price wins. An auction print never halts."]),
    ("", "The print 165.24 releases two sell stops", ORANGE,
     ["S1: sell 342, stop 166.91, limit 162.79.   S2: sell 323, stop 166.73, limit 171.85.",
      "Queue: S1, S2.   Trailing buy stop T (65, trail 1.78) ratchets down to 167.02."]),
    ("", "S1 sells 342 at 167.26", ORANGE,
     ["to the auction buyer's left-over bid. The print 167.26 reaches T's 167.02:",
      "T becomes a market buy and joins the queue behind S2.   Queue: S2, T."]),
    ("", "S2 rests as the only offer", ORANGE,
     ["Its limit 171.85 is far above the best bid (167.26), so it trades nothing.",
      "The auction took every other seller: the ask side now holds only S2."]),
    ("", "T buys 65 at 171.85", RED,
     ["A market order meets a one-sided book: 4 % above the auction price,",
      "4 milliseconds after it, against a stop that was meant to sell on the way down."]),
    ("16:59:42.595", "The breaker halts COP again", RED,
     ["Checked once matching is done: 167.26 is 4.7 % below the reference 175.52",
      "(the average of the last five minutes' prints), beyond the 4 % of level L1."]),
]


def cascade() -> tuple[str, int, int]:
    w = 1200
    body = [f'<defs><marker id="a-dark" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="5" markerHeight="5" '
            f'orient="auto-start-reverse"><path d="M0,0 L10,5 L0,10 z" fill="{DARK}"/></marker></defs>',
            text(600, 44, "The reopening of 16:59:42: four milliseconds, one auction print, three stops", 26, "bold"),
            text(600, 78, "Triggered stops run first in, first out (each one's own triggers queue behind it)", 19, fill=MUTED)]
    y, bh, gap = 110, 112, 26
    for i, (stamp, head, colour, lines) in enumerate(STEPS):
        body.append(f'<rect x="200" y="{y}" width="960" height="{bh}" rx="10" fill="{colour}" fill-opacity="0.08" '
                    f'stroke="{colour}" stroke-width="2.5"/>')
        body.append(f'<circle cx="160" cy="{y + bh / 2}" r="20" fill="{colour}"/>')
        body.append(text(160, y + bh / 2 + 7, str(i + 1), 20, "bold", "white"))
        if stamp:
            body.append(text(100, y + bh / 2 + 6, stamp, 15, "bold", MUTED, "end"))
        body.append(text(222, y + 34, head, 21, "bold", colour, "start"))
        for k, s in enumerate(lines):
            body.append(text(222, y + 66 + 26 * k, s, 17, anchor="start"))
        if i < len(STEPS) - 1:
            body.append(f'<line x1="160" y1="{y + bh / 2 + 22}" x2="160" y2="{y + bh + gap + bh / 2 - 26}" '
                        f'stroke="{DARK}" stroke-width="3" marker-end="url(#a-dark)"/>')
        y += bh + gap
    y += 10
    body.append(f'<rect x="200" y="{y}" width="960" height="112" rx="10" fill="{LIGHT}" stroke="{GREY}" stroke-width="2"/>')
    body.append(text(222, y + 34, "Had T run as soon as it triggered, before S2", 21, "bold", MUTED, "start"))
    body.append(text(222, y + 66, "T would have found no offer at all and been cancelled; S2 would rest with all 323 shares,",
                     17, anchor="start"))
    body.append(text(222, y + 92, "and the last price would be 167.26, not 171.85. The same orders, a different market.",
                     17, anchor="start"))
    h = int(y + 140)
    return svg(w, h, body), w, h


def render(chrome: str, name: str, built: tuple[str, int, int], tmp: Path) -> None:
    content, w, h = built
    src = tmp / f"{name}.svg"
    src.write_text(content, encoding="utf-8")
    out = ASSETS / f"{name}.png"
    subprocess.run([chrome, "--headless=new", "--disable-gpu", "--hide-scrollbars",
                    "--force-device-scale-factor=2", f"--window-size={w},{h}",
                    f"--screenshot={out}", src.as_uri()],
                   check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    print(f"Wrote {out}")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--chrome", default=DEFAULT_CHROME, help="Chrome/Chromium executable")
    args = ap.parse_args()
    with tempfile.TemporaryDirectory() as tmp:
        render(args.chrome, "avalanche-cop-day", day(), Path(tmp))
        render(args.chrome, "avalanche-reopen-cascade", cascade(), Path(tmp))


if __name__ == "__main__":
    main()
