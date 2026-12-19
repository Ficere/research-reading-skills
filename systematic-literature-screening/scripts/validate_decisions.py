#!/usr/bin/env python3
"""Step 3/4: validate one annotator's title/abstract screening decisions.

Usage:
  python3 validate_decisions.py --work /app/work --decisions decisions_A.json [--lenient]

Checks (hard errors unless --lenient):
  * every deduplicated record has exactly one decision; no unknown record ids
  * decision in {include, exclude, refer}
  * criteria_version equals the current criteria version (no criteria drift)
  * exclude -> reason_code is an exclusion criterion id
  * include -> reason_code INC (or an inclusion id) + criteria_met lists inclusion ids
  * refer -> reason_code REFER + note
  * evidence quote is verbatim in title/abstract/metadata of THAT record
Writes work/screen_<annotator>.json with normalised decisions and validation results.
"""
from __future__ import annotations

import argparse
import re
from pathlib import Path

from sclib import load_json, now_iso, quote_in_source, save_json, _s

DECISION_MAP = {
    "include": "include", "included": "include", "in": "include", "inc": "include", "纳入": "include",
    "exclude": "exclude", "excluded": "exclude", "ex": "exclude", "exc": "exclude", "排除": "exclude",
    "refer": "refer", "referred": "refer", "uncertain": "refer", "borderline": "refer", "maybe": "refer",
    "待定": "refer", "转人工": "refer",
}
EVIDENCE_FIELDS = ("title", "abstract", "authors", "venue", "year", "language", "doi", "pmid", "arxiv", "url", "type", "tags")


def record_text(rec, field):
    if field == "meta":
        return ""
    if field.startswith("raw."):
        return _s((rec.get("raw") or {}).get(field[4:]))
    val = rec.get(field)
    if isinstance(val, list):
        return " ; ".join(_s(v) for v in val)
    if isinstance(val, dict):
        return " ; ".join(f"{k}: {_s(v)}" for k, v in val.items())
    return _s(val)


def norm_evidence(raw, default_field="title"):
    out = []
    if raw is None:
        return out
    if isinstance(raw, str):
        out.append({"field": default_field, "quote": raw})
    elif isinstance(raw, dict):
        f = _s(raw.get("field") or raw.get("source_field") or raw.get("section") or default_field).lower().strip()
        q = _s(raw.get("quote") or raw.get("text") or raw.get("snippet") or raw.get("span") or raw.get("evidence"))
        if q:
            out.append({"field": f or default_field, "quote": q})
    elif isinstance(raw, list):
        for it in raw:
            out.extend(norm_evidence(it, default_field))
    return out


def norm_decisions(obj, default_annotator="A"):
    if isinstance(obj, list):
        obj = {"decisions": obj}
    if not isinstance(obj, dict):
        raise SystemExit("ERROR: decisions file must be a JSON object or list")
    annotator = _s(obj.get("annotator") or obj.get("reviewer") or obj.get("rater") or default_annotator) or default_annotator
    crit_version = obj.get("criteria_version") or obj.get("version")
    raw_list = obj.get("decisions") or obj.get("screening") or obj.get("records") or obj.get("labels") or []
    decisions = []
    for i, d in enumerate(raw_list):
        if not isinstance(d, dict):
            continue
        rid = _s(d.get("record_id") or d.get("id") or d.get("rec_id") or d.get("record")).strip()
        dec_raw = _s(d.get("decision") or d.get("label") or d.get("judgment") or d.get("verdict") or d.get("action")).strip().lower()
        dec = DECISION_MAP.get(dec_raw, dec_raw)
        rc = _s(d.get("reason_code") or d.get("code") or d.get("reason") or d.get("criterion_id")).strip().upper()
        cm = d.get("criteria_met") or d.get("criteria_satisfied") or []
        if isinstance(cm, str):
            cm = [x.strip().upper() for x in re.split(r"[,;/\s]+", cm) if x.strip()]
        elif isinstance(cm, list):
            cm = [_s(x).strip().upper() for x in cm if _s(x).strip()]
        else:
            cm = []
        ev = norm_evidence(d.get("evidence") or d.get("evidence_quote") or d.get("quote") or d.get("support"),
                           _s(d.get("evidence_field") or d.get("field") or "title").lower() or "title")
        note = _s(d.get("note") or d.get("notes") or d.get("rationale") or d.get("comment")).strip()
        decisions.append({
            "record_id": rid, "decision": dec, "reason_code": rc, "criteria_met": cm,
            "evidence": ev, "note": note, "_index": i,
            "_annotator": _s(d.get("annotator") or d.get("reviewer") or "").strip() or annotator,
        })
    return {"annotator": annotator, "criteria_version": _s(crit_version) if crit_version is not None else None, "decisions": decisions}


