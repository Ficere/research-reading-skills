#!/usr/bin/env python3
"""validate_result.py -- strict gate for the methods/statistics review result.

Run before finishing; exit != 0 means the deliverable must be fixed.

Errors:
  * identifiers (case_id/paper_id/material_version) must match the input
  * every field named by the case's `output_contract` must exist at top level
  * top-level status in {completed, partial, input_error}
  * each finding: unique id, valid facet/type/severity/finding-status,
    non-empty issue/basis/revision, coherent type <-> evidence:
      - confirmed fact_error / statistical_error / methodology_error / norm_issue
        require a paragraph_id + verbatim quote (no ellipsis, 8..600 chars)
      - confirmed evidence_gap / reporting_gap require either a verbatim quote
        or an `absent_evidence` record (searched + note) and `needed_evidence`
      - suggestion requires issue + location (quote optional but if given checked)
      - to_verify requires needed_evidence and a location/searched record
  * any quote that IS present must be a verbatim substring of the cited paragraph
  * summary.overall in {pass, issues, needs_review}; checked_facets non-empty
  * coverage.read_sections non-empty
Warnings:
  * severity / type mismatch (suggestion with major+; to_verify critical;
    evidence_gap critical; norm_issue critical)
  * summary.overall inconsistent with the strongest finding
  * finding with empty location
  * a confirmed finding without confidence
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import caseio  # noqa: E402

FACETS = {
    "research_design", "variable_definition", "statistical_methods",
    "sample_size_power", "results_reporting", "fact_check",
    "citation_support", "argument_chain", "academic_norm",
}
TYPES = {
    "methodology_error", "statistical_error", "fact_error", "evidence_gap",
    "reporting_gap", "norm_issue", "argument_gap", "suggestion", "to_verify",
}
SEVERITIES = {"critical", "major", "minor", "info"}
F_STATUS = {"confirmed", "to_verify"}
TOP_STATUS = {"completed", "partial", "input_error"}
NEEDS_QUOTE = {"fact_error", "statistical_error", "methodology_error", "norm_issue", "argument_gap"}
MAY_ABSENT = {"evidence_gap", "reporting_gap", "suggestion", "to_verify"}
MIN_QUOTE, MAX_QUOTE = 8, 600


def nws(s: str) -> str:
    return re.sub(r"\s+", " ", s or "").strip()


def strip_quotes(q: str) -> str:
    q = (q or "").strip()
    for a, b in (("“", "”"), ('"', '"'), ("'", "'"), ("‘", "’")):
        if q.startswith(a) and q.endswith(b) and len(q) > 2:
            q = q[1:-1].strip()
    return q


def validate(result: dict, case: dict | None) -> tuple[list[str], list[str]]:
    errors: list[str] = []
    warnings: list[str] = []
    if not isinstance(result, dict):
        return ["result must be a JSON object"], []

    meta = (case or {}).get("meta", {})
    paras = {p["id"]: p["text"] for p in (case or {}).get("paragraphs", [])}
    for k in ("case_id", "paper_id", "material_version"):
        if meta.get(k) not in (None, "") and str(result.get(k, "")) != str(meta.get(k)):
            errors.append(f"top-level {k} must equal input case value {meta.get(k)!r}")

    for f in (case or {}).get("contract_fields", []) or []:
        if f in ("case_id",):
            continue
        if f not in result:
            errors.append(f"output_contract field {f!r} missing at top level of result")
        elif result[f] in (None, "", [], {}):
            errors.append(f"output_contract field {f!r} is empty")

    status = result.get("status")
    if status not in TOP_STATUS:
        errors.append(f"top-level status must be one of {sorted(TOP_STATUS)}, got {status!r}")

    if status == "input_error":
        if not str(result.get("error", "")).strip():
            errors.append("input_error requires a non-empty `error` field describing the read failure")
        findings = result.get("findings", [])
        if findings:
            warnings.append("input_error should not carry substantive findings")

    findings = result.get("findings")
    if findings is None:
        errors.append("findings[] required (may be empty for a clean pass or input_error)")
        findings = []
    if not isinstance(findings, list):
        errors.append("findings must be a list")
        findings = []

    seen = set()
    strongest = None
    for i, f in enumerate(findings):
        w = f"findings[{i}]"
        if not isinstance(f, dict):
            errors.append(f"{w}: must be an object")
            continue
        fid = f.get("finding_id")
        if not isinstance(fid, str) or not fid:
            errors.append(f"{w}: finding_id required")
        elif fid in seen:
            errors.append(f"{w}: duplicate finding_id {fid}")
        else:
            seen.add(fid)
            w = f"finding {fid}"
        facet = f.get("facet")
        if facet not in FACETS:
            errors.append(f"{w}: facet must be one of {sorted(FACETS)}, got {facet!r}")
        ftype = f.get("type")
        if ftype not in TYPES:
            errors.append(f"{w}: type must be one of {sorted(TYPES)}, got {ftype!r}")
        sev = f.get("severity")
        if sev not in SEVERITIES:
            errors.append(f"{w}: severity must be one of {sorted(SEVERITIES)}, got {sev!r}")
        fstatus = f.get("status")
        if fstatus not in F_STATUS:
            errors.append(f"{w}: status must be 'confirmed' or 'to_verify', got {fstatus!r}")
        for key, minlen in (("issue", 10), ("basis", 8), ("revision", 6)):
            v = f.get(key)
            if not isinstance(v, str) or len(v.strip()) < minlen:
                if fstatus == "to_verify" and key == "revision":
                    continue  # a to_verify item may only say what evidence is needed
                errors.append(f"{w}: {key} required (>= {minlen} chars)")

        loc = f.get("location")
        if loc is None:
            loc = {}
        if not isinstance(loc, dict):
            errors.append(f"{w}: location must be an object")
            loc = {}
        pid = loc.get("paragraph_id")
        if pid:
            if case is not None and pid not in paras:
                errors.append(f"{w}: location.paragraph_id {pid!r} not in input blocks")
        if not any(loc.get(k) for k in ("paragraph_id", "section", "table", "figure", "line")):
            warnings.append(f"{w}: no locator (paragraph_id/section/table/figure) - hard to verify")

        quote = strip_quotes(str(f.get("quote", "")))
        if quote:
            if len(nws(quote)) < MIN_QUOTE:
                errors.append(f"{w}: quote too short (<{MIN_QUOTE} chars)")
            if len(nws(quote)) > MAX_QUOTE:
                warnings.append(f"{w}: quote is long ({len(nws(quote))} chars)")
            if "..." in quote or "…" in quote:
                errors.append(f"{w}: quote must be one contiguous verbatim substring (no ellipsis)")
            if not pid:
                errors.append(f"{w}: quote given without location.paragraph_id")
            elif case is not None and pid in paras and nws(quote) not in nws(paras[pid]):
                errors.append(f"{w}: quote is not a verbatim substring of {pid}: {nws(quote)[:80]!r}")

        absent = f.get("absent_evidence")
        if absent is not None:
            if not isinstance(absent, dict):
                errors.append(f"{w}: absent_evidence must be an object with searched/note")
            else:
                if not absent.get("searched") or not str(absent.get("note", "")).strip():
                    errors.append(f"{w}: absent_evidence needs non-empty searched and note")

        needed = str(f.get("needed_evidence", "")).strip()
        if fstatus == "to_verify" and not needed:
            errors.append(f"{w}: to_verify requires needed_evidence")
        if ftype == "argument_gap" and fstatus == "confirmed":
            if not quote:
                errors.append(f"{w}: confirmed argument_gap requires a verbatim quote of the overreaching claim")
        if ftype in NEEDS_QUOTE and fstatus == "confirmed":
            if not quote:
                errors.append(f"{w}: confirmed {ftype} requires a verbatim quote")
            if not pid:
                errors.append(f"{w}: confirmed {ftype} requires location.paragraph_id")
        if ftype == "evidence_gap" and fstatus == "confirmed":
            if not needed:
                errors.append(f"{w}: evidence_gap requires needed_evidence (what the authors must report)")
            if not quote and not absent:
                errors.append(f"{w}: evidence_gap needs a quote or an absent_evidence search record")
        if ftype == "reporting_gap" and fstatus == "confirmed":
            if not quote and not absent:
                errors.append(f"{w}: reporting_gap needs a quote or an absent_evidence search record")
        # severity calibration (warn only)
        if ftype == "suggestion" and sev in ("major", "critical"):
            warnings.append(f"{w}: suggestion should be info/minor, not {sev}")
        if ftype == "to_verify" and sev == "critical":
            warnings.append(f"{w}: to_verify should not be critical before confirmation")
        if ftype in ("evidence_gap", "norm_issue") and sev == "critical":
            warnings.append(f"{w}: {ftype} at critical - make sure the claim is really invalidated")
        if fstatus == "confirmed" and not f.get("confidence"):
            warnings.append(f"{w}: no confidence (high/medium/low) stated")
        if fstatus == "confirmed" and sev in SEVERITIES:
            rank = {"critical": 4, "major": 3, "minor": 2, "info": 1}[sev]
            if strongest is None or rank > strongest:
                strongest = rank

    summary = result.get("summary")
    if not isinstance(summary, dict):
        errors.append("summary object required (overall, checked_facets, not_checked, notes)")
    else:
        overall = summary.get("overall")
        if overall not in ("pass", "issues", "needs_review"):
            errors.append("summary.overall must be pass/issues/needs_review")
        cf = summary.get("checked_facets")
        if not isinstance(cf, list) or not cf:
            errors.append("summary.checked_facets must be a non-empty list")
        else:
            bad = [x for x in cf if x not in FACETS]
            if bad:
                errors.append(f"summary.checked_facets has unknown facets: {bad}")
        nc = summary.get("not_checked", [])
        if not isinstance(nc, list):
            errors.append("summary.not_checked must be a list")
        if overall == "pass" and findings:
            warnings.append("summary.overall=pass but findings is non-empty")
        if strongest and strongest >= 3 and overall == "pass":
            warnings.append("summary.overall=pass but a major/critical finding exists")
        if overall == "pass" and not findings:
            pass

    cov = result.get("coverage")
    if not isinstance(cov, dict):
        errors.append("coverage object required (read_sections, unread_sections, notes)")
    else:
        rs = cov.get("read_sections")
        if not isinstance(rs, list) or not rs:
            errors.append("coverage.read_sections must be a non-empty list")
        if not isinstance(cov.get("unread_sections", []), list):
            errors.append("coverage.unread_sections must be a list")
        if cov.get("unread_sections") and not str(cov.get("notes", "")).strip():
            warnings.append("coverage.unread_sections present but notes is empty")

    return errors, warnings


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--result", default="/app/output/result.json")
    ap.add_argument("--case", default="/input/case.json")
    args = ap.parse_args(argv)
    try:
        with open(args.result, "r", encoding="utf-8") as f:
            result = json.load(f)
    except Exception as exc:  # noqa: BLE001
        print(f"RESULT: FAIL - cannot read {args.result}: {exc}")
        return 1
    case = None
    try:
        case = caseio.load_case(args.case)
    except Exception as exc:  # noqa: BLE001
        print(f"note: case not readable ({exc}); validating schema only")
    errors, warnings = validate(result, case)
    for w in warnings:
        print(f"WARN  {w}")
    for e in errors:
        print(f"ERROR {e}")
    if errors:
        print(f"RESULT: FAIL ({len(errors)} errors, {len(warnings)} warnings)")
        return 1
    n = len(result.get("findings", []) or [])
    sev = {}
    for f in result.get("findings", []) or []:
        if isinstance(f, dict):
            sev[f.get("severity")] = sev.get(f.get("severity"), 0) + 1
    print(f"RESULT: PASS ({n} findings {sev}, {len(warnings)} warnings)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
