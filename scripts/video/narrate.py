"""Add a voice-over to the demo video with Fish Audio text-to-speech.

Each segment is spoken inside its own time window (the brief's shots). Clips are cached in
data/video/voice/ by text, so only changed lines are sent again. A clip longer than its window is
sped up slightly (at most x1.2); if it still does not fit, the script stops and says which line.

Needs FISH_API_KEY and FISH_VOICE_ID in .env (FISH_MODEL optional, default s3-pro-free).

    uv run python scripts/video/narrate.py
Output: data/video/solarskies-demo-voice.mp4 (the video with the narration as its audio track).
"""

from __future__ import annotations

import hashlib
import json
import os
import subprocess
import sys
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
V = ROOT / "data" / "video"
VOICE = V / "voice"
VIDEO_IN = V / "solarskies-demo.mp4"
VIDEO_OUT = V / "solarskies-demo-voice.mp4"
LEAD = 0.6          # seconds of silence at the start of each window
MAX_SPEED = 1.2

# (start, end, text): windows follow the 7 shots of the brief
SEGMENTS = [
    (0, 20, "SolarSkies. A data lakehouse for the solar plant of the Faculty of Sciences of Sfax. "
            "A project by Mohamed Yassine Abid and Ahmed Bensalah, for the I3 Data Engineering course."),
    (20, 50, "Our question: how can the Faculty monitor and explain its solar plant's production, from historical "
             "and live data, reliably, historised and auditable? We use eight months of hourly data, "
             "five thousand eight hundred and thirty-two rows, plus a live inverter feed, to answer eight business questions."),
    (50, 76, "Bronze holds January to June: six batches, in schema version one. "
             "Then the July file arrives, with one new column: PV imputed, the hours filled in by the data owner."),
    (76, 103, "One command loads only the new batch. Bronze appends July. Silver applies seven quality rules, "
              "keeping seven hundred and twenty-seven rows and quarantining seventeen. Gold recomputes July. "
              "Bronze now has the new column, and older rows read null."),
    (103, 130, "In Gold, July gives one hundred and forty-three kilowatt hours, with ninety-nine point seven percent availability. "
               "We run the pipeline again: every batch is skipped, and no table version changes. The pipeline is idempotent."),
    (130, 152, "Our key scenario: inverter outages. The query reads the Gold daily mart. A day counts as an outage when "
               "three or more sunny hours have no reading. Nine days are flagged, and on four of them the plant produced nothing."),
    (152, 190, "The same Gold tables feed Apache Superset. The plant produces between one hundred and one and one hundred "
               "and forty-seven kilowatt hours a month, and daily energy follows the sunlight, except on outage days. "
               "So outages, not weather, explain the weak months: availability fell to ninety percent in February, "
               "and ninety-two and a half in April."),
    (190, 225, "Now a correction. The meter re-sends one hour of April. Bronze appends the correction batch, Silver merges it "
               "on the site and timestamp key, and Gold recomputes April. Time travel shows both values: version zero reads "
               "four hundred and seventy-seven watts, version one the corrected value. The history records the merge, "
               "with its reason and its ticket."),
    (225, 250, "Then a GDPR erasure. The twelfth of May is deleted from Bronze, Silver and Gold. Old versions still hold it, "
               "until VACUUM removes the files. Version zero can no longer be read, and the request is logged in an erasure register."),
    (250, 271, "Governance. The catalog is generated automatically, with every table's version, rows and partitions. "
               "One hundred and one hours out of five thousand eight hundred are quarantined: one point seven percent, "
               "highest in the outage months."),
    (271, 285, "Our limits: the live API returns no values yet, and the panel geometry is unknown. "
               "Next: live values, a true performance ratio, and outage alerts."),
    (285, 300, "Eight months of a solar plant, rebuilt with one command, and seventy-nine passing tests. Thank you."),
]


def env() -> dict:
    out = {}
    for line in (ROOT / ".env").read_text().splitlines():
        if "=" in line and not line.lstrip().startswith("#"):
            k, v = line.split("=", 1)
            out[k.strip()] = v.strip().strip('"').strip("'")
    return out


def tts(text: str, path: Path, e: dict) -> None:
    body = json.dumps({"text": text, "reference_id": e["FISH_VOICE_ID"], "format": "mp3"}).encode()
    req = urllib.request.Request("https://api.fish.audio/v1/tts", data=body, method="POST", headers={
        "Authorization": f"Bearer {e['FISH_API_KEY']}", "Content-Type": "application/json",
        "model": e.get("FISH_MODEL") or "s3-pro-free"})
    try:
        with urllib.request.urlopen(req, timeout=180) as r:
            path.write_bytes(r.read())
    except urllib.error.HTTPError as err:  # the key is never printed, only the API's answer
        sys.exit(f"Fish Audio error {err.code}: {err.read()[:300].decode(errors='replace')}")


def duration(path: Path) -> float:
    return float(subprocess.check_output(["ffprobe", "-v", "error", "-show_entries", "format=duration",
                                          "-of", "csv=p=0", str(path)]).decode())


def main() -> None:
    e = env()
    if not e.get("FISH_API_KEY") or not e.get("FISH_VOICE_ID"):
        sys.exit("FISH_API_KEY and FISH_VOICE_ID must be set in .env")
    VOICE.mkdir(parents=True, exist_ok=True)
    inputs, filters = [], []
    for i, (start, end, text) in enumerate(SEGMENTS):
        clip = VOICE / f"{i:02d}-{hashlib.sha1(text.encode()).hexdigest()[:10]}.mp3"
        if not clip.exists():
            tts(text, clip, e)
        d, room = duration(clip), end - start - LEAD - 0.3
        speed = max(1.0, d / room)
        if speed > MAX_SPEED:
            sys.exit(f"segment {i} ({start}-{end} s) is {d:.1f} s long, {room:.1f} s available: shorten its text")
        print(f"  {i:2d}  {start:3d}-{end:3d} s  clip {d:5.1f} s" + (f"  x{speed:.2f}" if speed > 1 else ""))
        inputs += ["-i", str(clip)]
        tempo = f"atempo={speed:.3f}," if speed > 1 else ""
        ms = int((start + LEAD) * 1000)
        filters.append(f"[{i + 1}:a]{tempo}aresample=48000,adelay={ms}|{ms}[a{i}]")
    n = len(SEGMENTS)
    graph = ";".join(filters) + ";" + "".join(f"[a{i}]" for i in range(n)) + \
        f"amix=inputs={n}:normalize=0:duration=longest,apad,atrim=0:{duration(VIDEO_IN):.3f},loudnorm=I=-16:TP=-1.5[out]"
    subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-i", str(VIDEO_IN), *inputs, "-filter_complex", graph,
                    "-map", "0:v", "-map", "[out]", "-t", "299.9", "-c:v", "copy", "-c:a", "aac", "-b:a", "160k", "-ar", "48000",
                    str(VIDEO_OUT)], check=True)
    print(f"-> {VIDEO_OUT}  ({duration(VIDEO_OUT):.1f} s)")


if __name__ == "__main__":
    main()
