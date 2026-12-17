"""Assemble the 5-minute demo video (7 timed shots) from the real recordings.

Inputs (made by record.sh and superset.py): data/video/s3_new_batch.cast, s5_merge_gdpr.cast,
s6_quality_lineage.cast (+ .marks), data/video/s4_dashboard/ (frames + timeline.json).
Output: data/video/solarskies-demo.mp4 and data/video/solarskies-demo.srt (captions, for a voice-over).

    uv run --no-project --with playwright python -I scripts/video/render.py

Recorded shots are never sped up: when a recording is shorter than its slot, the finished output of each
command is held on screen longer. If a recording were longer than its slot, it would be sped up and the
header would show the factor (for example "x1.5"), as the brief allows.
"""

from __future__ import annotations

import bisect
import glob
import html
import json
import os
import shutil
import subprocess
from pathlib import Path

from playwright.sync_api import sync_playwright

# ======================= edit here =======================
TEAM = ["Mohamed Yassine Abid", "Ahmed Bensalah"]
COURSE = "I3 Data Engineering · Data Lakehouse project · Faculty of Sciences of Sfax · 15/12/2026"
# =========================================================

ROOT = Path(__file__).resolve().parents[2]
V = ROOT / "data" / "video"
WORK = V / "render"
FPS = 15
W, H = 1920, 1080

STEPS = ["Title", "Problem", "New batch", "Analysis", "MERGE · GDPR", "Quality", "Conclusion"]
KICK = ["TITLE", "PROBLEM", "NEW BATCH", "ANALYSIS", "MERGE · GDPR", "QUALITY", "CONCLUSION"]

SHOTS = [
    {"n": 1, "title": "SolarSkies", "slot": "0:00 – 0:20", "dur": 20, "kind": "card", "card": "title"},
    {"n": 2, "title": "Problem and questions", "slot": "0:20 – 0:50", "dur": 30, "kind": "card", "card": "problem"},
    {"n": 3, "title": "A new batch arrives, from Bronze to Gold.", "slot": "0:50 – 2:10", "dur": 80,
     "kind": "cast", "src": "s3_new_batch", "captions": [
         ["Bronze holds January to June: six batches, schema version 1, no PV_imputed column."],
         ["The July file arrives with one new column: PV_imputed (hours filled in by the data owner)."],
         ["One command loads the new batch: only July is new, January to June are skipped.",
          "Bronze appends July; Silver applies 7 quality rules (727 rows kept, 17 quarantined); Gold recomputes."],
         ["Schema evolution: Bronze now has PV_imputed. July is schema v2 with 22 imputed hours; older rows read null."],
         ["Gold for July: 143.6 kWh, availability 99.7 %, 22 imputed and 17 quarantined hours."],
         ["Run it again: every batch is skipped and no table version changes. The pipeline is idempotent."]]},
    {"n": 4, "title": "Where did the energy go? Inverter outages.", "slot": "2:10 – 3:10", "dur": 22,
     "kind": "cast", "src": "s4_query", "captions": [
         ["The query: Q6 reads the Gold daily mart. A day counts as an outage when 3 or more sunny hours have no PV reading."],
         ["Result: 9 days flagged. On 24–25 February and 4–5 April the plant produced nothing despite the sun."]]},
    {"n": 4, "title": "Where did the energy go? Inverter outages.", "slot": "2:10 – 3:10", "dur": 38,
     "kind": "frames", "src": "s4_dashboard", "captions": [
         ["The same Gold tables in Apache Superset, read from a DuckDB snapshot; the charts load live."],
         ["Q1: 101 to 147 kWh per month, 1,021 kWh from January to August 2026."],
         ["Daily energy follows insolation, except the outage days that drop to zero."],
         ["Interpretation: outages, not weather, explain the weak months: availability fell to 89.9 % in February "
          "and 92.5 % in April."],
         ["Q8: the performance ratio exceeds 1 in winter only because radiation is measured flat while the panels are tilted."]]},
    {"n": 5, "title": "Correct one hour, erase one day, prove both.", "slot": "3:10 – 4:10", "dur": 60,
     "kind": "cast", "src": "s5_merge_gdpr", "captions": [
         ["Correction batch: Bronze appends the corrected hour, Silver MERGEs it on site_id + ts_utc, Gold recomputes April."],
         ["Before and after, by time travel: version 0 still reads the old value, version 1 the corrected one."],
         ["The table history is the audit trail: the MERGE carries its reason and ticket."],
         ["GDPR erasure of 12 May in Bronze, Silver and Gold, then VACUUM; the request is logged in an erasure register."],
         ["Before and after: the day is gone from every version; version 0 can no longer be read."]]},
    {"n": 6, "title": "Every table catalogued, every rejection counted.", "slot": "4:10 – 4:45", "dur": 21,
     "kind": "cast", "src": "s6_quality_lineage", "captions": [
         ["Catalog: every pipeline table with its version, rows, files and partitioning, generated automatically."],
         ["Rejection rate: 101 of 5,832 hours quarantined (1.73 %). February and April are highest: the inverter outages."]]},
    {"n": 6, "title": "Limits and next steps", "slot": "4:10 – 4:45", "dur": 14, "kind": "card", "card": "limits"},
    {"n": 7, "title": "Conclusion and sources", "slot": "4:45 – 5:00", "dur": 15, "kind": "card", "card": "end"},
]


