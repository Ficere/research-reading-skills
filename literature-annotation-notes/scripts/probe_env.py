#!/usr/bin/env python3
"""Probe the runtime: Python, document libraries/tools, OCR/PDF routes, runtime resources."""
from __future__ import annotations

import argparse
import json
import os
import shutil
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from skilllib import write_json  # noqa: E402


def find_resources_yaml():
    for p in (Path("/input/environment/resources.yaml"), Path("/app/environment/resources.yaml"),
              Path("/environment/resources.yaml"), Path.cwd() / "environment/resources.yaml"):
        if p.exists():
            return str(p)
    return ""


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--work", default="/app/work")
    args = ap.parse_args()
    work = Path(args.work)
    work.mkdir(parents=True, exist_ok=True)
    report = {"python": sys.version.split()[0], "python_exe": sys.executable, "tools": {}, "python_modules": {}}
    for tool in ("pdftotext", "mutool", "pdfinfo", "tesseract", "pdftoppm", "unzip", "zip", "libreoffice", "pandoc",
                 "python3", "uv", "pip3"):
        report["tools"][tool] = shutil.which(tool) or ""
    for mod in ("fitz", "pdfplumber", "pypdf", "PyPDF2", "pdfminer", "docx", "openpyxl", "pptx", "PIL",
                "numpy", "pandas", "lxml", "bs4"):
        try:
            __import__(mod)
            report["python_modules"][mod] = True
        except Exception:
            report["python_modules"][mod] = False
    mods = report["python_modules"]
    if mods.get("fitz"):
        pdf_route = "pymupdf"
    elif mods.get("pdfplumber"):
        pdf_route = "pdfplumber"
    elif mods.get("pypdf") or mods.get("PyPDF2"):
        pdf_route = "pypdf"
    elif report["tools"].get("pdftotext"):
        pdf_route = "pdftotext"
    else:
        pdf_route = "pdflite-stdlib-fallback"
    report["pdf_route"] = pdf_route
    report["docx_route"] = "python-docx" if mods.get("docx") else "stdlib-zip-xml"
    report["xlsx_route"] = "openpyxl" if mods.get("openpyxl") else "stdlib-zip-xml"
    report["pptx_route"] = "python-pptx" if mods.get("pptx") else "stdlib-zip-xml"
    report["ocr_route"] = ("pdftoppm+tesseract" if report["tools"].get("pdftoppm") and report["tools"].get("tesseract")
                           else "tesseract" if report["tools"].get("tesseract") else "runtime-ocr-tool-only")
    report["runtime_resources_yaml"] = find_resources_yaml()
    report["dsh_env"] = {k: v for k, v in os.environ.items() if k.startswith("DSH_") and "TOKEN" not in k.upper()}
    if pdf_route == "pdflite-stdlib-fallback":
        report["pdf_note"] = ("No external PDF extractor found. pdflite.py handles simple PDFs, ToUnicode CMaps and "
                              "annotation dicts, but complex layout/encrypted/scanned PDFs may fail. If the harness offers "
                              "pdf-text-tool / ocr-tool / pdf-render-tool (see environment/resources.yaml), use them and "
                              "save the extracted text to <work>/sidecars/<sha256>.json ({\"pages\":[{\"page\":1,\"text\":\"...\"}]}) "
                              "then re-run extract_library.py.")
    write_json(work / "env_report.json", report)
    print("PYTHON:", report["python"], "|", report["python_exe"])
    print("TOOLS:", {k: bool(v) for k, v in report["tools"].items()})
    print("PY_MODULES:", report["python_modules"])
    print("PDF_ROUTE:", pdf_route)
    print("DOCX_ROUTE:", report["docx_route"], "| XLSX_ROUTE:", report["xlsx_route"], "| PPTX_ROUTE:", report["pptx_route"])
    print("OCR_ROUTE:", report["ocr_route"])
    print("RESOURCES_YAML:", report["runtime_resources_yaml"] or "(not found)")
    if report.get("pdf_note"):
        print("NOTE:", report["pdf_note"])
    print("WROTE:", work / "env_report.json")
    return 0


if __name__ == "__main__":
    sys.exit(main())
