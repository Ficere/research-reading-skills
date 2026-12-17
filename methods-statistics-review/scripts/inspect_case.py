#!/usr/bin/env python3
"""inspect_case.py -- digest of the review case package.

Usage:
  python3 inspect_case.py --case /input/case.json --work /app/work

Writes <work>/case_digest.md and <work>/case_meta.json (identifiers, contract
field names, task text).  Exit 2 when the package cannot be read; the caller
must then emit a `needs_review`/`input_error`-style result without guessing.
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
    L = ["# Case digest", "", "## Identifiers"]
    for k in ("case_id", "paper_id", "material_version", "paper_title", "title",
              "difficulty", "domain"):
        if k in meta:
            L.append(f"- **{k}**: {meta[k]}")
    L.append(f"- **raw top-level keys**: {', '.join(case['raw_keys'])}")
    L.append("")
    if case.get("contract_fields"):
        L.append("## output_contract fields (must all appear in result.json)")
        for f in case["contract_fields"]:
            L.append(f"- `{f}`")
        L.append("")
    if case.get("output_contract") is not None:
        L.append("## output_contract (raw)")
        L.append("```json")
        L.append(json.dumps(case["output_contract"], ensure_ascii=False, indent=2)[:6000])
        L.append("```")
        L.append("")
    if case.get("task_text"):
        L.append("## task text")
        L.append(case["task_text"][:6000])
        L.append("")
    if case["questions"]:
        L.append(f"## questions ({len(case['questions'])})")
        for q in case["questions"]:
            L.append(f"### {q['id']}\n{q['text']}")
            for sp in q.get("sub_parts", []):
                L.append(f"  - {sp}")
        L.append("")
    L.append(f"## Paragraph / section index ({len(case['paragraphs'])})")
    L.append("")
    L.append("| id | section | kind | chars | preview |")
    L.append("|---|---|---|---:|---|")
    for p in case["paragraphs"]:
        prev = p["text"][:120].replace("|", "/").replace("\n", " ")
        L.append(f"| {p['id']} | {p.get('section', '')} | {p.get('kind', '')} | "
                 f"{len(p['text'])} | {prev} |")
    if case["warnings"]:
        L.append("")
        L.append("## Warnings")
        for w in case["warnings"]:
            L.append(f"- {w}")
    return "\n".join(L) + "\n"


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
    if not case["paragraphs"]:
        print("INSPECT_ERROR: no manuscript text found in case package")
        return 2
    os.makedirs(args.work, exist_ok=True)
    digest = build_digest(case)
    with open(os.path.join(args.work, "case_digest.md"), "w", encoding="utf-8") as f:
        f.write(digest)
    with open(os.path.join(args.work, "case_meta.json"), "w", encoding="utf-8") as f:
        json.dump({
            "case_id": case["meta"].get("case_id", ""),
            "paper_id": case["meta"].get("paper_id", ""),
            "material_version": case["meta"].get("material_version", ""),
            "contract_fields": case.get("contract_fields", []),
            "questions": case["questions"],
            "n_paragraphs": len(case["paragraphs"]),
            "warnings": case["warnings"],
        }, f, ensure_ascii=False, indent=2)
    print(digest)
    print(f"OK: {len(case['paragraphs'])} blocks; contract fields: {case.get('contract_fields', [])}; "
          f"digest -> {os.path.join(args.work, 'case_digest.md')}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
