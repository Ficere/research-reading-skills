#!/usr/bin/env python3
"""build_result.py -- draft -> final /app/output/result.json for the review.

Merges the input identifiers, fills only mechanical defaults (finding ids,
location object, empty lists, summary counts), then runs the strict gate.
Extra keys in the draft (output_contract field names) are preserved at the
top level.  A failing draft is written to <out>.partial and exit code 1.

Usage:
  python3 build_result.py --case /input/case.json \
      --draft /app/work/review_draft.json \
      --out /app/output/result.json

Draft: {"findings":[...], "summary":{...}, "coverage":{...}, ...contract
fields...}  or a bare list of findings.  Field rules: reference/output_contract.md
"""
from __future__ import annotations

import argparse
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import caseio  # noqa: E402
import validate_result  # noqa: E402


def normalize_finding(f: dict, i: int) -> dict:
    out = dict(f)
    out.setdefault("finding_id", f"F{i}")
    if not out.get("finding_id"):
        out["finding_id"] = f"F{i}"
    loc = out.get("location")
    if isinstance(loc, str):
        loc = {"section": loc}
    if not isinstance(loc, dict):
        loc = {}
    out["location"] = loc
    out.setdefault("status", "confirmed")
    if out.get("status") is None:
        out["status"] = "confirmed"
    if out.get("quote") is None:
        out["quote"] = ""
    return out


def compute_overall(findings: list[dict]) -> str:
    sev = {f.get("severity") for f in findings if isinstance(f, dict)}
    if "critical" in sev or "major" in sev:
        return "issues"
    if findings:
        return "issues" if any(f.get("status") == "confirmed" for f in findings) else "needs_review"
    return "pass"


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--case", default="/input/case.json")
    ap.add_argument("--draft", required=True)
    ap.add_argument("--out", default="/app/output/result.json")
    ap.add_argument("--force", action="store_true")
    args = ap.parse_args(argv)

    with open(args.draft, "r", encoding="utf-8-sig") as f:
        draft = json.load(f)
    case = caseio.load_case(args.case)
    meta = case["meta"]

    if isinstance(draft, list):
        draft = {"findings": draft}
    if not isinstance(draft, dict):
        print("BUILD: FAIL - draft must be an object or list of findings")
        return 1
    findings = draft.get("findings")
    if findings is None:
        findings = []
    if not isinstance(findings, list):
        print("BUILD: FAIL - draft findings must be a list")
        return 1
    findings = [normalize_finding(f, i + 1) for i, f in enumerate(findings) if isinstance(f, dict)]

    summary = draft.get("summary")
    if not isinstance(summary, dict):
        summary = {}
    if not summary.get("overall"):
        summary["overall"] = compute_overall(findings)
    if not summary.get("checked_facets"):
        summary["checked_facets"] = sorted({f.get("facet") for f in findings if f.get("facet")})
    summary.setdefault("not_checked", [])
    summary.setdefault("notes", "")
    counts = {}
    for f in findings:
        counts[f.get("severity", "?")] = counts.get(f.get("severity", "?"), 0) + 1
    summary["counts"] = counts

    coverage = draft.get("coverage")
    if not isinstance(coverage, dict):
        coverage = {}
    if not coverage.get("read_sections"):
        coverage["read_sections"] = ([f"blocks {case['paragraphs'][0]['id']}–{case['paragraphs'][-1]['id']}"]
                                     if case["paragraphs"] else ["all"])
    coverage.setdefault("unread_sections", [])
    coverage.setdefault("notes", "")

    result = {
        "case_id": meta.get("case_id", draft.get("case_id", "")),
        "paper_id": meta.get("paper_id", draft.get("paper_id", "")),
        "material_version": meta.get("material_version", draft.get("material_version", "")),
        "schema_version": 1,
        "skill": draft.get("skill", "methods-stats-review/1.0"),
        "status": draft.get("status", "input_error" if draft.get("error") else "completed"),
        "findings": findings,
        "summary": summary,
        "coverage": coverage,
    }
    if draft.get("error"):
        result["error"] = draft["error"]
    # preserve output_contract fields and other draft keys
    reserved = {"case_id", "paper_id", "material_version", "schema_version", "skill",
                "status", "findings", "summary", "coverage", "error"}
    for k, v in draft.items():
        if k not in reserved:
            result[k] = v

    errors, warnings = validate_result.validate(result, case)
    for w in warnings:
        print(f"WARN  {w}")
    for e in errors:
        print(f"ERROR {e}")
    if errors and not args.force:
        partial = args.out + ".partial"
        os.makedirs(os.path.dirname(os.path.abspath(partial)), exist_ok=True)
        with open(partial, "w", encoding="utf-8") as f:
            json.dump(result, f, ensure_ascii=False, indent=2)
        print(f"BUILD: FAIL - {len(errors)} validation errors; draft -> {partial} "
              f"(fix and re-run; do not ship the partial file)")
        return 1
    os.makedirs(os.path.dirname(os.path.abspath(args.out)), exist_ok=True)
    with open(args.out, "w", encoding="utf-8") as f:
        json.dump(result, f, ensure_ascii=False, indent=2)
        f.write("\n")
    print(f"BUILD: wrote {args.out} ({len(findings)} findings, status={result['status']}, "
          f"overall={summary['overall']})")
    print("RESULT: PASS" if not errors else f"RESULT: WRITTEN WITH {len(errors)} ERRORS (--force)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
