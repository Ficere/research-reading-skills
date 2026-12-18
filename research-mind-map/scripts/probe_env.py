#!/usr/bin/env python3
"""probe_env.py — report local runtime capabilities for the research mind-map Skill."""
from __future__ import annotations

import argparse
import json
import shutil
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import mapcore  # noqa: E402


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--work", default="")
    a = ap.parse_args()
    tools = {n: (shutil.which(n) or "") for n in ["pdftotext", "pdftoppm", "pandoc", "soffice", "libreoffice", "python3", "git"]}
    mods = {}
    for m in ["fitz", "pypdf", "pdfplumber", "docx", "PIL", "yaml"]:
        try:
            __import__(m)
            mods[m] = True
        except Exception:
            mods[m] = False
    report = {
        "python": sys.version.split()[0], "platform": sys.platform, "tools": tools, "python_modules": mods,
        "render_route": "builtin SVG (no browser required) + self-contained HTML; Mermaid/OPML/Markdown outline always written",
        "notes": [
            "Mind map rendering is deterministic pure-Python SVG; no headless browser, graphviz or Pillow needed.",
            "PDF/DOCX material extraction reuses pdftotext/PyMuPDF/pypdf/pdfplumber or zip+XML; scanned PDFs need OCR.",
        ],
    }
    if a.work:
        mapcore.write_json(Path(a.work) / "env_report.json", report)
    print("ENV " + json.dumps({"python": report["python"], "tools": {k: bool(v) for k, v in tools.items()}, "mods": mods}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
