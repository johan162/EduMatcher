#!/usr/bin/env python3
"""Generate the hand-drawn figures for the Reference Manual.

Writes to docs/assets/reference-manual/:
  processes-message-bus.png        every process on the engine's three ZeroMQ sockets (2x render)
  processes-message-bus-small.png  the same at 80% size, tagged 300 DPI: the one the chapter includes

Used in docs/books/reference-manual/part-1-command-line/010-processes-environment-and-ports.md
("Background — Why Separate Processes?"). It replaces a Mermaid diagram too wide for the PDF and
EPUB builds. Builds the SVG by hand, renders it to PNG with headless Google Chrome at device scale 2,
then writes the -small copy with Pillow.

Usage: poetry run python docs/scripts/gen_reference_figures.py [--chrome PATH]
"""

from __future__ import annotations

import argparse
import platform
import subprocess
import tempfile
from pathlib import Path

from PIL import Image

DEFAULT_CHROME = (
    "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"
    if platform.system() == "Darwin"
    else "/usr/bin/google-chrome"
)
ASSETS = Path(__file__).resolve().parent.parent / "assets" / "reference-manual"
SMALL_SCALE = 0.8
SMALL_DPI = 300

BLUE, ORANGE, GREEN, DARK, MUTED = "#2b6cb0", "#dd6b20", "#2f855a", "#1a202c", "#4a5568"
FONT = 'font-family="Helvetica, Arial, sans-serif"'

# Processes that send commands or requests to PULL :5555 and also subscribe to PUB :5556,
# by group: (name, what it is).
TRADER_GATEWAYS = [
    ("pm-alf-console", "ALF order entry console"),
    ("pm-alf-gwy", "ALF over TCP"),
    ("pm-balf-gwy", "binary ALF over TCP"),
    ("pm-api-gwy", "REST and WebSocket"),
]
AUTOMATION = [
    ("pm-scheduler", "session transitions"),
    ("pm-admin · pm-admin-cli", "admin commands"),
    ("pm-mm-bot", "market-maker quotes"),
    ("pm-ai-trader · pm-ai-swarm *", "AI bots"),
    ("pm-market-sim · pm-news", "simulated news"),
    ("pm-index", "index values"),
]
DISPLAYS = [
    ("pm-viewer", "order book viewer"),
    ("pm-board", "market board"),
    ("pm-ticker", "trade ticker"),
    ("pm-stats", "statistics recorder"),
    ("pm-md-gwy", "market-data gateway"),
]
# Processes that only subscribe to PUB :5556.
READERS = [
    ("pm-orders", "order status"),
    ("pm-audit", "event log"),
    ("pm-clearing", "positions, P&amp;L"),
    ("pm-ralf-gwy", "post-trade feed"),
    ("pm-monitor", "health, metrics"),
]


def text(
    x: float,
    y: float,
    s: str,
    size: int = 20,
    weight: str = "normal",
    fill: str = DARK,
    anchor: str = "middle",
    style: str = "normal",
) -> str:
    return (
        f'<text x="{x:.1f}" y="{y:.1f}" {FONT} font-size="{size}" font-weight="{weight}" '
        f'font-style="{style}" fill="{fill}" text-anchor="{anchor}">{s}</text>'
    )


def marker(name: str, colour: str) -> str:
    return (
        f'<marker id="a-{name}" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="5" markerHeight="5" '
        f'orient="auto-start-reverse"><path d="M0,0 L10,5 L0,10 z" fill="{colour}"/></marker>'
    )


def arrow(
    x1: float,
    y1: float,
    x2: float,
    y2: float,
    colour: str,
    name: str,
    dashed: bool = False,
) -> str:
    dash = ' stroke-dasharray="10 7"' if dashed else ""
    return (
        f'<line x1="{x1:.1f}" y1="{y1:.1f}" x2="{x2:.1f}" y2="{y2:.1f}" stroke="{colour}" stroke-width="3.5" '
        f'marker-end="url(#a-{name})"{dash}/>'
    )


