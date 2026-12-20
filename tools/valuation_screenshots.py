#!/usr/bin/env python3
"""Capture real pm-valuation screens for the IPO Valuation Guide.

Runs the bundled Tornfalk case in an isolated tmux server. The terminal's
actual coloured panes are rendered in headless Chrome and saved at 300 DPI.
No scenario or report is written to the working directory.

Usage: poetry run python tools/valuation_screenshots.py [--chrome PATH]
Requires tmux and Chrome/Chromium.
"""

from __future__ import annotations

import argparse
import io
import re
import shutil
import subprocess
import tempfile
import time
from pathlib import Path

from PIL import Image
from rich.console import Console
from rich.style import Style
from rich.terminal_theme import MONOKAI
from rich.text import Span, Text

REPO = Path(__file__).resolve().parents[1]
ASSETS = REPO / "docs" / "assets" / "valuation-guide"
COLS, ROWS = 130, 32
WIDTH, LINE_HEIGHT = 1536, 24
ANSI = re.compile(r"\x1b\[[0-9;:]*m")


def terminal_text(pane: str) -> Text:
    text = Text.from_ansi(pane)
    spans = []
    for span in text.spans:
        style = span.style
        if isinstance(style, Style) and style.reverse:
            foreground = (
                style.color.get_truecolor(MONOKAI)
                if style.color
                else MONOKAI.foreground_color
            )
            background = (
                style.bgcolor.get_truecolor(MONOKAI, foreground=False)
                if style.bgcolor
                else MONOKAI.background_color
            )
            style += Style(color=background.hex, bgcolor=foreground.hex, reverse=False)
        spans.append(Span(span.start, span.end, style))
    text.spans = spans
    return text


class Capture:
    def __init__(self, root: Path, chrome: str) -> None:
        self.root = root
        self.socket = root / "tmux.sock"
        self.chrome = chrome

    def tmux(self, *args: str) -> str:
        result = subprocess.run(
            ["tmux", "-S", str(self.socket), *args],
            check=True,
            capture_output=True,
            text=True,
        )
        return result.stdout

    def start(self, name: str, rows: int, *command: str) -> None:
        self.tmux(
            "new-session",
            "-d",
            "-s",
            name,
            "-x",
            str(COLS),
            "-y",
            str(rows),
            "-c",
            str(self.root),
            *command,
        )

    def keys(self, name: str, *keys: str) -> None:
        self.tmux("send-keys", "-t", f"{name}:0.0", *keys)

    def literal(self, name: str, text: str) -> None:
        self.tmux("send-keys", "-t", f"{name}:0.0", "-l", text)

    def pane(self, name: str) -> str:
        return self.tmux("capture-pane", "-p", "-e", "-N", "-t", f"{name}:0.0")

    def wait(
        self, name: str, text: str, timeout: float = 30, occurrences: int = 1
    ) -> None:
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            if ANSI.sub("", self.pane(name)).count(text) >= occurrences:
                return
            time.sleep(0.1)
        raise RuntimeError(f"Timed out waiting for {text!r} in {name}")

    def screenshot(self, name: str, filename: str, rows: int = ROWS) -> None:
        console = Console(
            file=io.StringIO(),
            record=True,
            width=COLS,
            force_terminal=True,
            color_system="truecolor",
        )
        console.print(terminal_text(self.pane(name)), end="", soft_wrap=True)
        html = console.export_html(
            theme=MONOKAI,
            inline_styles=True,
            code_format="""<!DOCTYPE html><html><head><meta charset="utf-8">
<style>
html, body {{ margin: 0; background: {background}; color: {foreground}; }}
pre {{ margin: 0; padding: 16px; font: 19px/{line_height}px "DejaVu Sans Mono", monospace;
       white-space: pre; }}
{stylesheet}
</style></head><body><pre>{code}</pre></body></html>""".replace(
                "{line_height}", str(LINE_HEIGHT)
            ),
        )
        source = self.root / f"{filename}.html"
        source.write_text(html, encoding="utf-8")
        target = ASSETS / f"{filename}.png"
        subprocess.run(
            [
                self.chrome,
                "--headless=new",
                "--disable-gpu",
                "--no-sandbox",
                "--hide-scrollbars",
                "--force-device-scale-factor=1.25",
                f"--user-data-dir={self.root / 'chrome-profile'}",
                f"--window-size={WIDTH},{rows * LINE_HEIGHT + 32}",
                f"--screenshot={target}",
                source.as_uri(),
            ],
            check=True,
            capture_output=True,
        )
        with Image.open(target) as image:
            image.convert("RGB").save(target, dpi=(300, 300))
        print(f"Wrote {target}")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--chrome", default="google-chrome", help="Chrome/Chromium executable"
    )
    args = parser.parse_args()
    executable = shutil.which("pm-valuation")
    if executable is None:
        raise RuntimeError(
            "pm-valuation is not on PATH; run this script with poetry run"
        )
    ASSETS.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="valuation-screenshots-") as tmp:
        capture = Capture(Path(tmp), args.chrome)
        try:
            capture.start(
                "interview",
                ROWS,
                executable,
                "--case",
                "tornfalk",
                "--level",
                "intermediate",
                "--mode",
                "deterministic",
            )
            capture.wait("interview", "─ 1 Company")
            capture.keys("interview", "NPage")
            capture.wait("interview", "─ 2 Market")
            capture.keys("interview", "NPage")
            capture.wait("interview", "─ 3 Customers")
            capture.keys("interview", "Tab", "Tab", "Tab")
            capture.wait("interview", "Annual churn —")
            capture.screenshot("interview", "interview")

            capture.keys("interview", "F4")
            capture.wait("interview", "Live preview explained")
            capture.screenshot("interview", "live-preview-explained")
            capture.keys("interview", "Escape")
            capture.literal("interview", "lots")
            capture.keys("interview", "F5")
            capture.wait("interview", "Fix 1 problem")
            capture.screenshot("interview", "invalid-answer")
            capture.keys("interview", "C-d")
            capture.wait("interview", "117.45")
            capture.keys("interview", "PPage")
            capture.wait("interview", "─ 2 Market")
            capture.keys("interview", "NPage")
            capture.wait("interview", "─ 3 Customers")
            capture.keys("interview", "F9")
            capture.wait("interview", "Save the scenario to")
            capture.screenshot("interview", "save-scenario")
            capture.keys("interview", "Escape")

            capture.keys("interview", "F5")
            capture.wait("interview", "SECTIONS")
            capture.screenshot("interview", "report")
            capture.keys("interview", "b")
            capture.wait("interview", "─ 3 Customers")
            capture.keys("interview", "Tab", "Tab", "Tab")
            capture.literal("interview", "10")
            capture.wait("interview", "110.78")
            capture.keys("interview", "F5")
            capture.wait("interview", "SECTIONS")
            capture.keys("interview", "c")
            capture.wait("interview", "Compared with the previous run", occurrences=2)
            capture.screenshot("interview", "report-comparison")

            capture.start("cli", 12, "bash", "--noprofile", "--norc")
            capture.wait("cli", "bash-")
            capture.literal(
                "cli",
                "pm-valuation --no-tui --level expert; printf 'Exit status: %s\\n' $?",
            )
            capture.keys("cli", "Enter")
            capture.wait("cli", "Exit status: 2")
            capture.screenshot("cli", "usage-error", rows=12)
        finally:
            if capture.socket.exists():
                capture.tmux("kill-server")


if __name__ == "__main__":
    main()
