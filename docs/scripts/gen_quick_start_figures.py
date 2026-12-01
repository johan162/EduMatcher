#!/usr/bin/env python3
"""Generate the hand-drawn figures for the Quick Start guide.

Writes to docs/assets/quick-start/:
  system-one-picture.png        the programs around the engine, by what they do (2x render)
  system-one-picture-small.png  the same at 80% size, tagged 300 DPI: the one the chapter includes
  trading-day-phases.png        the session phases with the shipped weekday times (2x render)
  trading-day-phases-small.png  the same at 80% size, tagged 300 DPI
  library-overview.png          the books of the library, by what the reader wants to do (2x render)
  library-overview-small.png    the same at 80% size, tagged 300 DPI

Used in docs/books/quick-start/part-1-see-it-run/010-what-is-edumatcher.md ("The system in one
picture"), part-2-next-steps/010-run-a-trading-session.md ("A trading day has phases") and
part-2-next-steps/030-choose-your-book.md ("The library at a glance"). They
replace Mermaid diagrams too wide for the PDF and EPUB builds. Shares the drawing
and rendering helpers of gen_reference_figures.py.

Usage: poetry run python docs/scripts/gen_quick_start_figures.py [--chrome PATH]
"""

from __future__ import annotations

import argparse
import tempfile
from pathlib import Path

from gen_reference_figures import (
    BLUE,
    DARK,
    DEFAULT_CHROME,
    GREEN,
    MUTED,
    ORANGE,
    arrow,
    box,
    marker,
    render,
    svg,
    text,
)

ASSETS = Path(__file__).resolve().parent.parent / "assets" / "quick-start"

SENDERS = [
    ("pm-alf-console", "trader console"),
    ("pm-admin", "operator console"),
    ("pm-mm-bot · pm-ai-trader", "trading bots"),
    ("pm-alf-gwy · pm-balf-gwy", "external trading programs"),
]
RECORDERS = [
    ("pm-clearing", "positions and P&amp;L"),
    ("pm-stats", "prices and volumes"),
    ("pm-audit", "full event log"),
    ("pm-index", "market index"),
]
# Bottom row first in reading order below: the two that feed the browser applications.
SHARERS = [
    ("pm-ralf-gwy", "post-trade feed"),
    ("pm-dc-gwy", "drop copy"),
    ("pm-api-gwy", "REST and WebSocket"),
    ("pm-md-gwy", "market-data feed"),
]


def program(
    x: float, y: float, w: float, h: float, colour: str, name: str, what: str
) -> list[str]:
    return [
        box(x, y, w, h, colour, 0.10),
        text(x + w / 2, y + h / 2 - 4, name, 18, "bold", colour),
        text(x + w / 2, y + h / 2 + 22, what, 16, fill=MUTED),
    ]


