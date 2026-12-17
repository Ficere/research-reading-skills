#!/usr/bin/env python3
"""augment_case.py -- attach an extracted full text to a case package.

Use when /input/case.json carries no paragraph list (e.g. only a PDF or a raw
text file was provided).  The text is split into stable blocks P1..Pn and
written next to the original metadata/contract, producing a case file that all
other scripts (inspect/search/stats/build/validate) can consume.

Usage:
  python3 augment_case.py --case /input/case.json --text /app/work/extracted.txt \
      --out /app/work/case.json
  # or when there is no case.json at all:
  python3 augment_case.py --case "" --text /app/work/extracted.txt \
      --out /app/work/case.json --case-id <id>

The text should keep page/section markers (e.g. "=== page 3 ===" or section
headings) on their own lines; such short lines are kept as section labels for
the following block instead of being embedded in it.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import caseio  # noqa: E402


def split_blocks(text: str):
    lines = text.replace("\r\n", "\n").replace("\r", "\n").split("\n")
    blocks, cur, section = [], [], ""
    def flush():
        nonlocal cur
        if cur:
            body = "\n".join(cur).strip()
            if body:
                blocks.append({"paragraph_id": f"P{len(blocks) + 1}", "text": body,
                               **({"section": section} if section else {})})
            cur = []
    for ln in lines:
        s = ln.strip()
        if not s:
            flush()
            continue
        # section / page markers on their own line
        if len(s) <= 120 and (re.match(r"^#{1,6}\s+", s) or re.match(r"^(===|--)\s*.*\s*(===|--)$", s)
                              or re.match(r"^(page|Page|PAGE)\s+\d+", s)
                              or (len(s) <= 80 and re.match(r"^(\d+(\.\d+)*)[\.\s]\s*[A-Z]", s))):
            flush()
            section = re.sub(r"^#{1,6}\s+", "", s).strip()
            continue
        cur.append(ln)
        if sum(len(x) for x in cur) > 1400:
            flush()
    flush()
    return blocks


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--case", default="/input/case.json")
    ap.add_argument("--text", required=True)
    ap.add_argument("--out", default="/app/work/case.json")
    ap.add_argument("--case-id", default="")
    args = ap.parse_args(argv)
    raw = {}
    if args.case and os.path.exists(args.case):
        with open(args.case, "r", encoding="utf-8-sig") as f:
            raw = json.load(f)
    if not isinstance(raw, dict):
        raw = {}
    with open(args.text, "r", encoding="utf-8-sig") as f:
        text = f.read()
    blocks = split_blocks(text)
    if not blocks:
        print("AUGMENT: FAIL - extracted text has no content")
        return 1
    raw["paragraphs"] = blocks
    if args.case_id and "case_id" not in raw:
        raw["case_id"] = args.case_id
    raw.setdefault("material_version", "")
    os.makedirs(os.path.dirname(os.path.abspath(args.out)), exist_ok=True)
    with open(args.out, "w", encoding="utf-8") as f:
        json.dump(raw, f, ensure_ascii=False, indent=2)
    print(f"AUGMENT: {len(blocks)} blocks from {args.text} -> {args.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