def box(
    x: float,
    y: float,
    w: float,
    h: float,
    colour: str,
    fill_opacity: float = 0.08,
    dashed: bool = False,
) -> str:
    dash = ' stroke-dasharray="10 7"' if dashed else ""
    return (
        f'<rect x="{x:.1f}" y="{y:.1f}" width="{w:.1f}" height="{h:.1f}" rx="10" fill="{colour}" '
        f'fill-opacity="{fill_opacity}" stroke="{colour}" stroke-width="2.5"{dash}/>'
    )


def svg(w: int, h: int, body: list[str]) -> str:
    return "\n".join(
        [
            f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}">',
            f'<rect width="{w}" height="{h}" fill="white"/>',
            *body,
            "</svg>",
        ]
    )


def process_list(
    x: float, y: float, w: float, title: str, rows: list[tuple[str, str]], h: float
) -> list[str]:
    """A group box: a title, then each process name with what it is underneath."""
    out = [
        box(x, y, w, h, BLUE, 0.06),
        text(x + w / 2, y + 34, title, 21, "bold", BLUE),
    ]
    for i, (name, what) in enumerate(rows):
        ry = y + 76 + i * 48
        out.append(text(x + 22, ry, name, 18, "bold", anchor="start"))
        out.append(text(x + 22, ry + 21, what, 16, fill=MUTED, anchor="start"))
    return out


