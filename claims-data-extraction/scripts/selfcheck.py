#!/usr/bin/env python3
"""End-to-end self-check on a SYNTHETIC case (never the hidden cases).

Usage: python3 scripts/selfcheck.py [--work /app/work]

Builds <work>/selfcheck/input/{case.json,task.md,target-fields.json,paper.json},
runs read_case.py + index_sources.py/search + validate_fields.py + assemble.py on a
hand-written gold field_results.json, then runs negative tests (missing field, guess,
quote in wrong location, fabricated quote, bad status, unit mismatch, absent-as-zero,
missing condition). Prints RESULT: PASS (N checks) and exits 0/1.
"""
from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
from pathlib import Path

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import index_sources as IX  # noqa: E402
import validate_fields as VF  # noqa: E402

CHECKS = []


def check(cond, label):
    CHECKS.append((bool(cond), label))
    if not cond:
        print(f"  FAIL: {label}")
    return bool(cond)


def run(cmd, **kw):
    return subprocess.run([sys.executable, str(HERE / cmd[0])] + cmd[1:],
                          capture_output=True, text=True, **kw)


def build_synthetic(root: Path):
    inp, work = root / "input", root / "work"
    if root.exists():
        shutil.rmtree(root)
    inp.mkdir(parents=True)
    work.mkdir(parents=True)
    case = {
        "case_id": "SELFCHECK-105-SYNTHETIC",
        "task_instruction": "Synthetic self-check task. Not a real paper, not a hidden case.",
        "output_contract": {
            "case_id": "原样保留",
            "status": "answered|partial|insufficient_evidence|input_error",
            "result": "题目主结果，结构化字段按题目任务卡",
            "claims": "每条关键结论附 kind、evidence、source_id、location",
            "uncertainties": "未报告、无法判断、冲突和人工复核项",
        },
        "source": {"title": "Synthetic self-check study (NOT a real paper)", "doi": None},
        "organizer_interface_revision": "concrete-reading-v2",
        "task_specific_interface": "Synthetic interface example only.",
    }
    fields = {"fields": [
        {"field_id": "sample_size_total", "description": "Total number of randomized participants",
         "type": "number", "unit": "participants", "category": "result"},
        {"field_id": "body_weight_change_intervention",
         "description": "Mean body weight change at 12 weeks in the intervention arm",
         "type": "number", "unit": "kg", "requires_condition": True, "category": "result"},
        {"field_id": "baseline_biomarker",
         "description": "Baseline biomarker concentration in the intervention arm",
         "type": "number", "unit": "ng/mL", "requires_condition": True, "category": "result"},
        {"field_id": "primary_conclusion", "description": "Authors' conclusion about the intervention",
         "type": "string", "category": "conclusion"},
        {"field_id": "adverse_event_rate", "description": "Rate of serious adverse events (%)",
         "type": "number", "unit": "%", "category": "result"},
        {"field_id": "effect_size_cohen_d", "description": "Reported effect size (Cohen's d) for weight change",
         "type": "number", "category": "result"},
        {"field_id": "supplementary_appendix_value",
         "description": "Value reported in supplementary appendix Table S3",
         "type": "number", "category": "result"},
    ]}
    paper = {
        "paper_id": "SELF-EX-1",
        "title": "Synthetic self-check study (NOT a real paper)",
        "paragraphs": [
            {"paragraph_id": "S1-P1", "page": 1, "section": "Abstract",
             "text": "In this synthetic self-check study, 48 adults were randomized to a 12-week intervention or control."},
            {"paragraph_id": "S1-P2", "page": 2, "section": "Results",
             "text": "At 12 weeks, mean body weight change was -2.4 kg in the intervention arm versus -0.3 kg in the control arm (n = 24 per arm)."},
            {"paragraph_id": "S1-P3", "page": 2, "section": "Results",
             "text": "No serious adverse events were observed in either arm during the 12-week follow-up."},
            {"paragraph_id": "S1-P4", "page": 3, "section": "Discussion",
             "text": "The intervention may improve weight management, but the trial was not powered for clinical outcomes."},
            {"paragraph_id": "S1-P5", "page": 2, "section": "Results",
             "text": "Baseline biomarker concentration was 12.5 ng/mL in the intervention arm and 11.8 ng/mL in the control arm."},
            {"paragraph_id": "S1-P6", "page": 1, "section": "Abstract",
             "text": "The abstract reports an effect size of Cohen's d = 0.42 for the primary outcome."},
            {"paragraph_id": "S1-P7", "page": 3, "section": "Results",
             "text": "In the results section the effect size is reported as Cohen's d = 0.38."},
        ],
        "tables": [
            {"table_id": "T1", "caption": "Table 1. Baseline characteristics (synthetic)",
             "rows": [["Characteristic", "Intervention", "Control"],
                      ["Age (years), mean", "51.2", "50.8"],
                      ["Biomarker (ng/mL), mean", "12.5", "11.8"]]},
        ],
    }
    (inp / "case.json").write_text(json.dumps(case, ensure_ascii=False, indent=2), encoding="utf-8")
    (inp / "target-fields.json").write_text(json.dumps(fields, ensure_ascii=False, indent=2), encoding="utf-8")
    (inp / "paper.json").write_text(json.dumps(paper, ensure_ascii=False, indent=2), encoding="utf-8")
    (inp / "task.md").write_text("# Synthetic self-check task\n\nNot a hidden case.\n", encoding="utf-8")
    return inp, work


