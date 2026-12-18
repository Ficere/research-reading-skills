#!/usr/bin/env python3
"""Probe the runtime: Python version, optional text/PDF modules, CLI tools, /input listing.

Usage: python3 scripts/probe_env.py [--work /app/work] [--input /input] [--out PATH]
Writes env_report.json (default <work>/env_report.json) and prints it.
"""
from __future__ import annotations

import argparse
import importlib.util
import json
import os
import shutil
import sys
from pathlib import Path

MODULES = [
    "pypdf", "PyPDF2", "fitz", "pdfminer", "pdfplumber", "openpyxl",
    "pandas", "numpy", "docx", "yaml", "bs4", "lxml", "PIL",
]
TOOLS = [
    "pdftotext", "pdfinfo", "pdftoppm", "pandoc", "libreoffice", "soffice",
    "tesseract", "magick", "convert", "git", "python3",
]


def probe(work: str, input_dir: str) -> dict:
    in_dir = Path(input_dir)
    files = []
    if in_dir.is_dir():
        for p in sorted(in_dir.rglob("*")):
            if p.is_file() and not any(part.startswith(".") for part in p.relative_to(in_dir).parts):
                files.append(str(p.relative_to(in_dir)))
    return {
        "python": sys.version.split()[0],
        "executable": sys.executable,
        "cwd": os.getcwd(),
        "modules": {m: bool(importlib.util.find_spec(m)) for m in MODULES},
        "tools": {t: shutil.which(t) for t in TOOLS},
        "input_dir": str(in_dir),
        "input_exists": in_dir.is_dir(),
        "input_files": files[:80],
        "work_dir": str(Path(work)),
        "work_writable": _writable(Path(work)),
    }


def _writable(p: Path) -> bool:
    try:
        p.mkdir(parents=True, exist_ok=True)
        t = p / ".write_probe"
        t.write_text("ok", encoding="utf-8")
        t.unlink()
        return True
    except OSError:
        return False


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--work", default="/app/work")
    ap.add_argument("--input", default="/input")
    ap.add_argument("--out", default=None)
    a = ap.parse_args(argv)
    report = probe(a.work, a.input)
    out = Path(a.out) if a.out else Path(a.work) / "env_report.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