def chips(n: int, dark: bool = False) -> str:
    return '<div class="pills">' + "".join(
        f'<span class="pill{" on" if i + 1 == n else ""}">{s}</span>' for i, s in enumerate(STEPS)) + "</div>"


def kicker(n: int) -> str:
    return " ".join(f"0{n}") + " · " + " ".join(KICK[n - 1]).replace("   ", "  ")


def initials(name: str) -> str:
    return "".join(w[0] for w in name.split()[:3:2] if w) if len(name.split()) > 2 else "".join(w[0] for w in name.split())


def top(n: int) -> str:
    return f'<div class="mark"></div>{chips(n)}'


def card_html(name: str) -> str:
    e = html.escape
    if name == "title":
        team = "".join(f'<div class="member"><div class="ring">{e(initials(t))}</div><b>{e(t)}</b></div>' for t in TEAM)
        return f"""<div class="slide"><div class="blob b1"></div><div class="blob b2"></div><div class="blob b3"></div>
          <div class="mark"></div><div class="tagrow"><span class="tagp solid">SOLARSKIES</span>
          <span class="tagp">I3 Data Engineering</span><span class="tagp">Projet Data Lakehouse · 15/12/2026</span></div>
          <h1 class="hero">SOLARSKIES</h1>
          <p class="sub">A data lakehouse for a solar plant in Sfax</p>
          <p class="desc">Eight months of hourly PV, weather and air-quality data, plus a live inverter feed,
          turned into versioned, quality-checked tables and answers.</p>
          <div class="team">{team}</div><p class="by">Faculty of Sciences of Sfax</p></div>"""
    if name == "problem":
        flow = [("THE PLANT", "1 kWp, one microinverter", "Faculty of Sciences of Sfax"),
                ("THE BATCHES", "8 monthly files, Jan–Aug 2026", "5,832 hourly rows; a new column in July"),
                ("THE LIVE FEED", "Sungrow iSolarCloud API", "polled every 5 minutes into Redpanda")]
        cards = '<span class="arr">→</span>'.join(
            f'<div class="fc"><p class="k">{a}</p><b>{b}</b><span>{c}</span></div>' for a, b, c in flow)
        cards += ('<span class="arr">→</span><div class="fc dark"><p class="k">SOLARSKIES</p><b>Bronze → Silver → Gold</b>'
                  '<span>versioned Delta tables, SQL answers</span></div>')
        qs = ["Monthly energy, per kWp per day", "Best and worst day of each month", "Heat effect at equal sunlight",
              "Dust (PM10) effect", "Rainy against dry days", "Inverter outages and weak days",
              "Data reliability per month", "Performance ratio over the year"]
        ql = "".join(f'<div class="q"><em>Q{i+1}</em>{e(q)}</div>' for i, q in enumerate(qs))
        return f"""<div class="slide">{top(2)}<p class="kick">{kicker(2)}</p>
          <p class="quote">« How can the Faculty of Sciences of Sfax monitor and explain its solar plant's production
          from historical and live data, reliably, historised and auditable? »</p>
          <h2 style="top:262px">Three sources, one plant.<br>Eight questions to answer.</h2>
          <div class="flow">{cards}</div><div class="qgrid">{ql}</div></div>"""
    if name == "limits":
        rows = [("Live feed", "the API returns timestamps but no values for this microinverter",
                 "obtain OAuth access, then add a Silver step for the stream"),
                ("Performance ratio", "panel tilt and azimuth unknown: radiation is measured flat",
                 "get the panel geometry and compute plane-of-array radiation"),
                ("Imputation", "37 values filled by an unknown method: flagged, not verified",
                 "confirm the method with the data owner"),
                ("Rain counter", "unit and reset of the running total not confirmed",
                 "check the station documentation"),
                ("Scope", "one plant, eight months; one writer per table, local only",
                 "commit lock and TLS before sharing; alerts on outages")]
        tr = "".join(f"<tr><td><b>{e(a)}</b></td><td>{e(b)}</td><td class='o'>{e(c)}</td></tr>" for a, b, c in rows)
        return f"""<div class="slide">{top(6)}<p class="kick">{kicker(6)}</p>
          <h2>What we measured,<br>and the limits of each number.</h2>
          <table class="lim"><tr><th>LIMIT</th><th>WHY IT MATTERS</th><th>NEXT STEP</th></tr>{tr}</table></div>"""
    if name == "end":
        return f"""<div class="slide">{top(7)}<div class="blob b4"></div><p class="kick">{kicker(7)}</p>
          <h2>Eight months of a solar plant,<br>rebuilt with one command.</h2>
          <div class="ends">
            <div class="fc"><p class="k">DATA SOURCES</p><b>Hourly plant export, Jan–Aug 2026</b>
              <span>PV, weather and air quality · Faculty of Sciences of Sfax</span>
              <b>Sungrow iSolarCloud OpenAPI</b><span>live inverter readings</span></div>
            <div class="fc"><p class="k">TOOLS</p><b>SeaweedFS 4.48 · deltalake 1.6.6</b>
              <span>DuckDB 2.0.0 · PyArrow 26.0.1 · Python 3.13</span><b>Superset · Redpanda</b>
              <span>AI assistance: Claude (Anthropic), declared in the slides annex</span></div>
            <div class="fc dark"><p class="k">WHAT IT DELIVERS</p><b>5,832 hours, 101 quarantined (1.73 %)</b>
              <span>9 outage days found · every change versioned and audited</span><b>79 automated tests pass</b>
              <span>installation guide, slides and catalog in the repository</span></div></div>
          <div class="stake">Thank you · {' · '.join(e(t) for t in TEAM)}</div></div>"""
    raise KeyError(name)