def validate(dec_obj, records, criteria, lenient=False):
    errors, warnings = [], []
    ids = [r["id"] for r in records]
    by_id = {r["id"]: r for r in records}
    decisions = dec_obj["decisions"]
    inc_ids = {c["id"] for c in criteria.get("inclusion", [])}
    exc_ids = {c["id"] for c in criteria.get("exclusion", [])}
    cur_version = _s(criteria.get("version") or "v1")

    if dec_obj.get("criteria_version") is None:
        (warnings if lenient else errors).append("criteria_version missing on decisions file; cannot verify drift")
    elif _s(dec_obj["criteria_version"]) != cur_version:
        old = sorted({d["record_id"] for d in decisions if d["record_id"]})
        errors.append(f"CRITERIA_DRIFT: decisions made under version {dec_obj['criteria_version']} but current criteria version is {cur_version}; re-screen ALL {len(old)} records under the current version")
    seen = {}
    for d in decisions:
        rid = d["record_id"]
        if not rid:
            errors.append(f"decision #{d['_index']} has no record_id")
            continue
        if rid not in by_id:
            errors.append(f"unknown record_id: {rid}")
            continue
        if rid in seen:
            errors.append(f"duplicate decision for record {rid}")
            continue
        seen[rid] = d
    missing = [i for i in ids if i not in seen]
    if missing:
        errors.append(f"ALL_RECORD_SCREENING violated: missing decisions for {len(missing)} records: {missing}")
    extra_note = len(decisions) - len(seen)

    for d in decisions:
        rid = d["record_id"]
        if rid not in by_id:
            continue
        rec = by_id[rid]
        dec, rc = d["decision"], d["reason_code"]
        if dec not in ("include", "exclude", "refer"):
            errors.append(f"{rid}: invalid decision '{dec}' (must be include/exclude/refer)")
            continue
        if dec == "exclude":
            if not exc_ids:
                if not re.match(r"^[A-Z][A-Z0-9_\-]{1,15}$", rc):
                    errors.append(f"{rid}: exclusion reason_code missing/invalid: '{rc}'")
            elif rc not in exc_ids:
                errors.append(f"{rid}: exclude reason_code '{rc}' is not an exclusion criterion id {sorted(exc_ids)}")
        elif dec == "include":
            if rc not in ("INC", "INCLUDE") and rc not in inc_ids:
                errors.append(f"{rid}: include must use reason_code=INC (or an inclusion id); got '{rc}'")
            if rc in inc_ids and rc not in d["criteria_met"]:
                d["criteria_met"].append(rc)
            if not d["criteria_met"]:
                (warnings if lenient else errors).append(f"{rid}: include decision must list which inclusion criteria it meets in criteria_met")
            bad = [c for c in d["criteria_met"] if c not in inc_ids]
            if bad and inc_ids:
                errors.append(f"{rid}: criteria_met references unknown inclusion criteria {bad}")
            if inc_ids and not (set(d["criteria_met"]) & inc_ids):
                (warnings if lenient else errors).append(f"{rid}: criteria_met has no current inclusion criterion id {sorted(inc_ids)}")
        elif dec == "refer":
            if rc not in ("REFER", "REF") and not rc.startswith("REF"):
                (warnings if lenient else errors).append(f"{rid}: refer decisions should use reason_code REFER; got '{rc}'")
            if not d["note"]:
                (warnings if lenient else errors).append(f"{rid}: refer decision needs a note explaining what is unresolved")
            if not d["evidence"] and not d["note"]:
                errors.append(f"{rid}: refer decision needs evidence or note")
        # evidence validation
        if not d["evidence"]:
            if dec in ("include", "exclude"):
                (warnings if lenient else errors).append(f"{rid}: {dec} decision has no evidence snippet")
            continue
        for ev in d["evidence"]:
            field = (ev.get("field") or "title").lower()
            quote = ev.get("quote") or ""
            if field == "meta":
                if quote.strip() in ("abstract_missing", "abstract_empty", "no_abstract"):
                    if (rec.get("abstract") or "").strip():
                        errors.append(f"{rid}: meta token '{quote}' used but the record HAS an abstract")
                else:
                    errors.append(f"{rid}: meta evidence token '{quote}' not recognised (use abstract_missing only when abstract is empty)")
                continue
            if field not in EVIDENCE_FIELDS and not field.startswith("raw."):
                # try to find field in raw
                if field in (rec.get("raw") or {}):
                    field = "raw." + field
                else:
                    errors.append(f"{rid}: evidence field '{field}' not available for this record")
                    continue
            text = record_text(rec, field)
            ok, mode = quote_in_source(quote, text)
            if not ok:
                errors.append(f"{rid}: evidence quote not found verbatim in {field}: {quote[:90]!r}")
            else:
                ev["match"] = mode
    # annotator consistency (informational)
    annots = sorted({d.get("_annotator") for d in decisions if d.get("_annotator")})
    out = {
        "annotator": dec_obj["annotator"],
        "criteria_version": dec_obj.get("criteria_version") or cur_version,
        "current_criteria_version": cur_version,
        "generated_at": now_iso(),
        "counts": {
            "records": len(ids),
            "decisions": len(seen),
            "include": sum(1 for d in decisions if d["decision"] == "include"),
            "exclude": sum(1 for d in decisions if d["decision"] == "exclude"),
            "refer": sum(1 for d in decisions if d["decision"] == "refer"),
            "duplicate_decision_entries": max(0, extra_note),
            "missing": len(missing),
        },
        "decisions": [{k: v for k, v in d.items() if not k.startswith("_")} for d in decisions if d["record_id"] in by_id],
        "validation": {"ok": not errors, "errors": errors, "warnings": warnings, "lenient": lenient},
        "decision_sources": annots,
    }
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--work", default="/app/work")
    ap.add_argument("--decisions", required=True)
    ap.add_argument("--lenient", action="store_true", help="external/supplied opinions may lack evidence/criteria_met; report as warnings")
    ap.add_argument("--out", default=None)
    args = ap.parse_args()
    work = Path(args.work)
    raw = load_json(args.decisions if Path(args.decisions).is_absolute() else work / args.decisions)
    if raw is None:
        raise SystemExit(f"ERROR: decisions file not found: {args.decisions}")
    records_obj = load_json(work / "records_unique.json")
    criteria = load_json(work / "criteria.json")
    if not records_obj or not criteria:
        raise SystemExit("ERROR: run discover_input.py and dedup.py first")
    dec_obj = norm_decisions(raw)
    out = validate(dec_obj, records_obj["records"], criteria, lenient=args.lenient)
    fname = args.out or f"screen_{re.sub(r'[^A-Za-z0-9]+', '_', out['annotator'])}.json"
    save_json(work / fname, out)
    c = out["counts"]
    print(f"VALIDATE [{out['annotator']}]: records={c['records']} decisions={c['decisions']} include={c['include']} exclude={c['exclude']} refer={c['refer']} missing={c['missing']}")
    for w in out["validation"]["warnings"]:
        print(f"WARN: {w}")
    for e in out["validation"]["errors"]:
        print(f"ERROR: {e}")
    print(f"RESULT: {'PASS' if out['validation']['ok'] else 'FAIL'} -> {work / fname}")
    if not out["validation"]["ok"]:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