def message_bus() -> tuple[str, int, int]:
    w, h = 1200, 1270
    body = [
        f"<defs>{marker('blue', BLUE)}{marker('green', GREEN)}{marker('orange', ORANGE)}</defs>",
        text(600, 44, "The ZeroMQ message bus", 28, "bold"),
        text(
            600,
            78,
            "One engine owns three sockets; every other process connects to them",
            20,
            fill=MUTED,
        ),
    ]

    # Producers that also subscribe.
    top_y, top_h = 110, 460
    body.append(box(30, top_y, 1140, top_h, MUTED, 0.03))
    body.append(text(600, top_y + 34, "Send commands and read events", 22, "bold"))
    body.append(
        text(600, top_y + 62, "PUSH → :5555  ·  SUB ← :5556", 18, "bold", MUTED)
    )
    col_y, col_h, col_w = top_y + 84, 362, 360
    for k, (title, rows) in enumerate(
        [
            ("Trader gateways", TRADER_GATEWAYS),
            ("Automation and bots", AUTOMATION),
            ("Displays and data gateways", DISPLAYS),
        ]
    ):
        body += process_list(45 + k * (col_w + 15), col_y, col_w, title, rows, col_h)

    # Commands down to PULL, events back up from PUB :5556.
    eng_y, eng_h = 670, 150
    body.append(arrow(300, top_y + top_h + 6, 300, eng_y - 6, BLUE, "blue"))
    body.append(text(316, 610, "commands, requests", 18, "bold", BLUE, "start"))
    body.append(text(316, 634, "PUSH → :5555", 17, fill=MUTED, anchor="start"))
    body.append(arrow(600, eng_y - 6, 600, top_y + top_h + 6, GREEN, "green"))
    body.append(text(616, 610, "all market events", 18, "bold", GREEN, "start"))
    body.append(text(616, 634, "SUB ← :5556", 17, fill=MUTED, anchor="start"))

    # The engine and its three sockets.
    body.append(
        f'<rect x="150" y="{eng_y}" width="900" height="{eng_h}" rx="12" fill="{DARK}"/>'
    )
    body.append(text(600, eng_y + 40, "pm-engine", 26, "bold", "white"))
    body.append(
        text(
            600,
            eng_y + 68,
            "the only process that writes to the order book",
            17,
            fill="#e2e8f0",
        )
    )
    for cx, label, note in [
        (300, "PULL :5555", "commands in"),
        (600, "PUB :5556", "all events"),
        (900, "PUB :5557", "drop copy"),
    ]:
        body.append(
            f'<rect x="{cx - 120}" y="{eng_y + 84}" width="240" height="52" rx="26" fill="white" '
            f'fill-opacity="0.15"/>'
        )
        body.append(text(cx, eng_y + 107, label, 19, "bold", "white"))
        body.append(text(cx, eng_y + 128, note, 15, fill="#e2e8f0"))

    # Subscribers only, from PUB :5556.
    low_y, low_h = 920, 230
    body.append(arrow(600, eng_y + eng_h + 6, 600, low_y - 6, GREEN, "green"))
    body.append(text(584, 876, "SUB ← :5556", 17, fill=MUTED, anchor="end"))
    body.append(box(30, low_y, 600, low_h, GREEN, 0.05))
    body.append(text(330, low_y + 34, "Read events only", 21, "bold", GREEN))
    for i, (name, what) in enumerate(READERS):
        col, row = i % 3, i // 3
        bx = 45 + col * 195 + (97 if row else 0)
        by = low_y + 56 + row * 84
        body.append(box(bx, by, 180, 70, GREEN, 0.10))
        body.append(text(bx + 90, by + 30, name, 18, "bold", GREEN))
        body.append(text(bx + 90, by + 54, what, 15, fill=MUTED))

    # Drop copy, from PUB :5557.
    body.append(
        arrow(900, eng_y + eng_h + 6, 900, low_y - 6, ORANGE, "orange", dashed=True)
    )
    body.append(text(916, 876, "SUB ← :5557", 17, fill=MUTED, anchor="start"))
    body.append(box(660, low_y, 510, low_h, ORANGE, 0.05, dashed=True))
    body.append(
        text(915, low_y + 34, "Drop copy: each gateway's fills", 21, "bold", ORANGE)
    )
    for i, (name, what) in enumerate(
        [
            ("pm-alf-console · pm-alf-gwy", "the fills of their own sessions"),
            ("pm-dc-gwy → TCP :5590", "risk / compliance systems without ZeroMQ"),
            ("External risk / compliance", "subscribing with ZeroMQ directly"),
        ]
    ):
        ry = low_y + 76 + i * 50
        body.append(text(682, ry, name, 18, "bold", anchor="start"))
        body.append(text(682, ry + 21, what, 16, fill=MUTED, anchor="start"))

    body.append(
        text(
            600,
            h - 70,
            "* AI traders enter orders through pm-alf-gwy (ALF over TCP); "
            "they push only reference and snapshot requests directly.",
            16,
            fill=MUTED,
            style="italic",
        )
    )
    body.append(
        text(
            600,
            h - 34,
            "No process shares memory with another: every arrow is a ZeroMQ socket.",
            19,
            fill=DARK,
        )
    )
    return svg(w, h, body), w, h


def render(
    chrome: str,
    name: str,
    built: tuple[str, int, int],
    tmp: Path,
    assets: Path = ASSETS,
) -> None:
    content, w, h = built
    src = tmp / f"{name}.svg"
    src.write_text(content, encoding="utf-8")
    out = assets / f"{name}.png"
    subprocess.run(
        [
            chrome,
            "--headless=new",
            "--disable-gpu",
            "--no-sandbox",
            "--hide-scrollbars",
            f"--user-data-dir={tmp / 'chrome-profile'}",
            "--force-device-scale-factor=2",
            f"--window-size={w},{h}",
            f"--screenshot={out}",
            src.as_uri(),
        ],
        check=True,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    print(f"Wrote {out}")
    small = assets / f"{name}-small.png"
    with Image.open(out) as im:
        size = (round(im.width * SMALL_SCALE), round(im.height * SMALL_SCALE))
        im.convert("RGB").resize(size, Image.Resampling.LANCZOS).save(
            small, dpi=(SMALL_DPI, SMALL_DPI)
        )
    print(f"Wrote {small}")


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
        for name, fn in [("processes-message-bus", message_bus)]:
            render(args.chrome, name, fn(), Path(tmp))


if __name__ == "__main__":
    main()
