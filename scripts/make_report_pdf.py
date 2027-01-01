"""Export REPORT.md to REPORT.pdf with headless Chrome.

Usage: python scripts/make_report_pdf.py
Needs Google Chrome at the standard Windows path (or set CHROME_PATH).
"""
from __future__ import annotations

import html
import os
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MD = ROOT / "REPORT.md"
HTML = ROOT / "REPORT.html"
PDF = ROOT / "REPORT.pdf"
CHROME = os.environ.get("CHROME_PATH", "C:/Program Files/Google/Chrome/Application/chrome.exe")

STYLE = """
@page { size: A4; margin: 11mm 11mm; }
body { font-family: Georgia, 'Times New Roman', serif; color: #111; font-size: 9.4pt; line-height: 1.30; }
h1 { font-size: 17pt; margin: 0 0 5pt; }
h2 { font-size: 12pt; margin: 9pt 0 3pt; border-bottom: 1px solid #bbb; padding-bottom: 2pt; }
h3 { font-size: 10.5pt; margin: 7pt 0 2pt; }
p { margin: 2pt 0; }
table { border-collapse: collapse; width: 100%; margin: 3pt 0; font-size: 8.2pt; }
th, td { border: 1px solid #999; padding: 2pt 4pt; text-align: left; vertical-align: top; }
th { background: #eee; }
code, pre { font-family: Consolas, monospace; font-size: 8.2pt; background: #f4f4f4; }
pre { padding: 4pt; white-space: pre-wrap; }
li { margin: 1pt 0; }
"""


def inline(text: str) -> str:
    text = html.escape(text)
    text = re.sub(r"`([^`]+)`", r"<code>\1</code>", text)
    text = re.sub(r"\*\*([^*]+)\*\*", r"<strong>\1</strong>", text)
    return text


def to_html(markdown: str) -> str:
    out, i = [], 0
    lines = markdown.splitlines()
    while i < len(lines):
        line = lines[i]
        if line.startswith("```"):
            block = []
            i += 1
            while i < len(lines) and not lines[i].startswith("```"):
                block.append(html.escape(lines[i]))
                i += 1
            out.append("<pre>" + "\n".join(block) + "</pre>")
        elif line.startswith("# "):
            out.append(f"<h1>{inline(line[2:])}</h1>")
        elif line.startswith("## "):
            out.append(f"<h2>{inline(line[3:])}</h2>")
        elif line.startswith("### "):
            out.append(f"<h3>{inline(line[4:])}</h3>")
        elif line.strip().startswith("|") and i + 1 < len(lines) and re.match(r"^\s*\|[\s:|-]+\|\s*$", lines[i + 1]):
            rows = []
            while i < len(lines) and lines[i].strip().startswith("|"):
                rows.append([c.strip() for c in lines[i].strip().strip("|").split("|")])
                i += 1
            head, body = rows[0], rows[2:]
            table = "<table><thead><tr>" + "".join(f"<th>{inline(c)}</th>" for c in head) + "</tr></thead><tbody>"
            for r in body:
                table += "<tr>" + "".join(f"<td>{inline(c)}</td>" for c in r) + "</tr>"
            out.append(table + "</tbody></table>")
            continue
        elif line.startswith("- "):
            items = []
            while i < len(lines) and lines[i].startswith("- "):
                items.append(f"<li>{inline(lines[i][2:])}</li>")
                i += 1
            out.append("<ul>" + "".join(items) + "</ul>")
            continue
        elif line.strip():
            out.append(f"<p>{inline(line)}</p>")
        i += 1
    return (
        "<!doctype html><html><head><meta charset='utf-8'><title>Spend It Right Report</title>"
        f"<style>{STYLE}</style></head><body>" + "\n".join(out) + "</body></html>"
    )


def main() -> int:
    html_text = to_html(MD.read_text(encoding="utf-8"))
    HTML.write_text(html_text, encoding="utf-8")
    if not Path(CHROME).exists():
        print(f"Chrome not found at {CHROME}. Wrote {HTML}. Set CHROME_PATH to export PDF.")
        return 1
    subprocess.run(
        [CHROME, "--headless=new", "--disable-gpu", "--no-pdf-header-footer",
         f"--print-to-pdf={PDF}", HTML.as_uri()],
        check=True, timeout=120,
    )
    print("Wrote", PDF, f"({PDF.stat().st_size} bytes)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
