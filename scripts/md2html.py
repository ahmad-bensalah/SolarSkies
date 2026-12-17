"""Markdown (+ front matter) -> print-ready HTML. Used for docs/install-guide.pdf:
    uv run --no-project --with markdown python scripts/md2html.py docs/install-guide.md /tmp/guide.html
    cp docs/architecture.png /tmp/ && chrome --headless --no-pdf-header-footer --print-to-pdf=docs/install-guide.pdf file:///tmp/guide.html
"""
import re
import sys
from pathlib import Path

import markdown

src, out = sys.argv[1], sys.argv[2]
text = Path(src).read_text()
meta = {}
if text.startswith("---"):
    _, fm, text = text.split("---", 2)
    meta = dict(re.findall(r'^(\w+):\s*"?(.*?)"?$', fm, re.M))
body = markdown.markdown(text, extensions=["tables", "fenced_code"])
css = """body{font-family:'DejaVu Sans',Arial,sans-serif;font-size:10.5pt;line-height:1.4;margin:0}@page{size:A4;margin:1.5cm 1.6cm}
h1{font-size:16pt;color:#0b5394;border-bottom:1px solid #0b5394;margin-top:18pt}h2{font-size:13pt;color:#0b5394}
table{border-collapse:collapse;width:100%;margin:6pt 0;font-size:9.5pt}th,td{border:1px solid #999;padding:3pt 5pt;text-align:left}
th{background:#e8eef7}pre{background:#f4f4f4;padding:6pt;font-size:9pt;white-space:pre-wrap}code{font-family:'DejaVu Sans Mono',monospace;font-size:9pt}
img{max-width:100%}blockquote{border-left:3px solid #0b5394;margin-left:0;padding-left:10pt;color:#333}
.cover{text-align:center;margin-top:5cm}.cover h1{border:0;font-size:24pt}"""
cover = f'<div class="cover"><h1>{meta.get("title","")}</h1><p style="font-size:14pt">{meta.get("subtitle","")}</p><p>{meta.get("date","")}</p></div><div style="page-break-after:always"></div>'
Path(out).write_text(f"<!DOCTYPE html><html><head><meta charset='utf-8'><style>{css}</style></head><body>{cover}{body}</body></html>")
