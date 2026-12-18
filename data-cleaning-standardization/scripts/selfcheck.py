#!/usr/bin/env python3
"""End-to-end self-check for the cleaning skill on a SYNTHETIC dirty batch (never hidden cases).

Usage: python3 scripts/selfcheck.py [--work /app/work]

Builds <work>/selfcheck/{input,work} with 24 synthetic extraction rows (unit conversions,
ranges, ± errors, unknown/incompatible/missing units, categorical synonyms, unmapped values,
exact + identity duplicates, cross-source conflicts, different-condition rows, out-of-range,
missing markers), runs read_inputs.py + clean_table.py + validate_outputs.py, asserts the
expected cleaned values / flags / pending items / change traceability / idempotence, then runs
negative tests on copies of the outputs. Prints RESULT: PASS (N/N checks).
"""
from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import subprocess
import sys
from pathlib import Path

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import clean_table as CT  # noqa: E402
import validate_outputs as VO  # noqa: E402

CHECKS = []


def check(cond, label):
    CHECKS.append(bool(cond))
    if not cond:
        print(f"  FAIL: {label}")
    return bool(cond)


def sha(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def run(cmd, **kw):
    return subprocess.run([sys.executable, str(HERE / cmd[0])] + cmd[1:], capture_output=True, text=True, **kw)


def rows():
    R = []

    def add(rid, src, metric, raw, unit, cond, loc=""):
        R.append({"row_id": rid, "source_id": src, "metric": metric, "raw_value": raw,
                  "unit": unit, "condition": cond, "statistic": "mean",
                  "locator": loc or f"{src}:p1", "quote": f"synthetic quote for {metric} {cond}"})

    add("R001", "P1", "body_weight_change", "2.4", "kg", "12 weeks")
    add("R002", "P1", "weight change", "2.4", "KG", "12 weeks")
    add("R003", "P2", "body_weight_change", "-2400", "g", "12 weeks")
    add("R004", "P2", "glucose", "5.4", "mM", "fasting")
    add("R005", "P1", "glucose", "97", "mg/dL", "fasting")
    add("R006", "P1", "biomarker", "1.2 ± 0.3", "µg/mL", "baseline")
    add("R007", "P1", "biomarker", "10-20", "ng/mL", "day 7")
    add("R008", "P1", "temperature", "309.65", "K", "baseline")
    add("R009", "P1", "cell viability", "NA", "%", "24 h")
    add("R010", "P1", "biomarker", "12", "furlongs", "day 7")
    add("R011", "P3", "body_weight_change", "3.1", "kg", "12 weeks")
    add("R012", "P1", "body_weight_change", "2.4", "kg", "24 weeks")
    add("R013", "P1", "glucose", "1200", "µmol/L", "fasting")
    add("R014", "P1", "biomarker", "1.2 ± 0.3", "µg/mL", "baseline")
    add("R015", "P1", "body_weight_change", "2.4", "", "12 weeks")
    add("R016", "P1", "response", "complete response", "", "12 weeks")
    add("R017", "P1", "response", "CR", "", "12 weeks")
    add("R018", "P1", "response", "surprise outcome", "", "12 weeks")
    add("R019", "P1", "biomarker", "1,250", "pg/mL", "day 14")
    add("R020", "P1", "biomarker", "2.5e3", "pg/mL", "day 21")
    add("R021", "P1", "body_weight_change", "999", "kg", "48 weeks")
    add("R022", "P1", "biomarker", "n.r.", "ng/mL", "day 28")
    add("R023", "P1", "mystery metric", "7", "units", "baseline")
    add("R024", "P2", "response", "partial response", "", "4 weeks")
    return R


def build(root: Path):
    inp, work = root / "input", root / "work"
    if root.exists():
        shutil.rmtree(root)
    inp.mkdir(parents=True)
    work.mkdir(parents=True)
    case = {
        "case_id": "SELFCHECK-F4-SYNTHETIC",
        "task_instruction": "Synthetic dirty extraction batch. Not a real paper, not a hidden case.",
        "output_contract": {
            "case_id": "原样保留",
            "status": "completed|partial|input_error",
            "result": "清洗后的可统计数据表",
            "changes": "行级变更记录：row_id + rule_id + before/after + formula",
            "pending": "待确认清单：未知/不兼容单位、未映射名称、冲突、重复建议",
            "anomalies": "缺失、越界、单位问题、解析失败",
        },
        "source": {"title": "Synthetic extraction batch (NOT real)", "doi": None},
    }
    (inp / "case.json").write_text(json.dumps(case, ensure_ascii=False, indent=2), encoding="utf-8")
    (inp / "records.json").write_text(json.dumps(rows(), ensure_ascii=False, indent=2), encoding="utf-8")
    (inp / "unit_rules.json").write_text(json.dumps(
        {"note": "synthetic rule file for layout detection", "prefixes": ["k", "m", "u", "n"],
         "units": {"kg": "mass", "mmol/L": "amount/volume", "ng/mL": "mass/volume"}}, ensure_ascii=False, indent=2),
        encoding="utf-8")
    (inp / "task.md").write_text("# Synthetic cleaning self-check\n\nNot a hidden case.\n", encoding="utf-8")
    cfg = {
        "format": "long",
        "row_id_column": "row_id", "source_id_column": "source_id",
        "metric_column": "metric", "value_column": "raw_value", "unit_column": "unit",
        "condition_columns": ["condition"], "locator_columns": ["locator", "quote"],
        "canonical_names": {
            "body_weight_change": "body_weight_change", "body weight change": "body_weight_change",
            "weight change": "body_weight_change", "glucose": "glucose", "biomarker": "biomarker",
            "temperature": "temperature", "cell viability": "viability", "response": "response",
        },
        "fields": [
            {"canonical": "body_weight_change", "type": "number", "target_unit": "kg",
             "bounds": {"min": -100, "max": 100}},
            {"canonical": "glucose", "type": "number", "target_unit": "mmol/L"},
            {"canonical": "biomarker", "type": "number", "target_unit": "ng/mL"},
            {"canonical": "temperature", "type": "number", "target_unit": "°C"},
            {"canonical": "viability", "type": "number", "target_unit": "%"},
            {"canonical": "response", "type": "category", "allowed_values": ["CR", "PR", "SD", "PD"],
             "synonyms": {"complete response": "CR", "partial response": "PR",
                          "stable disease": "SD", "progressive disease": "PD"}},
        ],
        "conflict_key": ["field", "condition"],
    }
    (work / "cleaning_config.json").write_text(json.dumps(cfg, ensure_ascii=False, indent=2), encoding="utf-8")
    return inp, work


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--work", default="/app/work")
    a = ap.parse_args(argv)
    root = Path(a.work) / "selfcheck"
    inp, work = build(root)
    out = root / "output"

    # 1. read_inputs
    r = run(["read_inputs.py", "--input", str(inp), "--work", str(work)])
    check(r.returncode == 0, "read_inputs.py exits 0")
    model = json.loads((work / "input_model.json").read_text(encoding="utf-8"))
    check(model["case_id"] == "SELFCHECK-F4-SYNTHETIC", "case_id preserved")
    check(len(model["records"]) == 24, "24 input rows loaded")
    check(model["suggested"]["format"] == "long", "suggested layout is long")
    check(model["suggested"]["metric_column"] == "metric" and model["suggested"]["value_column"] == "raw_value",
          "metric/value columns detected")
    check(any(x["file"] == "unit_rules.json" for x in model["rule_files"]), "rule file detected")

    # 2. clean_table CLI
    r = run(["clean_table.py", "--input", str(inp), "--work", str(work), "--output", str(out)])
    check(r.returncode == 0 and "RESULT: PASS" in r.stdout, "clean_table.py PASS (" + r.stdout.strip().splitlines()[-1] + ")")
    cleaned = json.loads((out / "cleaned.json").read_text(encoding="utf-8"))
    recs = cleaned["records"]
    check(len(recs) == 24, "24 cleaned records (no row dropped)")
    by = {}
    for x in recs:
        by.setdefault(x["row_id"], []).append(x)

    def one(rid):
        return by[rid][0]

    # 3. value correctness / flags
    check(one("R001")["value"] == 2.4 and one("R001")["unit"] == "kg", "R001 unchanged 2.4 kg")
    check(one("R002")["value"] == 2.4 and one("R002")["unit"] == "kg", "R002 KG normalized to kg")
    check("unit_normalized" in one("R002")["flags"], "R002 unit_normalized flagged (R05)")
    check(one("R002")["duplicate_of"] == "R001", "R002 identity duplicate of R001")
    check(one("R003")["value"] == -2.4 and one("R003")["unit"] == "kg", "R003 -2400 g -> -2.4 kg")
    check(one("R003")["value_exact"] == "-2.4", "R003 exact value recorded")
    check("unit_converted" in one("R003")["flags"], "R003 unit_converted flagged")
    check(one("R004")["value"] == 5.4 and one("R004")["unit"] == "mmol/L", "R004 mM -> mmol/L value 5.4")
    check(one("R005")["standardized"] is False and one("R005")["unit"] == "mg/dL" and one("R005")["value"] == 97,
          "R005 mg/dL not force-converted")
    check("unit_incompatible" in one("R005")["flags"], "R005 unit_incompatible flagged")
    check(one("R006")["value"] == 1200 and one("R006")["error"] == 300 and one("R006")["unit"] == "ng/mL",
          "R006 1.2 ± 0.3 ug/mL -> 1200 ± 300 ng/mL")
    check(one("R006")["value_exact"] == "1200 ± 300", "R006 exact ± string")
    check(one("R007")["value"] == "10–20" and one("R007")["value_low"] == 10 and one("R007")["value_high"] == 20,
          "R007 range 10–20 preserved")
    check(one("R008")["value"] == 36.5 and one("R008")["unit"] == "°C", "R008 309.65 K -> 36.5 °C")
    check(one("R009")["value"] is None and "missing_value" in one("R009")["flags"], "R009 NA -> null + missing_value")
    check(one("R010")["standardized"] is False and one("R010")["unit"] == "furlongs", "R010 unknown unit kept raw")
    check("unknown_unit" in one("R010")["flags"], "R010 unknown_unit flagged")
    check(one("R013")["value"] == 1.2 and one("R013")["unit"] == "mmol/L", "R013 1200 umol/L -> 1.2 mmol/L")
    check(one("R014")["duplicate_of"] == "R006", "R014 exact duplicate of R006")
    check("exact_duplicate_of:R006" in one("R014")["flags"], "R014 exact_duplicate flag")
    check(one("R015")["value"] == 2.4 and "unit_missing" in one("R015")["flags"] and one("R015")["standardized"] is False,
          "R015 missing unit kept raw + flagged")
    check(one("R016")["value"] == "CR", "R016 'complete response' -> CR")
    check(one("R017")["value"] == "CR", "R017 CR allowed value")
    check(one("R018")["value"] == "surprise outcome" and "unmapped_category" in one("R018")["flags"],
          "R018 unmapped category kept raw + flagged")
    check(one("R019")["value"] == 1.25 and one("R019")["unit"] == "ng/mL", "R019 1,250 pg/mL -> 1.25 ng/mL")
    check(one("R020")["value"] == 2.5 and one("R020")["unit"] == "ng/mL", "R020 2.5e3 pg/mL -> 2.5 ng/mL")
    check(one("R021")["value"] == 999 and "out_of_range" in one("R021")["flags"], "R021 out_of_range flagged, value kept")
    check(one("R022")["value"] is None and "missing_value" in one("R022")["flags"], "R022 n.r. -> null")
    check(one("R023")["value"] == 7 and "unmapped_field" in one("R023")["flags"], "R023 unmapped field flagged")
    check(one("R024")["value"] == "PR", "R024 'partial response' -> PR")

    # 4. duplicates & conflicts
    check(one("R012")["duplicate_of"] == "", "R012 (24 weeks) not merged with 12-week rows")
    check("conflict_group:" not in one("R012")["flags"], "R012 not in 12-week conflict group")
    pending = json.loads((out / "pending_confirmation.json").read_text(encoding="utf-8"))["items"]
    ptypes = {}
    for p in pending:
        ptypes.setdefault(p["type"], []).append(p)
    for t in ("unit_incompatible", "unknown_unit", "unit_missing", "unmapped_category",
              "unmapped_field", "source_conflict"):
        check(t in ptypes, f"pending type {t} present")
    bw = [p for p in ptypes.get("source_conflict", []) if p["field"] == "body_weight_change"]
    check(len(bw) == 1, "one body_weight_change source_conflict")
    if bw:
        rows_in = set(bw[0]["row_ids"])
        check({"R001", "R003", "R011"} <= rows_in, "conflict candidates include P1/P2/P3 rows")
        check("R012" not in rows_in, "24-week row excluded from 12-week conflict")
        vals = {str(c.get("value")) for c in bw[0]["candidates"]}
        check(len(vals) >= 2, "conflict keeps >= 2 distinct values")
    gl = [p for p in ptypes.get("source_conflict", []) if p["field"] == "glucose"]
    check(len(gl) == 1 and any("R013" in p["row_ids"] for p in gl), "glucose conflict includes converted R013")
    check(any(p["type"] == "unit_incompatible" and "R005" in p["row_ids"] for p in pending),
          "mg/dL -> mmol/L pending references R005")
    check(any(p["type"] == "unknown_unit" and "R010" in p["row_ids"] for p in pending),
          "furlongs pending references R010")
    check(any(p["type"] == "unit_missing" and "R015" in p["row_ids"] for p in pending),
          "missing unit pending references R015")
    dedupe = json.loads((out / "dedupe_suggestions.json").read_text(encoding="utf-8"))["groups"]
    id_groups = [g for g in dedupe if g["type"] == "identity_duplicate"]
    check(any(set(g["rows"]) == {"R001", "R002"} for g in id_groups), "identity dup group R001/R002")
    check(any(set(g["rows"]) == {"R006", "R014"} for g in id_groups), "identity dup group R006/R014")
    check(not any("R012" in g["rows"] for g in id_groups), "no identity group crosses conditions (R012)")

    # 5. anomalies
    anoms = json.loads((out / "anomalies.json").read_text(encoding="utf-8"))["items"]
    at = {x["type"] for x in anoms}
    check({"missing_value", "out_of_range", "unit_missing", "unknown_unit", "unit_incompatible"} <= at,
          "anomaly types recorded")
    check(all(a["row_id"] in {r["row_id"] for r in rows()} for a in anoms), "anomalies reference input rows")

    # 6. changes traceability + formulas
    changes = [json.loads(line) for line in (out / "changes.jsonl").read_text(encoding="utf-8").splitlines() if line.strip()]
    check(len(changes) > 0, "changes.jsonl non-empty")
    check(all(c["rule_id"] in CT.RULES for c in changes), "every change rule_id in R01..R20")
    check(all(c.get("row_id") and "before" in c and "after" in c for c in changes), "every change traceable")
    r003_changes = [c for c in changes if c["row_id"] == "R003" and c["rule_id"] == "R06"]
    check(len(r003_changes) == 1 and "formula" in r003_changes[0], "R003 has R06 change with formula")
    r008_changes = [c for c in changes if c["row_id"] == "R008" and c["rule_id"] == "R06"]
    check(len(r008_changes) == 1 and "affine" in r008_changes[0].get("formula", ""), "R008 affine temperature formula")
    r019_changes = [c for c in changes if c["row_id"] == "R019" and c["rule_id"] == "R06"]
    check(len(r019_changes) == 1, "R019 conversion recorded")
    rules_applied = json.loads((out / "rules_applied.json").read_text(encoding="utf-8"))["rules"]
    rcounts = {x["rule_id"]: x["count"] for x in rules_applied}
    check(rcounts.get("R06", 0) >= 5, "R06 counted")
    check(all(x["count"] >= 0 for x in rules_applied), "rule counts present for all R01..R20")

    # 7. result.json contract + status
    res = json.loads((out / "result.json").read_text(encoding="utf-8"))
    contract = json.loads((inp / "case.json").read_text(encoding="utf-8"))["output_contract"]
    check(all(k in res for k in contract), "result.json has every output_contract key")
    check(res.get("case_id") == "SELFCHECK-F4-SYNTHETIC", "result.json case_id")
    check(res.get("status") == "partial", "status partial because pending items exist")
    check(res.get("validation", {}).get("ok") is True, "result.json validation ok")

    # 8. validate_outputs CLI PASS + recomputation is real
    cfg = CT.normalize_config(json.loads((work / "cleaning_config.json").read_text(encoding="utf-8")), model)
    rep = VO.validate(model, cfg, out)
    check(rep["ok"], "validate_outputs PASS")
    check(rep["checks"]["rows_missing"] == 0 and rep["checks"]["rows_unknown"] == 0, "row coverage clean")
    check(rep["checks"]["recompute_checked"] >= 14, "recompute checked numeric records")

    # 9. idempotence
    h1 = {f: sha(out / f) for f in ("cleaned.csv", "cleaned.json", "changes.jsonl", "pending_confirmation.json",
                                    "anomalies.json", "dedupe_suggestions.json")}
    r2 = run(["clean_table.py", "--input", str(inp), "--work", str(work), "--output", str(root / "output2")])
    check(r2.returncode == 0, "second run ok")
    h2 = {f: sha(root / "output2" / f) for f in h1}
    check(h1 == h2, "idempotent outputs (byte-identical across runs)")

    # 10. negative tests on copies
    def bad_copy(name):
        d = root / name
        if d.exists():
            shutil.rmtree(d)
        shutil.copytree(out, d)
        return d

    def neg(mutate, expect_substr, label):
        d = bad_copy("neg_" + hashlib.md5(label.encode()).hexdigest()[:6])
        mutate(d)
        rr = VO.validate(model, cfg, d)
        ok = (not rr["ok"]) and any(expect_substr in e for e in rr["errors"])
        check(ok, label)

    def m_drop(d):
        c = json.loads((d / "cleaned.json").read_text(encoding="utf-8"))
        c["records"] = [x for x in c["records"] if x["row_id"] != "R021"]
        (d / "cleaned.json").write_text(json.dumps(c, ensure_ascii=False), encoding="utf-8")
    neg(m_drop, "missing from cleaned output", "negative: dropped row detected")

    def m_value(d):
        c = json.loads((d / "cleaned.json").read_text(encoding="utf-8"))
        for x in c["records"]:
            if x["row_id"] == "R003":
                x["value_exact"] = "-9.9"
        (d / "cleaned.json").write_text(json.dumps(c, ensure_ascii=False), encoding="utf-8")
    neg(m_value, "!= recomputed", "negative: wrong converted value detected")

    def m_raw(d):
        c = json.loads((d / "cleaned.json").read_text(encoding="utf-8"))
        for x in c["records"]:
            if x["row_id"] == "R001":
                x["raw_value"] = "3.4"
        (d / "cleaned.json").write_text(json.dumps(c, ensure_ascii=False), encoding="utf-8")
    neg(m_raw, "raw_value mutated", "negative: mutated raw value detected")

    def m_rule(d):
        lines = [json.loads(x) for x in (d / "changes.jsonl").read_text(encoding="utf-8").splitlines() if x.strip()]
        lines[0]["rule_id"] = "R99"
        (d / "changes.jsonl").write_text("\n".join(json.dumps(x, ensure_ascii=False) for x in lines) + "\n", encoding="utf-8")
    neg(m_rule, "unknown rule_id", "negative: unknown rule_id detected")

    def m_pending(d):
        p = json.loads((d / "pending_confirmation.json").read_text(encoding="utf-8"))
        p["items"].append({"pending_id": "P999", "type": "unknown_unit", "row_ids": ["R999"],
                           "field": "x", "detail": "bad ref", "rule_id": "R10"})
        (d / "pending_confirmation.json").write_text(json.dumps(p, ensure_ascii=False), encoding="utf-8")
    neg(m_pending, "unknown row_ids", "negative: pending with unknown row detected")

    def m_contract(d):
        rj = json.loads((d / "result.json").read_text(encoding="utf-8"))
        rj.pop("pending", None)
        (d / "result.json").write_text(json.dumps(rj, ensure_ascii=False), encoding="utf-8")
    neg(m_contract, "missing output_contract key", "negative: missing contract key detected")

    def m_cross(d):
        dd = json.loads((d / "dedupe_suggestions.json").read_text(encoding="utf-8"))
        dd["groups"].append({"type": "identity_duplicate", "rows": ["R001", "R012"],
                             "suggestion": "bad merge across conditions"})
        (d / "dedupe_suggestions.json").write_text(json.dumps(dd, ensure_ascii=False), encoding="utf-8")
    neg(m_cross, "mixes different source/field/condition", "negative: cross-condition merge detected")

    passed, total = sum(CHECKS), len(CHECKS)
    print(f"RESULT: {'PASS' if passed == total else 'FAIL'} ({passed}/{total} checks)")
    return 0 if passed == total else 1


if __name__ == "__main__":
    sys.exit(main())