def grid(x0: float, y0: float, rows: list[tuple[str, str]], colour: str) -> list[str]:
    """Four programs in two rows of two, inside a 540-wide panel."""
    out: list[str] = []
    for i, (name, what) in enumerate(rows):
        out += program(
            x0 + 15 + (i % 2) * 262,
            y0 + 60 + (i // 2) * 104,
            248,
            88,
            colour,
            name,
            what,
        )
    return out


def system_one_picture() -> tuple[str, int, int]:
    w, h = 1200, 1060
    body = [
        f"<defs>{marker('blue', BLUE)}{marker('green', GREEN)}{marker('orange', ORANGE)}</defs>",
        text(600, 44, "EduMatcher in one picture", 28, "bold"),
        text(
            600,
            78,
            "Many small programs; only the engine owns the order books",
            20,
            fill=MUTED,
        ),
    ]

    # Programs that send orders and commands.
    top_y = 110
    body.append(box(30, top_y, 1140, 180, BLUE, 0.04))
    body.append(text(600, top_y + 36, "Send orders and commands", 22, "bold", BLUE))
    for i, (name, what) in enumerate(SENDERS):
        bx = 45 + i * 280
        body += program(bx, top_y + 60, 270, 100, BLUE, name, what)

    # The engine.
    eng_y, eng_h = 380, 110
    for i in range(len(SENDERS)):
        sx = 45 + i * 280 + 135
        body.append(arrow(sx, top_y + 186, 390 + i * 140, eng_y - 6, BLUE, "blue"))
    body.append(
        f'<rect x="300" y="{eng_y}" width="600" height="{eng_h}" rx="12" fill="{DARK}"/>'
    )
    body.append(text(600, eng_y + 46, "pm-engine", 26, "bold", "white"))
    body.append(
        text(
            600,
            eng_y + 80,
            "matching engine · owns the order books",
            18,
            fill="#e2e8f0",
        )
    )

    # What the engine announces: recorded, and shared with the outside world.
    low_y, low_h = 590, 270
    body.append(arrow(400, eng_y + eng_h + 6, 295, low_y - 6, GREEN, "green"))
    body.append(text(330, 545, "orders, trades, prices", 17, fill=MUTED, anchor="end"))
    body.append(arrow(800, eng_y + eng_h + 6, 885, low_y - 6, ORANGE, "orange"))
    body.append(text(870, 545, "market data, fills", 17, fill=MUTED, anchor="start"))
    body.append(arrow(700, low_y - 6, 700, eng_y + eng_h + 6, BLUE, "blue"))
    body.append(
        text(690, 560, "browser orders,", 15, fill=BLUE, anchor="end", style="italic")
    )
    body.append(
        text(690, 578, "via pm-api-gwy", 15, fill=BLUE, anchor="end", style="italic")
    )

    body.append(box(30, low_y, 540, low_h, GREEN, 0.04))
    body.append(text(300, low_y + 36, "Record what happened", 22, "bold", GREEN))
    body += grid(30, low_y, RECORDERS, GREEN)
    body.append(box(630, low_y, 540, low_h, ORANGE, 0.04))
    body.append(
        text(900, low_y + 36, "Share it with the outside world", 22, "bold", ORANGE)
    )
    body += grid(630, low_y, SHARERS, ORANGE)

    # The browser applications, fed by pm-api-gwy and pm-md-gwy (the bottom row on the right).
    web_y = 930
    body.append(
        arrow(769, low_y + low_h - 10, 769, web_y - 6, ORANGE, "orange").replace(
            "/>", ' marker-start="url(#a-orange)"/>'
        )
    )
    body.append(arrow(1031, low_y + low_h - 10, 1031, web_y - 6, ORANGE, "orange"))
    body.append(box(630, web_y, 540, 100, ORANGE, 0.10))
    body.append(text(900, web_y + 40, "Browser applications", 20, "bold", ORANGE))
    body.append(
        text(
            900,
            web_y + 70,
            "trading screen · market display · order book viewer",
            16,
            fill=MUTED,
        )
    )

    # Logging, beside everything.
    body.append(box(30, web_y, 540, 100, MUTED, 0.06, dashed=True))
    body.append(text(300, web_y + 40, "pm-log-srv", 20, "bold"))
    body.append(text(300, web_y + 70, "collects every program's log", 16, fill=MUTED))
    return svg(w, h, body), w, h


# The weekday timetable shipped in s3-nominal-nomm (schedule.weekdays, Europe/Stockholm):
# (phase, width, colour, what happens, duration). Widths are for reading, not to scale.
PHASES = [
    ("CLOSED", 120, MUTED, ["orders", "rejected"], ""),
    ("PRE_OPEN", 195, BLUE, ["orders accepted,", "nothing trades"], "25 min"),
    ("OPENING_AUCTION", 215, ORANGE, ["orders collected", "for one price"], "5 min"),
    (
        "CONTINUOUS",
        280,
        GREEN,
        ["normal matching,", "one order at a time"],
        "6 h 30 min",
    ),
    ("CLOSING_AUCTION", 215, ORANGE, ["orders collected", "for one price"], "5 min"),
    ("CLOSED", 115, MUTED, ["DAY orders", "expire"], ""),
]
BOUNDARIES = ["09:00", "09:25", "09:30", "16:00", "16:05"]


def trading_day() -> tuple[str, int, int]:
    w, h = 1200, 520
    body = [
        f"<defs>{marker('orange', ORANGE)}</defs>",
        text(600, 44, "A trading day has phases", 28, "bold"),
        text(
            600,
            78,
            "Weekday timetable as shipped in s3-nominal-nomm (Europe/Stockholm time)",
            20,
            fill=MUTED,
        ),
    ]
    band_y, band_h, x = 200, 150, 30.0
    edges = [x]
    for name, width, colour, what, duration in PHASES:
        body.append(box(x + 3, band_y, width - 6, band_h, colour, 0.12))
        size = 18 if len(name) > 12 else 20
        body.append(text(x + width / 2, band_y + 36, name, size, "bold", colour))
        for k, line in enumerate(what):
            body.append(text(x + width / 2, band_y + 72 + k * 24, line, 17))
        if duration:
            body.append(
                text(
                    x + width / 2,
                    band_y + band_h - 14,
                    duration,
                    16,
                    fill=MUTED,
                    style="italic",
                )
            )
        x += width
        edges.append(x)

    # The time axis: one tick per phase change.
    axis_y = band_y + band_h + 40
    body.append(
        f'<line x1="30" y1="{axis_y}" x2="1170" y2="{axis_y}" stroke="{DARK}" stroke-width="2.5"/>'
    )
    for edge, label in zip(edges[1:-1], BOUNDARIES):
        body.append(
            f'<line x1="{edge:.1f}" y1="{axis_y - 12}" x2="{edge:.1f}" y2="{axis_y + 12}" '
            f'stroke="{DARK}" stroke-width="2.5"/>'
        )
        body.append(text(edge, axis_y + 40, label, 20, "bold"))

    # The two uncrosses: the auctions end by trading every matched order at one price.
    for edge, label in [
        (edges[3], "uncross: one opening price"),
        (edges[5], "uncross: one closing price"),
    ]:
        body.append(arrow(edge, 128, edge, band_y - 6, ORANGE, "orange"))
        body.append(text(edge, 116, label, 17, "bold", ORANGE))

    body.append(
        text(
            600,
            h - 22,
            "Phase widths are not to scale; pm-scheduler moves the exchange on at each time.",
            17,
            fill=MUTED,
            style="italic",
        )
    )
    return svg(w, h, body), w, h


PURPLE, TEAL, RED = "#6b46c1", "#2c7a7b", "#c53030"
# (what the reader wants, book, what it covers, its shape, colour), from each book.toml.
LIBRARY = [
    (
        "learn by doing, step by step",
        "Training Guide",
        ["every feature, through exercises", "with checkpoints"],
        "30 chapters · read in order",
        BLUE,
    ),
    (
        "trade, make markets, run bots",
        "Participant Guide",
        ["order types, auctions, combos,", "market making, P&amp;L, the screens"],
        "6 parts",
        GREEN,
    ),
    (
        "run an exchange for a class",
        "Operator's Guide",
        ["install, configure, run,", "supervise and recover"],
        "6 parts",
        ORANGE,
    ),
    (
        "connect my own program",
        "Protocols and Clients",
        ["write a program that trades on,", "or listens to, the exchange"],
        "5 parts",
        PURPLE,
    ),
    (
        "understand or change the code",
        "Architecture and Developer Guide",
        ["how EduMatcher is built,", "and how to change it"],
        "4 parts",
        TEAL,
    ),
    (
        "leave a market running on its own",
        "AI Traders and Market Simulation",
        ["AI traders, hidden values, news,", "for days or weeks"],
        "4 parts",
        RED,
    ),
]


def library() -> tuple[str, int, int]:
    w, h = 1200, 900
    body = [
        f"<defs>{marker('dark', DARK)}</defs>",
        text(600, 44, "The EduMatcher library", 28, "bold"),
        text(
            600,
            78,
            "Pick the book that matches what you want to do next",
            20,
            fill=MUTED,
        ),
    ]
    body.append(
        f'<rect x="420" y="108" width="360" height="56" rx="28" fill="{DARK}"/>'
    )
    body.append(text(600, 143, "You are here: Quick Start Guide", 20, "bold", "white"))
    body.append(arrow(600, 170, 600, 214, DARK, "dark"))
    body.append(text(600, 246, "I want to …", 22, "bold"))

    cw, ch = 360, 190
    for i, (want, title, about, shape, colour) in enumerate(LIBRARY):
        x, y = 30 + (i % 3) * (cw + 30), 272 + (i // 3) * (ch + 26)
        body.append(box(x, y, cw, ch, colour, 0.08))
        body.append(
            text(x + cw / 2, y + 34, f"… {want}", 17, "bold", colour, style="italic")
        )
        size = 22 if len(title) < 26 else 19
        body.append(text(x + cw / 2, y + 76, title, size, "bold"))
        for k, line in enumerate(about):
            body.append(text(x + cw / 2, y + 110 + k * 22, line, 16, fill=MUTED))
        body.append(text(x + cw / 2, y + ch - 16, shape, 15, colour))

    # The two books every reader dips into, whatever the path.
    by = 272 + 2 * (ch + 26) + 20
    body.append(box(30, by, 555, 110, MUTED, 0.06, dashed=True))
    body.append(text(307, by + 40, "Reference Manual", 22, "bold"))
    body.append(
        text(307, by + 70, "look up one command, option, configuration", 16, fill=MUTED)
    )
    body.append(text(307, by + 92, "field or term, from any guide", 16, fill=MUTED))
    body.append(box(615, by, 555, 110, MUTED, 0.06, dashed=True))
    body.append(text(892, by + 40, "How an Exchange Works", 22, "bold"))
    body.append(
        text(892, by + 70, "new to markets? Exchanges in general,", 16, fill=MUTED)
    )
    body.append(text(892, by + 92, "without any software", 16, fill=MUTED))

    body.append(
        text(
            600,
            h - 24,
            "Only the Training Guide is read from start to finish; "
            "open the others when you have a question they answer.",
            17,
            fill=MUTED,
            style="italic",
        )
    )
    return svg(w, h, body), w, h


def main() -> None:
    ap = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    ap.add_argument(
        "--chrome", default=DEFAULT_CHROME, help="Chrome/Chromium executable"
    )
    args = ap.parse_args()
    ASSETS.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as tmp:
        for name, fn in [
            ("system-one-picture", system_one_picture),
            ("trading-day-phases", trading_day),
            ("library-overview", library),
        ]:
            render(args.chrome, name, fn(), Path(tmp), ASSETS)


if __name__ == "__main__":
    main()
