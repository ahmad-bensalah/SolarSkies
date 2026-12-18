"""Render the SolarSkies LinkedIn video (deliverables/4-linkedin-video.mp4) from video.html.

The page holds six scenes in the sketch style of the deck; this script feeds it the real command output
kept in assets/src/terminal/, renders every frame with Playwright, writes a small piano-and-pad score
with numpy, and muxes both with ffmpeg.

    uv run --no-project --with playwright --with numpy python -I scripts/linkedin/render.py --stills 3,12,22,33,45,53
    uv run --no-project --with playwright --with numpy python -I scripts/linkedin/render.py

Browser: Playwright's, or any Chrome with CHROME_PATH=/path/to/chrome.
"""

from __future__ import annotations

import argparse
import math
import os
import shutil
import subprocess
import wave
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
TERMINAL = ROOT / "assets" / "src" / "terminal"
WORK = HERE / "work"
OUT = ROOT / "deliverables" / "4-linkedin-video.mp4"
FPS, DURATION = 30, 56.0


def table_rows(name: str) -> list[list[str]]:
    """Data rows of a DuckDB box table (lines between │ … │), as lists of trimmed cells."""
    rows = []
    for line in (TERMINAL / name).read_text().splitlines():
        if line.startswith("│"):
            rows.append([c.strip() for c in line.strip("│").split("│")])
    return rows


def data() -> dict[str, list[str]]:
    lineage = [r for r in table_rows("lineage.txt") if r[0][:2].isdigit()]
    rejects = table_rows("rejects.txt")
    head = ["batch", "loaded", "quarantined", "reject_pct"]
    body = [r for r in rejects if r[0] not in ("batch", "varchar")]
    fmt = "{:<9}{:>7}{:>14}{:>13}"
    return {
        "lineage": [f"{r[1]:<11}{r[2]:<20} → {r[3]:<26}{r[4]:>5}" for r in lineage[:8]],
        "rejects": [fmt.format(*head)] + [fmt.format(*r) for r in body],
        "health": [x for x in (TERMINAL / "health.txt").read_text().splitlines() if x.strip()],
    }


def open_page(browser):
    page = browser.new_page(viewport={"width": 1920, "height": 1080})
    page.goto((HERE / "video.html").as_uri())
    page.evaluate("document.fonts.ready")
    page.evaluate("d => init(d)", data())
    page.wait_for_load_state("networkidle")
    page.wait_for_timeout(300)
    return page


def render_range(args: tuple[int, int, str]) -> int:
    start, stop, outdir = args
    from playwright.sync_api import sync_playwright
    with sync_playwright() as p:
        browser = p.chromium.launch(executable_path=os.environ.get("CHROME_PATH") or None,
                                    args=["--allow-file-access-from-files"])
        page = open_page(browser)
        for f in range(start, stop):
            page.evaluate("t => seek(t)", f / FPS)
            page.screenshot(path=f"{outdir}/f_{f:05d}.jpg", type="jpeg", quality=92)
        browser.close()
    return stop - start


# ---------- score: C major, 90 BPM, pad + piano arpeggio + soft bass ----------
SR = 44100


def note(midi: float) -> float:
    return 440.0 * 2 ** ((midi - 69) / 12)


def piano(freq: float, dur: float, vel: float) -> np.ndarray:
    t = np.arange(int(SR * dur)) / SR
    env = np.exp(-t * 3.2) * (1 - np.exp(-t * 400))
    tone = np.sin(2 * np.pi * freq * t) + .35 * np.sin(4 * np.pi * freq * t) + .12 * np.sin(6 * np.pi * freq * t)
    return vel * env * tone


def score(duration: float) -> np.ndarray:
    n = int(SR * duration)
    mix = np.zeros(n)
    beat = 60 / 90
    chords = [[60, 64, 67], [55, 59, 62], [57, 60, 64], [53, 57, 60]]      # C  G  Am  F
    bar = 4 * beat
    t_all = np.arange(n) / SR
    for b in range(int(duration / bar) + 1):
        c = chords[(b // 2) % 4]
        t0 = b * bar
        # pad: slow swell on the chord, two bars per chord
        if b % 2 == 0:
            i0, i1 = int(t0 * SR), min(n, int((t0 + 2 * bar + .5) * SR))
            tt = t_all[i0:i1] - t0
            env = np.minimum(1, tt / 1.2) * np.minimum(1, np.maximum(0, (2 * bar + .5 - tt) / 1.0))
            for m in c:
                for det in (-0.06, 0.06):
                    mix[i0:i1] += .045 * env * np.sin(2 * np.pi * note(m - 12 + det) * tt)
        # bass on beats 1 and 3
        for k in (0, 2):
            s = piano(note(c[0] - 24), 1.4, .28)
            i = int((t0 + k * beat) * SR)
            mix[i:i + len(s)] += s[: max(0, n - i)]
        # piano: eighth-note arpeggio, up then down, from the second bar on
        if b >= 1:
            seq = [c[0] + 12, c[1] + 12, c[2] + 12, c[0] + 24, c[2] + 12, c[1] + 12, c[0] + 12, c[1] + 12]
            for k, m in enumerate(seq):
                s = piano(note(m), 1.2, .11 if k % 2 else .15)
                i = int((t0 + k * beat / 2) * SR)
                mix[i:i + len(s)] += s[: max(0, n - i)]
    fade = np.minimum(1, t_all / 1.0) * np.minimum(1, np.maximum(0, (duration - t_all) / 2.5))
    mix *= fade
    mix /= np.max(np.abs(mix)) / 10 ** (-3 / 20)                          # peak at -3 dBFS
    return mix


def write_wav(path: Path, x: np.ndarray) -> None:
    pcm = (np.clip(x, -1, 1) * 32767).astype("<i2")
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(SR)
        w.writeframes(pcm.tobytes())


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--stills", help="comma-separated seconds: write PNG stills to work/stills and stop")
    ap.add_argument("--workers", type=int, default=min(6, os.cpu_count() or 2))
    ap.add_argument("--out", type=Path, default=OUT)
    args = ap.parse_args()
    WORK.mkdir(exist_ok=True)

    if args.stills:
        from playwright.sync_api import sync_playwright
        d = WORK / "stills"
        d.mkdir(exist_ok=True)
        with sync_playwright() as p:
            browser = p.chromium.launch(executable_path=os.environ.get("CHROME_PATH") or None,
                                        args=["--allow-file-access-from-files"])
            page = open_page(browser)
            for s in args.stills.split(","):
                page.evaluate("t => seek(t)", float(s))
                page.screenshot(path=d / f"t_{float(s):05.1f}.png")
                print(d / f"t_{float(s):05.1f}.png")
            browser.close()
        return

    frames = WORK / "frames"
    shutil.rmtree(frames, ignore_errors=True)
    frames.mkdir()
    total = int(DURATION * FPS)
    step = math.ceil(total / args.workers)
    jobs = [(i, min(total, i + step), str(frames)) for i in range(0, total, step)]
    with ProcessPoolExecutor(args.workers) as ex:
        done = sum(ex.map(render_range, jobs))
    print(f"frames {done}")
    wav = WORK / "score.wav"
    write_wav(wav, score(DURATION))
    args.out.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-framerate", str(FPS), "-i", str(frames / "f_%05d.jpg"),
                    "-i", str(wav), "-c:v", "libx264", "-crf", "20", "-preset", "slow", "-pix_fmt", "yuv420p",
                    "-c:a", "aac", "-b:a", "160k", "-shortest", "-movflags", "+faststart", str(args.out)], check=True)
    print(f"-> {args.out}")


if __name__ == "__main__":
    main()
