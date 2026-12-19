#!/usr/bin/env python3
"""Step 6: audit the count ledger, assemble deliverables, write result.json.

Usage: python3 audit_finalize.py --input /input --work /app/work --output /app/output

Required work files (produced by the previous steps):
  input_map.json, records_norm.json, criteria.json, queries.json,
  records_unique.json, dedup.json, screen_A.json, screen_B.json,
  conflicts.json, decisions_final.json
Optional: output_contract.json, run_notes.json (uncertainties/limitations/overrides)
"""
from __future__ import annotations

import argparse
import json
import re
import shutil
from pathlib import Path

from sclib import load_json, now_iso, save_json, save_text, write_csv, _s

DEFAULT_FILES = [
    "search_protocol.md", "search_log.json", "criteria.json", "dedup_report.json",
    "screening.json", "screening.csv", "conflicts_report.json", "conflicts_report.md",
    "adjudication_report.json", "audit_log.json", "human_review.json", "omissions.json",
    "evidence.json", "result.json",
]

CONTRACT_HINTS = [
    ("omission", "omissions.json"), ("missing", "omissions.json"), ("limitation", "omissions.json"),
    ("gap", "omissions.json"),
    ("evidence", "evidence.json"), ("source", "evidence.json"), ("provenance", "evidence.json"),
    ("conflict", "conflicts_report.json"), ("disagree", "conflicts_report.json"), ("adjudicat", "conflicts_report.json"),
    ("audit", "audit_log.json"), ("change", "audit_log.json"), ("log", "audit_log.json"), ("trace", "audit_log.json"),
    ("human", "human_review.json"), ("confirm", "human_review.json"), ("review", "human_review.json"),
    ("dedup", "dedup_report.json"), ("duplicat", "dedup_report.json"),
    ("protocol", "search_protocol.md"), ("query", "search_protocol.md"), ("search", "search_protocol.md"),
    ("criteria", "criteria.json"), ("eligib", "criteria.json"), ("standard", "criteria.json"), ("inclusion", "criteria.json"),
    ("screen", "screening.json"), ("decision", "screening.json"), ("judg", "screening.json"), ("label", "screening.json"),
    ("candidate", "screening.json"), ("record", "screening.json"),
    ("result", "result.json"), ("summary", "result.json"), ("report", "result.json"),
]


def map_contract(fields):
    mapping = {}
    for field, spec in (fields or {}).items():
        s = f"{field} {json.dumps(spec, ensure_ascii=False) if not isinstance(spec, str) else spec}".lower()
        explicit = re.search(r"([A-Za-z0-9_\-]+\.(?:md|json|txt|csv|jsonl))", s)
        target = None
        for kw, fname in CONTRACT_HINTS:
            if kw in field.lower():
                target = fname
                break
        if target is None:
            for kw, fname in CONTRACT_HINTS:
                if kw in s:
                    target = fname
                    break
        if target is None:
            target = "result.json"
        if explicit:
            fname = explicit.group(1)
            if fname not in ("result.json",) and fname != target:
                mapping[field] = {"source": target, "target": fname}
                continue
        mapping[field] = {"source": target, "target": target}
    return mapping


def esc(v):
    return _s(v).replace("|", "\\|").replace("\n", " ")


