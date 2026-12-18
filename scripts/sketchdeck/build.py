"""SolarSkies presentation in the sketch-deck style (paper, ink, one accent colour).

Writes one HTML file per slide in scripts/sketchdeck/slides/ (with the speaker notes in <aside>),
deck.json (slide order) and the PDF
deliverables/2-presentation.pdf. Every number comes from docs/questions.md, the demo outputs and the
governance tables.

    uv run --no-project --with playwright python -I scripts/sketchdeck/build.py
"""

from __future__ import annotations

import glob
import json
import os
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
OUT_PDF = ROOT / "deliverables" / "2-presentation.pdf"
TEAM = "Mohamed Yassine Abid · Ahmed Bensalah"
FOOT = "SolarSkies · FSS · I3 Data Engineering"

# palette (light blue, chosen by the team); deck.css holds the same values
INK, GREY, SOFT, LINE = "#1E1E1E", "#6E6E6E", "#4A4A4A", "#9A9A9A"
ACC, ACC_FILL, TITLE, ALERT, ALERT_FILL = "#1E8FD6", "#D8E9F1", "#14467A", "#C8433A", "#F3D9D6"
K = "Kalam, cursive"
M = "JetBrains Mono, monospace"


# ---------------------------------------------------------------- helpers
def arrow(w: int = 56, dashed: bool = False) -> str:
    d = ' stroke-dasharray="8 8"' if dashed else ""
    return (f'<svg class="arr" width="{w}" height="24" viewBox="0 0 {w} 24" aria-label="then">'
            f'<line x1="2" y1="12" x2="{w - 6}" y2="12" stroke="{INK}" stroke-width="3"{d}/>'
            f'<path d="M{w - 14} 5 L{w - 4} 12 L{w - 14} 19" fill="none" stroke="{INK}" stroke-width="3"/></svg>')


def box(label: str, sub: str = "", hot: bool = False, w: int = 220, h: int = 96) -> str:
    s = f'<br><span class="g">{sub}</span>' if sub else ""
    return f'<div class="box{" hot" if hot else ""}" style="width:{w}px;height:{h}px"><p>{label}{s}</p></div>'


def pipe(items, cls="pipe", **kw) -> str:
    parts = []
    for i, it in enumerate(items):
        if i:
            parts.append(arrow())
        parts.append(box(*it, **kw) if isinstance(it, tuple) else box(it, **kw))
    return f'<div class="{cls}">{"".join(parts)}</div>'


def head(title: str, sub: str) -> str:
    return f'<h1 class="title a1">{title}</h1>\n<div class="rule a1"></div>\n<p class="sub a1">{sub}</p>\n'


NAV = ["Context", "Architecture", "Data", "Pipeline", "Scenarios", "Demos", "Governance"]
GROUP = {"problem": "Context", "why": "Context", "architecture": "Architecture", "choices": "Architecture",
         "risks": "Architecture", "sources": "Data", "bronze": "Pipeline", "silver": "Pipeline", "gold": "Pipeline",
         "rejects": "Pipeline", "governance": "Governance", "conclusion": "Governance"}


def topbar(sid: str, n: int) -> str:
    if sid in ("title", "thanks"):
        return ('<div class="tags"><span class="tagp solid">SOLARSKIES</span><span class="tagp">I3 Data Engineering</span>'
                '<span class="tagp">Projet Data Lakehouse · 15/12/2026</span></div>')
    g = GROUP.get(sid) or ("Scenarios" if sid.startswith("scen") else "Demos" if sid.startswith("demo") else None)
    label = g.upper() if g else "ANNEX"
    kick = " ".join(f"{n:02d}") + " · " + " ".join(label)
    pills = "".join(f'<span class="pill{" on" if x == g else ""}">{x}</span>' for x in NAV)
    return f'<p class="kick">{kick}</p><div class="pills">{pills}</div>'


def section(sid: str, n: int, body: str, notes: str) -> str:
    return (f'<section id="{sid}" data-transition="fade">\n{topbar(sid, n)}\n{body}\n'
            f'<div class="foot"><p>{FOOT}</p><p>{n:02d}</p></div>\n<aside>{notes}</aside>\n</section>\n')


def bars(vals, labels, w=800, h=320, hot=(), alert=(), fmt="{:g}", lo=0.0, hi=None, ref=None, ref_label=""):
    """Bar chart in ink: one rectangle per value, hot bars in the accent, alert bars in the alert colour."""
    hi = hi or max(vals) * 1.15
    n, top, base = len(vals), 34, h - 40
    bw = (w - 20) / n
    out = [f'<svg width="{w}" height="{h}" viewBox="0 0 {w} {h}">',
           f'<line x1="6" y1="{base}" x2="{w - 4}" y2="{base}" stroke="{INK}" stroke-width="3"/>']
    for i, v in enumerate(vals):
        x = 10 + i * bw + bw * 0.16
        bh = max(2, (v - lo) / (hi - lo) * (base - top))
        fill, stroke, txt = "#FFFFFF", INK, INK
        if i in hot:
            fill, stroke, txt = ACC_FILL, ACC, ACC
        if i in alert:
            fill, stroke, txt = ALERT_FILL, ALERT, ALERT
        out.append(f'<rect x="{x:.0f}" y="{base - bh:.0f}" width="{bw * 0.68:.0f}" height="{bh:.0f}" rx="6" '
                   f'fill="{fill}" stroke="{stroke}" stroke-width="3"/>')
        out.append(f'<text x="{x + bw * 0.34:.0f}" y="{base - bh - 8:.0f}" text-anchor="middle" font-family="{K}" '
                   f'font-weight="700" font-size="27" fill="{txt}">{fmt.format(v)}</text>')
        out.append(f'<text x="{x + bw * 0.34:.0f}" y="{h - 10}" text-anchor="middle" font-family="{K}" '
                   f'font-size="24" fill="{SOFT}">{labels[i]}</text>')
    if ref is not None:
        y = base - (ref - lo) / (hi - lo) * (base - top)
        out.append(f'<line x1="6" y1="{y:.0f}" x2="{w - 4}" y2="{y:.0f}" stroke="{GREY}" stroke-width="2" stroke-dasharray="8 8"/>'
                   f'<text x="{w - 8}" y="{y - 8:.0f}" text-anchor="end" font-family="{K}" font-size="22" fill="{GREY}">{ref_label}</text>')
    return "".join(out) + "</svg>"


def panel(q: str, title: str, chart: str, sql: str, result: str, limit: str, cls: str = "a2") -> str:
    return (f'<div class="qp {cls}"><p class="qk">{q}</p><p class="qt">{title}</p>'
            f'<p class="sql">{sql}</p>{chart}<p class="res">{result}</p>'
            f'<div class="chip lim"><p>limit: {limit}</p></div></div>')


def versions(steps, w=800, h=210):
    """A row of version circles joined by arrows: (label under, text inside, kind) with kind in '', hot, alert."""
    n = len(steps)
    gap = (w - 230) / max(1, n - 1) if n > 1 else 0
    out = [f'<svg width="{w}" height="{h}" viewBox="0 0 {w} {h}">']
    for i, (inside, under, kind) in enumerate(steps):
        x = 115 + i * gap if n > 1 else w / 2
        stroke = {"hot": ACC, "alert": ALERT}.get(kind, INK)
        fill = {"hot": ACC_FILL, "alert": ALERT_FILL}.get(kind, "#FFFFFF")
        if i:
            x0 = 115 + (i - 1) * gap + 56
            out.append(f'<line x1="{x0:.0f}" y1="70" x2="{x - 60:.0f}" y2="70" stroke="{INK}" stroke-width="3"/>'
                       f'<path d="M{x - 72:.0f} 62 L{x - 59:.0f} 70 L{x - 72:.0f} 78" fill="none" stroke="{INK}" stroke-width="3"/>')
        out.append(f'<circle cx="{x:.0f}" cy="70" r="54" fill="{fill}" stroke="{stroke}" stroke-width="{5 if kind else 3}"/>'
                   f'<text x="{x:.0f}" y="82" text-anchor="middle" font-family="{K}" font-weight="700" font-size="36" fill="{stroke}">{inside}</text>')
        for j, line in enumerate(under.split("|")):
            out.append(f'<text x="{x:.0f}" y="{164 + j * 34}" text-anchor="middle" font-family="{K}" font-size="30" fill="{SOFT}">{line}</text>')
    return "".join(out) + "</svg>"


