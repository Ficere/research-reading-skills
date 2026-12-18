#!/usr/bin/env python3
"""Gate for cleaning outputs: coverage, provenance, traceability, recomputation, conflict handling.

Usage:
  python3 scripts/validate_outputs.py --work /app/work --output /app/output [--input /input]

Checks:
  * every input row_id is represented in cleaned.json; no unknown row_id; nothing dropped
  * raw_value equals the input cell (raw values are never mutated)
  * every change has row_id + rule_id (R01..R20) + before + after
  * every pending item / anomaly references existing rows and a known rule
  * converted records recompute from raw_value + raw_unit + config to value_exact
  * non-standardized records were NOT converted (value equals parsed raw number)
  * identity-duplicate groups share the same field/condition/source (no cross-condition merge)
  * conflict pending items really contain >= 2 distinct values
  * result.json contains case_id + every output_contract key
Exit 0 = PASS, 1 = FAIL.
"""
from __future__ import annotations

import argparse
import json
import sys
from decimal import Decimal, InvalidOperation
from pathlib import Path

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))
import clean_table as CT  # noqa: E402


def _load_lines(p: Path):
    if not p.is_file():
        return []
    rows = []
    for line in p.read_text(encoding="utf-8").splitlines():
        if line.strip():
            rows.append(json.loads(line))
    return rows


def _dec(s):
    try:
        return Decimal(str(s))
    except (InvalidOperation, ValueError):
        return None


def _close(a, b, rel=1e-9):
    da, db = _dec(a), _dec(b)
    if da is None or db is None:
        return str(a) == str(b)
    if da == db:
        return True
    if da == 0 or db == 0:
        return abs(da - db) <= Decimal("1e-12")
    return abs(da - db) <= abs(db) * Decimal(str(rel))