def reason_text(criteria, code):
    if code == "INC":
        return "meets listed inclusion criteria"
    if code == "REFER":
        return "insufficient information / conflict; human review"
    for c in criteria.get("all", []):
        if c["id"] == code:
            return c["text"]
    return code


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--input", default="/input")
    ap.add_argument("--work", default="/app/work")
    ap.add_argument("--output", default="/app/output")
    args = ap.parse_args()
    work, out = Path(args.work), Path(args.output)
    out.mkdir(parents=True, exist_ok=True)
    case_id = "unknown"

    def req(name):
        obj = load_json(work / name)
        if obj is None:
            raise SystemExit(f"ERROR: missing work/{name}; complete the previous step first")
        return obj

    input_map = req("input_map.json")
    records_norm = req("records_norm.json")
    criteria = req("criteria.json")
    queries_obj = load_json(work / "queries.json", {"queries": [], "protocol_scope": {}})
    dedup = req("dedup.json")
    records_unique = req("records_unique.json")
    screen_a = req("screen_A.json")
    screen_b = req("screen_B.json")
    conflicts = req("conflicts.json")
    final = req("decisions_final.json")
    contract_obj = load_json(work / "output_contract.json", {"fields": {}})
    run_notes = load_json(work / "run_notes.json", {}) or {}
    case_id = _s(records_norm.get("case_id") or input_map.get("case_id") or "unknown")

    recs = {r["id"]: r for r in records_unique.get("records", [])}
    rec_order = [r["id"] for r in records_unique.get("records", [])]
    decisions = {d["record_id"]: d for d in final.get("decisions", [])}

    # ---------------------------------------------------------- counts & closure
    identified = int(records_norm.get("count") or len(records_norm.get("records", [])))
    unique = int(records_unique.get("count") or len(recs))
    dup_removed = int(dedup.get("duplicates_removed") or 0)
    n_inc = sum(1 for d in final.get("decisions", []) if d.get("decision") == "include")
    n_exc = sum(1 for d in final.get("decisions", []) if d.get("decision") == "exclude")
    n_ref = sum(1 for d in final.get("decisions", []) if d.get("decision") == "refer")
    screened = len(final.get("decisions", []))
    closure = {
        "identified": identified,
        "duplicates_removed": dup_removed,
        "unique": unique,
        "screened": screened,
        "included": n_inc,
        "excluded": n_exc,
        "referred": n_ref,
        "identified_equals_unique_plus_removed": identified == unique + dup_removed,
        "dedup_and_unique_consistent": dedup.get("unique_count") == unique,
        "unique_equals_screened": unique == screened,
        "screened_equals_included_excluded_referred": screened == n_inc + n_exc + n_ref,
        "all_records_have_decision": all(rid in decisions for rid in rec_order),
    }
    closure["closes"] = all(v is True for k, v in closure.items() if k.endswith(("consistent", "screened", "decision")) or k.endswith("_revealed")) and closure["identified_equals_unique_plus_removed"]
    closure["closes"] = bool(closure["identified_equals_unique_plus_removed"] and closure["dedup_and_unique_consistent"] and closure["unique_equals_screened"] and closure["screened_equals_included_excluded_referred"] and closure["all_records_have_decision"])

    version_audit = {
        "current_criteria_version": criteria.get("version"),
        "criteria_hash": criteria.get("hash"),
        "screen_A_version": screen_a.get("criteria_version"),
        "screen_B_version": screen_b.get("criteria_version"),
        "final_version": final.get("criteria_version"),
        "all_current": all(_s(v) == _s(criteria.get("version")) for v in (screen_a.get("criteria_version"), screen_b.get("criteria_version"), final.get("criteria_version"))),
        "note": "Every decision must use the current criteria version; if criteria change, re-screen ALL records and keep the version history in change_records.",
    }

    # final decision quality: include/exclude must carry evidence
    quality_errors = []
    exc_ids = {c["id"] for c in criteria.get("exclusion", [])}
    inc_ids = {c["id"] for c in criteria.get("inclusion", [])}
    for d in final.get("decisions", []):
        if d["decision"] == "exclude" and exc_ids and d.get("reason_code") not in exc_ids:
            quality_errors.append(f"{d['record_id']}: exclusion reason_code {d.get('reason_code')!r} not in criteria")
        if d["decision"] == "include" and inc_ids and not (set(d.get("criteria_met") or []) & inc_ids):
            quality_errors.append(f"{d['record_id']}: include has no valid criteria_met")
        if d["decision"] in ("include", "exclude") and not d.get("evidence"):
            quality_errors.append(f"{d['record_id']}: {d['decision']} has no evidence snippet")

    # ---------------------------------------------------------- human review
    human_items = list(conflicts.get("human_items") or [])
    possible_dups = dedup.get("possible_duplicates") or []
    metadata_conflicts = dedup.get("metadata_conflicts") or []
    missing_meta = []
    for rid in rec_order:
        r = recs[rid]
        miss = [f for f in ("abstract", "doi", "language", "year") if not r.get(f)]
        if miss:
            missing_meta.append({"record_id": rid, "missing_fields": miss})
    included_ids = [d["record_id"] for d in final.get("decisions", []) if d["decision"] == "include"]
    refer_ids = [d["record_id"] for d in final.get("decisions", []) if d["decision"] == "refer"]
    human_review = {
        "generated_at": now_iso(),
        "case_id": case_id,
        "policy": [
            "All include decisions are provisional until a human researcher confirms the final inclusion list against the protocol.",
            "All refer decisions (and escalated disagreements) require a human adjudicator; the skill never forces inclusion/exclusion on unresolved conflicts.",
            "Possible duplicates that were NOT merged require a human duplicate check.",
            "Where the abstract is missing, any title-only judgement is provisional.",
            "Supplied conflicting opinions are inputs to arbitrate, not ground truth.",
        ],
        "included_requiring_confirmation": included_ids,
        "refer_requiring_adjudication": refer_ids,
        "items": human_items,
        "possible_duplicates": possible_dups,
        "metadata_conflicts": metadata_conflicts,
        "missing_metadata": missing_meta,
    }

    # ---------------------------------------------------------- omissions & limits
    omissions = {
        "generated_at": now_iso(),
        "case_id": case_id,
        "search_coverage": {
            "snapshot_note": records_norm.get("snapshot_note"),
            "queries_supplied": len(queries_obj.get("queries", [])),
            "live_database_search_performed": False,
            "global_recall_claimed": False,
            "statement": "Only the supplied finite snapshot was screened. No live database query, grey-literature search or hand-search was run; no claim of exhaustive recall is made.",
        },
        "not_assessable": [],
        "possible_duplicates_not_merged": possible_dups,
        "metadata_conflicts": metadata_conflicts,
        "records_with_missing_metadata": missing_meta,
        "unresolved_or_escalated": human_items,
        "criteria_fallback_defaults": bool(criteria.get("fallback_defaults")),
        "limitations": [
            "Title/abstract screening only; full-text eligibility and risk of bias are out of scope.",
            "Model decisions are provisional; final inclusion and all escalated conflicts require a human researcher.",
            "Reason codes are limited to the criteria version listed in criteria.json.",
        ] + [str(x) for x in (run_notes.get("limitations") or [])],
    }

    # ---------------------------------------------------------- audit log
    def stage(name, inp, outp, operator, basis, notes="", timestamp=None):
        return {"stage": name, "timestamp": timestamp or now_iso(), "operator": operator,
                "input_count": inp, "output_count": outp, "removed": (inp - outp) if isinstance(inp, int) and isinstance(outp, int) and name == "dedup" else 0,
                "basis_file": basis, "notes": notes}

    stages = [
        stage("input_discovery", None, identified, "skill:discover_input", "input_map.json records_norm.json",
              f"{len(input_map.get('record_sources', []))} record source(s); criteria version {criteria.get('version')} from {criteria.get('source_ref')}; criteria_fallback_defaults={criteria.get('fallback_defaults')}"),
        stage("dedup", identified, unique, "skill:dedup", "dedup.json", f"merged groups={dedup.get('merged_group_count')}; possible unmerged={len(possible_dups)}; metadata conflicts={len(metadata_conflicts)}"),
        stage("screening_A", unique, len(screen_a.get("decisions", [])), f"annotator:{screen_a.get('annotator')}", "screen_A.json", f"validation ok={screen_a.get('validation', {}).get('ok')}", screen_a.get("generated_at")),
        stage("screening_B", unique, len(screen_b.get("decisions", [])), f"annotator:{screen_b.get('annotator')}", "screen_B.json", f"validation ok={screen_b.get('validation', {}).get('ok')}", screen_b.get("generated_at")),
        stage("conflict_adjudication", conflicts.get("disagreement_count", 0), len(conflicts.get("adjudications", [])) + len(conflicts.get("human_items", [])), "agent:adjudication", "conflicts.json adjudications", f"agreement_rate={conflicts.get('agreement_rate')}; escalated/unresolved={len(conflicts.get('human_items', []))}"),
        stage("screening_final", unique, screened, "skill:conflicts", "decisions_final.json", f"include={n_inc} exclude={n_exc} refer={n_ref}"),
    ]
    audit_log = {
        "generated_at": now_iso(),
        "case_id": case_id,
        "criteria_version": criteria.get("version"),
        "criteria_hash": criteria.get("hash"),
        "counts": closure,
        "version_audit": version_audit,
        "stages": stages,
        "quality_errors": quality_errors,
        "unresolved_human_items": len(human_items),
        "closure_ok": closure["closes"] and version_audit["all_current"] and not quality_errors,
    }

    # ---------------------------------------------------------- screening outputs
    screening_rows = []
    excluded_by_reason = {}
    include_list = []
    for rid in rec_order:
        r = recs[rid]
        d = decisions.get(rid, {"record_id": rid, "decision": "missing", "reason_code": "", "evidence": [], "provenance": "missing"})
        ev_text = " | ".join(f"[{e.get('field')}] {e.get('quote')}" for e in (d.get("evidence") or []))
        row = {
            "record_id": rid, "decision": d.get("decision"), "reason_code": d.get("reason_code"),
            "reason_text": reason_text(criteria, d.get("reason_code")),
            "criteria_met": d.get("criteria_met") or [],
            "title": r.get("title"), "year": r.get("year"), "venue": r.get("venue"), "doi": r.get("doi"),
            "pmid": r.get("pmid"), "arxiv": r.get("arxiv"), "language": r.get("language"),
            "source_exports": r.get("source_exports") or [], "source_refs": r.get("source_refs") or [],
            "merged_from": [m.get("id") for m in (r.get("merged_from") or [])],
            "evidence": d.get("evidence") or [], "evidence_text": ev_text,
            "note": d.get("note") or "", "provenance": d.get("provenance") or "",
            "conflict_id": d.get("conflict_id"),
            "record_source_ref": (r.get("source_refs") or [""])[0],
        }
        screening_rows.append(row)
        if d.get("decision") == "exclude":
            excluded_by_reason[d.get("reason_code")] = excluded_by_reason.get(d.get("reason_code"), 0) + 1
        if d.get("decision") == "include":
            include_list.append(row)

    # ---------------------------------------------------------- protocol / reports
    qscope = queries_obj.get("protocol_scope") or {}
    lines = []
    lines.append(f"# Systematic search and screening protocol — case {case_id}")
    lines.append("")
    lines.append(f"Generated: {now_iso()}  ")
    lines.append(f"Criteria version: **{criteria.get('version')}** (source: `{criteria.get('source_ref')}`; hash `{str(criteria.get('hash'))[:12]}`)")
    lines.append("")
    lines.append("## 1. Research question")
    lines.append("")
    lines.append(records_norm.get("research_question") or run_notes.get("research_question") or "(not stated in the input; see task.md)")
    lines.append("")
    lines.append("## 2. Search scope (finite snapshot)")
    lines.append("")
    lines.append("Only the records supplied in the input snapshot were screened. No live database query was executed and no claim of exhaustive recall is made.")
    lines.append("")
    if queries_obj.get("queries"):
        lines.append("| Query id | Source / database | Query string | Fields | Date range | Languages | Executed | Filters |")
        lines.append("|---|---|---|---|---|---|---|---|")
        for q in queries_obj["queries"]:
            def cell(v):
                if v is None or v == "":
                    return "not specified in input"
                if isinstance(v, (list, dict)):
                    return json.dumps(v, ensure_ascii=False).replace("|", "\\|")
                return esc(v)
            lines.append(f"| {q.get('id')} | {cell(q.get('source') or q.get('database') or q.get('platform'))} | {cell(q.get('query'))} | {cell(q.get('fields'))} | {cell(q.get('date_range'))} | {cell(q.get('languages') or q.get('language'))} | {cell(q.get('executed') or q.get('executed_at') or q.get('search_date'))} | {cell(q.get('filters') or q.get('limits'))} |")
    else:
        lines.append("No query strings were present in the supplied input. The protocol therefore records the snapshot as supplied and does not invent queries.")
    lines.append("")
    if qscope:
        lines.append("Other scope fields supplied: " + "; ".join(f"`{k}`={json.dumps(v, ensure_ascii=False) if isinstance(v, (list, dict)) else _s(v)}" for k, v in qscope.items()))
        lines.append("")
    lines.append("## 3. Eligibility criteria")
    lines.append("")
    lines.append("| Type | Code | Criterion |")
    lines.append("|---|---|---|")
    for c in criteria.get("all", []):
        lines.append(f"| {c.get('type')} | `{c.get('id')}` | {esc(c.get('text'))} |")
    lines.append("")
    lines.append("Exclusion decisions cite one exclusion code as `reason_code`; inclusion decisions use `reason_code=INC` and list the inclusion codes met in `criteria_met`. `REFER` marks unresolved or insufficient-information cases for human adjudication.")
    if criteria.get("fallback_defaults"):
        lines.append("")
        lines.append("**Note:** no structured criteria were found in the input; the generic default criteria in `criteria.json` were used and are flagged `fallback_defaults=true`. Replace them with the protocol's own criteria if they are stated in task.md.")
    lines.append("")
    lines.append("## 4. Workflow and decisions")
    lines.append("")
    lines.append("1. Normalise every exported record and preserve its source export(s) and source reference.")
    lines.append("2. Consolidate duplicates using identifier or title+author+year evidence (preprints vs published versions merged with basis); possible duplicates without enough evidence are NOT merged and are flagged for human check.")
    lines.append("3. Screen ALL deduplicated records twice, independently (annotators A and B), reason code + verbatim evidence snippet per record.")
    lines.append("4. Classify disagreements, then adjudicate each with a criterion id, verbatim evidence and rationale; unresolved disagreements are referred to a human, never decided by majority or averaging.")
    lines.append("5. Reconcile counts and write the audit log. Criteria changes require re-screening ALL records under the new version.")
    lines.append("")
    lines.append("## 5. Count ledger")
    lines.append("")
    lines.append("| Stage | Count |")
    lines.append("|---|---:|")
    lines.append(f"| Records identified (snapshot exports) | {identified} |")
    lines.append(f"| Duplicates removed (merged, with basis) | {dup_removed} |")
    lines.append(f"| Unique records screened | {unique} |")
    lines.append(f"| Excluded | {n_exc} |")
    lines.append(f"| Included (provisional, human confirmation required) | {n_inc} |")
    lines.append(f"| Referred / escalated to human | {n_ref} |")
    lines.append("")
    lines.append(f"Closure checks: identified = unique + removed → {closure['identified_equals_unique_plus_removed']}; unique = screened → {closure['unique_equals_screened']}; screened = included + excluded + referred → {closure['screened_equals_included_excluded_referred']}.")
    lines.append("")
    if excluded_by_reason:
        lines.append("Excluded by reason code: " + ", ".join(f"`{k}`={v}" for k, v in sorted(excluded_by_reason.items())))
        lines.append("")
    if include_list:
        lines.append("### Provisional inclusion list")
        lines.append("")
        lines.append("| Record | Title | Year | Reason | Evidence |")
        lines.append("|---|---|---|---|---|")
        for row in include_list:
            lines.append(f"| {row['record_id']} | {esc(row['title'])[:120]} | {row['year'] or ''} | {row['reason_code']} (criteria met: {', '.join(row['criteria_met'])}) | {esc(row['evidence_text'])[:160]} |")
        lines.append("")
    lines.append("## 6. Files and provenance")
    lines.append("")
    for f in ("search_log.json", "criteria.json", "dedup_report.json", "screening.json", "screening.csv", "conflicts_report.json", "adjudication_report.json", "audit_log.json", "human_review.json", "omissions.json", "evidence.json", "result.json"):
        lines.append(f"- `{f}`")
    lines.append("")
    lines.append("## 7. Limits")
    lines.append("")
    for lim in omissions["limitations"]:
        lines.append(f"- {lim}")
    lines.append("")
    protocol_md = "\n".join(lines)

    clines = [f"# Conflict and adjudication report — case {case_id}", "",
              f"Annotators: {conflicts.get('annotators')} · criteria version {conflicts.get('criteria_version')}",
              f"Records compared: {conflicts.get('records_compared')} · agreement: {conflicts.get('agreement_count')} ({conflicts.get('agreement_rate')}) · disagreements: {conflicts.get('disagreement_count')}", ""]
    if conflicts.get("by_type"):
        clines.append("By type: " + ", ".join(f"{k}={v}" for k, v in conflicts["by_type"].items()))
        clines.append("")
    if conflicts.get("conflicts"):
        clines.append("| Conflict | Record | Type | A | B | Adjudication |")
        clines.append("|---|---|---|---|---|---|")
        adj_by_id = {a["conflict_id"]: a for a in conflicts.get("adjudications", [])}
        for c in conflicts["conflicts"]:
            a = c.get("a") or {}
            b = c.get("b") or {}
            adj = adj_by_id.get(c["conflict_id"])
            res = "UNRESOLVED → human" if not adj else (f"{adj['status']}: {adj.get('resolved_decision', '')} / {adj.get('resolved_reason_code', '')}" if adj["status"] == "resolved" else "escalated to human")
            clines.append(f"| {c['conflict_id']} | {c['record_id']} | {c['type']} | {a.get('decision', 'missing')} / {a.get('reason_code', '')} | {b.get('decision', 'missing')} / {b.get('reason_code', '')} | {res} |")
        clines.append("")
        for c in conflicts["conflicts"]:
            adj = adj_by_id.get(c["conflict_id"])
            if not adj:
                continue
            clines.append(f"### {c['conflict_id']} — record {c['record_id']} ({c['type']})")
            clines.append("")
            if adj["status"] == "resolved":
                clines.append(f"- Resolution: **{adj['resolved_decision']}** / `{adj['resolved_reason_code']}` (rule basis `{adj.get('rule_basis')}`)")
                clines.append(f"- Rationale: {adj.get('rationale')}")
                for e in adj.get("evidence", []):
                    clines.append(f"- Evidence [{e.get('field')}]: \"{e.get('quote')}\"")
            else:
                clines.append(f"- Escalated to human: {adj.get('escalation_reason') or adj.get('rationale')}")
            clines.append("")
    else:
        clines.append("No disagreements were found between the two independent passes.")
        clines.append("")
    conflicts_md = "\n".join(clines)

    search_log = {
        "generated_at": now_iso(),
        "case_id": case_id,
        "research_question": records_norm.get("research_question"),
        "snapshot_note": records_norm.get("snapshot_note"),
        "live_search_performed": False,
        "queries": queries_obj.get("queries", []),
        "protocol_scope": qscope,
        "record_sources": records_norm.get("record_sources", []),
        "coverage_limits": [
            "Finite snapshot only; no live database access.",
            "No global recall or exhaustive coverage is claimed.",
            "Records are used exactly as attributed in the input; no citation is fabricated or completed from memory.",
        ],
    }

    screen_out = {
        "generated_at": now_iso(),
        "case_id": case_id,
        "criteria_version": criteria.get("version"),
        "criteria_hash": criteria.get("hash"),
        "counts": {"records": unique, "include": n_inc, "exclude": n_exc, "refer": n_ref},
        "excluded_by_reason": excluded_by_reason,
        "provenance_counts": {p: sum(1 for r in screening_rows if r["provenance"] == p) for p in sorted({r["provenance"] for r in screening_rows})},
        "records": screening_rows,
        "included_records": [{"record_id": r["record_id"], "title": r["title"], "doi": r["doi"], "year": r["year"],
                              "venue": r["venue"], "reason_code": r["reason_code"], "criteria_met": r["criteria_met"],
                              "evidence": r["evidence"]} for r in include_list],
    }

    dedup_report = dict(dedup)
    dedup_report.update({"case_id": case_id, "generated_at": dedup.get("generated_at") or now_iso(),
                         "merged_records": [{"record_id": rid, "cluster_id": recs[rid].get("cluster_id"),
                                             "merged_from": recs[rid].get("merged_from"),
                                             "source_exports": recs[rid].get("source_exports"),
                                             "field_provenance": recs[rid].get("field_provenance")} for rid in rec_order]})

    evidence = {
        "generated_at": now_iso(),
        "case_id": case_id,
        "criteria": {"version": criteria.get("version"), "source_ref": criteria.get("source_ref"), "hash": criteria.get("hash")},
        "queries": [{"id": q.get("id"), "source": q.get("source") or q.get("database"), "source_ref": q.get("source_ref")} for q in queries_obj.get("queries", [])],
        "record_sources": records_norm.get("record_sources", []),
        "records": [{"record_id": rid, "source_exports": recs[rid].get("source_exports"), "source_refs": recs[rid].get("source_refs"),
                     "decision": decisions.get(rid, {}).get("decision"), "provenance": decisions.get(rid, {}).get("provenance"),
                     "conflict_id": decisions.get(rid, {}).get("conflict_id"),
                     "evidence": decisions.get(rid, {}).get("evidence", []),
                     "stage_files": ["screen_A.json", "screen_B.json", "conflicts.json", "screening.json"]} for rid in rec_order],
    }

    uncertainties = []
    if human_items:
        uncertainties.append(f"{len(human_items)} escalated/unresolved annotator conflicts require human adjudication.")
    if refer_ids:
        uncertainties.append(f"{len(refer_ids)} records are referred (not included or excluded) pending human review.")
    if possible_dups:
        uncertainties.append(f"{len(possible_dups)} possible duplicate pairs were NOT merged for lack of decisive evidence.")
    if metadata_conflicts:
        uncertainties.append(f"{len(metadata_conflicts)} metadata conflicts were detected among duplicate candidates.")
    if criteria.get("fallback_defaults"):
        uncertainties.append("Criteria were not structured in the input; generic fallback criteria were used and must be replaced by the protocol's criteria if stated in task.md.")
    if missing_meta:
        uncertainties.append(f"{len(missing_meta)} records have missing metadata (see human_review.json).")
    for x in (run_notes.get("uncertainties") or []):
        uncertainties.append(_s(x))

    missing_info = []
    if not queries_obj.get("queries"):
        missing_info.append("No query strings were present in the input; search protocol documents the snapshot without inventing queries.")
    if missing_meta:
        missing_info.append(f"Missing fields in {len(missing_meta)} records: " + "; ".join(f"{m['record_id']}→{','.join(m['missing_fields'])}" for m in missing_meta[:20]))
    for x in (run_notes.get("missing_info") or []):
        missing_info.append(_s(x))

    change_records = [
        {"change": "criteria_version_recorded", "criteria_version": criteria.get("version"), "hash": criteria.get("hash"),
         "note": "All passes and the final decisions use this version; a criteria change requires re-screening ALL records."},
        {"change": "screening_provenance", "details": screen_out["provenance_counts"]},
        {"change": "dedup_decisions", "merged_groups": dedup.get("merged_group_count"), "possible_unmerged": len(possible_dups),
         "rule_counts": {c["cluster_id"]: c.get("rule_counts") for c in dedup.get("clusters", []) if len(c.get("member_ids", [])) > 1}},
    ]
    for x in (run_notes.get("change_records") or []):
        change_records.append(x)

    status = "ok"
    if not recs or not final.get("decisions"):
        status = "failed"
    elif not closure["closes"] or quality_errors or not version_audit["all_current"]:
        status = "partial"

    # ---------------------------------------------------------- write primary outputs
    save_text(out / "search_protocol.md", protocol_md)
    save_json(out / "search_log.json", search_log)
    save_json(out / "criteria.json", criteria)
    save_json(out / "dedup_report.json", dedup_report)
    save_json(out / "screening.json", screen_out)
    write_csv(out / "screening.csv", [{**r, "criteria_met": ";".join(r["criteria_met"] or []), "source_exports": ";".join(r["source_exports"] or []), "source_refs": ";".join(r["source_refs"] or []), "merged_from": ";".join(r["merged_from"] or [])} for r in screening_rows],
              ["record_id", "decision", "reason_code", "reason_text", "criteria_met", "title", "year", "venue", "doi", "pmid", "arxiv", "language", "source_exports", "source_refs", "merged_from", "evidence_text", "provenance", "conflict_id", "note"])
    save_json(out / "conflicts_report.json", conflicts)
    save_text(out / "conflicts_report.md", conflicts_md)
    save_json(out / "adjudication_report.json", {"case_id": case_id, "generated_at": conflicts.get("generated_at"),
                                                 "annotators": conflicts.get("annotators"), "agreement_rate": conflicts.get("agreement_rate"),
                                                 "disagreement_count": conflicts.get("disagreement_count"),
                                                 "adjudications": conflicts.get("adjudications", []),
                                                 "unresolved": [c for c in conflicts.get("conflicts", []) if not any(a["conflict_id"] == c["conflict_id"] for a in conflicts.get("adjudications", []))],
                                                 "human_items": human_items})
    save_json(out / "audit_log.json", audit_log)
    save_json(out / "human_review.json", human_review)
    save_json(out / "omissions.json", omissions)
    save_json(out / "evidence.json", evidence)

    # ---------------------------------------------------------- contract mapping
    contract_fields = (contract_obj or {}).get("fields") or {}
    mapping = map_contract(contract_fields)
    contract_outputs = {}
    for field, m in mapping.items():
        src, tgt = m["source"], m["target"]
        if src != tgt and (out / src).exists():
            shutil.copyfile(out / src, out / tgt)
        contract_outputs[field] = tgt
    if contract_outputs:
        # contract fields present in criteria etc: keep criteria at root too when ambiguous
        pass
    # also fill any contract fields not captured because fields is a list of names
    for field, fname in contract_outputs.items():
        if not (out / fname).exists() and (out / "result.json").exists():
            contract_outputs[field] = "result.json"

    result = {
        "case_id": case_id,
        "status": status,
        "generated_at": now_iso(),
        "task": "Systematic literature search protocol, evidence-preserving deduplication, title/abstract screening with reason codes, two-annotator conflict adjudication, and audit ledger.",
        "research_question": records_norm.get("research_question") or run_notes.get("research_question"),
        "criteria_version": criteria.get("version"),
        "counts": closure,
        "included_records": screen_out["included_records"],
        "excluded_by_reason": excluded_by_reason,
        "conflicts": {"total": conflicts.get("disagreement_count"), "by_type": conflicts.get("by_type"),
                      "agreement_rate": conflicts.get("agreement_rate"), "escalated_or_unresolved": len(human_items)},
        "human_confirmation_required": {"included": included_ids, "refer": refer_ids, "other_items": len(human_items)},
        "closure_ok": audit_log["closure_ok"],
        "sources": {
            "record_sources": records_norm.get("record_sources", []),
            "queries": [{k: q.get(k) for k in ("id", "source", "database", "source_ref", "query") if q.get(k)} for q in queries_obj.get("queries", [])],
            "criteria": {"version": criteria.get("version"), "source_ref": criteria.get("source_ref"), "hash": criteria.get("hash")},
            "files": {"criteria": "criteria.json", "search_protocol": "search_protocol.md", "search_log": "search_log.json", "dedup": "dedup_report.json", "screening": "screening.json", "conflicts": "conflicts_report.json", "audit": "audit_log.json", "evidence": "evidence.json"},
        },
        "uncertainties": uncertainties,
        "missing_info": missing_info,
        "limitations": omissions["limitations"],
        "change_records": change_records,
        "outputs": {k: v for k, v in contract_outputs.items()} or {f: f for f in DEFAULT_FILES if f != "result.json"},
        "stage_status": {"discover_input": "ok", "dedup": "ok", "screen_A": screen_a.get("validation", {}).get("ok"), "screen_B": screen_b.get("validation", {}).get("ok"),
                         "conflicts": not conflicts.get("adjudication_errors"), "audit": audit_log["closure_ok"]},
        "run": {"work_dir": str(work), "output_dir": str(out), "generated_at": now_iso(), "tool": "skill:doc-screening"},
    }
    for field, fname in contract_outputs.items():
        result[field] = fname
    save_json(out / "result.json", result)

    print(f"COUNTS: identified={identified} duplicates_removed={dup_removed} unique={unique} screened={screened} include={n_inc} exclude={n_exc} refer={n_ref}")
    print(f"CLOSURE: {closure['closes']} (identified=unique+removed:{closure['identified_equals_unique_plus_removed']}, unique=screened:{closure['unique_equals_screened']}, screened=sum:{closure['screened_equals_included_excluded_referred']}, all_decided:{closure['all_records_have_decision']})")
    print(f"CRITERIA: version={criteria.get('version')} all_current={version_audit['all_current']} fallback_defaults={criteria.get('fallback_defaults')}")
    print(f"CONFLICTS: total={conflicts.get('disagreement_count')} adjudicated={len(conflicts.get('adjudications', []))} unresolved={len(human_items)}")
    print(f"CONTRACT: {contract_outputs or '(none; default deliverables written)'}")
    print(f"OUTPUTS: {sorted(p.name for p in out.iterdir() if p.is_file())}")
    for e in quality_errors:
        print(f"QUALITY_ERROR: {e}")
    print(f"FINALIZE: {'PASS' if status == 'ok' else status.upper()} -> {out}")
    if status != "ok":
        raise SystemExit(1)


if __name__ == "__main__":
    main()
