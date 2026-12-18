"""Screenshots for the README (assets/screenshots/*.png), all 1920 x 1200 so the README grid lines up.

Two kinds:
  superset   the dashboard, from a running Superset (docker compose --profile dashboard up -d,
             then uv run python -m solarskies.dashboard). Logs in with SUPERSET_ADMIN_PASSWORD from .env.
  terminal   real command output, kept in assets/src/terminal/*.txt, drawn as a GNOME Terminal window
             with the author's profile: Solarized palette, background rgb(4,32,64) at 19 % transparency
             over the desktop wallpaper, Monospace 11. The wallpaper is read from GNOME (or
             SOLARSKIES_WALLPAPER) at render time and is not stored in the repository.

Playwright and Pillow are not project dependencies: they are only taken for the command.

    uv run --with playwright --with pillow python assets/src/screenshots.py superset
    uv run --with playwright --with pillow python assets/src/screenshots.py terminal

Browser: Playwright's (`playwright install chromium`), or any Chrome with CHROME_PATH=/path/to/chrome.
"""

from __future__ import annotations

import base64
import html
import io
import os
import subprocess
import sys
from pathlib import Path
from urllib.parse import unquote, urlparse

from dotenv import load_dotenv
from PIL import Image
from playwright.sync_api import Page, sync_playwright

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "assets" / "screenshots"
TERMINAL = Path(__file__).resolve().parent / "terminal"
URL = os.environ.get("SUPERSET_URL", "http://127.0.0.1:8088").rstrip("/")
DASHBOARD = "SolarSkies: PV production"
SIZE = (1920, 1200)                  # every screenshot, in pixels
SUPERSET_BG = (247, 247, 247)        # the dashboard's page colour, around a single chart

# name -> title of the chart card to capture; "dashboard" is the top of the page
SUPERSET_SHOTS = {
    "dashboard": None,
    "performance-ratio": "Q8 Performance ratio",
    "reliability": "Q7 Data reliability",
    "energy-timeline": "Energy per day, history and live",
}

# name -> the commands typed in that terminal, each with the file holding its real output
TERMINAL_SHOTS = {
    "pipeline": [("uv run python -m solarskies.pipeline", "pipeline.txt")],
    "lineage": [("uv run python scripts/show.py lineage", "lineage.txt"),
                ("uv run python scripts/show.py rejects", "rejects.txt")],
    "health": [('uv run python -m solarskies.health; echo "exit=$?"', "health.txt")],
    "demos": [("uv run python -m solarskies.demos", "demos.txt")],
}
USER_HOST, CWD = "ahmed-bensalah@LOQ", "~/I3/Projects/SolarSkies"

# GNOME Terminal profile (dconf /org/gnome/terminal/legacy/profiles:/...)
FG, BG, ALPHA = "rgb(239,239,255)", (4, 32, 64), 0.81
GREEN, BLUE = "rgb(133,153,0)", "rgb(38,139,210)"          # Solarized palette 2 and 4

ICON = {   # header-bar icons, white strokes on 16 x 16
    "tab": '<rect x="2.5" y="2.5" width="11" height="11" rx="2"/><path d="M8 5.5v5M5.5 8h5"/>',
    "search": '<circle cx="7" cy="7" r="4.2"/><path d="M10.2 10.2 13.5 13.5"/>',
    "menu": '<path d="M3 4.5h10M3 8h10M3 11.5h10"/>',
    "min": '<path d="M5 8h6"/>',
    "max": '<rect x="5" y="5" width="6" height="6" rx="0.8"/>',
    "close": '<path d="M5.2 5.2l5.6 5.6M10.8 5.2l-5.6 5.6"/>',
}

TERMINAL_CSS = """
html, body { margin: 0; background: transparent; }
.win { position: relative; width: 960px; height: 600px; border-radius: 12px; overflow: hidden;
       background: #222222; font-family: 'DejaVu Sans Mono', monospace; }
.bar { height: 46px; background: #222222; border-bottom: 1px solid #181818; position: relative; }
.title { position: absolute; inset: 0; display: flex; align-items: center; justify-content: center;
         color: #f5f5f5; font: 700 15px 'Ubuntu Sans', 'Ubuntu', sans-serif; }
.btn { position: absolute; top: 6px; width: 34px; height: 34px; border-radius: 6px; background: #373737;
       display: flex; align-items: center; justify-content: center; }
.ctl { position: absolute; top: 11px; width: 24px; height: 24px; border-radius: 50%; background: #373737;
       display: flex; align-items: center; justify-content: center; }
svg { fill: none; stroke: #f5f5f5; stroke-width: 1.4; stroke-linecap: round; stroke-linejoin: round; }
.body { position: absolute; top: 47px; left: 0; right: 0; bottom: 0; background-size: cover;
        background-position: center; }
.tint { position: absolute; inset: 0; }
pre { position: absolute; left: 4px; right: 16px; bottom: auto; top: 3px; margin: 0; color: FG;
      font-size: 14.67px; line-height: 17px; white-space: pre-wrap; overflow-wrap: anywhere; }
.u { color: GREEN; font-weight: 700; } .d { color: BLUE; font-weight: 700; }
.cursor { display: inline-block; width: 1.5px; height: 15px; background: FG; vertical-align: -3px; }
.scroll { position: absolute; right: 3px; top: 4px; bottom: 4px; width: 4px; border-radius: 2px;
          background: rgba(220,220,220,.85); }
""".replace("FG", FG).replace("GREEN", GREEN).replace("BLUE", BLUE)


