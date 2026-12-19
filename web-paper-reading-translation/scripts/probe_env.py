#!/usr/bin/env python3
"""Probe the runtime for the web-paper reading & translation skill.

Checks Python, HTML/HTTP libraries, browser automation (Playwright/Chromium), runtime tools
resources.yaml), and prints the routes the skill will use.
"""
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
    report = {"python": sys.version.split()[0], "python_exe": sys.executable, "tools": {}, "python_modules": {},
              "platform": sys.platform}
    for tool in ("node", "npx", "chromium", "chromium-browser", "google-chrome", "google-chrome-stable",
                 "chrome", "playwright", "curl", "wget", "tesseract", "pdftotext"):
        report["tools"][tool] = shutil.which(tool) or ""
    for mod in ("playwright", "selenium", "requests", "urllib3", "bs4", "lxml", "html5lib", "trafilatura",
                "readability", "newspaper", "justext", "markdownify", "PIL"):
        try:
            __import__(mod)
            report["python_modules"][mod] = True
        except Exception:
            report["python_modules"][mod] = False
    mods = report["python_modules"]
    tools = report["tools"]
    # browser route
    browser_route = "none"
    if mods.get("playwright"):
        browser_route = "playwright"
    elif any(tools.get(x) for x in ("chromium", "chromium-browser", "google-chrome", "google-chrome-stable", "chrome")):
        browser_route = "chrome-binary"
    report["browser_route"] = browser_route
    report["http_route"] = "urllib-stdlib" if not mods.get("requests") else "requests-or-urllib"
    report["html_route"] = "stdlib-html.parser" if not (mods.get("lxml") or mods.get("bs4")) else "lxml/bs4-optional"
    # chromium app on macOS
    for app in ("/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
                "/Applications/Chromium.app/Contents/MacOS/Chromium"):
        if Path(app).exists():
            report["chrome_app"] = app
            if browser_route == "none":
                browser_route = "chrome-binary"
                report["browser_route"] = browser_route
            break
    report["runtime_resources_yaml"] = find_resources_yaml()
    report["dsh_env"] = {k: v for k, v in os.environ.items() if k.startswith("DSH_") and "TOKEN" not in k.upper()}
    report["notes"] = [
        "Snapshots are always preferred when provided; live fetch is only used when no snapshot exists and the case permits it.",
        "If browser_route=none, acquire.py falls back to urllib (static HTML only) and records route=urllib-http; dynamic pages may be incomplete -> report honestly.",
        "Runtime tools (browser-automation / pdf-text-tool / ocr-tool) are listed in environment/resources.yaml; use them through the harness when a live page or PDF needs rendering.",
        "Translation itself is done by the agent (model), not by any network translation API; scripts provide extraction, glossary, validation and assembly.",
    ]
    write_json(work / "env_report.json", report)
    print("PYTHON:", report["python"], "|", report["python_exe"])
    print("TOOLS:", {k: bool(v) for k, v in report["tools"].items()})
    print("PY_MODULES:", report["python_modules"])
    print("BROWSER_ROUTE:", report["browser_route"], "| HTTP_ROUTE:", report["http_route"], "| HTML_ROUTE:", report["html_route"])
    print("RESOURCES_YAML:", report["runtime_resources_yaml"] or "(not found)")
    print("WROTE:", work / "env_report.json")
    return 0


if __name__ == "__main__":
    sys.exit(main())
