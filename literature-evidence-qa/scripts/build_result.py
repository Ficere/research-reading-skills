#!/usr/bin/env python3
"""build_result.py -- turn the agent's answer draft into the final result.json.

It merges the input identifiers from the case package, fills mechanical
defaults that are safe (claim ids, empty lists, status inference when omitted),
then runs the same strict gate as validate_result.py and refuses to write a
failing result unless --force is given (a failing draft can still be saved to
--out.partial for inspection).

Usage:
  python3 build_result.py --case /input/case.json \
      --draft /app/work/answers_draft.json \
      --out /app/output/result.json --also-legacy

Draft format: either {"answers":[...], "coverage":{...}} or a bare list of
answers.  Each answer: question_id, answer, conditions[], status, claims[],
unanswered_parts[].  See reference/output_schema.md.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import caseio  # noqa: E402
import validate_result  # noqa: E402


def infer_status(a: dict) -> str:
    if a.get("status"):
        return a["status"]
    unanswered = a.get("unanswered_parts") or []
    claims = a.get("claims") or []
    if claims and unanswered:
        return "partial"
    if claims:
        return "answered"
    return "insufficient_evidence"


def normalize(a: dict, qid: str, qtext: str) -> dict:
    out = dict(a)
    out["question_id"] = qid
    if not out.get("question"):
        out["question"] = qtext
    out.setdefault("conditions", [])
    if out["conditions"] is None:
        out["conditions"] = []
    if isinstance(out["conditions"], str):
        out["conditions"] = [out["conditions"]] if out["conditions"].strip() else []
    if "claims" not in out or out["claims"] is None:
        out["claims"] = []
    if "unanswered_parts" not in out or out["unanswered_parts"] is None:
        out["unanswered_parts"] = []
    out["status"] = infer_status(out)
    # normalize claims
    claims = []
    for i, c in enumerate(out["claims"], 1):
        if not isinstance(c, dict):
            continue
        c = dict(c)
        c.setdefault("claim_id", f"{qid}-C{i}")
        if not c.get("claim_id"):
            c["claim_id"] = f"{qid}-C{i}"
        if c.get("kind") not in ("reported", "inferred"):
            c["kind"] = "reported" if c.get("evidence") else "inferred"
        ev = c.get("evidence") or []
        if isinstance(ev, dict):
            ev = [ev]
        c["evidence"] = ev
        claims.append(c)
    out["claims"] = claims
    if not out.get("answer") and out["status"] == "input_error":
        out["answer"] = "Input package could not be read; no answer was produced."
    return out


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--case", default="/input/case.json")
    ap.add_argument("--draft", required=True)
    ap.add_argument("--out", default="/app/output/result.json")
    ap.add_argument("--also-legacy", action="store_true",
                    help="also copy to /app/answers.json (legacy path)")
    ap.add_argument("--force", action="store_true", help="write even if validation fails")
    args = ap.parse_args(argv)

    with open(args.draft, "r", encoding="utf-8-sig") as f:
        draft = json.load(f)
    case = caseio.load_case(args.case)
    meta = case["meta"]
    qmap = {q["id"]: q for q in case["questions"]}

    if isinstance(draft, list):
        draft = {"answers": draft}
    if not isinstance(draft, dict):
        print("BUILD: FAIL - draft must be an object or list")
        return 1
    answers_in = draft.get("answers")
    if not isinstance(answers_in, list):
        print("BUILD: FAIL - draft has no answers[] list")
        return 1

    answers = []
    for i, a in enumerate(answers_in):
        if not isinstance(a, dict):
            continue
        qid = str(a.get("question_id") or a.get("id") or a.get("qid") or "").strip()
        if not qid:
            # position fallback when draft follows the case order
            qid = case["questions"][i]["id"] if i < len(case["questions"]) else f"Q{i+1}"
        q = qmap.get(qid, {})
        answers.append(normalize(a, qid, q.get("text", "")))

    # top level
    coverage = draft.get("coverage")
    if not isinstance(coverage, dict):
        coverage = {}
    if not coverage.get("read_sections"):
        coverage["read_sections"] = [f"paragraphs {p['id']}" for p in case["paragraphs"]] or ["all"]
    coverage.setdefault("unread_sections", [])
    coverage.setdefault("notes", "")
    result = {
        "case_id": meta.get("case_id", draft.get("case_id", "")),
        "paper_id": meta.get("paper_id", draft.get("paper_id", "")),
        "material_version": meta.get("material_version", draft.get("material_version", "")),
        "schema_version": 1,
        "skill": draft.get("skill", "evidence-linked-paper-qa/1.0"),
        "answers": answers,
        "coverage": coverage,
    }
    for k in ("input_notes", "conflicts", "notes"):
        if k in draft:
            result[k] = draft[k]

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
        print(f"BUILD: FAIL - {len(errors)} validation errors; draft saved to {partial} "
              f"(fix the draft and re-run; do not ship the partial file)")
        return 1

    os.makedirs(os.path.dirname(os.path.abspath(args.out)), exist_ok=True)
    with open(args.out, "w", encoding="utf-8") as f:
        json.dump(result, f, ensure_ascii=False, indent=2)
        f.write("\n")
    print(f"BUILD: wrote {args.out} ({len(answers)} answers, "
          f"{sum(len(a['claims']) for a in answers)} claims)")
    if args.also_legacy:
        try:
            with open("/app/answers.json", "w", encoding="utf-8") as f:
                json.dump(result, f, ensure_ascii=False, indent=2)
                f.write("\n")
            print("BUILD: legacy copy -> /app/answers.json")
        except OSError as exc:
            print(f"BUILD: legacy copy skipped ({exc})")
    print("RESULT: PASS" if not errors else f"RESULT: WRITTEN WITH {len(errors)} ERRORS (--force)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
