#!/usr/bin/env python3
"""finalize.py — validate and assemble reviewable mind-map deliverables into --out.

Usage:
  python3 finalize.py --work /app/work --input /input --out /app/output [--strict]

Writes (all UTF-8 text):
  mindmap.json (clean editable model), mindmap.svg, mindmap.html, mindmap.md,
  mindmap.mmd, mindmap.opml, evidence_map.json, issues.json, audit_report.md,
  preserved_facts.json, uncertainties.json, change_log.json,
  deliverable_manifest.json, result.json (case_id + every output_contract field).

Status is "ok" only when validation passes (exact quotes, graph structure, required coverage)
and the map has at least 3 nodes; otherwise "partial" with explicit limits. --strict exits 2
when status != ok.
"""
from __future__ import annotations

import argparse
import copy
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import mapcore  # noqa: E402
import render_map  # noqa: E402


def strip_private(obj):
    if isinstance(obj, dict):
        return {k: strip_private(v) for k, v in obj.items() if not str(k).startswith("_")}
    if isinstance(obj, list):
        return [strip_private(x) for x in obj]
    return obj


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--work", default="/app/work")
    ap.add_argument("--input", default="/input")
    ap.add_argument("--out", default="/app/output")
    ap.add_argument("--strict", action="store_true")
    a = ap.parse_args()
    work, out = Path(a.work), Path(a.out)
    out.mkdir(parents=True, exist_ok=True)

    facts = mapcore.read_json(work / "case_facts.json", {}) or {}
    sb = mapcore.read_json(work / "source_blocks.json", {}) or {}
    blocks = sb.get("blocks") or []
    case = mapcore.read_json(Path(a.input) / "case.json", {}) or {}
    case_id = str(facts.get("case_id") or case.get("case_id") or "UNKNOWN")
    mpath = work / "mindmap.json"
    map_obj = mapcore.read_json(mpath, None)
    if map_obj is None:
        print(json.dumps({"ok": False, "error": {"code": "E_MAP_NOT_FOUND", "detail": str(mpath)}}))
        return 2
    if not isinstance(map_obj, dict):
        print(json.dumps({"ok": False, "error": {"code": "E_MAP_NOT_OBJECT"}}))
        return 2
    map_obj = copy.deepcopy(map_obj)
    map_obj["case_id"] = str(map_obj.get("case_id") or case_id)
    map_obj.setdefault("version", "v1")
    val = mapcore.validate_map(map_obj, blocks, facts)

    # render all views into the output dir
    info = render_map.render_all(work, map_obj, blocks, val, out)
    # clean editable model
    mapcore.write_json(out / "mindmap.json", strip_private(map_obj))

    stats = val.get("stats", {})
    errors = val.get("errors", [])
    warnings = val.get("warnings", [])
    cov = stats.get("coverage", [])
    missing_cov = [c for c in cov if c.get("status") not in ("covered", "partial", "covered_auto")]
    req_topics = facts.get("required_topics") or []
    uncertainties = []
    if isinstance(map_obj.get("uncertainties"), list):
        uncertainties.extend(str(x) for x in map_obj["uncertainties"])
    for e in errors:
        uncertainties.append({"type": "validation_error", "code": e.get("code"), "detail": e.get("detail")})
    if not req_topics:
        uncertainties.append({"type": "no_required_topic_checklist",
                              "detail": "case.json supplied no required_topics/coverage checklist; coverage is self-declared by the map."})
    if missing_cov:
        uncertainties.append({"type": "uncovered_required_topics", "detail": [c.get("topic") for c in missing_cov]})
    unc_file = mapcore.read_json(work / "uncertainties.json", None)
    if isinstance(unc_file, list):
        uncertainties.extend(str(x) for x in unc_file)
    elif isinstance(unc_file, dict):
        uncertainties.extend(unc_file.get("uncertainties", []) or [])

    node_count = stats.get("nodes", 0)
    status = "ok" if (val.get("ok") and node_count >= 3 and not missing_cov) else "partial"
    if node_count < 3 and not errors:
        uncertainties.append({"type": "too_few_nodes", "detail": f"only {node_count} nodes; a usable research map needs at least 3."})

    ev = mapcore.build_evidence_map(map_obj, blocks, val)
    preserved = {
        "case_id": case_id,
        "policy": "No source text is rewritten. Every node and relation stores exact quotations plus block/source/page/section locators; every quote is re-verified byte-for-byte (whitespace/Unicode-NFC normalized) at finalize time.",
        "source_files": sb.get("files", []),
        "source_blocks": len(blocks),
        "quotes_total": stats.get("evidence_total", 0),
        "quotes_verified": stats.get("evidence_verified", 0),
        "all_quotes_verified": val.get("ok", False) and stats.get("evidence_total", 0) == stats.get("evidence_verified", 0),
        "numeric_and_condition_quotes": [
            {"node_id": n.get("node_id"), "label": n.get("label"), "quotes": [x.get("quote") for x in n.get("evidence", [])]}
            for n in ev.get("nodes", []) if any(ch.isdigit() for ch in " ".join(x.get("quote", "") for x in n.get("evidence", [])))
        ][:40],
        "coverage": cov,
        "required_topics": [r.get("topic") for r in req_topics],
        "constraints": facts.get("constraints"),
    }
    mapcore.write_json(out / "preserved_facts.json", preserved)

    history = map_obj.get("revision_history")
    if not isinstance(history, list) or not history:
        history = [{"op": "initial_generation", "at": None, "by": "skill",
                    "detail": "Map built from supplied source blocks; validation issues and uncertainties are listed in issues.json / uncertainties.json."}]
    change_log = {
        "case_id": case_id,
        "map_version": map_obj.get("version"),
        "history": history,
        "operations_supported": ["add_node", "edit_label", "reparent", "add_relation", "add_evidence", "merge_nodes", "mark_gap", "mark_inference"],
        "validation": {"ok": val.get("ok"), "errors": len(errors), "warnings": len(warnings),
                       "error_codes": sorted({e.get("code") for e in errors}), "warning_codes": sorted({w.get("code") for w in warnings})},
        "manual_confirmations": uncertainties,
    }
    mapcore.write_json(out / "change_log.json", change_log)
    mapcore.write_json(out / "uncertainties.json", {"case_id": case_id, "status": status, "uncertainties": uncertainties})

    manifest = {}
    for p in sorted(out.iterdir()):
        if p.is_file() and p.name not in ("deliverable_manifest.json", "result.json"):
            manifest[p.name] = {"bytes": p.stat().st_size, "sha256": mapcore.sha256_file(p)}
    mapcore.write_json(out / "deliverable_manifest.json", {"case_id": case_id, "files": manifest})

    deliverable_value = {
        "path": "mindmap.html",
        "preview": "mindmap.html",
        "vector": "mindmap.svg",
        "editable_model": "mindmap.json",
        "outline": "mindmap.md",
        "diagram": "mindmap.mmd",
        "opml": "mindmap.opml",
        "nodes": node_count,
        "relations": stats.get("relations", 0),
        "max_depth": stats.get("max_depth", 0),
        "title": map_obj.get("title", ""),
        "purpose": map_obj.get("purpose", ""),
    }
    preserved_value = {
        "file": "preserved_facts.json",
        "source_blocks": len(blocks),
        "quotes_total": stats.get("evidence_total", 0),
        "quotes_verified": stats.get("evidence_verified", 0),
        "all_quotes_verified": preserved["all_quotes_verified"],
        "summary": "Source quotes are stored verbatim with locators; no unreported facts or connections are invented.",
    }
    evidence_value = {
        "file": "evidence_map.json",
        "node_entries": len(ev.get("nodes", [])),
        "relation_entries": len(ev.get("relations", [])),
        "all_evidence_verified": ev.get("all_evidence_verified"),
        "coverage": cov,
    }
    change_value = {
        "file": "change_log.json",
        "map_version": map_obj.get("version"),
        "history": history,
        "validation_errors": len(errors),
        "validation_warnings": len(warnings),
    }
    contract = facts.get("output_contract") or case.get("output_contract") or {}
    extra = mapcore.read_json(work / "contract_extra.json", {}) or {}
    result = {
        "case_id": case_id,
        "status": status,
        "version": map_obj.get("version"),
        "summary": {
            "title": map_obj.get("title", ""),
            "purpose": map_obj.get("purpose", ""),
            "nodes": node_count,
            "relations": stats.get("relations", 0),
            "max_depth": stats.get("max_depth", 0),
            "inference_nodes": stats.get("inference_nodes", 0),
            "gap_nodes": stats.get("gap_nodes", 0),
            "evidence_verified": stats.get("evidence_verified", 0),
            "evidence_total": stats.get("evidence_total", 0),
            "coverage": cov,
            "validation_ok": val.get("ok"),
            "errors": [{"code": e.get("code"), "detail": e.get("detail")} for e in errors],
            "warnings": [{"code": w.get("code"), "detail": w.get("detail")} for w in warnings],
            "preview": "mindmap.html",
        },
        "uncertainties": uncertainties,
        "files": sorted(manifest),
    }
    alias = {
        "deliverable": deliverable_value, "result": deliverable_value, "mindmap": deliverable_value,
        "map": deliverable_value, "outline": deliverable_value,
        "preserved_facts": preserved_value, "evidence_map": evidence_value,
        "change_log": change_value, "status": status, "uncertainties": uncertainties,
    }
    if not isinstance(contract, dict) or not contract:
        contract = {k: k for k in ("case_id", "deliverable", "preserved_facts", "evidence_map", "change_log")}
    for key in contract:
        if key == "case_id":
            result["case_id"] = case_id
        elif key in alias:
            result[key] = alias[key]
        elif key in extra:
            result[key] = extra[key]
        else:
            lower = key.lower()
            if any(w in lower for w in ("mindmap", "map", "deliverable", "outline", "artifact", "result", "node", "relation")):
                result[key] = deliverable_value
            elif "evidence" in lower or "source" in lower or "citation" in lower or "quote" in lower:
                result[key] = evidence_value
            elif "change" in lower or "version" in lower or "history" in lower:
                result[key] = change_value
            elif "preserv" in lower or "fact" in lower:
                result[key] = preserved_value
            elif "uncertain" in lower or "limit" in lower or "gap" in lower or "manual" in lower:
                result[key] = uncertainties
            elif "status" in lower:
                result[key] = status
            else:
                result[key] = {"status": "not_provided_by_workflow", "note": "see deliverable_manifest.json", "available_files": sorted(manifest)}
    mapcore.write_json(out / "result.json", result)

    print("FINALIZE " + json.dumps({"ok": True, "status": status, "out": str(out), "nodes": node_count,
                                    "relations": stats.get("relations", 0), "evidence": f"{stats.get('evidence_verified', 0)}/{stats.get('evidence_total', 0)}",
                                    "errors": len(errors), "warnings": len(warnings), "files": len(manifest) + 2}, ensure_ascii=False))
    if a.strict and status != "ok":
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