EXTRA_CSS = f"""
/* ---- SolarSkies additions (new class names only) ---- */
@font-face{{font-family:Kalam;src:url(fonts/kalam-latin-300-normal.woff2) format("woff2");font-weight:300}}
@font-face{{font-family:Kalam;src:url(fonts/kalam-latin-400-normal.woff2) format("woff2");font-weight:400}}
@font-face{{font-family:Kalam;src:url(fonts/kalam-latin-700-normal.woff2) format("woff2");font-weight:700}}
@font-face{{font-family:'JetBrains Mono';src:url(fonts/jetbrains-mono-latin-400-normal.woff2) format("woff2");font-weight:400}}
@font-face{{font-family:'JetBrains Mono';src:url(fonts/jetbrains-mono-latin-600-normal.woff2) format("woff2");font-weight:600}}
@font-face{{font-family:Manrope;src:url(fonts/manrope-latin-wght-normal.woff2) format("woff2");font-weight:200 800}}
section {{ width:1920px; height:1080px; box-sizing:border-box; position:relative; overflow:hidden; page-break-after:always; }}
aside {{ display:none; }}
.box .g {{ color:var(--grey); font-size:28px; }} .box.hot .g {{ color:var(--accent); }}
.pipe .box p {{ font-size:36px; }}
.two {{ display:grid; grid-template-columns:1fr 1fr; gap:48px; margin-top:34px; }}
.qp {{ display:flex; flex-direction:column; gap:8px; }}
.qk {{ margin:0; font-family:'JetBrains Mono',monospace; font-size:24px; color:var(--accent); font-weight:600; }}
.qt {{ margin:0; font-size:40px; line-height:1.1; font-weight:700; }}
.sql {{ margin:0 0 6px; font-family:'JetBrains Mono',monospace; font-size:21px; color:var(--soft); }}
.res {{ margin:0; font-size:34px; line-height:1.15; }} .res .hl {{ color:var(--accent); font-weight:700; }}
.lim {{ align-self:flex-start; padding:6px 22px; border-width:2px; }} .lim p {{ font-size:26px; color:var(--grey); }}
.cards {{ display:grid; gap:24px; margin-top:36px; }}
.card {{ border:3px solid var(--ink); border-radius:18px; background:var(--card); padding:18px 26px; }}
.card h3 {{ margin:0; font-size:38px; line-height:1.1; }} .card p {{ margin:6px 0 0; font-size:28px; line-height:1.25; color:var(--soft); }}
.card.hot {{ border:5px solid var(--accent); background:var(--accent-fill); }} .card.hot h3 {{ color:var(--accent); }}
.card.danger {{ border-color:var(--alert); }} .card.danger h3 {{ color:var(--alert); }}
.card .m {{ font-family:'JetBrains Mono',monospace; font-size:24px; color:var(--ink); }}
.frame-w {{ margin-top:30px; border:3px solid var(--line); border-radius:22px; background:#FFFFFF; padding:10px; }}
table.sk {{ border-collapse:collapse; margin-top:26px; font-size:27px; background:#fff; border:3px solid var(--ink); }}
table.sk th {{ text-align:left; font-family:'JetBrains Mono',monospace; font-size:22px; font-weight:600; padding:6px 20px; border-bottom:3px solid var(--ink); }}
table.sk td {{ padding:3px 20px; border-bottom:1px solid var(--line); }}
table.sk td.m {{ font-family:'JetBrains Mono',monospace; font-size:22px; }}
table.sk td.hl {{ color:var(--accent); font-weight:700; }}
.demo-cap {{ margin:0; font-size:32px; line-height:1.2; }} .demo-cap .hl {{ color:var(--accent); font-weight:700; }}
.stamp {{ color:var(--alert); font-weight:700; }}
/* ---- merged with the previous deck: labels, pills, reading font, dark highlight cards ---- */
.kick {{ position:absolute; left:128px; top:46px; margin:0; font-family:Manrope,sans-serif; font-size:20px; font-weight:800;
        letter-spacing:5px; color:var(--accent); white-space:pre; }}
.pills {{ position:absolute; right:128px; top:40px; display:flex; gap:8px; }}
.pill {{ font-family:Manrope,sans-serif; font-size:17px; font-weight:600; padding:5px 15px; border-radius:20px; color:#8A8F93;
        border:2px solid transparent; }}
.pill.on {{ border-color:var(--ink); color:var(--ink); font-weight:800; }}
.tags {{ position:absolute; left:128px; top:40px; display:flex; gap:10px; }}
.tagp {{ font-family:Manrope,sans-serif; border:2px solid var(--ink); border-radius:20px; padding:4px 16px; font-size:18px; font-weight:700; }}
.tagp.solid {{ background:var(--accent); border-color:var(--accent); color:#fff; }}
.sub, .cap, .note, .res, .demo-cap, .card p, .rule-row p, .check p, .stat .lbl, .stat .src, .chip p, .badge p,
table.sk td, .who, .dec-cap, .bub.final p {{ font-family:Manrope,sans-serif; }}
.sub {{ font-size:38px; font-weight:600; }} .cap {{ font-size:25px; }} .rule-row p, .check p {{ font-size:34px; }}
.card p {{ font-size:25px; }} .res {{ font-size:30px; font-weight:600; }} .demo-cap {{ font-size:28px; font-weight:600; }}
.note {{ font-size:29px; }} .chip p, .badge p {{ font-size:28px; font-weight:600; }} .lim p {{ font-size:22px; }}
.stat .lbl {{ font-size:32px; font-weight:700; }} .stat .src {{ font-size:25px; }}
.bub.final p {{ font-style:italic; font-weight:600; }}
.card.hot, .stat.hot {{ background:#141414; border:3px solid #141414; box-shadow:10px 10px 0 var(--accent); }}
.card.hot h3, .card.hot p, .stat.hot .lbl {{ color:#FFFFFF; }} .card.hot .m, .stat.hot .src {{ color:#C9D3DA; }}
.stat.hot .big {{ color:#7CC4EE; }}
.sql {{ background:#141414; color:#E8EEF2; border-radius:10px; padding:8px 14px; font-size:19px; align-self:flex-start; }}
pre.term {{ margin:14px 0 0; background:#141414; color:#E8EEF2; border-radius:14px; padding:14px 20px;
           font-family:'JetBrains Mono',monospace; font-size:19px; line-height:1.4; box-shadow:8px 8px 0 var(--accent); white-space:pre; overflow:hidden; }}
pre.term b {{ color:#7CC4EE; font-weight:600; }}
.demo-row {{ display:grid; grid-template-columns:1.12fr 1fr; gap:36px; margin-top:4px; align-items:start; }}
.demo-row pre.term {{ margin:0; font-size:17px; line-height:1.38; padding:12px 18px; }}
pre.term .c {{ color:#8FA3B0; }}
.blk {{ margin:0 0 8px; font-family:Manrope,sans-serif; font-size:19px; font-weight:800; letter-spacing:3px; color:var(--accent); }}
.blk span {{ font-family:'JetBrains Mono',monospace; font-weight:400; letter-spacing:0; color:var(--grey); font-size:17px; }}
.why {{ margin:16px 0 0; font-family:Manrope,sans-serif; font-size:25px; line-height:1.3; color:var(--soft); }}
.why b {{ color:var(--ink); }}
/* ---- title slide ---- */
.ts {{ position:absolute; left:0; right:0; top:0; bottom:170px; padding:150px 128px 0; display:flex; gap:70px; align-items:flex-start; }}
.ts-left {{ flex:1; padding-top:40px; }}
.ts-kick {{ margin:0; font-family:Manrope,sans-serif; font-size:22px; font-weight:800; letter-spacing:6px; color:var(--accent); }}
.ts-title {{ margin:10px 0 0; font-family:Kalam,cursive; font-weight:700; font-size:190px; line-height:1; color:var(--title); }}
.ts-title span {{ color:var(--accent); }}
.ts-pitch {{ margin:34px 0 0; width:820px; font-family:Manrope,sans-serif; font-size:36px; line-height:1.35; font-weight:500; }}
.ts-pitch .hl {{ color:var(--accent); font-weight:700; }}
.ts-team {{ display:flex; gap:44px; margin-top:54px; }}
.tm {{ display:flex; align-items:center; gap:20px; }}
.tm .ring {{ width:104px; height:104px; border-radius:50%; border:4px solid var(--accent); background:#fff; box-shadow:0 0 0 8px var(--accent-fill);
            display:flex; align-items:center; justify-content:center; font-family:Kalam,cursive; font-weight:700; font-size:42px; color:var(--title); }}
.tm b {{ display:block; font-family:Manrope,sans-serif; font-size:28px; font-weight:800; white-space:nowrap; }}
.ts-meta {{ margin:44px 0 0; font-family:Manrope,sans-serif; font-size:23px; color:var(--grey); padding-top:18px; border-top:2px dashed var(--line); width:860px; }}
.tm p {{ margin:4px 0 0; font-family:Manrope,sans-serif; font-size:21px; color:var(--grey); }}
.ts-card {{ width:740px; margin-top:24px; background:#fff; border:3px solid var(--ink); border-radius:28px; padding:30px 40px 26px;
           box-shadow:14px 14px 0 var(--accent); }}
.ts-stats {{ display:grid; grid-template-columns:repeat(3,1fr); border-top:2px dashed var(--line); margin-top:8px; padding-top:18px; }}
.ts-stats div {{ text-align:center; }} .ts-stats b {{ display:block; font-family:Kalam,cursive; font-size:54px; line-height:1; }}
.ts-stats span {{ font-family:Manrope,sans-serif; font-size:21px; color:var(--grey); }}
.ts-stats .on b {{ color:var(--accent); }}
"""