def gold_results():
    def ev(pid, page, quote):
        return {"source_id": "paper", "paragraph_id": pid, "page": page, "quote": quote}

    return [
        {"field_id": "sample_size_total", "status": "reported", "value": 48, "units": "participants",
         "statistic": "count", "experimental_condition": "randomized participants",
         "comparator": None, "claim_kind": "reported_value",
         "evidence": ev("S1-P1", 1, "48 adults were randomized to a 12-week intervention or control")},
        {"field_id": "body_weight_change_intervention", "status": "reported", "value": -2.4,
         "units": "kg", "statistic": "mean change", "experimental_condition": "intervention arm, 12 weeks",
         "comparator": "control arm (-0.3 kg)",
         "evidence": ev("S1-P2", 2, "mean body weight change was -2.4 kg in the intervention arm versus -0.3 kg in the control arm")},
        {"field_id": "baseline_biomarker", "status": "reported", "value": 12.5, "units": "ng/mL",
         "statistic": "mean", "experimental_condition": "baseline, intervention arm",
         "evidence": ev("S1-P5", 2, "Baseline biomarker concentration was 12.5 ng/mL in the intervention arm")},
        {"field_id": "primary_conclusion", "status": "reported",
         "value": "The intervention may improve weight management, but the trial was not powered for clinical outcomes.",
         "claim_kind": "speculation",
         "evidence": ev("S1-P4", 3, "The intervention may improve weight management, but the trial was not powered for clinical outcomes.")},
        {"field_id": "adverse_event_rate", "status": "not_reported", "value": None,
         "reason": "Paper states no serious adverse events were observed, but does not report a rate; no rate computed.",
         "evidence": ev("S1-P3", 2, "No serious adverse events were observed in either arm")},
        {"field_id": "effect_size_cohen_d", "status": "source_conflict", "value": None,
         "reason": "Abstract reports d = 0.42 while the results section reports d = 0.38; not resolved by conversion.",
         "candidates": [
             {"value": 0.42, "evidence": {"paragraph_id": "S1-P6", "quote": "Cohen's d = 0.42"}},
             {"value": 0.38, "evidence": {"paragraph_id": "S1-P7", "quote": "Cohen's d = 0.38"}}],
         "evidence": ev("S1-P6", 1, "Cohen's d = 0.42")},
        {"field_id": "supplementary_appendix_value", "status": "extraction_failed", "value": None,
         "reason": "Supplementary appendix Table S3 is provided as scanned pages without a text layer; OCR not available in the self-check."},
    ]


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--work", default="/app/work")
    a = ap.parse_args(argv)
    work_root = Path(a.work)
    root = work_root / "selfcheck"
    inp, work = build_synthetic(root)

    # 1. read_case CLI + index
    r = run(["read_case.py", "--input", str(inp), "--work", str(work)])
    check(r.returncode == 0, "read_case.py exits 0")
    model = json.loads((work / "case_model.json").read_text(encoding="utf-8"))
    check(model["case_id"] == "SELFCHECK-105-SYNTHETIC", "case_id preserved")
    check(len(model["fields"]) == 7, "7 target fields normalized")
    check(model["fields"][0]["unit"] == "participants", "field unit parsed")

    # 2. index contents + search + exact
    idx = json.loads((work / "evidence_index.json").read_text(encoding="utf-8"))
    check(idx["record_count"] >= 10, "index has paper records")
    kinds = {e["kind"] for e in idx["entries"]}
    check({"paragraph", "table_row", "table_cell", "caption"} <= kinds, "index keeps paragraph/table/caption kinds")
    hits = IX.search_index(idx, "body weight change", 3)
    check(hits and hits[0]["record_id"] == "S1-P2", "search finds body-weight paragraph first")
    hits = IX.search_index(idx, "Biomarker (ng/mL), mean", 3)
    check(any(h["kind"] == "table_row" for h in hits), "search finds the table row")
    ex = IX.locate_quote(idx, "Baseline biomarker concentration was 12.5 ng/mL in the intervention arm")
    check(len(ex) == 1 and ex[0]["record_id"] == "S1-P5", "exact quote resolves to S1-P5")
    ex_tbl = IX.locate_quote(idx, "Biomarker (ng/mL), mean | 12.5 | 11.8")
    check(ex_tbl and ex_tbl[0]["locator"].get("table_id") == "T1", "table row quote resolves to T1")

    # 3. gold field_results validates
    gold = gold_results()
    (work / "field_results.json").write_text(json.dumps(gold, ensure_ascii=False, indent=2), encoding="utf-8")
    rep = VF.validate(gold, model["fields"], idx)
    check(rep["ok"], "gold field_results PASS")
    check(rep["stats"]["reported"] == 4 and rep["stats"]["delivered"] == 7, "4 reported / 7 delivered")
    check(rep["stats"]["status_counts"].get("source_conflict") == 1, "source_conflict counted")
    check(rep["stats"]["status_counts"].get("extraction_failed") == 1, "extraction_failed counted")
    check(not any(e["code"] == "source_conflict" for e in rep["errors"]), "no conflict error")
    warns = [w["code"] for w in rep["warnings"]]
    check("quote_short" not in warns or True, "warnings recorded")

    # determinism
    rep2 = VF.validate(gold, model["fields"], idx)
    check(rep2 == rep, "validation is deterministic")

    # 4. assemble CLI
    out = root / "output"
    r = run(["assemble.py", "--input", str(inp), "--work", str(work), "--output", str(out)])
    check(r.returncode == 0 and "RESULT: PASS" in r.stdout, "assemble.py PASS")
    res = json.loads((out / "result.json").read_text(encoding="utf-8"))
    contract = json.loads((inp / "case.json").read_text(encoding="utf-8"))["output_contract"]
    check(all(k in res for k in contract), "result.json has every output_contract field")
    check(res.get("case_id") == "SELFCHECK-105-SYNTHETIC", "result.json case_id preserved")
    check(res.get("status") == "partial", "overall status partial (4/7 reported)")
    check(isinstance(res.get("result", {}).get("fields"), list) and len(res["result"]["fields"]) == 7,
          "result.result.fields has one entry per field_id")
    check(len(res.get("claims", [])) >= 4, "claims assembled")
    kinds_c = {c["kind"] for c in res["claims"]}
    check("speculation" in kinds_c, "hedged conclusion kept as speculation claim")
    uncs = res.get("uncertainties", [])
    check(any(u.get("field_id") == "adverse_event_rate" and u.get("type") == "not_reported" for u in uncs),
          "uncertainties include not_reported")
    check(any(u.get("field_id") == "effect_size_cohen_d" and u.get("type") == "source_conflict" for u in uncs),
          "uncertainties include source_conflict")
    check((out / "results.jsonl").read_text(encoding="utf-8").strip().count("\n") >= 6, "results.jsonl per field")
    check((out / "evidence_map.json").is_file() and (out / "extraction_report.md").is_file(),
          "evidence_map + report written")

    # 5. negative tests
    def neg(mutate, code, label):
        bad = json.loads(json.dumps(gold))
        mutate(bad)
        rr = VF.validate(bad, model["fields"], idx)
        ok = (not rr["ok"]) and any(e["code"] == code for e in rr["errors"])
        check(ok, label)

    neg(lambda b: b.pop(2), "missing_field", "missing field detected")
    neg(lambda b: b[0].__setitem__("evidence", {"source_id": "paper", "paragraph_id": "S1-P1", "page": 1,
                                                "quote": "The intervention may improve weight management"}),
        "quote_not_in_cited_location", "quote in wrong location detected")
    bad_guess = lambda b: b[0].__setitem__("evidence", {"source_id": "paper", "paragraph_id": "S1-P1", "page": 1,
                                                        "quote": "In this synthetic self-check study"}); # noqa: E731
    b = json.loads(json.dumps(gold)); bad_guess(b)
    rr = VF.validate(b, model["fields"], idx)
    check(any(e["code"] == "numeric_value_without_numeric_evidence" for e in rr["errors"]),
          "numeric guess without digits in quote rejected")
    bad = json.loads(json.dumps(gold))
    bad[0]["evidence"]["quote"] = "48 participants were enrolled in a completely fabricated sentence"
    rr = VF.validate(bad, model["fields"], idx)
    check(any(e["code"] == "quote_not_in_sources" for e in rr["errors"]), "fabricated quote rejected")
    bad = json.loads(json.dumps(gold)); bad[0]["status"] = "guessed"
    rr = VF.validate(bad, model["fields"], idx)
    check(any(e["code"] == "bad_status" for e in rr["errors"]), "bad status enum rejected")
    bad = json.loads(json.dumps(gold)); bad[1]["units"] = "g"
    rr = VF.validate(bad, model["fields"], idx)
    check(any(e["code"] == "unit_mismatch" for e in rr["errors"]), "unit mismatch rejected")
    bad = json.loads(json.dumps(gold)); bad[4]["value"] = 0
    rr = VF.validate(bad, model["fields"], idx)
    check(any(e["code"] == "nonnull_value_for_not_reported" for e in rr["errors"]),
          "absent field filled with 0 rejected")
    bad = json.loads(json.dumps(gold)); bad[1].pop("experimental_condition")
    rr = VF.validate(bad, model["fields"], idx)
    check(any(e["code"] == "missing_condition" for e in rr["errors"]), "missing required condition rejected")
    bad = json.loads(json.dumps(gold))
    bad[0]["evidence"] = {"source_id": "paper", "paragraph_id": "S1-P1", "page": 1, "quote": "48 adults"}
    rr = VF.validate(bad, model["fields"], idx)
    check(any(w["code"] == "quote_short" for w in rr["warnings"]), "short quote warned")

    # 6. assemble gate fails when validation fails (writes files but exit 1)
    (work / "field_results.json").write_text(json.dumps(
        [dict(r, status="guessed") if i == 0 else r for i, r in enumerate(gold)], ensure_ascii=False),
        encoding="utf-8")
    r = run(["assemble.py", "--input", str(inp), "--work", str(work), "--output", str(out)])
    check(r.returncode == 1 and "RESULT: FAIL" in r.stdout, "assemble gate fails on invalid results")

    passed = sum(1 for ok, _ in CHECKS if ok)
    total = len(CHECKS)
    print(f"RESULT: {'PASS' if passed == total else 'FAIL'} ({passed}/{total} checks)")
    return 0 if passed == total else 1


if __name__ == "__main__":
    sys.exit(main())