PAGE = """<!doctype html><html><head><meta charset="utf-8">
<link rel="stylesheet" href="vendor/asciinema-player.css">
<style>
@font-face{font-family:Manrope;src:url(vendor/manrope-latin-wght-normal.woff2) format("woff2");font-weight:200 800}
@font-face{font-family:Caveat;src:url(vendor/caveat-latin-600-normal.woff2) format("woff2");font-weight:600}
*{box-sizing:border-box} html,body{margin:0;width:1920px;height:1080px;overflow:hidden;font-family:Manrope,sans-serif;
  background:#f5f9fc;color:#111}
.mark{display:none}
.pills{position:absolute;right:60px;top:48px;display:flex;gap:10px}
.pill{font-size:17px;padding:5px 16px;border-radius:20px;color:#8a8682;border:1.5px solid transparent;font-weight:600}
.pill.on{border-color:#111;color:#111;font-weight:700}
.kick{position:absolute;left:60px;top:108px;margin:0;color:#1e8fd6;font-size:20px;font-weight:800;letter-spacing:6px;white-space:pre}
#title{position:absolute;left:60px;top:140px;margin:0;font-size:50px;font-weight:800;font-style:italic;color:#1e8fd6;letter-spacing:-1px}
#meta{position:absolute;right:60px;top:150px;display:flex;gap:12px;align-items:center;font-size:20px;color:#62605f;font-weight:600}
.tag{border:1.5px solid #1e8fd6;color:#1e8fd6;border-radius:20px;padding:3px 14px;font-size:17px;font-weight:700}
#body{position:absolute;left:60px;top:226px;width:1800px;height:688px;background:#111;border-radius:16px;
  box-shadow:10px 10px 0 #1e8fd6;overflow:hidden;display:flex;align-items:center;justify-content:center}
#body.img{background:#fff;border:1.5px solid #d5e1ea}
#cap{position:absolute;left:60px;bottom:28px;width:1800px;height:104px;background:#fff;border:1.5px solid #d5e1ea;border-radius:14px;
  display:flex;align-items:center;gap:26px;padding:0 34px;font-size:29px;line-height:1.3;font-weight:600}
#cap b{color:#1e8fd6;font-size:16px;letter-spacing:3px;font-weight:800;flex:none}
#term{width:1780px;height:672px}#shot{max-width:1798px;max-height:686px;display:block}
.ap-overlay,.ap-overlay-start,.ap-control-bar{display:none!important}
.ap-player{border-radius:0!important}
.asciinema-player-theme-solar{--term-color-foreground:#f2efe9;--term-color-background:#111111;
  --term-color-0:#111111;--term-color-1:#ff5a4f;--term-color-2:#2ec4a6;--term-color-3:#ffb766;--term-color-4:#6aa7ff;
  --term-color-5:#c79bff;--term-color-6:#5fd0e0;--term-color-7:#e8e4de;--term-color-8:#62605f;--term-color-9:#ff7a70;
  --term-color-10:#4fe0c0;--term-color-11:#ffb766;--term-color-12:#8cbcff;--term-color-13:#d9b8ff;--term-color-14:#86e2ee;--term-color-15:#ffffff}
#slide{position:absolute;inset:0;display:none}
.slide{position:absolute;inset:0;background:#f5f9fc;overflow:hidden}
.blob{position:absolute;border-radius:50%;background:radial-gradient(circle at 35% 35%,#dcefff,#a8d4f5);opacity:.55}
.b1{width:520px;height:520px;right:-120px;top:-160px}.b2{width:260px;height:260px;right:300px;top:250px;opacity:.35}
.b3{width:380px;height:380px;right:40px;bottom:-170px;opacity:.45}.b4{width:420px;height:420px;right:-160px;bottom:-200px;opacity:.4}
.tagrow{position:absolute;left:60px;top:46px;display:flex;gap:10px}
.tagp{border:1.5px solid #111;border-radius:20px;padding:4px 16px;font-size:18px;font-weight:700}
.tagp.solid{background:#1e8fd6;border-color:#1e8fd6;color:#fff}
.hero{position:absolute;left:60px;top:250px;margin:0;font-size:200px;line-height:1;font-weight:800;font-style:italic;color:#1e8fd6;letter-spacing:-6px}
.sub{position:absolute;left:66px;top:480px;margin:0;font-size:46px;font-weight:800}
.desc{position:absolute;left:66px;top:556px;margin:0;width:1050px;font-size:27px;line-height:1.45;color:#3b3937}
.team{position:absolute;left:66px;top:720px;display:flex;gap:70px}
.member{display:flex;flex-direction:column;align-items:center;gap:14px;font-size:26px}
.ring{width:150px;height:150px;border-radius:50%;border:6px solid #1e8fd6;background:#fff;display:flex;align-items:center;
  justify-content:center;font-size:54px;font-weight:800;color:#111;box-shadow:0 0 0 8px #e1f0fb}
.by{position:absolute;left:70px;top:950px;margin:0;font-size:30px;font-family:Caveat,cursive;color:#62605f}
.slide h2{position:absolute;left:60px;top:175px;margin:0;font-size:62px;line-height:1.12;font-weight:800;font-style:italic;color:#1e8fd6;letter-spacing:-1.5px}
.quote{position:absolute;left:60px;top:150px;margin:0;width:1700px;border-left:6px solid #1e8fd6;padding:4px 0 4px 26px;
  font-size:28px;font-style:italic;line-height:1.4;color:#111;font-weight:600}
.slide .kick{top:108px}
.flow{position:absolute;left:60px;top:430px;display:flex;align-items:stretch;gap:0}
.arr{color:#1e8fd6;font-size:40px;font-weight:800;display:flex;align-items:center;padding:0 18px}
.fc{background:#fff;border:1.5px solid #d5e1ea;border-radius:12px;padding:24px 28px;width:380px;display:flex;flex-direction:column;gap:6px}
.fc .k{margin:0 0 6px;color:#1e8fd6;font-size:16px;font-weight:800;letter-spacing:3px}
.fc b{font-size:25px}.fc span{font-size:20px;color:#62605f;line-height:1.35;margin-bottom:8px}
.fc.dark{background:#111;color:#fff;border-color:#111;box-shadow:8px 8px 0 #1e8fd6}.fc.dark span{color:#c9c5bf}
.qgrid{position:absolute;left:60px;top:680px;width:1800px;display:grid;grid-template-columns:repeat(4,1fr);gap:16px}
.q{background:#fff;border:1.5px solid #d5e1ea;border-radius:12px;padding:18px 22px;font-size:22px;font-weight:600}
.q em{font-style:normal;color:#1e8fd6;font-weight:800;margin-right:12px}
table.lim{position:absolute;left:60px;top:370px;width:1800px;border-collapse:collapse;background:#fff;font-size:24px;border-radius:12px;overflow:hidden}
.lim th{background:#111;color:#fff;text-align:left;font-size:16px;letter-spacing:3px;padding:16px 24px}
.lim td{padding:18px 24px;border-bottom:1.5px solid #e6eef4;vertical-align:top}.lim td.o{color:#156ea8;font-weight:600}
.ends{position:absolute;left:60px;top:370px;display:flex;gap:30px}.ends .fc{width:580px}
.stake{position:absolute;left:60px;top:740px;background:#111;color:#fff;border-radius:40px;padding:18px 40px;font-size:30px;
  font-weight:800;box-shadow:6px 6px 0 #1e8fd6}
</style></head><body>
<div id="frame"><div class="mark"></div><div id="pillbox"></div><p class="kick" id="kick"></p><p id="title"></p>
<div id="meta"><span id="tags"></span><span id="slot"></span></div>
<div id="body"></div><div id="cap"></div></div><div id="slide"></div>
<script src="vendor/asciinema-player.min.js"></script>
<script>
let player=null;const $=id=>document.getElementById(id);
function setHead(n,ti,sl,tg,ch,kk){$('kick').textContent=kk;$('title').textContent=ti;$('slot').textContent=sl;
  $('tags').innerHTML=tg.map(x=>'<span class="tag">'+x+'</span>').join(' ');$('pillbox').innerHTML=ch;}
function setCap(t){$('cap').innerHTML=t?'<b>ON SCREEN</b><span></span>':'';if(t){$('cap').lastChild.textContent=t;}
  $('cap').style.visibility=t?'visible':'hidden';}
function setCard(h){$('frame').style.display='none';$('slide').style.display='block';$('slide').innerHTML=h;}
function showFrame(){$('frame').style.display='block';$('slide').style.display='none';}
function setImg(src){showFrame();$('body').className='img';if(!$('shot')){$('body').innerHTML='<img id="shot">';}
  return new Promise(r=>{const i=$('shot');i.onload=()=>r();i.src=src;});}
async function loadCast(text,cols,rows){showFrame();$('body').className='';$('body').innerHTML='<div id="term"></div>';
  player=AsciinemaPlayer.create({data:text},$('term'),
    {cols:cols,rows:rows,autoPlay:false,preload:true,controls:false,fit:'both',theme:'solar',
     terminalFontFamily:'"JetBrainsMono Nerd Font Mono","DejaVu Sans Mono",monospace'});
  for(let i=0;i<100&&!(player.getDuration&&player.getDuration());i++){await new Promise(r=>setTimeout(r,50));}
  return player.getDuration();}
async function seek(t){await player.seek(t);await new Promise(r=>requestAnimationFrame(()=>requestAnimationFrame(r)));}
</script></body></html>"""


