"""Record the Superset dashboard (shot 4): a real, scripted browser session, captured frame by frame with
real timestamps. Logs in before recording starts (the password is read from .env and never shown).

    uv run --no-project --with playwright python -I scripts/video/superset.py
Output: data/video/s4_dashboard/  frame_NNNN.jpg + timeline.json (frame times and caption marks)
"""

from __future__ import annotations

import glob
import json
import os
import re
import time
from pathlib import Path

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "data" / "video" / "s4_dashboard"
URL = "http://127.0.0.1:8088"
W, H = 1920, 870


def main() -> None:
    env = dict(re.findall(r"^(\w+)=(.*)$", (ROOT / ".env").read_text(), re.M))
    exe = glob.glob(os.path.expanduser("~/.cache/ms-playwright/chromium_headless_shell-1255/*/chrome-headless-shell"))[0]
    OUT.mkdir(parents=True, exist_ok=True)
    for f in OUT.glob("*"):
        f.unlink()
    frames, marks = [], []
    with sync_playwright() as p:
        b = p.chromium.launch(executable_path=exe, args=["--no-sandbox"])
        pg = b.new_page(viewport={"width": W, "height": H})
        pg.set_default_timeout(30000)
        pg.goto(URL + "/login/", wait_until="domcontentloaded"); pg.wait_for_timeout(4000)
        pg.fill("#username", "admin"); pg.fill("#password", env["SUPERSET_ADMIN_PASSWORD"])
        pg.keyboard.press("Enter"); pg.wait_for_timeout(4000)
        pg.goto(URL + "/superset/welcome/", wait_until="domcontentloaded"); pg.wait_for_timeout(3000)
        t0 = time.time()

        def shot() -> None:
            path = OUT / f"frame_{len(frames):04d}.jpg"
            pg.screenshot(path=str(path), type="jpeg", quality=88)
            frames.append(round(time.time() - t0, 3))

        def hold(seconds: float, every: float = 0.25) -> None:
            end = time.time() + seconds
            while time.time() < end:
                shot(); time.sleep(max(0.0, every - 0.05))

        def scroll(px: int, step: int = 45) -> None:
            pg.mouse.move(W / 2, H / 2)
            for _ in range(abs(px) // step):
                pg.mouse.wheel(0, step if px > 0 else -step); shot()

        marks.append(0.0)
        pg.goto(URL + "/superset/dashboard/1/", wait_until="commit")
        hold(14)                     # the dashboard loads its charts live from DuckDB
        marks.append(frames[-1]); hold(4)
        scroll(560); marks.append(frames[-1]); hold(4)
        scroll(470); marks.append(frames[-1]); hold(5)
        scroll(460); marks.append(frames[-1]); hold(4)
        b.close()
    (OUT / "timeline.json").write_text(json.dumps({"frames": frames, "marks": marks}))
    print(f"{len(frames)} frames over {frames[-1]:.1f} s; marks {marks}")


if __name__ == "__main__":
    main()
