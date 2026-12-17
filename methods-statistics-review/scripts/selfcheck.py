#!/usr/bin/env python3
"""selfcheck.py -- end-to-end local test on a SYNTHETIC review example.

Pipeline: inspect_case -> search_evidence -> stats_scan -> build_result ->
validate_result, plus negative tests that MUST fail:
  fabricated quote, confirmed fact_error without quote, missing contract field,
  invalid severity, to_verify without needed_evidence.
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
    ap.add_argument("--work", default="/tmp/selfcheck_review")
    args = ap.parse_args(argv)
    work = args.work
    if os.path.isdir(work):
        shutil.rmtree(work)
    os.makedirs(work)
    case = os.path.join(ROOT, "examples", "sample_case.json")
    draft = os.path.join(ROOT, "examples", "sample_draft.json")

    out = run([PY, os.path.join(HERE, "inspect_case.py"), "--case", case, "--work", work])
    assert "SAMPLE-REVIEW-001" in out and "revision_list" in out, out
    print("inspect_case: OK (contract fields discovered)")

    out = run([PY, os.path.join(HERE, "search_evidence.py"), "--case", case,
               "--query", "样本量 效能", "--limit", "3"])
    assert "P6" in out, out
    print("search_evidence: OK (Chinese -> English/stat glossary)")

    out = run([PY, os.path.join(HERE, "stats_scan.py"), "--case", case, "--tag", "p"])
    assert "P1" in out and "P7" in out
    out = run([PY, os.path.join(HERE, "stats_scan.py"), "--case", case, "--tag", "power"], expect=1)
    assert "No tagged statements" in out, out
    print("stats_scan: OK (p-values found; no power calculation found)")

    res = os.path.join(work, "result.json")
    out = run([PY, os.path.join(HERE, "build_result.py"), "--case", case,
               "--draft", draft, "--out", res])
    assert "RESULT: PASS" in out, out
    with open(res, encoding="utf-8") as f:
        result = json.load(f)
    assert result["case_id"] == "SAMPLE-REVIEW-001"
    assert len(result["findings"]) == 9
    assert "revision_list" in result
    print("build_result (good draft): PASS")

    out = run([PY, os.path.join(HERE, "validate_result.py"), "--result", res, "--case", case])
    assert "RESULT: PASS" in out, out
    print("validate_result (good result): PASS")

    # negative 1: fabricated quote
    bad = copy.deepcopy(result)
    bad["findings"][1]["quote"] = "Participants were randomized using a central computer-generated sequence"
    p = os.path.join(work, "bad_quote.json")
    json.dump(bad, open(p, "w", encoding="utf-8"), ensure_ascii=False)
    out = run([PY, os.path.join(HERE, "validate_result.py"), "--result", p, "--case", case], expect=1)
    assert "not a verbatim substring" in out, out
    print("negative (fabricated quote): rejected")

    # negative 2: confirmed fact_error without quote
    bad = copy.deepcopy(result)
    bad["findings"][4]["quote"] = ""
    p = os.path.join(work, "no_quote.json")
    json.dump(bad, open(p, "w", encoding="utf-8"), ensure_ascii=False)
    out = run([PY, os.path.join(HERE, "validate_result.py"), "--result", p, "--case", case], expect=1)
    assert "requires a verbatim quote" in out, out
    print("negative (confirmed fact_error without quote): rejected")

    # negative 3: missing required output_contract field
    bad = copy.deepcopy(result)
    bad.pop("revision_list", None)
    p = os.path.join(work, "missing_contract.json")
    json.dump(bad, open(p, "w", encoding="utf-8"), ensure_ascii=False)
    out = run([PY, os.path.join(HERE, "validate_result.py"), "--result", p, "--case", case], expect=1)
    assert "output_contract field 'revision_list' missing" in out, out
    print("negative (missing output_contract field): rejected")

    # negative 4: invalid severity
    bad = copy.deepcopy(result)
    bad["findings"][0]["severity"] = "huge"
    p = os.path.join(work, "bad_sev.json")
    json.dump(bad, open(p, "w", encoding="utf-8"), ensure_ascii=False)
    out = run([PY, os.path.join(HERE, "validate_result.py"), "--result", p, "--case", case], expect=1)
    assert "severity must be one of" in out, out
    print("negative (invalid severity): rejected")

    # negative 5: to_verify without needed_evidence
    bad = copy.deepcopy(result)
    bad["findings"][8].pop("needed_evidence", None)
    p = os.path.join(work, "verify_no_need.json")
    json.dump(bad, open(p, "w", encoding="utf-8"), ensure_ascii=False)
    out = run([PY, os.path.join(HERE, "validate_result.py"), "--result", p, "--case", case], expect=1)
    assert "to_verify requires needed_evidence" in out, out
    print("negative (to_verify without needed_evidence): rejected")

    sev = {}
    for f in result["findings"]:
        sev[f["severity"]] = sev.get(f["severity"], 0) + 1
    print(f"SELFCHECK PASS: {len(result['findings'])} findings {sev}, contract fields preserved; "
          f"2 positive + 5 negative checks passed; result -> {res}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