def timeline(marks: list[float], end: float, dur: float) -> tuple[list[tuple[float, float, float]], float]:
    """Segments (video_start, real_start, real_len) and speed; holds fill the slot after each segment."""
    marks = [0.0] + marks[1:] if marks else [0.0]
    lens = [(marks[i + 1] if i + 1 < len(marks) else end) - marks[i] for i in range(len(marks))]
    real = sum(lens)
    speed = max(1.0, real / dur)
    hold = max(0.0, (dur - real / speed) / len(lens))
    segs, v = [], 0.0
    for m, L in zip(marks, lens):
        segs.append((v, m, L))
        v += L / speed + hold
    return segs, speed


def at(segs, speed, v: float) -> tuple[int, float, float]:
    """Video time -> (segment index, real time, fraction of the segment's video span elapsed)."""
    k = max(0, bisect.bisect_right([s[0] for s in segs], v) - 1)
    v0, m, L = segs[k]
    span = (segs[k + 1][0] if k + 1 < len(segs) else None)
    real = m + min((v - v0) * speed, max(0.0, L - 0.7))   # hold before the next prompt appears
    frac = (v - v0) / ((span - v0) if span else 1e9)
    return k, real, frac


def caption_for(captions, k, frac) -> str:
    if not captions:
        return ""
    parts = captions[min(k, len(captions) - 1)]
    return parts[min(len(parts) - 1, int(frac * len(parts)))]