def wallpaper_url() -> str | None:
    """The desktop wallpaper as a small data URL, or None (then the plain profile colour is used)."""
    path = os.environ.get("SOLARSKIES_WALLPAPER")
    if not path:
        try:
            uri = subprocess.run(["gsettings", "get", "org.gnome.desktop.background", "picture-uri-dark"],
                                 capture_output=True, text=True, check=True).stdout.strip().strip("'")
            path = unquote(urlparse(uri).path)
        except (OSError, subprocess.CalledProcessError):
            return None
    if not path or not Path(path).is_file():
        return None
    im = Image.open(path).convert("RGB")
    im.thumbnail((2400, 2400))
    buf = io.BytesIO()
    im.save(buf, "JPEG", quality=85)
    return "data:image/jpeg;base64," + base64.b64encode(buf.getvalue()).decode()


def prompt() -> str:
    return f'<span class="u">{USER_HOST}</span>:<span class="d">{CWD}</span>$ '


def terminal_html(session: list[tuple[str, str]], wallpaper: str | None) -> str:
    lines = []
    for command, output_file in session:
        lines.append(prompt() + html.escape(command))
        lines.append(html.escape((TERMINAL / output_file).read_text().rstrip("\n")))
    lines.append(prompt() + '<span class="cursor"></span>')
    icon = lambda k: f'<svg width="16" height="16" viewBox="0 0 16 16">{ICON[k]}</svg>'
    background = f"background-image: url('{wallpaper}');" if wallpaper else ""
    r, g, b = BG
    return (f"<html><head><style>{TERMINAL_CSS}</style></head><body><div class='win'>"
            f"<div class='bar'><div class='title'>{USER_HOST}: {CWD}</div>"
            f"<div class='btn' style='left:9px'>{icon('tab')}</div>"
            f"<div class='btn' style='right:182px'>{icon('search')}</div>"
            f"<div class='btn' style='right:141px'>{icon('menu')}</div>"
            f"<div class='ctl' style='right:97px'>{icon('min')}</div>"
            f"<div class='ctl' style='right:57px'>{icon('max')}</div>"
            f"<div class='ctl' style='right:17px'>{icon('close')}</div></div>"
            f"<div class='body' style=\"{background}\"><div class='tint' style='background: rgba({r},{g},{b},{ALPHA})'>"
            f"</div><pre>{chr(10).join(lines)}</pre><div class='scroll'></div></div>"
            f"</div></body></html>")


def shoot_terminal(page: Page) -> None:
    wallpaper = wallpaper_url()
    page.set_viewport_size({"width": 960, "height": 600})
    for name, session in TERMINAL_SHOTS.items():
        page.set_content(terminal_html(session, wallpaper))
        page.wait_for_timeout(300)
        overflow = page.evaluate("() => { const p = document.querySelector('pre'), b = document.querySelector('.body');"
                                 " return p.offsetTop + p.scrollHeight - b.clientHeight; }")
        if overflow > 0:
            print(f"  ! {name}: {overflow}px of output below the window")
        page.locator(".win").screenshot(path=OUT / f"{name}.png", omit_background=True)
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


def fit(png: bytes, path: Path, margin: int = 60) -> None:
    """Scale an image to fit SIZE (less a margin) and centre it on the dashboard's page colour."""
    im = Image.open(io.BytesIO(png)).convert("RGB")
    box = (SIZE[0] - 2 * margin, SIZE[1] - 2 * margin) if margin else SIZE
    im.thumbnail(box, Image.LANCZOS)
    canvas = Image.new("RGB", SIZE, SUPERSET_BG)
    canvas.paste(im, ((SIZE[0] - im.width) // 2, (SIZE[1] - im.height) // 2))
    canvas.save(path, optimize=True)


def shoot_superset(page: Page) -> None:
    login(page)
    open_dashboard(page)
    for name, title in SUPERSET_SHOTS.items():
        if title is None:                            # 1440 x 900 CSS px: same shape as SIZE
            fit(page.screenshot(clip={"x": 0, "y": 0, "width": 1440, "height": 900}), OUT / f"{name}.png", margin=0)
        else:
            if "standalone=2" not in page.url:      # the sticky title bar would cover the cards
                open_dashboard(page, standalone=2)
            card = page.locator(".dashboard-component-chart-holder", has_text=title).first
            card.scroll_into_view_if_needed()
            page.wait_for_timeout(800)
            fit(card.screenshot(), OUT / f"{name}.png")
        print(f"  assets/screenshots/{name}.png")


def main() -> None:
    which = sys.argv[1] if len(sys.argv) > 1 else "terminal"
    load_dotenv(ROOT / ".env")
    OUT.mkdir(parents=True, exist_ok=True)
    with sync_playwright() as p:
        browser = p.chromium.launch(executable_path=os.environ.get("CHROME_PATH") or None)
        if which == "terminal":
            shoot_terminal(browser.new_page(device_scale_factor=2))      # 960 x 600 -> 1920 x 1200
        else:
            shoot_superset(browser.new_page(viewport={"width": 1440, "height": 900}, device_scale_factor=3))
        browser.close()


if __name__ == "__main__":
    main()
