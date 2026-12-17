#!/usr/bin/env python3
"""selfcheck.py -- end-to-end local test on a SYNTHETIC example case.

It runs the same pipeline the agent will run on the hidden case:
  inspect_case -> search_paragraphs -> build_result -> validate_result
plus negative tests that must fail: a fabricated quote, a missing answer, and a
`reported` claim without evidence.

Usage:
  python3 selfcheck.py [--work /tmp/selfcheck_litqa]
"""
from __future__ import annotations

import argparse
import copy
import json
import os
import shutil
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
PY = sys.executable


def run(cmd, expect=0):
    p = subprocess.run(cmd, capture_output=True, text=True)
    if p.returncode != expect:
        print("CMD FAILED:", " ".join(cmd))
        print(p.stdout[-3000:])
        print(p.stderr[-2000:])
        raise SystemExit(1)
    return p.stdout


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--work", default="/tmp/selfcheck_litqa")
    args = ap.parse_args(argv)
    work = args.work
    if os.path.isdir(work):
        shutil.rmtree(work)
    os.makedirs(work)
    case = os.path.join(ROOT, "examples", "sample_case.json")
    draft = os.path.join(ROOT, "examples", "sample_answers_draft.json")

    # 1) inspect
    out = run([PY, os.path.join(HERE, "inspect_case.py"), "--case", case, "--work", work])
    assert "Q1" in out and "P1" in out
    print("inspect_case: OK")

    # 2) search (Chinese query expands through the glossary to English synonyms)
    out = run([PY, os.path.join(HERE, "search_paragraphs.py"), "--case", case,
               "--query", "降解率 温度", "--limit", "4"])
    assert "P4" in out or "P3" in out, out
    print("search_paragraphs: OK")

    # 3) build from the good draft
    res = os.path.join(work, "result.json")
    out = run([PY, os.path.join(HERE, "build_result.py"), "--case", case,
               "--draft", draft, "--out", res])
    assert "RESULT: PASS" in out, out
    with open(res, encoding="utf-8") as f:
        result = json.load(f)
    assert result["case_id"] == "SAMPLE-DEMO-001"
    assert len(result["answers"]) == 3
    print("build_result (good draft): PASS")

    # 4) validate the final file
    out = run([PY, os.path.join(HERE, "validate_result.py"), "--result", res, "--case", case])
    assert "RESULT: PASS" in out, out
    print("validate_result (good result): PASS")

    # 5) negative: fabricated quote
    bad = copy.deepcopy(result)
    bad["answers"][0]["claims"][0]["evidence"][0]["quote"] = "Zn-doped samples were prepared at 999 °C in vacuum"
    badp = os.path.join(work, "bad_quote.json")
    with open(badp, "w", encoding="utf-8") as f:
        json.dump(bad, f, ensure_ascii=False)
    out = run([PY, os.path.join(HERE, "validate_result.py"), "--result", badp, "--case", case],
              expect=1)
    assert "not a verbatim substring" in out, out
    print("negative (fabricated quote): rejected as expected")

    # 6) negative: missing answer
    bad2 = copy.deepcopy(result)
    bad2["answers"] = [a for a in bad2["answers"] if a["question_id"] != "Q3"]
    badp2 = os.path.join(work, "missing_q.json")
    with open(badp2, "w", encoding="utf-8") as f:
        json.dump(bad2, f, ensure_ascii=False)
    out = run([PY, os.path.join(HERE, "validate_result.py"), "--result", badp2, "--case", case],
              expect=1)
    assert "missing answers for questions" in out, out
    print("negative (missing answer): rejected as expected")

    # 7) negative: reported claim without evidence
    bad3 = copy.deepcopy(result)
    bad3["answers"][1]["claims"][0]["evidence"] = []
    badp3 = os.path.join(work, "no_evidence.json")
    with open(badp3, "w", encoding="utf-8") as f:
        json.dump(bad3, f, ensure_ascii=False)
    out = run([PY, os.path.join(HERE, "validate_result.py"), "--result", badp3, "--case", case],
              expect=1)
    assert "requires >=1 evidence" in out, out
    print("negative (reported without evidence): rejected as expected")

    # summary
    n_claims = sum(len(a["claims"]) for a in result["answers"])
    n_ev = sum(len(c["evidence"]) for a in result["answers"] for c in a["claims"])
    print(f"SELFCHECK PASS: 3 answers / {n_claims} claims / {n_ev} evidence items; "
          f"2 positive + 3 negative checks passed; result -> {res}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
