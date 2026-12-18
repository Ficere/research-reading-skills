#!/usr/bin/env python3
"""Validate field_results.json against the requested fields and the evidence index.

Usage:
  python3 scripts/validate_fields.py --work /app/work [--fields /app/work/field_results.json]
                                     [--model /app/work/case_model.json] [--strict]

Checks (errors block delivery, warnings are reported):
  * one result per requested field_id, no duplicates, no unknown ids
  * status in {reported, not_reported, source_conflict, extraction_failed}
  * reported -> non-null value + exact quote + location; quote is really in the cited record
    (paragraph_id / table row / caption) of the evidence index
  * not_reported / extraction_failed -> value must stay null + a reason
  * source_conflict -> reason + conflicting candidates/citations
  * unit / allowed value / required condition / required comparator follow the field spec
  * a numeric value needs digits in its quote unless marked derived with a formula
  * hedged language ("may", "suggest", "可能", "提示", ...) is flagged for claim-kind review
Exit code 0 = PASS, 1 = FAIL.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))
import index_sources as IX  # noqa: E402

STATUSES = {"reported", "not_reported", "source_conflict", "extraction_failed"}
CLAIM_KINDS = {"reported_value", "explicit_conclusion", "limitation", "speculation",
               "method", "result", "other"}
HEDGE = re.compile(r"\b(?:may|might|could|would|suggest(?:s|ed)?|likely|possibly|probably|appears?|"
                   r"seems?|potential(?:ly)?|is thought to|putative)\b|可能|或许|提示|推测|疑似|有望",
                   re.IGNORECASE)
NUM_RE = re.compile(r"[-+<>≤≥~]?\s*\d[\d,.\s]*(?:[eE][-+]?\d+)?")


def norm_unit(u) -> str:
    if u is None:
        return ""
    s = str(u).strip().lower()
    s = s.replace("μ", "u").replace("µ", "u").replace("º", "°")
    s = re.sub(r"\s+", "", s)
    s = s.replace("per", "/")
    return s


def is_numeric(v) -> bool:
    if isinstance(v, (int, float)) and not isinstance(v, bool):
        return True
    if isinstance(v, str):
        return bool(re.match(r"^\s*[-+<>≤≥~]?\s*\d[\d,.\s]*(?:[eE][-+]?\d+)?\s*$", v))
    return False


def load_field_results(path: Path) -> list:
    obj = json.loads(path.read_text(encoding="utf-8"))
    if isinstance(obj, list):
        return obj
    for k in ("fields", "field_results", "results", "fieldResults"):
        if isinstance(obj.get(k), list):
            return obj[k]
    if isinstance(obj.get("result"), dict):
        for k in ("fields", "field_results"):
            if isinstance(obj["result"].get(k), list):
                return obj["result"][k]
    raise ValueError(f"cannot find a field list in {path}")


def _find_entry(index: dict, pid: str | None) -> list:
    if not pid or not index:
        return []
    hits = [e for e in index.get("entries", [])
            if e.get("record_id") == pid or e.get("locator", {}).get("paragraph_id") == pid]
    if hits:
        return hits
    # suffix / case-insensitive fallback (agent may cite "p3-para-2" of "paper#p3-para-2")
    low = str(pid).lower()
    hits = [e for e in index.get("entries", []) if str(e.get("record_id", "")).lower().endswith(low)]
    return hits


def _ev(r: dict) -> dict:
    ev = r.get("evidence")
    if isinstance(ev, list):
        ev = ev[0] if ev else {}
    return ev if isinstance(ev, dict) else {}


def _quote(r: dict) -> str:
    ev = _ev(r)
    q = ev.get("quote") or r.get("quote") or r.get("evidence_quote") or ""
    return q if isinstance(q, str) else ""


def _locator(r: dict) -> dict:
    ev = _ev(r)
    out = {}
    for k in ("source_id", "paragraph_id", "page", "table_id", "row", "column", "figure_id",
              "section", "location"):
        v = ev.get(k, r.get(k))
        if v not in (None, ""):
            out[k] = v
    return out


def validate(field_results: list, fields: list, index: dict | None = None,
             strict: bool = False) -> dict:
    report = {"ok": True, "errors": [], "warnings": [], "stats": {},
              "field_checks": []}
    errs, warns = report["errors"], report["warnings"]

    def err(fid, code, msg):
        errs.append({"field_id": fid, "code": code, "message": msg})

    def warn(fid, code, msg):
        warns.append({"field_id": fid, "code": code, "message": msg})

    spec_by_id = {f["field_id"]: f for f in fields}
    seen = {}
    for r in field_results:
        if not isinstance(r, dict):
            err(None, "bad_result_item", "field result is not an object")
            continue
        fid = r.get("field_id") or r.get("fieldId") or r.get("id")
        if fid in (None, ""):
            err(None, "missing_field_id", f"result item without field_id: {str(r)[:120]}")
            continue
        fid = str(fid)
        if fid in seen:
            err(fid, "duplicate_field_id", "field_id appears more than once")
        seen[fid] = r
    for f in fields:
        if f["field_id"] not in seen:
            err(f["field_id"], "missing_field", "requested field has no result")
    for fid in seen:
        if fid not in spec_by_id:
            warn(fid, "unknown_field_id", "result is for a field_id not in target-fields")
            if strict:
                err(fid, "unknown_field_id_strict", "strict mode rejects unknown field_id")

    status_counts = {}
    entries = index.get("entries", []) if index else []
    for fid, r in seen.items():
        spec = spec_by_id.get(fid, {})
        st = r.get("status")
        checks = []
        if st not in STATUSES:
            err(fid, "bad_status", f"status {st!r} not in {sorted(STATUSES)}")
        else:
            status_counts[st] = status_counts.get(st, 0) + 1
        value = r.get("value", r.get("scalar"))
        unit = r.get("units", r.get("unit"))
        quote = _quote(r)
        ev = _ev(r)
        loc = _locator(r)
        reason = r.get("reason") or r.get("note") or r.get("notes") or ""

        # ---------------- status-specific requirements
        if st == "reported":
            if value is None or (isinstance(value, str) and not value.strip()) or value == []:
                err(fid, "reported_without_value", "status=reported but value is empty")
            if not quote:
                err(fid, "reported_without_quote", "status=reported needs evidence.quote (literal)")
            if not loc:
                err(fid, "reported_without_location",
                    "status=reported needs a location (paragraph_id/table row/page/figure)")
            if "source_id" not in loc:
                warn(fid, "missing_source_id", "evidence has no source_id")
        elif st in ("not_reported", "extraction_failed"):
            if value not in (None, "", []):
                err(fid, "nonnull_value_for_" + st, f"status={st} must keep value null, got {value!r}")
            if not str(reason).strip():
                err(fid, "missing_reason", f"status={st} needs a reason/note")
        elif st == "source_conflict":
            if not str(reason).strip():
                err(fid, "missing_reason", "status=source_conflict needs a reason")
            cand = r.get("candidates") or r.get("conflicts") or r.get("conflicting_values")
            if not cand and not quote:
                err(fid, "conflict_missing_evidence",
                    "status=source_conflict needs conflicting candidates or citations")
            if value not in (None, "", []) and not cand:
                warn(fid, "conflict_with_scalar",
                     "scalar value set without candidates; a conflict must not be silently resolved")

        # ---------------- evidence resolution against the index
        if quote:
            pid = loc.get("paragraph_id") or loc.get("record_id") or ev.get("record_id")
            cited = _find_entry(index, pid) if (index and pid) else []
            if index:
                if cited:
                    hit = any(IX.quote_in_entry(e, quote) for e in cited)
                    if not hit:
                        elsewhere = IX.locate_quote(index, quote)
                        if elsewhere:
                            err(fid, "quote_not_in_cited_location",
                                f"quote is not in cited record {pid}; found in "
                                f"{[h['record_id'] for h in elsewhere[:3]]}")
                        else:
                            err(fid, "quote_not_in_sources",
                                "quote not found anywhere in the evidence index")
                else:
                    hits = IX.locate_quote(index, quote)
                    if hits:
                        warn(fid, "paragraph_id_not_in_index",
                             f"cited paragraph_id {pid!r} not in index; quote found in "
                             f"{[h['record_id'] for h in hits[:3]]}")
                        checks.append("quote_located_elsewhere")
                    else:
                        err(fid, "quote_not_in_sources",
                            "quote not found anywhere in the evidence index")
                if len(ix_norm(quote)) < 12 and st == "reported":
                    warn(fid, "quote_short", "evidence quote is shorter than 12 characters")
            else:
                warn(fid, "no_evidence_index", "no evidence_index.json: quote could not be resolved")

        # ---------------- unit / allowed values / condition / comparator
        spec_unit = norm_unit(spec.get("unit"))
        res_unit = norm_unit(unit)
        if st == "reported" and spec_unit:
            if not res_unit:
                err(fid, "missing_unit", f"field spec expects unit {spec['unit']!r} but result has none")
            elif spec_unit != res_unit:
                err(fid, "unit_mismatch", f"field spec unit {spec['unit']!r} != result unit {unit!r}")
        allowed = spec.get("allowed_values")
        if st == "reported" and isinstance(allowed, list) and allowed:
            al = {str(a).strip().lower() for a in allowed}
            if str(value).strip().lower() not in al:
                err(fid, "value_not_allowed", f"value {value!r} not in allowed_values {allowed}")
        if st == "reported" and spec.get("requires_condition"):
            if not str(r.get("experimental_condition") or r.get("condition") or "").strip():
                err(fid, "missing_condition", "field spec requires an experimental_condition")
        if st == "reported" and spec.get("requires_comparator"):
            if not str(r.get("comparator") or "").strip():
                err(fid, "missing_comparator", "field spec requires a comparator")

        # ---------------- numeric evidence
        if st == "reported" and is_numeric(value):
            derived = bool(r.get("derived") or r.get("calculation") or r.get("derivation")
                           or r.get("formula"))
            nums = re.findall(r"\d+(?:[.,]\d+)?", quote)
            if quote and not nums and not derived:
                err(fid, "numeric_value_without_numeric_evidence",
                    "numeric value reported but the quote contains no digits and no derivation is given")
            elif quote and nums and not derived:
                vstr = str(value).replace(",", "")
                m = re.search(r"\d+(?:\.\d+)?", vstr)
                if m:
                    tok = m.group(0)
                    if tok not in quote.replace(",", "") and tok.rstrip("0").rstrip(".") not in quote:
                        warn(fid, "value_digits_not_in_quote",
                             f"value digits {tok} not literally present in quote (check conversion/rounding)")

        # ---------------- hedge / claim-kind review
        kind = r.get("claim_kind") or r.get("kind")
        if kind is not None and kind not in CLAIM_KINDS:
            warn(fid, "unknown_claim_kind", f"claim_kind {kind!r} not in {sorted(CLAIM_KINDS)}")
        if quote and HEDGE.search(quote):
            if kind == "explicit_conclusion":
                warn(fid, "hedged_quote_marked_explicit",
                     "hedged wording in quote but claim_kind=explicit_conclusion")
            elif kind is None and spec.get("category") in ("conclusion", "claim"):
                warn(fid, "hedge_kind_unset", "hedged wording: record claim_kind (speculation/limitation)")

        if not any(e["field_id"] == fid for e in errs):
            checks.append("ok")
        report["field_checks"].append({"field_id": fid, "status": st,
                                       "checks": checks,
                                       "has_quote": bool(quote),
                                       "location": loc})

    report["stats"] = {
        "requested": len(fields),
        "delivered": len(seen),
        "missing": max(0, len(fields) - len(seen)),
        "status_counts": status_counts,
        "reported": status_counts.get("reported", 0),
        "errors": len(errs),
        "warnings": len(warns),
    }
    if strict:
        report["stats"]["errors"] = len(errs)
    report["ok"] = len(errs) == 0
    return report


def ix_norm(s: str) -> str:
    return re.sub(r"\s+", " ", s or "").strip()


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--work", default="/app/work")
    ap.add_argument("--fields", default=None, help="field_results json (default <work>/field_results.json)")
    ap.add_argument("--model", default=None, help="case_model.json (default <work>/case_model.json)")
    ap.add_argument("--strict", action="store_true")
    ap.add_argument("--out", default=None)
    a = ap.parse_args(argv)
    work = Path(a.work)
    model_path = Path(a.model) if a.model else work / "case_model.json"
    if not model_path.is_file():
        print(f"ERROR: {model_path} not found; run read_case.py first", file=sys.stderr)
        return 2
    model = json.loads(model_path.read_text(encoding="utf-8"))
    fields = model.get("fields") or []
    fields_path = Path(a.fields) if a.fields else work / "field_results.json"
    if not fields_path.is_file():
        alt = Path("/app/output/result.json")
        if a.fields is None and alt.is_file():
            fields_path = alt
        else:
            print(f"ERROR: {fields_path} not found", file=sys.stderr)
            return 2
    results = load_field_results(fields_path)
    index = None
    idx_path = work / "evidence_index.json"
    if idx_path.is_file():
        index = json.loads(idx_path.read_text(encoding="utf-8"))
    report = validate(results, fields, index, strict=a.strict)
    report["source_file"] = str(fields_path)
    out = Path(a.out) if a.out else work / "validation_report.json"
    out.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({"ok": report["ok"], "stats": report["stats"],
                      "errors": report["errors"][:20], "warnings": report["warnings"][:20]},
                     ensure_ascii=False, indent=2))
    print("RESULT:", "PASS" if report["ok"] else "FAIL")
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
