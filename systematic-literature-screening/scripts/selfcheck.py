#!/usr/bin/env python3
"""End-to-end self-check on the bundled SYNTHETIC case (not an official case).

Usage: python3 selfcheck.py --work /tmp/screen-selfcheck

Runs: discover_input -> dedup -> validate_decisions x2 -> conflicts (+adjudications)
      -> audit_finalize, then negative tests (bad quote, missing record, criteria drift,
      bad reason code, missing adjudication, tampered count ledger, lenient external opinions).
Prints 'RESULT: PASS (n/n checks)' on success.
"""
from __future__ import annotations

import argparse
import copy
import json
import os
import os
import shutil
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
SKILL = HERE.parent
SYN = SKILL / "examples" / "synthetic_case"


def run(args, cwd=HERE, expect_ok=True):
    proc = subprocess.run([sys.executable] + [str(a) for a in args], cwd=str(cwd), capture_output=True, text=True, env={**os.environ, 'PYTHONDONTWRITEBYTECODE': '1'})
    ok = (proc.returncode == 0) == expect_ok
    return proc, ok


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--work", default="/app/work")
    args = ap.parse_args()
    base = Path(args.work).resolve()
    if base.name == "_selfcheck":
        root = base
    else:
        root = base / "_selfcheck"
    if root.exists():
        shutil.rmtree(root)
    W = root / "work"
    O = root / "out"
    W.mkdir(parents=True)
    checks = []

    def check(name, cond, detail=""):
        checks.append(bool(cond))
        print(f"[{'PASS' if cond else 'FAIL'}] {name}" + (f" — {detail}" if detail and not cond else ""))

    # ---- pipeline
    p, ok = run([HERE / "discover_input.py", "--input", SYN, "--work", W])
    check("discover_input runs", ok)
    im = json.loads((W / "input_map.json").read_text())
    check("records detected across 2 exports (11 raw)", im["record_count"] == 11 and len(im["record_sources"]) == 2, str(im.get("record_sources")))
    check("criteria parsed (4 include, 6 exclude, v1)", im["inclusion_count"] == 4 and im["exclusion_count"] == 6 and im["criteria_version"] == "v1")
    check("queries parsed (2)", len(im["queries"]) == 2)

    p, ok = run([HERE / "dedup.py", "--work", W])
    check("dedup runs", ok)
    dedup = json.loads((W / "dedup.json").read_text())
    check("dedup: 11 -> 9 unique, 2 removed", dedup["input_count"] == 11 and dedup["unique_count"] == 9 and dedup["duplicates_removed"] == 2)
    pairs = {tuple(sorted(c["member_ids"])): c for c in dedup["clusters"] if len(c["member_ids"]) > 1}
    check("same-DOI duplicate merged (R001+R007)", ("R001", "R007") in pairs and "D1_same_doi" in pairs[("R001", "R007")]["rule_counts"])
    check("preprint/published version merged with basis (R003+R008)", ("R003", "R008") in pairs and "D4_preprint_published_version" in pairs[("R003", "R008")]["rule_counts"])
    check("similar title NOT auto-merged (R005 vs R010 flagged)", any(set(d["record_ids"]) == {"R005", "R010"} for d in dedup["possible_duplicates"]))
    check("primary keeps richer record (R001/R003)", {c["primary_id"] for c in dedup["clusters"] if len(c["member_ids"]) > 1} == {"R001", "R003"})

    for f in ("decisions_A.json", "decisions_B.json", "adjudications.json"):
        shutil.copyfile(SYN / f, W / f)
    p, ok = run([HERE / "validate_decisions.py", "--work", W, "--decisions", "decisions_A.json"])
    check("screen A validates", ok and "RESULT: PASS" in p.stdout, p.stdout + p.stderr)
    p, ok = run([HERE / "validate_decisions.py", "--work", W, "--decisions", "decisions_B.json"])
    check("screen B validates", ok and "RESULT: PASS" in p.stdout, p.stdout + p.stderr)

    p, ok = run([HERE / "conflicts.py", "--work", W, "--a", "screen_A.json", "--b", "screen_B.json", "--adjudications", "adjudications.json"])
    check("conflicts + adjudications validate", ok and "RESULT: PASS" in p.stdout, p.stdout + p.stderr)
    conf = json.loads((W / "conflicts.json").read_text())
    check("2 conflicts classified (decision + reason)", conf["disagreement_count"] == 2 and conf["by_type"] == {"decision_conflict": 1, "reason_code_conflict": 1}, str(conf["by_type"]))
    check("1 conflict escalated to human, never majority-voted", len(conf["human_items"]) == 1 and conf["human_items"][0]["record_id"] == "R009")
    final = json.loads((W / "decisions_final.json").read_text())
    fc = {d["record_id"]: d for d in final["decisions"]}
    check("reason conflict resolved to E4", fc["R006"]["decision"] == "exclude" and fc["R006"]["reason_code"] == "E4" and fc["R006"]["provenance"] == "adjudicated")
    check("unresolved decision conflict becomes refer", fc["R009"]["decision"] == "refer" and fc["R009"]["provenance"] == "escalated")

    p, ok = run([HERE / "audit_finalize.py", "--input", SYN, "--work", W, "--output", O])
    check("audit_finalize PASS", ok and "FINALIZE: PASS" in p.stdout, p.stdout + p.stderr)
    res = json.loads((O / "result.json").read_text())
    check("counts close (11=9+2, 9=3+5+1)", res["counts"]["identified"] == 11 and res["counts"]["unique"] == 9 and res["counts"]["duplicates_removed"] == 2 and res["counts"]["included"] == 3 and res["counts"]["excluded"] == 5 and res["counts"]["referred"] == 1)
    check("result.json has case_id/status/sources/uncertainties", res["case_id"] == "SELF-SCREEN-01" and res["status"] == "ok" and res["sources"] and res["uncertainties"])
    check("included list = R001,R002,R003", [r["record_id"] for r in res["included_records"]] == ["R001", "R002", "R003"])
    need_files = ["search_protocol.md", "search_log.json", "criteria.json", "dedup_report.json", "screening.json", "screening.csv",
                  "conflicts_report.json", "conflicts_report.md", "adjudication_report.json", "audit_log.json", "human_review.json", "omissions.json", "evidence.json", "result.json"]
    check("all 14 deliverables present and non-empty", all((O / f).exists() and (O / f).stat().st_size > 0 for f in need_files), str([f for f in need_files if not (O / f).exists()]))
    scrub = json.loads((O / "screening.json").read_text())
    check("screening.json covers all 9 unique records", len(scrub["records"]) == 9 and scrub["counts"]["include"] == 3)
    audit = json.loads((O / "audit_log.json").read_text())
    check("audit ledger: 6 stages, closure_ok, version current", len(audit["stages"]) == 6 and audit["closure_ok"] is True and audit["version_audit"]["all_current"] is True)
    check("preprint merged record keeps both source exports", any(r["record_id"] == "R003" and set(r["source_exports"]) == {"PubMed", "Embase"} for r in scrub["records"]))

    # ---- negative tests
    dA = json.loads((SYN / "decisions_A.json").read_text())

    def bad_file(name, mutate):
        d = copy.deepcopy(dA)
        mutate(d)
        p = W / name
        p.write_text(json.dumps(d, ensure_ascii=False, indent=2))
        return p

    b1 = bad_file("neg_quote.json", lambda d: d["decisions"][3]["evidence"][0].__setitem__("quote", "murine modelx of sepsis"))
    p, ok = run([HERE / "validate_decisions.py", "--work", W, "--decisions", b1.name], expect_ok=False)
    check("negative: fabricated quote rejected", ok and "not found verbatim" in p.stdout, p.stdout)

    b2 = bad_file("neg_missing.json", lambda d: d["decisions"].pop())
    p, ok = run([HERE / "validate_decisions.py", "--work", W, "--decisions", b2.name], expect_ok=False)
    check("negative: missing record rejected (all-record screening)", ok and "ALL_RECORD_SCREENING" in p.stdout, p.stdout)

    b3 = bad_file("neg_version.json", lambda d: d.__setitem__("criteria_version", "v0"))
    p, ok = run([HERE / "validate_decisions.py", "--work", W, "--decisions", b3.name], expect_ok=False)
    check("negative: criteria drift rejected", ok and "CRITERIA_DRIFT" in p.stdout, p.stdout)

    b4 = bad_file("neg_code.json", lambda d: d["decisions"][3].__setitem__("reason_code", "E9"))
    p, ok = run([HERE / "validate_decisions.py", "--work", W, "--decisions", b4.name], expect_ok=False)
    check("negative: reason code outside criteria rejected", ok and "not an exclusion criterion id" in p.stdout, p.stdout)

    b5 = bad_file("neg_meta.json", lambda d: d["decisions"][0]["evidence"].append({"field": "meta", "quote": "abstract_missing"}))
    p, ok = run([HERE / "validate_decisions.py", "--work", W, "--decisions", b5.name], expect_ok=False)
    check("negative: abstract_missing token rejected when abstract exists", ok and "HAS an abstract" in p.stdout, p.stdout)

    p, ok = run([HERE / "conflicts.py", "--work", W, "--a", "screen_A.json", "--b", "screen_B.json"], expect_ok=False)
    check("negative: conflicts without adjudications rejected", ok and "no adjudication entry" in p.stdout, p.stdout)

    adj = json.loads((SYN / "adjudications.json").read_text())
    adj["adjudications"] = [a for a in adj["adjudications"] if a["conflict_id"] == "X001"]
    (W / "neg_adj.json").write_text(json.dumps(adj, ensure_ascii=False, indent=2))
    p, ok = run([HERE / "conflicts.py", "--work", W, "--a", "screen_A.json", "--b", "screen_B.json", "--adjudications", "neg_adj.json"], expect_ok=False)
    check("negative: unresolved conflict must be adjudicated or escalated", ok and "X002" in p.stdout and "no adjudication entry" in p.stdout, p.stdout)

    # lenient external opinions (no evidence / criteria_met) validate with warnings only
    ext = {"annotator": "external_fixture", "criteria_version": "v1", "decisions": [
        {"record_id": r, "decision": ("include" if r in ("R001", "R002", "R003") else "exclude"),
         "reason_code": ("INC" if r in ("R001", "R002", "R003") else ("E2" if r == "R010" else "E1"))}
        for r in ("R001", "R002", "R003", "R004", "R005", "R006", "R009", "R010", "R011")]}
    (W / "opinions_external.json").write_text(json.dumps(ext, ensure_ascii=False, indent=2))
    p, ok = run([HERE / "validate_decisions.py", "--work", W, "--decisions", "opinions_external.json", "--lenient", "--out", "screen_ext.json"])
    check("lenient external opinions accepted with warnings", ok and "WARN" in p.stdout, p.stdout + p.stderr)

    # tampered ledger: remove one final decision -> finalize must fail closure
    W2 = root / "work_bad"
    shutil.copytree(W, W2)
    fin = json.loads((W2 / "decisions_final.json").read_text())
    fin["decisions"] = [d for d in fin["decisions"] if d["record_id"] != "R011"]
    (W2 / "decisions_final.json").write_text(json.dumps(fin, ensure_ascii=False, indent=2))
    p, ok = run([HERE / "audit_finalize.py", "--input", SYN, "--work", W2, "--output", root / "out_bad"], expect_ok=False)
    out_bad = (root / "out_bad" / "result.json")
    check("negative: broken count ledger detected", ok and "unique=screened:False" in p.stdout and out_bad.exists(), p.stdout + p.stderr)

    # contract mapping
    W3 = root / "work_contract"
    shutil.copytree(W, W3)
    (W3 / "output_contract.json").write_text(json.dumps({"fields": {"screening_results": "screening.json", "dedup_report": "deduplication_report.json", "search_protocol": "protocol.md", "audit_trail": "audit_log.json"}}))
    p, ok = run([HERE / "audit_finalize.py", "--input", SYN, "--work", W3, "--output", root / "out_contract"])
    res3 = json.loads((root / "out_contract" / "result.json").read_text()) if ok else {}
    check("output_contract fields mapped and copied", ok and res3.get("screening_results") == "screening.json" and res3.get("dedup_report") == "deduplication_report.json" and (root / "out_contract" / "deduplication_report.json").exists() and res3.get("search_protocol") == "protocol.md")

    passed = sum(1 for c in checks if c)
    print(f"RESULT: {'PASS' if passed == len(checks) else 'FAIL'} ({passed}/{len(checks)} checks)")
    sys.exit(0 if passed == len(checks) else 1)


if __name__ == "__main__":
    main()
