#!/usr/bin/env python3
"""Assemble delivery files from field_results.json + case_model.json and run the gate.

Usage:
  python3 scripts/assemble.py --input /input --work /app/work --output /app/output [--strict]

Writes:
  <output>/result.json            case_id + every output_contract field + validation summary
  <output>/field_results.json     {"case_id", "fields":[one entry per requested field_id]}
  <output>/results.jsonl          one JSON object per field (for batch use)
  <output>/claims.json            key claims with kind + evidence + location
  <output>/uncertainties.json     not_reported / source_conflict / extraction_failed items
  <output>/evidence_map.json      cited quote -> resolved location
  <output>/extraction_report.md   human-readable ledger
Exit code 0 = PASS (no validation errors), 1 = FAIL.
"""
from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))
import index_sources as IX  # noqa: E402
import validate_fields as VF  # noqa: E402


def _load_json(p: Path, default=None):
    if p.is_file():
        return json.loads(p.read_text(encoding="utf-8"))
    return default


def _claim_kind(r: dict, spec: dict) -> str:
    k = r.get("claim_kind") or r.get("kind")
    if k:
        return str(k)
    cat = (spec.get("category") or "").lower()
    if any(w in cat for w in ("conclusion", "claim", "finding", "insight")):
        return "explicit_conclusion"
    if any(w in cat for w in ("limitation", "caveat")):
        return "limitation"
    if any(w in cat for w in ("speculat", "hypothes")):
        return "speculation"
    return "reported_value"


def _fmt_value(r: dict) -> str:
    v = r.get("value")
    if isinstance(v, (dict, list)):
        v = json.dumps(v, ensure_ascii=False)
    parts = [str(v)]
    if r.get("units") or r.get("unit"):
        parts.append(str(r.get("units") or r.get("unit")))
    extra = []
    for k, label in (("statistic", "stat"), ("experimental_condition", "cond"),
                     ("comparator", "vs"), ("error", "err")):
        if r.get(k) not in (None, ""):
            extra.append(f"{label}={r[k]}")
    return " ".join(p for p in parts if p not in (None, "")) + (" (" + "; ".join(extra) + ")" if extra else "")