# ---------------------------------------------------------------- slides
def slides() -> list[tuple[str, str, str]]:
    S = []

    # 01 title: split layout, text left, framed sketch right
    def cyl(x, y, w, h, label, hot=False):
        st, fill, col = (ACC, ACC_FILL, ACC) if hot else (INK, "#FFFFFF", INK)
        sw = 5 if hot else 3
        return (f'<path d="M{x} {y} L{x} {y + h} A{w / 2} 18 0 0 0 {x + w} {y + h} L{x + w} {y}" fill="{fill}" stroke="{st}" stroke-width="{sw}"/>'
                f'<ellipse cx="{x + w / 2}" cy="{y}" rx="{w / 2}" ry="18" fill="{fill}" stroke="{st}" stroke-width="{sw}"/>'
                f'<text x="{x + w / 2}" y="{y + h / 2 + 22}" text-anchor="middle" font-family="{K}" font-weight="700" font-size="38" fill="{col}">{label}</text>')
    art = (f'<svg width="660" height="470" viewBox="0 0 660 470" aria-label="A sun above a tilted solar panel; a dashed arrow labelled every hour flows into three stacked tables: Bronze, Silver and Gold">'
           f'<circle cx="92" cy="78" r="38" fill="#FFFFFF" stroke="{INK}" stroke-width="3"/>'
           f'<g stroke="{INK}" stroke-width="3" stroke-linecap="round">'
           f'<line x1="92" y1="18" x2="92" y2="30"/><line x1="92" y1="126" x2="92" y2="138"/><line x1="32" y1="78" x2="44" y2="78"/><line x1="140" y1="78" x2="152" y2="78"/>'
           f'<line x1="50" y1="36" x2="58" y2="44"/><line x1="126" y1="112" x2="134" y2="120"/><line x1="50" y1="120" x2="58" y2="112"/><line x1="126" y1="44" x2="134" y2="36"/></g>'
           f'<path d="M40 330 L130 210 L330 210 L240 330 Z" fill="#FFFFFF" stroke="{INK}" stroke-width="3"/>'
           f'<g stroke="{SOFT}" stroke-width="2"><line x1="70" y1="290" x2="270" y2="290"/><line x1="100" y1="250" x2="300" y2="250"/>'
           f'<line x1="107" y1="330" x2="197" y2="210"/><line x1="173" y1="330" x2="263" y2="210"/></g>'
           f'<line x1="185" y1="330" x2="185" y2="372" stroke="{INK}" stroke-width="3"/><line x1="140" y1="372" x2="230" y2="372" stroke="{INK}" stroke-width="3"/>'
           f'<text x="185" y="420" text-anchor="middle" font-family="{K}" font-size="28" fill="{SOFT}">1 kWp · Sfax</text>'
           f'<path d="M250 160 C330 120 360 120 400 150" fill="none" stroke="{INK}" stroke-width="3" stroke-dasharray="9 8"/>'
           f'<path d="M386 140 L402 152 L384 158" fill="none" stroke="{INK}" stroke-width="3"/>'
           f'<text x="300" y="112" text-anchor="middle" font-family="{K}" font-size="26" fill="{GREY}">every hour</text>'
           + cyl(410, 60, 220, 70, "Bronze") + cyl(410, 200, 220, 70, "Silver") + cyl(410, 340, 220, 70, "Gold", hot=True)
           + f'<line x1="520" y1="150" x2="520" y2="178" stroke="{INK}" stroke-width="3"/><path d="M512 170 L520 182 L528 170" fill="none" stroke="{INK}" stroke-width="3"/>'
           + f'<line x1="520" y1="290" x2="520" y2="318" stroke="{INK}" stroke-width="3"/><path d="M512 310 L520 322 L528 310" fill="none" stroke="{INK}" stroke-width="3"/>'
           + "</svg>")
    members = "".join(
        f'<div class="tm"><div class="ring"><span>{n.split()[0][0]}{n.split()[-1][0]}</span></div><div><b>{n}</b></div></div>'
        for n in TEAM.split(" · "))
    S.append(("title", f"""<div class="ts">
<div class="ts-left">
<p class="ts-kick a1">DATA LAKEHOUSE · SOLAR MONITORING</p>
<h1 class="ts-title a1">Solar<span>Skies</span></h1>
<div class="rule a1" style="width:640px"></div>
<p class="ts-pitch a2">Eight months of a solar plant in Sfax, turned into <span class="hl">versioned, quality-checked</span> tables and answers.</p>
<div class="ts-team a3">{members}</div>
<p class="ts-meta a3">Faculty of Sciences of Sfax · I3 Data Engineering · December 2026</p>
</div>
<div class="ts-card a2">{art}
<div class="ts-stats"><div><b>5,832</b><span>hourly rows</span></div><div><b>8 + live</b><span>batches · API</span></div><div class="on"><b>79</b><span>tests pass</span></div></div>
</div></div>""",
              "SolarSkies is our data lakehouse for the 1 kWp solar plant of the Faculty of Sciences of Sfax. "
              "Hourly production, weather and air-quality data, eight months of it, plus a live feed from the inverter, "
              "go through three layers of Delta tables: Bronze keeps the raw batches, Silver cleans and checks them, "
              "Gold holds the business tables. Everything runs on a laptop, with open-source tools and no Java."))

    # 02 problem (asks pattern: bubble + rule cards)
    qs = ["monthly energy", "best and worst days", "heat effect", "dust effect", "rain effect",
          "inverter outages", "data reliability", "performance ratio"]
    qcards = "".join(f'<div class="rule-row{" danger" if i == 5 else ""}" style="padding:12px 22px"><p><span class="k">Q{i + 1}</span> {q}</p></div>'
                     for i, q in enumerate(qs))
    S.append(("problem", head("The question", 'Reliable, <span class="hl">historised</span>, auditable')
              + f"""<div class="ask a2" style="gap:56px">
<div class="chat" style="width:820px"><p class="who">the plant manager asks</p>
<div class="bub final"><p style="font-size:38px;line-height:1.3">How can the Faculty of Sciences of Sfax monitor and explain its solar plant's production,
from historical and live data, reliably, historised and auditable?</p></div>
<p class="cap" style="margin-top:10px">5,832 hourly rows · 8 monthly batches · 1 live feed</p></div>
<div style="display:grid;grid-template-columns:1fr 1fr;gap:16px;width:780px">{qcards}</div></div>""",
              "Our problem statement follows the brief's model. It breaks down into eight business questions, Q1 to Q8: "
              "monthly energy per kWp, best and worst days, the effect of heat, dust and rain at equal sunlight, inverter outages, "
              "how reliable each month's data is, and the performance ratio. Q6, the outages, is our key scenario: it is in red here "
              "because it is a problem for the plant."))

    # 03 why a lakehouse (safety pattern: check rows)
    chk = f'<svg viewBox="0 0 24 24" width="52" height="52" style="flex:none"><path d="M5 12l5 5L20 7" fill="none" stroke="{ACC}" stroke-width="3"/></svg>'
    rows = [("batches arrive every month", "APPEND by batch, reload skipped"),
            ("values get corrected", "MERGE with reason and ticket"),
            ("the format changes in July", "schema evolution, old rows read null"),
            ("indoor readings may be erased", "DELETE + VACUUM, erasure register"),
            ("every change must be explained", "versions, time travel, lineage")]
    S.append(("why", head("Why a lakehouse", 'Files that <span class="hl">change</span> need tables that remember')
              + '<div class="checks a2" style="margin-top:36px">'
              + "".join(f'<div class="check">{chk}<p>{a} <span class="g">→ {b}</span></p></div>' for a, b in rows) + "</div>",
              "The brief asks for a context that justifies a lakehouse, and ours has all five needs. The monthly files arrive "
              "in batches. The meter can re-send a corrected value. In July the data owner added a column, PV_imputed. "
              "The indoor sensor sits in an occupied office, so its readings reveal when someone is there: they may have to be erased. "
              "And every number in a report must be traceable to the version that produced it."))

    # 04 architecture (workflow pattern)
    def b(x, y, w, h, t, sub="", hot=False, dash=False):
        st = f'stroke="{ACC}" stroke-width="5" fill="{ACC_FILL}"' if hot else f'stroke="{INK}" stroke-width="3" fill="#FFFFFF"'
        if dash:
            st += ' stroke-dasharray="9 8"'
        col = ACC if hot else INK
        s = (f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="14" {st}/>'
             f'<text x="{x + w / 2}" y="{y + (h / 2 if not sub else h / 2 - 6) + 10}" text-anchor="middle" font-family="{K}" font-weight="700" font-size="30" fill="{col}">{t}</text>')
        if sub:
            s += f'<text x="{x + w / 2}" y="{y + h / 2 + 30}" text-anchor="middle" font-family="{M}" font-size="17" fill="{SOFT}">{sub}</text>'
        return s

    def ar(x1, y1, x2, y2, dash=False, label=""):
        d = ' stroke-dasharray="8 7"' if dash else ""
        import math
        a = math.atan2(y2 - y1, x2 - x1)
        hx1, hy1 = x2 - 13 * math.cos(a - 0.45), y2 - 13 * math.sin(a - 0.45)
        hx2, hy2 = x2 - 13 * math.cos(a + 0.45), y2 - 13 * math.sin(a + 0.45)
        s = (f'<line x1="{x1}" y1="{y1}" x2="{x2}" y2="{y2}" stroke="{INK}" stroke-width="3"{d}/>'
             f'<path d="M{hx1:.0f} {hy1:.0f} L{x2} {y2} L{hx2:.0f} {hy2:.0f}" fill="none" stroke="{INK}" stroke-width="3"/>')
        if label:
            s += f'<text x="{(x1 + x2) / 2}" y="{(y1 + y2) / 2 - 10}" text-anchor="middle" font-family="{K}" font-size="20" fill="{GREY}">{label}</text>'
        return s

    arch = (f'<svg width="1120" height="560" viewBox="0 0 1120 560" aria-label="Architecture: 8 monthly CSV files and the iSolarCloud API through Redpanda feed Bronze tables; Bronze to Silver with quarantine and the site dimension; Silver to Gold; Gold read by DuckDB and Superset; all Delta tables on SeaweedFS; governance tables record lineage, quality and the catalog">'
            + f'<rect x="230" y="20" width="560" height="440" rx="20" fill="none" stroke="{LINE}" stroke-width="3" stroke-dasharray="12 10"/>'
            + f'<text x="510" y="52" text-anchor="middle" font-family="{K}" font-size="24" fill="{GREY}">Delta tables on SeaweedFS (S3)</text>'
            + b(10, 80, 180, 80, "8 CSV", "Jan–Aug 2026") + b(10, 250, 180, 80, "iSolarCloud", "API · 5 min")
            + b(10, 380, 180, 70, "Redpanda", "pv.raw")
            + b(260, 80, 150, 80, "Bronze", "pv_hourly") + b(260, 250, 150, 80, "Bronze", "pv_live")
            + b(450, 80, 150, 80, "Silver", "pv_hourly") + b(450, 200, 150, 70, "quarantine", "", dash=True)
            + b(450, 300, 150, 70, "dim_site")
            + b(630, 80, 140, 80, "Gold", "3 marts", hot=True)
            + b(860, 80, 230, 80, "DuckDB", "8 SQL questions") + b(860, 250, 230, 80, "Superset", "dashboard")
            + b(260, 470, 530, 70, "governance: lineage · quality · catalog", dash=True)
            + ar(190, 120, 258, 120) + ar(100, 330, 100, 378) + ar(190, 415, 258, 300)
            + ar(410, 120, 448, 120) + ar(525, 160, 525, 198, dash=True) + ar(600, 120, 628, 120)
            + ar(770, 120, 858, 120) + ar(975, 160, 975, 248)
            + ar(525, 440, 525, 468, dash=True)
            + "</svg>")
    S.append(("architecture", head("Architecture", 'Three layers, <span class="hl">one SQL engine</span>, all on a laptop')
              + f"""<div class="wf"><div class="shot a2">{arch}</div>
<div class="decisions"><p class="dec-cap a3">what we chose</p>
<div class="dec a3"><div class="num"><p>1</p></div><p class="txt"><span class="hl">Delta</span> tables<br>on S3 storage</p></div>
<div class="dec a3"><div class="num"><p>2</p></div><p class="txt"><span class="hl">DuckDB</span> for<br>every query</p></div>
<div class="dec a4"><div class="num"><p>3</p></div><p class="txt">one <span class="hl">writer</span><br>per table</p></div></div></div>""",
              "The batch path: eight monthly CSV files land in Bronze, partitioned by batch. Silver cleans, checks and deduplicates them, "
              "sends failed rows to a quarantine table and joins a site dimension. Gold holds three business marts, rebuilt month by month. "
              "DuckDB answers the eight questions, and Superset reads a read-only snapshot. The stream path: a poller calls the iSolarCloud API "
              "every five minutes, publishes to Redpanda, and a writer merges new readings into a separate Bronze table. "
              "Governance tables log lineage and quality, and a catalog is generated by scanning the bucket."))

    # 05 technical choices
    choices = [("Delta Lake 1.6.6", "ACID, versions, MERGE, constraints, from Python", True),
               ("DuckDB 2.0.0", "SQL in the process, no server", False),
               ("SeaweedFS 4.48", "S3 API in one container", False),
               ("PyArrow 26.0.1", "one memory format between them", False),
               ("partition by batch", "reload a month = one partition", False),
               ("Redpanda · Superset", "Kafka API without a JVM · dashboards", False)]
    S.append(("choices", head("Technical choices", 'Each tool <span class="hl">earns its place</span>')
              + '<div class="cards a2" style="grid-template-columns:repeat(3,1fr)">'
              + "".join(f'<div class="card{" hot" if hot else ""}"><h3>{a}</h3><p>{c}</p></div>' for a, c, hot in choices) + "</div>"
              + '<div class="next a3"><p class="cap">set aside</p><div class="chip"><p>Spark: Java + GBs of memory</p></div>'
                '<div class="chip"><p>MinIO: images no longer published</p></div><div class="chip"><p>plain Parquet: no history</p></div></div>',
              "Delta Lake through the deltalake library gives us transactions, versions and time travel, MERGE, CHECK constraints and "
              "schema evolution without Java. DuckDB runs SQL inside Python and reads Arrow tables without copying them. SeaweedFS gives "
              "an S3 API in a single container. Bronze is partitioned by batch, so one month is one partition: reloading it is skipped, "
              "replacing it touches nothing else. Silver and Gold are partitioned by month, so Gold rewrites only the month that changed. "
              "Spark was set aside because it needs Java and several gigabytes of memory; MinIO because its community images are no longer published."))

    # 06 limits and risks
    risks = [("volume", "a stream makes many small files → OPTIMIZE + Z-order", False),
             ("write concurrency", "conditional commits → checked at start, alerted", False),
             ("security", "local, no TLS → secrets only in .env, never in git", False),
             ("VACUUM", "0 h retention deletes the history too → only for erasures, logged", True),
             ("data", "live API returns no values · panel tilt unknown", False)]
    S.append(("risks", head("Limits and risks", 'What could break, and <span class="hl">what we did</span>')
              + '<div class="rules a2" style="width:100%;margin-top:34px">'
              + "".join(f'<div class="rule-row{" danger" if d else ""}"><p><span class="k">{a}</span> · {b}</p></div>' for a, b, d in risks) + "</div>",
              "Volume: the data is small, 5,832 rows, but a live feed every five minutes creates many small files; demo 6 compacts them. "
              "Concurrency: delta-rs writes each commit file with If-None-Match, and SeaweedFS refuses the second writer of a version, "
              "so delta-rs retries instead of overwriting: four writers racing a hundred commits lost none. Every writing job checks "
              "this at start and the health check alerts if the store stops refusing. A file lock still runs the batch jobs one at a "
              "time, so OPTIMIZE never fails a running MERGE with a conflict. Security: everything is local, without TLS; secrets live only in "
              "the .env file, which git ignores. VACUUM with zero retention deletes the files of every older version, so time travel before an "
              "erasure is lost: we run it only for erasure requests and log each one. Data limits: the live API answers with timestamps but no "
              "values for this microinverter, and the panel tilt is unknown."))

    # 07 sources (no licence row)
    S.append(("sources", head("The data", 'One plant export, <span class="hl">one live API</span>')
              + f"""<div class="two a2">
<div class="card"><h3>Plant export</h3><p>Faculty of Sciences of Sfax · inverter + weather station + air-quality sensor</p>
<p class="m">01/01/2026 – 31/08/2026 · hourly<br>8 CSV files · 5,832 rows · 25 → 26 columns</p></div>
<div class="card"><h3>Sungrow iSolarCloud OpenAPI</h3><p>live inverter readings, polled every 5 minutes</p>
<p class="m">gateway.isolarcloud.com.hk<br>119 readings collected · values empty</p></div></div>
<div class="next a3"><p class="cap" style="width:170px">columns used</p>
<div class="badge"><p>PV 1 · PV 2 · total</p></div><div class="badge"><p>radiation</p></div><div class="badge"><p>temperature</p></div>
<div class="badge"><p>rain</p></div><div class="badge"><p>PM10</p></div><div class="badge"><p>indoor sensor</p></div></div>
<p class="cap a4" style="margin-top:26px">full dictionary: docs/data-dictionary.md · PV empty 43 % of the time (night) · rain is a running total per event</p>""",
              "The batch source is the plant's hourly export, merged with the on-site weather station and the air-quality sensor, "
              "from January to August 2026: eight CSV files, 5,832 rows, 25 columns, and 26 from July when PV_imputed appears. "
              "The live source is the Sungrow iSolarCloud OpenAPI, polled every five minutes; it returned 119 readings, all without values. "
              "Profiling found that PV is empty 43 percent of the time, at night, and that the rain column is a running total per rain event, "
              "so Silver derives the hourly rain. The full column dictionary is in the repository."))

    # 08 bronze (clean pattern)
    bar = f"""<svg width="900" height="200" viewBox="0 0 900 200" aria-label="Bar of 8 batches: 6 in schema v1, 2 in schema v2 with PV_imputed">
<rect x="2" y="10" width="670" height="100" rx="14" fill="#FFFFFF" stroke="{INK}" stroke-width="3"/>
<rect x="672" y="10" width="226" height="100" rx="14" fill="{ACC_FILL}" stroke="{ACC}" stroke-width="4"/>
<text x="337" y="74" text-anchor="middle" font-family="{K}" font-weight="700" font-size="40" fill="{INK}">6 batches · schema v1</text>
<text x="785" y="74" text-anchor="middle" font-family="{K}" font-weight="700" font-size="40" fill="{ACC}">2 · v2</text>
<text x="337" y="160" text-anchor="middle" font-family="{K}" font-size="30" fill="{SOFT}">January – June</text>
<text x="785" y="160" text-anchor="middle" font-family="{K}" font-size="30" fill="{SOFT}">July – August</text></svg>"""
    S.append(("bronze", head("Bronze", 'Every batch kept <span class="hl">as it came</span>')
              + pipe([("monthly CSV", "typed read"), ("+ 4 columns", "_batch_id · _source_file"), ("APPEND", "partition by batch")],
                     cls="pipe clean-pipe a2", w=420, h=128)
              + f"""<div class="clean-row"><div class="split a3"><p class="cap">bronze/pv_hourly · 5,832 rows · versions 0 to 7</p>{bar}</div>
<div class="example a4" style="width:620px"><p class="cap">older rows, new column</p>
<div class="bub final"><p style="font-size:40px">PV_imputed = null, not 0</p></div>
<p class="note">null means <span class="hl">unknown</span>: nobody recorded it before July</p></div></div>""",
              "Each monthly file is read with an explicit schema, gets four technical columns, _source_file, _ingested_at, _batch_id and "
              "_schema_version, and is appended as one partition. Reloading a known batch is skipped. Names are normalised to snake_case in Silver. "
              "In July the new column arrives; the append uses schema merge, and the older rows read null. We chose null rather than 0 "
              "because before July nobody recorded whether a value had been filled in: 0 would claim they were all measured."))

    # 09 silver
    sbar = f"""<svg width="900" height="200" viewBox="0 0 900 200" aria-label="Bar of 5,832 hours: 5,731 in Silver, 101 in quarantine">
<rect x="2" y="10" width="846" height="100" rx="14" fill="#FFFFFF" stroke="{INK}" stroke-width="3"/>
<rect x="848" y="10" width="50" height="100" rx="8" fill="{ALERT_FILL}" stroke="{ALERT}" stroke-width="4"/>
<text x="420" y="74" text-anchor="middle" font-family="{K}" font-weight="700" font-size="44" fill="{INK}">5,731 hours in Silver</text>
<text x="873" y="160" text-anchor="middle" font-family="{K}" font-weight="700" font-size="30" fill="{ALERT}">101</text>
<text x="420" y="160" text-anchor="middle" font-family="{K}" font-size="30" fill="{SOFT}">quarantined, never dropped: 1.73 %</text></svg>"""
    S.append(("silver", head("Silver", 'One clean row per hour, <span class="hl">bad rows kept aside</span>')
              + pipe([("dedup", "site_id + ts_utc"), ("7 rules", "as SQL"), ("MERGE", "new batches only")],
                     cls="pipe clean-pipe a2", w=420, h=128)
              + f"""<div class="clean-row"><div class="split a3"><p class="cap">what Silver keeps</p>{sbar}</div>
<div class="example a4" style="width:620px"><p class="cap">failures by rule</p>
<p class="note" style="font-size:34px">61 PV missing in daylight<br>36 V × I ≠ power<br>3 rain spikes · 1 PV without sun</p>
<p class="cap" style="margin-top:8px">+ reference dimension silver/dim_site</p></div></div>""",
              "Silver deduplicates on site and UTC time, keeping the latest Bronze row for each hour, adds derived columns such as UTC time, month, "
              "hourly rain and an air-quality flag, and applies seven quality rules written as SQL. A row that fails any rule goes to the quarantine "
              "table with the names of the rules it failed: 101 rows, 1.73 percent. Silver is incremental: only Bronze batches it has not seen are "
              "processed, and MERGE inserts only new keys, so a replay adds nothing. The reference dimension dim_site describes the plant."))

    # 10 gold
    marts = [("daily_yield", "one row per day", "energy · peak · insolation · outage flag", "243 rows", False),
             ("weather_vs_pv", "month × sun × temperature", "output per W/m² by band", "80 rows", False),
             ("performance_ratio", "one row per month", "PR · availability · quality counts", "8 rows", True)]
    S.append(("gold", head("Gold", 'Three marts, rebuilt <span class="hl">one month at a time</span>')
              + '<div class="cards a2" style="grid-template-columns:repeat(3,1fr)">'
              + "".join(f'<div class="card{" hot" if h else ""}"><h3>{a}</h3><p>{g}</p><p>{c}</p><p class="m">{r}</p></div>' for a, g, c, r, h in marts)
              + "</div>"
              + f'<div class="next a3"><p class="cap" style="width:220px">when July arrives</p><div class="badge"><p>overwrite WHERE month = \'2026-07\'</p></div>'
                f'<div class="chip"><p>other months untouched</p></div></div>',
              "Gold has three marts computed with DuckDB. daily_yield has one row per day, with energy, peak power, insolation and an outage flag. "
              "weather_vs_pv groups hours by month, radiation band and temperature band, to compare output at equal sunlight. performance_ratio "
              "has one row per month with the performance ratio, availability and data-quality counts. Each mart is partitioned by month and "
              "rewritten with an overwrite limited to the month that changed."))

    # 11 rejection rates
    rej = [1.08, 3.72, 0.13, 3.61, 0.13, 0.69, 2.28, 2.42]
    S.append(("rejects", head("Rejection rates", '<span class="hl">1.73 %</span> rejected, and we know why')
              + f'<div class="frame-w a2" style="width:1100px">{bars(rej, ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug"], w=1076, h=360, alert=(1, 3), fmt="{:.2f} %", hi=4.6)}</div>'
              + '<div class="next a3"><div class="chip" style="border-color:#C8433A"><p><span class="stamp">outages</span> Feb · Apr: sun, no PV</p></div>'
                '<div class="chip"><p>Jul · Aug: V × I after processing</p></div><div class="badge"><p>logged in governance/quality</p></div></div>',
              "Rejection rate per batch, quarantined over loaded. February and April are highest, 3.7 and 3.6 percent: these are the inverter outages, "
              "sunny hours with no PV reading. July and August, 2.3 and 2.4 percent, are mostly hours where voltage times current does not match the "
              "reported power, after the data owner's processing. The rates come from the quality log: one row per batch and rule."))

    # 12–15 scenarios
    M8 = ["J", "F", "M", "A", "M", "J", "J", "A"]
    sc = [
        ("Q1", "Monthly energy", bars([100.8, 101.6, 112.0, 131.0, 146.7, 144.2, 143.6, 140.8], M8, hot=(4,), fmt="{:.0f}"),
         "SELECT month, energy_kwh, … FROM performance_ratio", '<span class="hl">1,021 kWh</span> in 8 months · 3.3 → 4.8 kWh/kWp/day',
         "quarantined hours count as 0",
         "Q1. Production rises from 101 kWh in January to 147 in May, then stays near 141 to 144. Per kWp, 3.3 kWh a day in winter and 4.5 to 4.8 in summer. "
         "Insolation tripled from January to June but energy rose only 43 percent: the tilted panels catch the low winter sun better than the flat sensor measures it. "
         "Limit: hours in quarantine count as no production, so February and April are slightly underestimated."),
        ("Q2", "Best and worst days", bars([4.80, 5.27, 5.56, 5.53, 5.60, 5.27, 5.36, 4.97], M8, hot=(4,), fmt="{:.1f}"),
         "row_number() OVER (PARTITION BY month …)", 'a clear day: <span class="hl">5 – 5.6 kWh</span>, all year',
         "one day per extreme",
         "Q2. The chart shows each month's best day: about 5 to 5.6 kWh, whatever the season. Worst days in winter are overcast, 0.77 kWh on 4 January, "
         "while in summer even the worst day gives over 3 kWh. Two worst days are 0 kWh, on 25 February and 5 April: inverter outages, not weather. "
         "Limit: one day per extreme; a partial outage can make a day the worst for the wrong reason."),
        ("Q3", "Heat at equal sunlight", bars([0.867, 0.843, 0.812, 0.783], ["600 · 20°", "600 · 30°", "800 · 20°", "800 · 30°"], hot=(1, 3), fmt="{:.3f}", lo=0.7, hi=0.9),
         "FROM weather_vs_pv WHERE radiation 400–800", 'about <span class="hl">−3 %</span> from 20–30 °C to 30–40 °C',
         "air, not panel temperature",
         "Q3. Output per unit of sunlight, at 600 and 800 watts per square metre, for two temperature bands. Going from 20–30 to 30–40 degrees costs about 3 percent, "
         "which matches the known loss of silicon panels with heat. At 400 watts the trend reverses, because those are morning and evening hours where the sun angle dominates. "
         "Limit: air temperature, not panel temperature; April to August only; few hours above 800."),
        ("Q4", "Dust (PM10)", bars([0.976, 1.009, 1.026], ["cleanest", "middle", "dustiest"], hot=(2,), fmt="{:.3f}", lo=0.9, hi=1.06),
         "ntile(3) OVER (PARTITION BY month ORDER BY pm10)", 'no loss: dusty days yield <span class="hl">+2.6 %</span>',
         "airborne dust ≠ dust on panels",
         "Q4. Days are split into thirds by PM10 within each month, and each day's yield is compared with its month's median. The dustiest third yields 2.6 percent more, not less: "
         "dusty days in Sfax are often dry and clear, so sunlight wins. Limit: PM10 is measured in the air; soiling on the panels and cleaning dates are not recorded."),
        ("Q5", "Rainy against dry days", bars([0.962, 0.811], ["dry · 200 days", "rainy · 34 days"], hot=(1,), fmt="{:.3f}", lo=0.6, hi=1.05),
         "CASE WHEN rain_mm >= 1 THEN 'rainy' …", 'rainy days: <span class="hl">−19 %</span> vs the month',
         "rain counter unit unconfirmed",
         "Q5. Rainy days, at least 1 millimetre, produce 19 percent less than their month's median. The cause is the cloud: rainy days get 3.4 kWh per square metre of sunlight against 4.7 on dry days. "
         "Limit: the rain gauge reports a running total per event, and its unit and reset are not confirmed."),
        ("Q6", "Inverter outages", bars([3, 4, 9, 9, 3, 11, 11, 3, 3], ["2/1", "23/2", "24/2", "25/2", "26/2", "4/4", "5/4", "6/4", "5/6"], alert=(2, 3, 5, 6), fmt="{:d} h"),
         "WHERE inverter_outage OR ratio < 0.5 × median", '<span class="hl">9 days</span>, 4 with no production at all',
         "a logger failure looks the same",
         "Q6, our key scenario. The bars are the sunny hours with no PV reading on each flagged day. Nine days, in two main episodes, 23 to 26 February and 4 to 6 April; "
         "the four red days produced nothing despite the sun. No other day ran below half its month's normal yield: when the inverter works, it works well. "
         "Limit: an outage is inferred from missing readings, so a logger or network failure would look the same."),
        ("Q7", "Data reliability", bars([98.3, 89.9, 100, 92.5, 100, 99.2, 99.7, 99.1], M8, alert=(1, 3), fmt="{:.0f}", lo=80, hi=102),
         "SELECT month, availability, … FROM performance_ratio", '<span class="hl">6 of 8</span> months ≥ 98 % measured',
         "imputation method unknown",
         "Q7. The share of daylight hours that were measured, per month. Six months are at 98 percent or more; February and April fall to 90 and 92.5 because of the outages. "
         "July and August hold 37 values filled in by the data owner, flagged in Silver. Limit: daylight hours only, and the imputation method is not documented."),
        ("Q8", "Performance ratio", bars([1.69, 1.46, 1.14, 0.93, 0.85, 0.78, 0.81, 0.86], M8, hot=(0,), fmt="{:.2f}", hi=1.95, ref=1.0, ref_label="PR = 1"),
         "SELECT month, pr_ghi FROM performance_ratio", 'above 1 in winter: <span class="hl">flat sensor</span>, tilted panels',
         "needs the panel tilt",
         "Q8. A real performance ratio cannot exceed 1, yet January reaches 1.69. The sensor measures radiation on a flat surface while the panels are tilted, "
         "and in winter a tilted panel receives much more than the flat sensor. From April the values, 0.78 to 0.93, are plausible. "
         "Limit: a true performance ratio needs the radiation on the panel plane, so the tilt and azimuth of the panels."),
    ]
    titles = [("Monthly energy, best days", "Q1 · Q2"), ("Heat and dust", "Q3 · Q4"),
              ("Rain and outages", "Q5 · Q6"), ("Reliability and PR", "Q7 · Q8")]
    for k in range(4):
        a, bq = sc[2 * k], sc[2 * k + 1]
        title, tag = titles[k]
        S.append((f"scenarios-{k + 1}", head(title, f'Scenarios <span class="hl">{tag}</span>: question, SQL, result, limit')
                  + f'<div class="two">{panel(*a[:6], cls="a2")}{panel(*bq[:6], cls="a3")}</div>',
                  a[6] + " " + bq[6]))

    # demos: one slide each (diagram on top, real output left, why it matters right)
    demos = [
        ("Schema evolution", 'A new column is <span class="hl">refused unless asked for</span>',
         [("v0", "June batch|no column", ""), ("✗", "append July|refused", "alert"), ("v1", "schema merge|+ PV_imputed", "hot"),
          ("null", "June rows|720 / 720", "")],
         """Demo 1: schema evolution
  v0 = batch 2026-06
       PV_imputed in schema: False
  append 2026-07 without schema_mode:
       rejected (SchemaMismatchError)
  append 2026-07 with schema_mode='merge':
       PV_imputed in schema: <b>True</b> (v1)
  June rows read PV_imputed = null: <b>720/720</b>""",
         "Why null, not 0", "Before July nobody recorded whether a value was filled in. Null says unknown; 0 would claim every value was measured.",
         "Appending the July batch without schema merge is refused with a SchemaMismatchError, so a silent schema change cannot slip into Bronze. "
         "With schema merge, the new column PV_imputed is added in version 1, and the 720 June rows read null. July has 22 imputed hours. "
         "We chose null rather than 0 because before July nobody recorded whether a value had been filled in."),
        ("Correction by MERGE", 'One hour corrected, <span class="hl">audited and compared</span>',
         [("B", "Bronze|correction batch", ""), ("S", "Silver|MERGE", "hot"), ("G", "Gold|April recomputed", ""),
          ("⇄", "time travel|v0 vs v1", "")],
         """Demo 2: correction by MERGE + audit
  bronze: batch 2026-04-corr appended, v1
  silver: MERGE on site_id + ts_utc
    2026-04-01 09:00  pv_total_w
    477.5 -> <b>429.75</b>  (1 row updated)
  history: MERGE | ticket=DEMO-2
  gold: April energy
    v0 130.975 kWh -> now <b>130.927 kWh</b>""",
         "Audit trail", "The commit carries the reason and the ticket, and version 0 still holds the old value: nothing is overwritten silently.",
         "The meter re-sends 1 April at 09:00 with a corrected reading, 10 percent lower. The correction is a batch of its own: it is appended to Bronze, "
         "cleaned by the same Silver transform and MERGEd into Silver on site and time, with a reason and a ticket in the commit metadata. Gold recomputes April. "
         "Time travel compares before and after: 477.5 against 429.75 watts for the hour, and 130.975 against 130.927 kWh for the month."),
        ("GDPR erasure", 'Erased from <span class="hl">every layer</span>, then from the history',
         [("v0", "12 May|24 rows", ""), ("v1", "DELETE|0 rows", "hot"), ("v0 ?", "still readable|time travel", "alert"),
          ("✗", "VACUUM|v0 gone", "hot")],
         """Demo 3: GDPR erasure + VACUUM + register
           before  after  in v0  v0 after VACUUM
  bronze       24      0     24  <b>False</b>
  silver       24      0     24  <b>False</b>
  gold          1      0      1  <b>False</b>
  register: 1 request logged for 3 tables""",
         "DELETE is not erasure", "Old versions keep the rows until VACUUM removes their files. Each erasure is logged in a register (GDPR article 17).",
         "The indoor sensor sits in an occupied office: its readings reveal when someone is there. An erasure request covers 12 May. "
         "DELETE removes the 24 hourly rows from Bronze and Silver and the daily row from Gold, but version 0 still holds them: time travel can read them. "
         "VACUUM with zero retention removes the old files, and version 0 can no longer be read. The request is logged in an erasure register."),
        ("CHECK constraint", 'A bad row is refused, <span class="hl">and nothing is written</span>',
         [("v0", "743 rows|pv_total_w ≥ 0", ""), ("−5 W", "append|one bad row", "alert"), ("✗", "write|refused", "alert"),
          ("v0", "still 743|no new version", "hot")],
         """Demo 4: CHECK constraint
  constraint pv_total_non_negative:
    pv_total_w >= 0
  append a row with pv_total_w = -5:
    DeltaError: 1 rows failed
    validation check
  no new version: <b>True</b>
  rows 743 (= 743)""",
         "Atomicity", "The whole write fails: not one row lands and no version is created, so readers never see half a commit.",
         "We add a CHECK constraint to the table: pv_total_w must be at least 0. Then we try to append a row with minus 5 watts. "
         "Delta refuses the whole write: one row failed validation, no row is written and no version is created. The table still has 743 rows."),
        ("History and time travel", 'Every version is <span class="hl">still there</span>',
         [("v0", "WRITE|744 rows", ""), ("v1", "WRITE|1,416", ""), ("v2", "WRITE|2,160", ""), ("v3", "RESTORE|744 rows", "hot")],
         """Demo 5: history + time travel
  history: v0 WRITE · v1 WRITE · v2 WRITE
  rows per version:
    v0 744 · v1 1,416 · v2 2,160
  as of the timestamp after batch 1:
    744 rows
  RESTORE to v0 -> new version <b>v3</b>
    744 rows""",
         "The log explains itself", "Each version records its operation and metrics; even RESTORE is a new version, so nothing is lost.",
         "The transaction log lists every version with its operation and metrics: three writes with 744, 1,416 and 2,160 rows. "
         "We read the table as of a version and as of a timestamp, then RESTORE version 0, which creates version 3 with 744 rows."),
        ("OPTIMIZE + Z-order", '32 small files become <span class="hl">3</span>, same data',
         [("30", "micro-batch|appends", ""), ("32", "small|files", "alert"), ("Z", "OPTIMIZE|z-order", "hot"), ("3", "files|same totals", "hot")],
         """Demo 6: OPTIMIZE + Z-order
  30 micro-batch appends over 3 months
    -> 32 files
  OPTIMIZE z_order(ts_utc,
                   solar_radiation_wm2)
    removed 32, added 3 -> <b>3 files</b>
  same rows and totals before/after: <b>True</b>""",
         "Why it matters", "The live stream writes every 5 minutes and leaves many small files; compaction keeps reads fast without changing the data.",
         "Thirty micro-batch appends over three months leave 32 small files, like the live stream would. OPTIMIZE with a Z-order on time and radiation "
         "rewrites them as 3 files, one per month, and the rows and totals are the same before and after."),
    ]
    how = [
        ("demo_1_schema_evolution.py", """# 1. June batch: no PV_imputed column
write_deltalake(uri, june)
# 2. July without schema evolution: refused
write_deltalake(uri, july, mode="append")
#    -> SchemaMismatchError
# 3. July with schema evolution
write_deltalake(uri, july, mode="append",
                schema_mode="merge")"""),
        ("demo_2_merge_correction.py", """# 1. Bronze: append the correction batch
write_deltalake(bronze, correction, mode="append")
# 2. Silver: same transform, MERGE on the key
fixed, bad, _ = silver.transform(bronze_all, batches=[BATCH])
silver_dt.merge(source=fixed, predicate=
    "t.site_id = s.site_id AND t.ts_utc = s.ts_utc",
    commit_properties=CommitProperties(custom_metadata=
        {"reason": REASON, "ticket": "DEMO-2"}),
).when_matched_update_all().execute()
# 3. Gold: overwrite April only
write_deltalake(gold, april, mode="overwrite",
                predicate="month = '2026-04'")"""),
        ("demo_3_gdpr_vacuum.py", """for layer in (bronze, silver, gold):
    dt.delete("CAST(ts_local AS DATE) = '2026-05-12'",
        commit_properties=CommitProperties(custom_metadata=
            {"reason": "GDPR erasure request", "ticket": "DEMO-3"}))
    DeltaTable(uri, version=0)     # still readable
    dt.vacuum(retention_hours=0, dry_run=False,
              enforce_retention_duration=False)
    DeltaTable(uri, version=0)     # FileNotFoundError
# one row per table in the register
write_deltalake(register, rows, mode="append")"""),
        ("demo_4_check_constraint.py", """# 1. add the constraint to the table
dt.alter.add_constraint(
    {"pv_total_non_negative": "pv_total_w >= 0"})
# 2. try to append one bad row
bad[0]["pv_total_w"] = -5.0
write_deltalake(uri, pa.Table.from_pylist(bad),
                mode="append")
#    -> DeltaError: 1 rows failed validation check
dt.version()      # unchanged: no new version"""),
        ("demo_5_time_travel.py", """for b in BATCHES[:3]:            # 3 writes: v0, v1, v2
    load_batch(b, uri=uri)
dt.history()                     # version, operation, metrics
DeltaTable(uri, version=1)       # read by version
dt.load_as_version(timestamp)    # read by timestamp
dt.restore(0)                    # a new version, v3"""),
        ("demo_6_optimize_zorder.py", """for i in range(30):              # 30 micro-batches
    write_deltalake(uri, data.slice(i * size, size),
        mode="append", partition_by=["month"])
len(dt.file_uris())              # 32 small files
dt.optimize.z_order(["ts_utc", "solar_radiation_wm2"])
len(dt.file_uris())              # 3 files"""),
    ]

    def code(src: str) -> str:
        import html as _h
        out = []
        for line in src.split("\n"):
            e = _h.escape(line, quote=False)
            if "#" in e:
                i = e.index("#")
                e = e[:i] + f'<span class="c">{e[i:]}</span>'
            out.append(e)
        return "\n".join(out)

    for i, (name, sub, steps, out, why_h, why, note) in enumerate(demos, 1):
        f, src = how[i - 1]
        S.append((f"demo-{i}", head(f"Demo {i} · {name}", sub)
                  + f'<div class="a2" style="margin-top:6px">{versions(steps, w=1660, h=200)}</div>'
                  + f'<div class="demo-row"><div class="a3"><p class="blk">HOW · <span>src/solarskies/demos/{f}</span></p>'
                  + f'<pre class="term code">{code(src)}</pre></div>'
                  + f'<div class="a3"><p class="blk">RESULT · <span>python -m solarskies.demos {i}</span></p><pre class="term">{out}</pre></div></div>'
                  + f'<p class="why a4"><b>{why_h}.</b> {why}</p>', note))

    # 19 governance (proof pattern)
    S.append(("governance", head("Governance", 'Every write <span class="hl">leaves a trace</span>')
              + '<div class="stats">'
                '<div class="stat a2"><p class="big">26</p><p class="lbl">lineage rows</p><p class="src">table@version → table@version</p></div>'
                '<div class="stat a3"><p class="big">56</p><p class="lbl">quality rows</p><p class="src">7 rules × 8 batches</p></div>'
                '<div class="stat hot a4"><p class="big">79</p><p class="lbl">tests pass</p><p class="src">one suite per task</p></div></div>'
                '<div class="next a4"><p class="cap">also</p><div class="badge"><p>catalog generated</p></div>'
                '<div class="badge"><p>docs/catalog.md</p></div><div class="badge"><p>erasure register</p></div></div>',
              "Governance has three tables. Lineage gets one row per write: which version of which table produced which version of which table, "
              "with the batches and the row count. The quality log has one row per batch and rule: rows checked, rows failed, percent. The catalog is "
              "generated by scanning the bucket: schema, version, rows, files, partitions and constraints, also written to docs/catalog.md. "
              "79 automated tests cover every task, from idempotent loading to the six demos and the dashboard."))

    # 20 conclusion (proof pattern)
    S.append(("conclusion", head("Conclusion", 'Eight months of a solar plant, <span class="hl">rebuilt with one command</span>')
              + '<div class="stats">'
                '<div class="stat a2"><p class="big">1,021</p><p class="lbl">kWh, Jan–Aug</p><p class="src">101 – 147 per month</p></div>'
                '<div class="stat hot a3"><p class="big">9</p><p class="lbl">outage days found</p><p class="src">the main loss, not weather</p></div>'
                '<div class="stat a4"><p class="big">1.73%</p><p class="lbl">rows quarantined</p><p class="src">never dropped</p></div></div>'
                '<div class="next a4"><p class="cap">next</p><div class="chip"><p>live values (OAuth)</p></div>'
                '<div class="chip"><p>true PR: panel tilt</p></div><div class="chip"><p>outage alerts</p></div></div>'
                '<p class="cap a4" style="margin-top:22px">sources: plant export, Faculty of Sciences of Sfax · Sungrow iSolarCloud OpenAPI</p>',
              "In short: the batch and live data of the plant become versioned, quality-checked tables and SQL answers, with open-source tools and no JVM. "
              "The plant produced 1,021 kWh from January to August. Outages, not weather, cost the most: nine days. 1.73 percent of the hours were "
              "quarantined, never silently dropped. Next steps: OAuth access for live values, the panel geometry for a true performance ratio, and alerts on outages."))

    # thank you (same look as the title slide)
    sun = (f'<svg width="460" height="460" viewBox="0 0 300 300" aria-label="A sketched sun">'
           f'<circle cx="150" cy="150" r="78" fill="{ACC_FILL}" stroke="{ACC}" stroke-width="5"/>'
           f'<g stroke="{INK}" stroke-width="4" stroke-linecap="round">'
           + "".join(f'<line x1="{150 + 100 * c:.0f}" y1="{150 + 100 * s:.0f}" x2="{150 + 132 * c:.0f}" y2="{150 + 132 * s:.0f}"/>'
                     for c, s in [(1, 0), (-1, 0), (0, 1), (0, -1), (.707, .707), (-.707, .707), (.707, -.707), (-.707, -.707)])
           + "</g></svg>")
    S.append(("thanks", f"""<div class="ts">
<div class="ts-left">
<p class="ts-kick a1">SOLARSKIES · DATA LAKEHOUSE</p>
<h1 class="ts-title a1">Thank <span>you</span></h1>
<div class="rule a1" style="width:640px"></div>
<p class="ts-pitch a2">Questions? The code, the guide and the demo video are in the repository.</p>
<div class="ts-team a3">{members}</div>
<p class="ts-meta a3">github.com/MohamedYassineAbid/SolarSkies</p>
</div>
<div class="a2" style="margin:20px 60px 0 0">{sun}</div></div>""",
              "Thank you for your attention. We are happy to take questions. Everything shown today is in the repository: "
              "the code, the installation guide for Linux, macOS and Windows, this presentation and the demonstration video. "
              "The annexes that follow hold the generated catalog, the contribution matrix and the AI usage declaration."))

    # annexes
    cat = [("bronze/pv_hourly", 7, "5,832", "_batch_id"), ("bronze/pv_live", 118, "119", "_ingest_date"),
           ("silver/pv_hourly", 2, "5,731", "month"), ("silver/quarantine", 2, "101", "month"), ("silver/dim_site", 0, "1", "–"),
           ("gold/daily_yield", 28, "243", "month"), ("gold/weather_vs_pv", 28, "80", "month"), ("gold/performance_ratio", 28, "8", "month"),
           ("governance/lineage", 25, "26", "–"), ("governance/quality", 2, "56", "–")]
    S.append(("annex-catalog", head("Annex 1 · Catalog", 'Generated by <span class="hl">scanning the bucket</span>')
              + '<table class="sk a2"><tr><th>table</th><th>version</th><th>rows</th><th>partitions</th></tr>'
              + "".join(f'<tr><td class="m">{t}</td><td>{v}</td><td>{r}</td><td class="m">{p}</td></tr>' for t, v, r, p in cat) + "</table>",
              "The catalog as generated by python -m solarskies.governance, which scans the bucket and writes governance/catalog and docs/catalog.md, "
              "with the full schema of each table. Demo tables are left out here."))
    tasks = [("T0 installation", 0), ("T1 data and dictionary", 1), ("T2 Bronze", 0), ("T3 live stream", 0), ("T4 Silver", 1),
             ("T5 Gold", 0), ("T6 six demos", 1), ("T7 governance", 0), ("T8 SQL and Superset", 1), ("T9 installation guide and slides", 0), ("T9 demonstration video", 1)]
    S.append(("annex-contributions", head("Annex 2 · Contributions", 'Who did <span class="hl">what</span>')
              + '<table class="sk a2" style="font-size:26px"><tr><th>task</th><th>Mohamed Yassine Abid</th><th>Ahmed Bensalah</th></tr>'
              + "".join(f'<tr><td>{t}</td><td class="{"hl" if o == 0 else ""}">{"100 %" if o == 0 else "–"}</td>'
                        f'<td class="{"hl" if o == 1 else ""}">{"100 %" if o == 1 else "–"}</td></tr>' for t, o in tasks) + "</table>",
              "Each task was done entirely by the member it was assigned to. Mohamed Yassine Abid: installation, Bronze, the live stream, Gold, governance, the installation guide and the slides. Ahmed Bensalah: the data and its dictionary, Silver, the six demos, the SQL questions and Superset, and the demonstration video."))
    S.append(("annex-ai", head("Annex 3 · AI usage", 'What AI did, and <span class="hl">how we checked it</span>')
              + '<div class="cards a2" style="grid-template-columns:1fr 1fr">'
                '<div class="card"><h3>Tool</h3><p>Claude (Anthropic), through Claude Code, working in the project folder</p></div>'
                '<div class="card"><h3>Used for</h3><p>pipeline code and tests, data profiling, installation guide, these slides, video assembly</p></div>'
                '<div class="card hot"><h3>Checked by running it</h3><p>every number here comes from code we ran: 79 tests, the demo outputs, docs/questions.md</p></div>'
                '<div class="card"><h3>Not delegated</h3><p>problem statement, data source, architecture choices, reading of the results</p></div></div>',
              "We used Claude, an AI coding assistant, through Claude Code. It helped write the pipeline code and its tests, profile the data, and produce the "
              "installation guide, these slides and the video. Every number on these slides comes from code we ran. The problem statement, the data source, "
              "the architecture choices and the interpretation of the results were decided and reviewed by the team."))
    return S


