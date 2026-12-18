#!/usr/bin/env python3
"""probe_env.py — report local runtime capabilities for the anchored paper-reader Skill."""
from __future__ import annotations

import argparse
import json
import shutil
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import readerlib  # noqa: E402


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--work", default="")
    a = ap.parse_args()
    tools = {n: (shutil.which(n) or "") for n in ["pdftotext", "pdftoppm", "pdftocairo", "pandoc", "soffice", "python3", "git"]}
    mods = {}
    for m in ["fitz", "pypdf", "pdfplumber", "docx", "PIL", "yaml"]:
        try:
            __import__(m)
            mods[m] = True
        except Exception:
            mods[m] = False
    report = {
        "python": sys.version.split()[0], "platform": sys.platform, "tools": tools, "python_modules": mods,
        "server": "stdlib http.server (localhost only); UI is a single UTF-8 text file embedded in reader_server.py",
        "notes": [
            "PDF text extraction: pdftotext, then PyMuPDF, pypdf, pdfplumber; scanned PDFs need OCR (pdf-render/ocr runtime tools).",
            "DOCX: zipfile + ElementTree; no python-docx needed. HTML/JSON/Markdown/TXT supported.",
            "No external frontend build or CDN is used; the reader UI is served locally at 127.0.0.1.",
        ],
    }
    if a.work:
        readerlib.write_json(Path(a.work) / "env_report.json", report)
    print("ENV " + json.dumps({"python": report["python"], "tools": {k: bool(v) for k, v in tools.items()}, "mods": mods}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
