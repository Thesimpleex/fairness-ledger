"""Render the terminal pictures of the README from real program output.

python scripts/make_screenshots.py

Runs the installed ``fairness-ledger`` command, converts its coloured output to HTML and
captures it as PNG in a light and a dark window at twice the display resolution. Needs the
``docs`` extra (``playwright``) and Google Chrome.
"""

from __future__ import annotations

import html
import io
import os
import re
import shlex
import subprocess
import sys
from pathlib import Path

from playwright.sync_api import sync_playwright
from rich.console import Console
from rich.terminal_theme import TerminalTheme
from rich.text import Text

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "docs" / "screenshots"
SHOTS = {"football": "fairness-ledger football twitter"}
COLUMNS = 88

Theme = dict[str, str]
THEMES: dict[str, Theme] = {
    "light": {
        "window": "#FFFFFF", "bar": "#F5F5F5", "ink": "#111111", "dot": "#D0D0D0",
        "red": "#C8102E", "grey": "#BDBDBD", "ring": "rgba(0,0,0,0.14)",
    },
    "dark": {
        "window": "#0F0F0F", "bar": "#1A1A1A", "ink": "#F5F5F5", "dot": "#3A3A3A",
        "red": "#FF4D5E", "grey": "#555555", "ring": "rgba(255,255,255,0.16)",
    },
}  # fmt: skip

PAGE = """<!doctype html><html><head><meta charset="utf-8"><style>
html, body {{ margin: 0; background: transparent; }}
#stage {{ display: inline-block; padding: 2px; }}
.window {{ border-radius: 10px; overflow: hidden; background: {window};
  box-shadow: 0 0 0 1px {ring}; }}
.bar {{ height: 34px; display: flex; align-items: center; padding: 0 14px; background: {bar}; }}
.dot {{ width: 11px; height: 11px; border-radius: 50%; margin-right: 8px; background: {dot}; }}
pre {{ margin: 0; padding: 18px 26px 22px; color: {ink}; white-space: pre;
  font: 14px/1.24 Menlo, ui-monospace, monospace; }}
.prompt {{ color: {red}; }}
.cmd {{ font-weight: 600; }}
.cross {{ position: relative; color: {grey}; }}
.cross i {{ position: absolute; left: 0; font-style: normal; color: {red}; }}
</style></head><body><div id="stage"><div class="window">
<div class="bar"><span class="dot"></span><span class="dot"></span><span class="dot"></span></div>
<pre><span class="prompt">$</span> <span class="cmd">{command}</span>

{body}</pre></div></div></body></html>
"""


def _rgb(colour: str) -> tuple[int, int, int]:
    return int(colour[1:3], 16), int(colour[3:5], 16), int(colour[5:7], 16)


def capture(command: str) -> str:
    """Output of the command with colours, as in a terminal of :data:`COLUMNS` columns."""
    argv = shlex.split(command)
    argv[0] = str(Path(sys.executable).with_name(argv[0]))
    env = {**os.environ, "FORCE_COLOR": "1", "TERM": "xterm-256color", "COLUMNS": str(COLUMNS)}
    env.pop("NO_COLOR", None)
    done = subprocess.run(argv, env=env, capture_output=True, text=True, check=True)
    return done.stdout


def page(command: str, output: str, theme: Theme) -> str:
    """HTML page that shows the command and its output in a window."""
    normal = [theme["ink"], theme["red"], *[theme["ink"]] * 6]
    bright = [theme["grey"], theme["red"], *[theme["ink"]] * 6]
    ansi = TerminalTheme(
        _rgb(theme["window"]),
        _rgb(theme["ink"]),
        [_rgb(c) for c in normal],
        [_rgb(c) for c in bright],
    )
    console = Console(
        record=True,
        width=COLUMNS,
        file=io.StringIO(),
        force_terminal=True,
        color_system="truecolor",
    )
    console.print(Text.from_ansi(output.rstrip("\n")), end="")
    body = console.export_html(theme=ansi, inline_styles=True, code_format="{code}")
    # a browser paints the background of a cell higher than the block characters next to it
    body = re.sub(
        r'<span style="[^"]*background-color[^"]*">│</span>',
        '<span class="cross">█<i>│</i></span>',
        body,
    )
    return PAGE.format(command=html.escape(command), body=body, **theme)


def main() -> int:
    OUT.mkdir(parents=True, exist_ok=True)
    with sync_playwright() as p:
        browser = p.chromium.launch(channel="chrome", headless=True)
        tab = browser.new_page(device_scale_factor=2, viewport={"width": 1200, "height": 900})
        for name, command in SHOTS.items():
            output = capture(command)
            for theme, colours in THEMES.items():
                tab.set_content(page(command, output, colours))
                path = OUT / f"{name}-{theme}.png"
                tab.locator("#stage").screenshot(path=str(path), omit_background=True)
                print(path.relative_to(ROOT))
        browser.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
