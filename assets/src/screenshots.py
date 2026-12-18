"""Screenshots for the README (assets/screenshots/*.png).

Two kinds:
  superset   the dashboard, from a running Superset (docker compose --profile dashboard up -d,
             then uv run python -m solarskies.dashboard). Logs in with SUPERSET_ADMIN_PASSWORD from .env.
  terminal   real command output, kept in assets/src/terminal/*.txt, drawn as a terminal window.

Playwright is not a project dependency: it is only taken for the command.

    uv run --with playwright python assets/src/screenshots.py superset
    uv run --with playwright python assets/src/screenshots.py terminal
    uv run --with playwright python assets/src/screenshots.py probe       # full-page dashboard, to pick crops

Browser: Playwright's (`playwright install chromium`), or any Chrome with CHROME_PATH=/path/to/chrome.
"""

from __future__ import annotations

import html
import os
import sys
from pathlib import Path

from dotenv import load_dotenv
from playwright.sync_api import Page, sync_playwright

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "assets" / "screenshots"
TERMINAL = Path(__file__).resolve().parent / "terminal"
URL = os.environ.get("SUPERSET_URL", "http://127.0.0.1:8088").rstrip("/")
DASHBOARD = "SolarSkies: PV production"
VIEWPORT = {"width": 1440, "height": 900}

# name -> title of the chart card to capture; "dashboard" is the top of the page
SUPERSET_SHOTS = {
    "dashboard": None,
    "performance-ratio": "Q8 Performance ratio",
    "reliability": "Q7 Data reliability",
    "energy-timeline": "Energy per day, history and live",
}
DASHBOARD_TOP = 900          # CSS px: the title and the first two rows of charts

# name -> (window title, command shown on the prompt line); WIDE ones get a wider window
TERMINAL_SHOTS = {
    "pipeline": ("pipeline", "uv run python -m solarskies.pipeline"),
    "lineage": ("governance", "duckdb: governance/lineage + governance/quality"),
    "health": ("health check", "uv run python -m solarskies.health; echo exit=$?"),
    "demos": ("delta lake demos", "uv run python -m solarskies.demos"),
}
WIDE = {"demos": 1240}

TERMINAL_CSS = """
body { margin: 0; background: #ffffff; padding: 24px; font-family: 'JetBrains Mono', 'DejaVu Sans Mono', monospace; }
.win { background: #0f172a; border-radius: 10px; box-shadow: 0 8px 28px rgba(15,23,42,.25); overflow: hidden; }
.bar { background: #1e293b; padding: 10px 14px; display: flex; align-items: center; gap: 8px; }
.dot { width: 12px; height: 12px; border-radius: 50%; display: inline-block; }
.title { color: #94a3b8; font-size: 13px; margin-left: 10px; }
pre { margin: 0; padding: 16px 20px 20px; color: #e2e8f0; font-size: 14px; line-height: 1.5;
      white-space: pre-wrap; overflow-wrap: anywhere; }
.prompt { color: #4ade80; } .cmd { color: #f8fafc; font-weight: 600; }
.alert { color: #f87171; } .ok { color: #4ade80; } .dim { color: #64748b; } .head { color: #fbbf24; }
"""


def colour(line: str) -> str:
    s = html.escape(line)
    stripped = line.strip()
    if stripped.startswith("ALERT") or "rejected" in line or "DeltaError" in line:
        return f'<span class="alert">{s}</span>'
    if stripped.startswith("ok "):
        return f'<span class="ok">{s}</span>'
    if stripped.startswith("…"):
        return f'<span class="dim">{s}</span>'
    if line and not line.startswith(" "):
        return f'<span class="head">{s}</span>'
    return s


def terminal_html(title: str, command: str, text: str) -> str:
    body = "\n".join(colour(x) for x in text.rstrip("\n").split("\n"))
    dots = "".join(f'<span class="dot" style="background:{c}"></span>' for c in ("#f87171", "#fbbf24", "#4ade80"))
    return (f"<html><head><style>{TERMINAL_CSS}</style></head><body><div class='win'>"
            f"<div class='bar'>{dots}<span class='title'>{html.escape(title)}</span></div>"
            f"<pre><span class='prompt'>$ </span><span class='cmd'>{html.escape(command)}</span>\n{body}</pre>"
            f"</div></body></html>")


def shoot_terminal(page: Page) -> None:
    for name, (title, command) in TERMINAL_SHOTS.items():
        page.set_viewport_size({"width": WIDE.get(name, 1000), "height": 400})
        page.set_content(terminal_html(title, command, (TERMINAL / f"{name}.txt").read_text()))
        page.locator(".win").screenshot(path=OUT / f"{name}.png")
        print(f"  assets/screenshots/{name}.png")


def login(page: Page) -> None:
    page.goto(f"{URL}/login/")
    page.fill("#username", "admin")
    page.fill("#password", os.environ["SUPERSET_ADMIN_PASSWORD"])
    page.press("#password", "Enter")
    page.wait_for_url(lambda u: "/login" not in u, timeout=30_000)


def open_dashboard(page: Page, standalone: int = 1) -> None:
    found = page.request.get(f"{URL}/api/v1/dashboard/",
                             params={"q": f"(filters:!((col:dashboard_title,opr:eq,value:'{DASHBOARD}')))"}).json()
    dash_id = found["result"][0]["id"]
    page.goto(f"{URL}/superset/dashboard/{dash_id}/?standalone={standalone}")   # 2: no title bar
    page.wait_for_selector(".chart-container", timeout=60_000)
    page.wait_for_load_state("networkidle")
    page.wait_for_timeout(3000)                      # charts finish drawing


def shoot_superset(page: Page, probe: bool) -> None:
    login(page)
    open_dashboard(page)
    if probe:
        page.screenshot(path=OUT / "_probe.png", full_page=True)
        print("  assets/screenshots/_probe.png")
        return
    for name, title in SUPERSET_SHOTS.items():
        if title is None:
            page.screenshot(path=OUT / f"{name}.png", clip={"x": 0, "y": 0, "width": VIEWPORT["width"],
                                                            "height": DASHBOARD_TOP})
        else:
            if "standalone=2" not in page.url:      # the sticky title bar would cover the cards
                open_dashboard(page, standalone=2)
            card = page.locator(".dashboard-component-chart-holder", has_text=title).first
            card.scroll_into_view_if_needed()
            page.wait_for_timeout(800)
            card.screenshot(path=OUT / f"{name}.png")
        print(f"  assets/screenshots/{name}.png")


def main() -> None:
    which = sys.argv[1] if len(sys.argv) > 1 else "terminal"
    load_dotenv(ROOT / ".env")
    OUT.mkdir(parents=True, exist_ok=True)
    with sync_playwright() as p:
        browser = p.chromium.launch(executable_path=os.environ.get("CHROME_PATH") or None)
        page = browser.new_page(viewport=VIEWPORT, device_scale_factor=2)
        if which == "terminal":
            shoot_terminal(page)
        else:
            shoot_superset(page, probe=which == "probe")
        browser.close()


if __name__ == "__main__":
    main()