def assemble(model: dict, field_results: list, index: dict | None, work: Path,
             report: dict) -> dict:
    fields = model.get("fields") or []
    spec_by_id = {f["field_id"]: f for f in fields}
    by_id = {}
    for r in field_results:
        if isinstance(r, dict):
            fid = r.get("field_id") or r.get("id")
            if fid not in (None, "") and str(fid) not in by_id:
                by_id[str(fid)] = r

    # ---------------- claims
    claims = []
    explicit_claims = _load_json(work / "claims.json", [])
    if isinstance(explicit_claims, dict):
        explicit_claims = explicit_claims.get("claims", [])
    for c in explicit_claims or []:
        if isinstance(c, dict):
            c = dict(c)
            c.setdefault("claim_id", f"C{len(claims) + 1:03d}")
            claims.append(c)
    for fid, r in by_id.items():
        if r.get("status") != "reported":
            continue
        spec = spec_by_id.get(fid, {})
        ev = dict(VF._ev(r))
        if not ev and not r.get("quote"):
            continue
        loc = VF._locator(r)
        cat = (spec.get("category") or "").lower()
        claims.append({
            "key_claim": bool(r.get("claim_kind") in ("explicit_conclusion", "limitation", "speculation")
                              or any(w in cat for w in ("conclusion", "claim", "limitation", "speculat"))),
            "claim_id": f"C{len(claims) + 1:03d}",
            "field_id": fid,
            "kind": _claim_kind(r, spec),
            "text": r.get("claim_text") or r.get("statement") or (
                (spec.get("description") or fid) + ": " + _fmt_value(r)),
            "value": r.get("value"),
            "units": r.get("units", r.get("unit")),
            "experimental_condition": r.get("experimental_condition") or r.get("condition"),
            "comparator": r.get("comparator"),
            "evidence": {"source_id": loc.get("source_id"),
                         "quote": VF._quote(r),
                         "location": {k: v for k, v in loc.items() if k != "source_id"}},
        })

    # ---------------- uncertainties
    uncertainties = []
    explicit_unc = _load_json(work / "uncertainties.json", [])
    if isinstance(explicit_unc, dict):
        explicit_unc = explicit_unc.get("uncertainties", [])
    for u in explicit_unc or []:
        if isinstance(u, dict):
            uncertainties.append(dict(u))
    for fid, r in by_id.items():
        if r.get("status") != "reported":
            loc = VF._locator(r)
            uncertainties.append({
                "field_id": fid,
                "type": r.get("status"),
                "reason": r.get("reason") or r.get("note") or r.get("notes") or "",
                "candidates": r.get("candidates") or r.get("conflicts"),
                "evidence": {"source_id": loc.get("source_id"), "quote": VF._quote(r),
                             "location": {k: v for k, v in loc.items() if k != "source_id"}}
                if VF._quote(r) else None,
                "needs_human_review": True,
            })
        for k in ("uncertainty", "limitations", "limitation"):
            v = r.get(k)
            if v not in (None, "", []):
                uncertainties.append({"field_id": fid, "type": "note", "reason": v,
                                      "needs_human_review": True})
    for fid, r in by_id.items():
        if r.get("status") == "reported" and r.get("needs_review"):
            uncertainties.append({"field_id": fid, "type": "needs_review",
                                  "reason": r.get("review_reason") or r.get("notes") or "flagged",
                                  "needs_human_review": True})

    # ---------------- summary + overall status
    stats = report.get("stats", {})
    requested = len(fields)
    delivered = len(by_id)
    reported = sum(1 for r in by_id.values() if r.get("status") == "reported")
    if requested == 0:
        overall = "input_error"
    elif reported == int(stats.get("requested", requested)) and delivered == requested:
        overall = "answered"
    elif reported > 0:
        overall = "partial"
    elif delivered > 0:
        overall = "insufficient_evidence"
    else:
        overall = "input_error"

    result_obj = {
        "summary": {
            "requested_fields": requested,
            "delivered_fields": delivered,
            "reported_fields": reported,
            "status_counts": stats.get("status_counts", {}),
            "field_ids": [f["field_id"] for f in fields],
            "interface_revision": model.get("organizer_interface_revision") or "",
        },
        "fields": field_results,
    }

    contract = model.get("output_contract")
    if not isinstance(contract, dict) or not contract:
        contract = {"case_id": "", "status": "", "result": "", "claims": "", "uncertainties": ""}
    extra = _load_json(work / "extra_contract.json", {})
    if not isinstance(extra, dict):
        extra = {}
    payload = {}
    for key in contract:
        if key == "case_id":
            payload[key] = model.get("case_id")
        elif key == "status":
            payload[key] = overall
        elif key == "result":
            payload[key] = result_obj
        elif key in ("claims", "key_claims"):
            payload[key] = claims
        elif key in ("uncertainties", "limitations"):
            payload[key] = uncertainties
        elif key in extra:
            payload[key] = extra[key]
        elif key in model:
            payload[key] = model[key]
        elif key == "source":
            payload[key] = model.get("source")
        elif key in ("task_instruction", "instruction"):
            payload[key] = model.get("task_instruction")
        else:
            payload[key] = None
    # always expose the stable core keys
    payload.setdefault("case_id", model.get("case_id"))
    payload.setdefault("status", overall)
    payload["field_results"] = field_results
    payload["claims"] = claims
    payload["uncertainties"] = uncertainties
    payload["source"] = model.get("source") or {}
    payload["interface"] = {
        "organizer_interface_revision": model.get("organizer_interface_revision"),
        "task_specific_interface": model.get("task_specific_interface"),
        "fields_path": model.get("fields_path"),
    }
    payload["validation"] = {"ok": report.get("ok"), "errors": report.get("errors"),
                             "warnings": report.get("warnings"), "stats": report.get("stats")}
    payload["run"] = {"generated_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
                      "assembler": "assemble.py/v1", "skill": "claims-data-extraction"}
    return payload


