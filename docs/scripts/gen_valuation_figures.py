#!/usr/bin/env python3
"""Generate the B5-friendly pm-valuation workflow illustration.

Writes an SVG and a 2x PNG to docs/assets/valuation-guide/, plus an 80%
PNG tagged 300 DPI for the book. Uses the shared reference-figure renderer.

Usage: poetry run python docs/scripts/gen_valuation_figures.py [--chrome PATH]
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

ASSETS = Path(__file__).resolve().parent.parent / "assets" / "valuation-guide"


def valuation_workflow() -> tuple[str, int, int]:
    w, h = 900, 1040
    body = [
        f"<defs>{marker('blue', BLUE)}{marker('green', GREEN)}"
        f"{marker('orange', ORANGE)}</defs>",
    ]
    steps = [
        ("Interview", "12 pages"),
        ("Forecast", "customers, costs, cash"),
        ("Two-stage DCF", "+ comparables"),
        ("Fair value", "per share"),
        ("Price range", "and book-building"),
    ]
    for i, (title, detail) in enumerate(steps):
        y = 20 + i * 120
        body.extend(
            [
                box(130, y, 640, 80, BLUE, 0.08),
                text(450, y + 34, title, 27, "bold", BLUE),
                text(450, y + 65, detail, 23, fill=MUTED),
                arrow(450, y + 104, 450, y + 116, BLUE, "blue"),
            ]
        )

    body.extend(
        [
            f'<path d="M450,620 L540,675 L450,730 L360,675 Z" '
            f'fill="white" stroke="{DARK}" stroke-width="2.5"/>',
            text(450, 684, "Verdict", 26, "bold"),
            f'<path d="M360,675 H230 V790" fill="none" stroke="{GREEN}" '
            'stroke-width="3.5" marker-end="url(#a-green)"/>',
            f'<path d="M540,675 H670 V790" fill="none" stroke="{ORANGE}" '
            'stroke-width="3.5" marker-end="url(#a-orange)"/>',
            text(230, 650, "PROCEED", 24, "bold", GREEN),
            text(670, 650, "POSTPONE", 24, "bold", ORANGE),
            box(55, 800, 350, 80, GREEN, 0.08),
            text(230, 835, "pm-new-symbol", 25, "bold", GREEN),
            text(230, 865, "command", 23, fill=MUTED),
            box(495, 800, 350, 80, ORANGE, 0.08),
            text(670, 849, "Why not", 25, "bold", ORANGE),
            arrow(230, 886, 230, 914, GREEN, "green"),
            box(55, 920, 350, 80, GREEN, 0.08),
            text(230, 955, "Opening auction", 25, "bold", GREEN),
            text(230, 985, "on EduMatcher", 23, fill=MUTED),
        ]
    )
    return svg(w, h, body), w, h


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--chrome", default=DEFAULT_CHROME, help="Chrome/Chromium executable"
    )
    args = parser.parse_args()
    ASSETS.mkdir(parents=True, exist_ok=True)
    built = valuation_workflow()
    (ASSETS / "valuation-workflow.svg").write_text(built[0], encoding="utf-8")
    with tempfile.TemporaryDirectory() as tmp:
        render(args.chrome, "valuation-workflow", built, Path(tmp), ASSETS)


if __name__ == "__main__":
    main()