def encode(frames_dir: Path, out: Path, fps: int) -> None:
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-framerate", str(fps), "-i", str(frames_dir / "f_%05d.jpg"),
                    "-f", "lavfi", "-i", "anullsrc=r=48000:cl=stereo", "-shortest",
                    "-c:v", "libx264", "-preset", "medium", "-crf", "18", "-pix_fmt", "yuv420p", "-r", "30",
                    "-c:a", "aac", "-b:a", "96k", str(out)], check=True)


def srt_time(t: float) -> str:
    h, rem = divmod(t, 3600); m, s = divmod(rem, 60)
    return f"{int(h):02d}:{int(m):02d}:{int(s):02d},{int((s % 1) * 1000):03d}"


def main() -> None:
    exe = glob.glob(os.path.expanduser("~/.cache/ms-playwright/chromium_headless_shell-1255/*/chrome-headless-shell"))[0]
    shutil.rmtree(WORK, ignore_errors=True); WORK.mkdir(parents=True)
    page_file = V / "frame.html"; page_file.write_text(PAGE)
    parts, subs, t_global = [], [], 0.0
    with sync_playwright() as p:
        b = p.chromium.launch(executable_path=exe, args=["--no-sandbox", "--allow-file-access-from-files"])
        pg = b.new_page(viewport={"width": W, "height": H})
        pg.goto(page_file.as_uri()); pg.wait_for_timeout(500)
        for i, s in enumerate(SHOTS):
            d = WORK / f"shot{i}"; d.mkdir()
            tags = []
            if s["kind"] == "cast":
                cast = (V / f"{s['src']}.cast").read_text()
                hdr = json.loads(cast.splitlines()[0])
                end = json.loads(cast.splitlines()[-1])[0] + 1.0
                marks = [float(x) for x in (V / f"{s['src']}.marks").read_text().split()]
                pg.evaluate("([t,c,r]) => loadCast(t,c,r)", [cast, hdr["width"], hdr["height"]])
            elif s["kind"] == "frames":
                tl = json.loads((V / s["src"] / "timeline.json").read_text())
                ftimes, marks, end = tl["frames"], tl["marks"], tl["frames"][-1] + 0.5
            if s["kind"] in ("cast", "frames"):
                segs, speed = timeline(marks, end, s["dur"])
                tags = ["recorded live"] + ([f"×{speed:.1f}"] if speed > 1.01 else [])
            pg.evaluate("([n,t,sl,tg,ch,kk]) => setHead(n,t,sl,tg,ch,kk)", [s["n"], s["title"], s["slot"], tags, chips(s["n"]), kicker(s["n"])])
            n_frames = int(round(s["dur"] * FPS))
            last_key, last_file = None, None
            if s["kind"] == "card":
                pg.evaluate("h => setCard(h)", card_html(s["card"]))
                pg.wait_for_timeout(300)
                pg.screenshot(path=str(d / "f_00000.jpg"), type="jpeg", quality=93)
                for f in range(1, n_frames):
                    os.link(d / "f_00000.jpg", d / f"f_{f:05d}.jpg")
            else:
                cap_prev, cap_start = None, 0.0
                for f in range(n_frames):
                    v = f / FPS
                    k, real, frac = at(segs, speed, v)
                    cap = caption_for(s.get("captions"), k, frac)
                    if cap != cap_prev:
                        if cap_prev:
                            subs.append((t_global + cap_start, t_global + v, cap_prev))
                        cap_prev, cap_start = cap, v
                    if s["kind"] == "cast":
                        key = (round(real * FPS), cap)
                    else:
                        key = (max(0, bisect.bisect_right(ftimes, real) - 1), cap)
                    path = d / f"f_{f:05d}.jpg"
                    if key == last_key:
                        os.link(last_file, path); continue
                    if s["kind"] == "cast":
                        pg.evaluate("t => seek(t)", real)
                    else:
                        pg.evaluate("src => setImg(src)", (V / s["src"] / f"frame_{key[0]:04d}.jpg").as_uri())
                    pg.evaluate("t => setCap(t)", cap)
                    pg.screenshot(path=str(path), type="jpeg", quality=93)
                    last_key, last_file = key, path
                if cap_prev:
                    subs.append((t_global + cap_start, t_global + s["dur"], cap_prev))
            out = WORK / f"shot{i}.mp4"; encode(d, out, FPS); parts.append(out)
            print(f"shot {s['n']} ({s['kind']}) {s['dur']} s rendered", flush=True)
            t_global += s["dur"]
        b.close()
    lst = WORK / "list.txt"; lst.write_text("".join(f"file '{p}'\n" for p in parts))
    final = V / "solarskies-demo.mp4"
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "concat", "-safe", "0", "-i", str(lst), "-c", "copy",
                    "-movflags", "+faststart", str(final)], check=True)
    (V / "solarskies-demo.srt").write_text("".join(
        f"{i+1}\n{srt_time(a)} --> {srt_time(b)}\n{t}\n\n" for i, (a, b, t) in enumerate(subs)))
    print(f"-> {final}  ({t_global:.0f} s)")


if __name__ == "__main__":
    main()