def write_markdown(path: Path, payload: dict, model: dict, field_results: list):
    lines = [f"# Extraction report — {model.get('case_id')}", ""]
    src = model.get("source") or {}
    if src:
        lines += [f"- source: {src.get('title') or '?'} (DOI: {src.get('doi') or 'n/a'})"]
    st = payload.get("status")
    s = (payload.get("result") or {}).get("summary", {})
    lines += [f"- overall status: **{st}**",
              f"- fields: {s.get('reported_fields', 0)} reported / {s.get('delivered_fields', 0)} delivered / "
              f"{s.get('requested_fields', 0)} requested",
              f"- validation: {'PASS' if payload.get('validation', {}).get('ok') else 'FAIL'} "
              f"({len(payload.get('validation', {}).get('errors') or [])} errors, "
              f"{len(payload.get('validation', {}).get('warnings') or [])} warnings)", ""]
    lines += ["## Field ledger", "",
              "| field_id | status | value | units | condition | comparator | evidence |",
              "|---|---|---|---|---|---|---|"]
    for r in field_results:
        if not isinstance(r, dict):
            continue
        ev = VF._locator(r)
        loc = ev.get("paragraph_id") or ev.get("location") or (
            f"p.{ev.get('page')}" if ev.get("page") else (ev.get("table_id") or ""))
        val = r.get("value")
        if isinstance(val, (dict, list)):
            val = json.dumps(val, ensure_ascii=False)
        val = str(val if val is not None else "—").replace("|", "\\|")
        quote = VF._quote(r).replace("|", "\\|").replace("\n", " ")
        if len(quote) > 140:
            quote = quote[:137] + "..."
        lines.append("| {fid} | {st} | {v} | {u} | {c} | {cmp} | {loc}: {q} |".format(
            fid=r.get("field_id"), st=r.get("status"), v=val,
            u=r.get("units", r.get("unit")) or "—",
            c=(r.get("experimental_condition") or r.get("condition") or "—"),
            cmp=(r.get("comparator") or "—"),
            loc=loc or "—", q=quote or "—"))
    lines += ["", "## Claims", ""]
    for c in payload.get("claims") or []:
        lines.append(f"- **{c.get('claim_id')}** [{c.get('kind')}] {c.get('text')}")
    lines += ["", "## Uncertainties / not reported", ""]
    if payload.get("uncertainties"):
        for u in payload["uncertainties"]:
            lines.append(f"- `{u.get('field_id')}` **{u.get('type')}**: {u.get('reason')}")
    else:
        lines.append("- none")
    lines += ["", "## Evidence map", ""]
    for r in field_results:
        if not isinstance(r, dict) or not VF._quote(r):
            continue
        ev = VF._locator(r)
        lines.append(f"- `{r.get('field_id')}`: {ev.get('source_id') or '?'} / "
                     f"{ev.get('paragraph_id') or ev.get('table_id') or ev.get('page') or '?'} — "
                     f"\"{VF._quote(r)[:200]}\"")
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--input", default="/input")
    ap.add_argument("--work", default="/app/work")
    ap.add_argument("--output", default="/app/output")
    ap.add_argument("--strict", action="store_true")
    a = ap.parse_args(argv)
    work, out = Path(a.work), Path(a.output)
    work.mkdir(parents=True, exist_ok=True)
    out.mkdir(parents=True, exist_ok=True)
    model_path = work / "case_model.json"
    if not model_path.is_file():
        print(f"ERROR: {model_path} missing; run read_case.py first", file=sys.stderr)
        return 2
    model = json.loads(model_path.read_text(encoding="utf-8"))
    fr_path = work / "field_results.json"
    if not fr_path.is_file():
        print(f"ERROR: {fr_path} missing; write one result per requested field_id first", file=sys.stderr)
        return 2
    field_results = VF.load_field_results(fr_path)
    index = None
    idx_path = work / "evidence_index.json"
    if idx_path.is_file():
        index = json.loads(idx_path.read_text(encoding="utf-8"))
    report = VF.validate(field_results, model.get("fields") or [], index, strict=a.strict)
    payload = assemble(model, field_results, index, work, report)

    (out / "result.json").write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    (out / "field_results.json").write_text(
        json.dumps({"case_id": model.get("case_id"), "fields": field_results}, ensure_ascii=False, indent=2),
        encoding="utf-8")
    (out / "results.jsonl").write_text(
        "\n".join(json.dumps(r, ensure_ascii=False) for r in field_results) + "\n", encoding="utf-8")
    (out / "claims.json").write_text(json.dumps(payload.get("claims") or [], ensure_ascii=False, indent=2),
                                     encoding="utf-8")
    (out / "uncertainties.json").write_text(
        json.dumps(payload.get("uncertainties") or [], ensure_ascii=False, indent=2), encoding="utf-8")
    # evidence map for audit
    emap = []
    for r in field_results:
        if not isinstance(r, dict):
            continue
        q = VF._quote(r)
        if not q:
            continue
        loc = VF._locator(r)
        hits = IX.locate_quote(index, q) if index else []
        emap.append({"field_id": r.get("field_id"), "quote": q, "cited": loc,
                     "resolved": [{"record_id": h["record_id"], "match": h["match"]} for h in hits[:3]]})
    (out / "evidence_map.json").write_text(json.dumps(emap, ensure_ascii=False, indent=2), encoding="utf-8")
    write_markdown(out / "extraction_report.md", payload, model, field_results)

    print(json.dumps({"case_id": model.get("case_id"), "status": payload.get("status"),
                      "contract_keys": sorted((model.get("output_contract") or {}).keys()),
                      "validation_ok": report["ok"], "stats": report["stats"],
                      "errors": report["errors"][:10]}, ensure_ascii=False, indent=2))
    print("RESULT:", "PASS" if report["ok"] else "FAIL")
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
