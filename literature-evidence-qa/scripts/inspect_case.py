#!/usr/bin/env python3
"""inspect_case.py -- read the case package, print a digest and the full task.

Usage:
  python3 inspect_case.py --case /input/case.json --work /app/work

Writes:
  <work>/case_digest.md    human-readable digest (metadata, questions, paragraph index)
  <work>/case_questions.json  {"case_id","paper_id","material_version","questions":[...]}
Exit code 0 on success, 2 when the case cannot be parsed (the caller should then
emit an `input_error` result instead of guessing paper content).
"""
from __future__ import annotations

import argparse
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import caseio  # noqa: E402


def build_digest(case: dict) -> str:
    meta = case["meta"]
    lines = []
    lines.append("# Case digest")
    lines.append("")
    lines.append("## Identifiers")
    for k in ("case_id", "paper_id", "material_version", "paper_title", "title",
              "difficulty", "domain", "task"):
        if k in meta:
            lines.append(f"- **{k}**: {meta[k]}")
    lines.append(f"- **raw top-level keys**: {', '.join(case['raw_keys'])}")
    lines.append("")
    lines.append("## Questions (%d)" % len(case["questions"]))
    for q in case["questions"]:
        lines.append(f"### {q['id']}")
        lines.append(q["text"])
        for i, sp in enumerate(q.get("sub_parts", []), 1):
            lines.append(f"  - sub-part {i}: {sp}")
        lines.append("")
    lines.append("## Paragraph index (%d)" % len(case["paragraphs"]))
    lines.append("")
    lines.append("| id | section | kind | chars | preview |")
    lines.append("|---|---|---|---:|---|")
    for p in case["paragraphs"]:
        prev = p["text"][:110].replace("|", "/").replace("\n", " ")
        lines.append(f"| {p['id']} | {p.get('section', '')} | {p.get('kind', '')} | "
                     f"{len(p['text'])} | {prev} |")
    if case["warnings"]:
        lines.append("")
        lines.append("## Warnings")
        for w in case["warnings"]:
            lines.append(f"- {w}")
    return "\n".join(lines) + "\n"


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--case", default="/input/case.json")
    ap.add_argument("--work", default="/app/work")
    args = ap.parse_args(argv)
    try:
        case = caseio.load_case(args.case)
    except Exception as exc:  # noqa: BLE001
        print(f"INSPECT_ERROR: cannot read {args.case}: {exc}")
        return 2
    if not case["questions"]:
        print("INSPECT_ERROR: no question list found in case package")
        return 2
    os.makedirs(args.work, exist_ok=True)
    digest = build_digest(case)
    with open(os.path.join(args.work, "case_digest.md"), "w", encoding="utf-8") as f:
        f.write(digest)
    with open(os.path.join(args.work, "case_questions.json"), "w", encoding="utf-8") as f:
        json.dump({
            "case_id": case["meta"].get("case_id", ""),
            "paper_id": case["meta"].get("paper_id", ""),
            "material_version": case["meta"].get("material_version", ""),
            "questions": case["questions"],
        }, f, ensure_ascii=False, indent=2)
    print(digest)
    print(f"OK: {len(case['questions'])} questions, {len(case['paragraphs'])} paragraphs; "
          f"digest -> {os.path.join(args.work, 'case_digest.md')}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