def validate(model: dict, cfg: dict, out_dir: Path, input_dir: str | None = None) -> dict:
    errors: list[str] = []
    checks: dict[str, int] = {}
    out = Path(out_dir)

    def err(msg):
        errors.append(msg)

    required_files = ["cleaned.csv", "cleaned.json", "changes.jsonl", "pending_confirmation.json",
                      "anomalies.json", "dedupe_suggestions.json", "rules_applied.json",
                      "cleaning_report.md", "result.json"]
    for f in required_files:
        if not (out / f).is_file():
            err(f"missing output file {f}")
    if errors:
        return {"ok": False, "errors": errors, "checks": checks}

    cleaned = json.loads((out / "cleaned.json").read_text(encoding="utf-8"))
    records = cleaned.get("records") or []
    changes = _load_lines(out / "changes.jsonl")
    pending = (json.loads((out / "pending_confirmation.json").read_text(encoding="utf-8")) or {}).get("items") or []
    anomalies = (json.loads((out / "anomalies.json").read_text(encoding="utf-8")) or {}).get("items") or []
    dedupe = (json.loads((out / "dedupe_suggestions.json").read_text(encoding="utf-8")) or {}).get("groups") or []
    result = json.loads((out / "result.json").read_text(encoding="utf-8"))

    input_rows = model.get("records") or []
    in_ids = [str(r.get("row_id")) for r in input_rows]
    in_by_id = {str(r.get("row_id")): r for r in input_rows}
    rec_ids = [str(r.get("row_id")) for r in records]
    checks["input_rows"] = len(in_ids)
    checks["cleaned_records"] = len(records)

    # 1. coverage / no invented rows
    missing = sorted(set(in_ids) - set(rec_ids))
    unknown = sorted(set(rec_ids) - set(in_ids))
    checks["rows_missing"] = len(missing)
    checks["rows_unknown"] = len(unknown)
    if missing:
        err(f"input row_ids missing from cleaned output: {missing[:10]}")
    if unknown:
        err(f"cleaned output contains row_ids not in input: {unknown[:10]}")

    # 2. raw_value fidelity
    raw_map = {}
    if cfg.get("format") == "long":
        vcol = cfg.get("value_column")
        for i, r in enumerate(input_rows):
            rid = str(r.get("row_id"))
            raw_map[rid] = "" if r.get(vcol) is None else str(r.get(vcol))
    bad_raw = 0
    for rec in records:
        rid = str(rec.get("row_id"))
        if cfg.get("format") == "long" and rid in raw_map:
            if str(rec.get("raw_value", "")) != raw_map[rid]:
                bad_raw += 1
                err(f"raw_value mutated for row {rid} field {rec.get('field')}: "
                    f"{rec.get('raw_value')!r} != input {raw_map[rid]!r}")
        elif cfg.get("format") != "long":
            row = in_by_id.get(rid)
            if row is not None:
                vals = {("" if v is None else str(v)) for v in row.values()}
                if str(rec.get("raw_value", "")) not in vals:
                    bad_raw += 1
                    err(f"raw_value {rec.get('raw_value')!r} not found in input row {rid}")
    checks["raw_value_mismatches"] = bad_raw

    # 3. changes traceability
    known_rules = set(CT.RULES)
    bad_changes = 0
    for c in changes:
        cid = c.get("change_id")
        if str(c.get("row_id")) not in in_by_id:
            bad_changes += 1
            err(f"change {cid} references unknown row_id {c.get('row_id')}")
        if c.get("rule_id") not in known_rules:
            bad_changes += 1
            err(f"change {cid} has unknown rule_id {c.get('rule_id')}")
        for k in ("row_id", "rule_id", "action", "before", "after"):
            if k not in c:
                bad_changes += 1
                err(f"change {cid} missing key {k}")
    checks["changes"] = len(changes)
    checks["bad_changes"] = bad_changes

    # 4. pending / anomalies / dedupe references
    bad_refs = 0
    for p in pending:
        rids = p.get("row_ids") or []
        if not rids or any(str(x) not in in_by_id for x in rids):
            bad_refs += 1
            err(f"pending {p.get('pending_id')} references unknown row_ids {rids}")
        if p.get("rule_id") not in known_rules:
            bad_refs += 1
            err(f"pending {p.get('pending_id')} has unknown rule_id {p.get('rule_id')}")
        if not p.get("type") or not p.get("detail"):
            bad_refs += 1
            err(f"pending {p.get('pending_id')} lacks type/detail")
    for a in anomalies:
        if str(a.get("row_id")) not in in_by_id:
            bad_refs += 1
            err(f"anomaly {a.get('anomaly_id')} references unknown row_id {a.get('row_id')}")
        if a.get("rule_id") not in known_rules:
            bad_refs += 1
            err(f"anomaly {a.get('anomaly_id')} has unknown rule_id {a.get('rule_id')}")
    for g in dedupe:
        for x in g.get("rows") or []:
            if str(x) not in in_by_id:
                bad_refs += 1
                err(f"dedupe group references unknown row {x}")
    checks["pending_items"] = len(pending)
    checks["anomalies"] = len(anomalies)
    checks["dedupe_groups"] = len(dedupe)
    checks["bad_references"] = bad_refs

    # 5. recomputation from raw_value + raw_unit
    rec_by_row = {}
    for rec in records:
        rec_by_row.setdefault(str(rec.get("row_id")), []).append(rec)
    bad_recompute = 0
    checked = 0
    for rec in records:
        parsed = CT.parse_value(rec.get("raw_value", ""))
        kind = parsed.get("kind")
        if kind in ("missing", "text"):
            continue
        target = None
        flags = str(rec.get("flags") or "")
        unit_out = rec.get("unit") or ""
        raw_unit = rec.get("raw_unit") or ""
        converted = "unit_converted" in flags
        if converted:
            target = unit_out
        if parsed.get("unit") and not raw_unit:
            raw_unit = parsed["unit"]
        try:
            nums = CT.shape_of(parsed)
            if converted:
                conv = CT.convert_numbers(nums, raw_unit, target, affine=cfg.get("affine_temperature", True))
                expected = conv
            else:
                expected = nums
        except CT.UnitError:
            if converted:
                bad_recompute += 1
                err(f"row {rec.get('row_id')} field {rec.get('field')} marked converted but unit conversion fails "
                    f"({raw_unit!r} -> {target!r})")
            continue
        checked += 1
        if kind == "number":
            if not _close(rec.get("value_exact"), CT.dec_str(expected.get("value"))):
                bad_recompute += 1
                err(f"row {rec.get('row_id')} field {rec.get('field')}: value_exact {rec.get('value_exact')} "
                    f"!= recomputed {CT.dec_str(expected.get('value'))} ({rec.get('raw_value')} {raw_unit})")
        elif kind == "pm":
            parts = [x.strip() for x in str(rec.get("value_exact", "")).split("±")]
            ok_pm = (len(parts) == 2 and _close(parts[0], CT.dec_str(expected.get("value")))
                     and _close(parts[1], CT.dec_str(expected.get("error")))
                     and _close(rec.get("error_exact"), CT.dec_str(expected.get("error"))))
            if not ok_pm:
                bad_recompute += 1
                err(f"row {rec.get('row_id')} field {rec.get('field')}: ± value/error do not recompute")
        elif kind == "range":
            parts = str(rec.get("value_exact", "")).split("–")
            if len(parts) == 2:
                if not _close(parts[0], CT.dec_str(expected["low"])) or not _close(parts[1], CT.dec_str(expected["high"])):
                    bad_recompute += 1
                    err(f"row {rec.get('row_id')} field {rec.get('field')}: range does not recompute "
                        f"({parts} vs {CT.dec_str(expected['low'])},{CT.dec_str(expected['high'])})")
            else:
                bad_recompute += 1
                err(f"row {rec.get('row_id')} field {rec.get('field')}: range value_exact malformed {rec.get('value_exact')!r}")
        # non-standardized must not have been converted
        if not rec.get("standardized") and converted:
            bad_recompute += 1
            err(f"row {rec.get('row_id')} field {rec.get('field')}: standardized=false but flagged unit_converted")
    checks["recompute_checked"] = checked
    checks["recompute_mismatches"] = bad_recompute

    # 6. dedupe groups never cross condition/source (identity merges only)
    cross = 0
    for g in dedupe:
        if g.get("type") != "identity_duplicate":
            continue
        sig = set()
        for rid in g.get("rows") or []:
            for r in rec_by_row.get(str(rid), []):
                sig.add((r.get("source_id"), r.get("field"), r.get("condition")))
        if len(sig) > 1:
            cross += 1
            err(f"identity duplicate group {g.get('rows')} mixes different source/field/condition: {sorted(sig)}")
    checks["cross_context_duplicate_groups"] = cross

    # 7. conflicts really contain >= 2 distinct values
    bad_conflicts = 0
    for p in pending:
        if p.get("type") in ("source_conflict", "same_source_conflict"):
            cands = p.get("candidates") or []
            vals = {str((c.get("value"), c.get("unit"))) for c in cands}
            if len(vals) < 2:
                bad_conflicts += 1
                err(f"conflict {p.get('pending_id')} has fewer than 2 distinct values: {vals}")
    checks["conflict_items"] = sum(1 for p in pending if p.get("type") in ("source_conflict", "same_source_conflict"))
    checks["bad_conflicts"] = bad_conflicts

    # 8. result.json contract keys
    contract = model.get("output_contract") if isinstance(model.get("output_contract"), dict) else {}
    for k in contract:
        if k not in result:
            err(f"result.json missing output_contract key {k!r}")
    if str(result.get("case_id")) != str(model.get("case_id")):
        err(f"result.json case_id {result.get('case_id')!r} != input case_id {model.get('case_id')!r}")
    summary = (result.get("result") or {}).get("summary") or {}
    if summary.get("measurement_records") != len(records):
        err("result.json summary measurement_records != cleaned.json record count")
    checks["contract_keys"] = len(contract)
    return {"ok": len(errors) == 0, "errors": errors, "checks": checks}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--input", default="/input")
    ap.add_argument("--work", default="/app/work")
    ap.add_argument("--output", default="/app/output")
    ap.add_argument("--config", default=None)
    a = ap.parse_args(argv)
    work = Path(a.work)
    model_path = work / "input_model.json"
    if not model_path.is_file():
        print(f"ERROR: {model_path} missing; run read_inputs.py first", file=sys.stderr)
        return 2
    model = json.loads(model_path.read_text(encoding="utf-8"))
    cfg_path = Path(a.config) if a.config else work / "cleaning_config.json"
    raw_cfg = json.loads(cfg_path.read_text(encoding="utf-8")) if cfg_path.is_file() else {}
    cfg = CT.normalize_config(raw_cfg, model)
    report = validate(model, cfg, Path(a.output), a.input)
    print(json.dumps(report, ensure_ascii=False, indent=2))
    print("RESULT:", "PASS" if report["ok"] else "FAIL")
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