def main() -> None:
    from playwright.sync_api import sync_playwright
    deck = slides()
    (HERE / "slides").mkdir(exist_ok=True)
    for old in (HERE / "slides").glob("*.html"):
        old.unlink()
    order, html_all = [], []
    for i, (sid, body, note) in enumerate(deck, 1):
        h = section(sid, i, body, note)
        (HERE / "slides" / f"{i:02d}-{sid}.html").write_text(h)
        order.append(f"{i:02d}-{sid}")
        html_all.append(h)
    (HERE / "deck.json").write_text(json.dumps({"order": order}, indent=1))
    css = (HERE / "deck.css").read_text() + EXTRA_CSS
    page = HERE / "deck.html"
    page.write_text(f"<!doctype html><html><head><meta charset='utf-8'><style>@page{{size:1920px 1080px;margin:0}}"
                    f"body{{margin:0}}*{{animation:none!important}}{css}</style></head><body>{''.join(html_all)}</body></html>")
    exe = (glob.glob(os.path.expanduser("~/.cache/ms-playwright/chromium_headless_shell-*/*/chrome-headless-shell")) or [None])[0]
    with sync_playwright() as p:
        b = p.chromium.launch(executable_path=exe, args=["--no-sandbox", "--allow-file-access-from-files"])
        pg = b.new_page(viewport={"width": 1920, "height": 1080})
        pg.goto(page.as_uri())
        pg.wait_for_timeout(1000)
        low = pg.evaluate("""() => [...document.querySelectorAll('section')].map((s, i) => {
            const top = s.getBoundingClientRect().top; let m = 0;
            s.querySelectorAll('*').forEach(e => { if (e.closest('.foot') || e.closest('aside')) return;
              const r = e.getBoundingClientRect(); if (r.height) m = Math.max(m, r.bottom - top); });
            return [i + 1, Math.round(m)]; }).filter(x => x[1] > 920)""")
        pg.pdf(path=str(OUT_PDF), width="1920px", height="1080px", print_background=True)
        b.close()
    print(f"-> {OUT_PDF} ({len(deck)} slides)")
    print("content below y 920:", low or "none")


if __name__ == "__main__":
    main()
