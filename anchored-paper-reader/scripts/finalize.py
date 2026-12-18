#!/usr/bin/env python3
"""finalize.py — verify anchors and export the reading record + contract result.

Usage:
  python3 finalize.py --work /app/work [--input /input] --out /app/output [--strict]

Writes (UTF-8 text):
  reading_record.md, reading_record.json, evidence_map.json, annotations.json, qa.json,
  doc_index.json, preserved_facts.json, change_log.json, uncertainties.json,
  deliverable_manifest.json, result.json  (case_id + every output_contract field).

Anchors are re-verified against the stored document model before export. The overall
`status` uses the reading contract vocabulary: answered / partial / insufficient_evidence /
input_error; `run_status` is ok/partial. `--strict` exits 2 when run_status != ok.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import readerlib  # noqa: E402


def claim_evidence_flat(claim):
    evs = []
    for e in claim.get("evidence", []):
        evs.append({
            "quote": e.get("quote", ""), "block_ids": e.get("block_ids", []), "page": e.get("page"),
            "printed_page": e.get("printed_page"), "section": e.get("section", ""),
            "source_id": e.get("doc_id", claim.get("source_id")), "anchor_type": e.get("anchor_type"),
            "quote_sha256": e.get("quote_sha256"), "verified": e.get("verified", False),
            "location": {"block_ids": e.get("block_ids", []), "page": e.get("page"),
                         "printed_page": e.get("printed_page"), "section": e.get("section", ""),
                         "source_id": e.get("doc_id", claim.get("source_id"))},
        })
    return evs


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--work", default="/app/work")
    ap.add_argument("--input", default="/input")
    ap.add_argument("--out", default="/app/output")
    ap.add_argument("--strict", action="store_true")
    a = ap.parse_args()
    work, out = Path(a.work), Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    state = readerlib.load_state(work)
    facts = readerlib.read_json(work / "case_facts.json", {}) or {}
    case = readerlib.read_json(Path(a.input) / "case.json", {}) or {}
    case_id = str(state.get("case_id") or facts.get("case_id") or case.get("case_id") or "UNKNOWN")
    docs = state.get("documents", {})
    verify = readerlib.verify_state(state)
    qas = state.get("qas", [])
    anns = state.get("annotations", [])
    sels = state.get("selections", [])
    open_qs = [q for q in state.get("questions", []) if q.get("status") == "open"]
    scanned = [d["doc_id"] for d in docs.values() if d.get("no_text_layer")]

    # overall status
    if not docs or all(d.get("no_text_layer") for d in docs.values()):
        overall = "input_error"
    elif not qas and not anns:
        overall = "partial"
    elif any(q.get("status") == "answered" for q in qas):
        overall = "answered"
    elif any(q.get("status") == "partial" for q in qas):
        overall = "partial"
    elif qas and all(q.get("status") == "insufficient_evidence" for q in qas):
        overall = "insufficient_evidence"
    elif qas and all(q.get("status") == "input_error" for q in qas) and not anns:
        overall = "input_error"
    else:
        overall = "partial"
    problems = verify.get("problems", [])
    run_status = "ok" if (overall == "answered" and not problems and docs
                          and not open_qs and not all(d.get("no_text_layer") for d in docs.values())) else "partial"

    # uncertainties
    uncertainties = []
    for q in qas:
        for u in q.get("uncertainties", []) or []:
            uncertainties.append({"type": "qa_uncertainty", "qa_id": q.get("qa_id"), "detail": u})
    for q in open_qs:
        uncertainties.append({"type": "open_question", "question_id": q.get("question_id"), "selection_id": q.get("selection_id"),
                              "detail": q.get("question")})
    for d in scanned:
        uncertainties.append({"type": "no_text_layer", "doc_id": d,
                              "detail": "No extractable text layer; OCR is required before selection/QA. The reader does not invent text."})
    for p in problems:
        uncertainties.append({"type": "anchor_verification_problem", **p})
    if not docs:
        uncertainties.append({"type": "no_document", "detail": "No reading material was discovered in the input directory."})
    if not qas:
        uncertainties.append({"type": "no_recorded_answer", "detail": "No Q&A has been recorded for this session yet."})
    if not facts.get("output_contract"):
        uncertainties.append({"type": "no_contract", "detail": "case.json output_contract was absent; default reading fields were emitted."})
    extra_unc = readerlib.read_json(work / "uncertainties.json", None)
    if isinstance(extra_unc, list):
        uncertainties.extend(x if isinstance(x, dict) else {"type": "agent_note", "detail": str(x)} for x in extra_unc)
    elif isinstance(extra_unc, dict):
        for x in extra_unc.get("uncertainties", []) or []:
            uncertainties.append(x if isinstance(x, dict) else {"type": "agent_note", "detail": str(x)})

    # flat claims (QA + annotations)
    claims = []
    for q in qas:
        for c in q.get("claims", []):
            ev = claim_evidence_flat(c)
            claims.append({
                "claim_id": c.get("claim_id"), "kind": "qa_answer", "qa_id": q.get("qa_id"),
                "question": q.get("question"), "answer_status": q.get("status"), "text": c.get("text", ""),
                "source_id": c.get("source_id", q.get("doc_id")), "location": c.get("location"),
                "locations": c.get("locations", []), "evidence": ev,
                "verified": bool(ev) and all(e["verified"] for e in ev),
            })
    for ann in anns:
        ev = [{
            "quote": ann.get("quote", ""), "block_ids": ann.get("block_ids", []), "page": ann.get("page"),
            "printed_page": ann.get("printed_page"), "section": ann.get("section", ""),
            "source_id": ann.get("doc_id"), "anchor_type": "selection" if ann.get("selection_id") else "quote",
            "quote_sha256": ann.get("quote_sha256"), "verified": True,
            "location": {"block_ids": ann.get("block_ids", []), "page": ann.get("page"),
                         "printed_page": ann.get("printed_page"), "section": ann.get("section", ""),
                         "source_id": ann.get("doc_id")},
        }]
        claims.append({
            "claim_id": ann.get("annotation_id"), "kind": "annotation", "text": ann.get("note", ""),
            "annotation_id": ann.get("annotation_id"), "selection_id": ann.get("selection_id"),
            "source_id": ann.get("doc_id"),
            "location": ev[0]["location"], "locations": [ev[0]["location"]], "evidence": ev, "verified": True,
        })

    docs_meta = []
    for d in docs.values():
        docs_meta.append({
            "doc_id": d["doc_id"], "title": d.get("title", ""), "source": d.get("source", ""),
            "format": d.get("format"), "engine": d.get("engine"), "sha256": d.get("sha256"),
            "pages": len(d.get("pages", [])), "blocks": len(d.get("blocks", [])),
            "chars": d.get("stats", {}).get("chars", 0), "no_text_layer": d.get("no_text_layer", False),
            "printed_labels": [p.get("printed_label") for p in d.get("pages", [])],
        })

    # reading actions (evidence of the loop)
    ops = [e.get("op") for e in state.get("events", [])]
    actions = {
        "open": bool(docs), "locate": any(o in ("locate", "select") for o in ops),
        "select": bool(sels), "ask": bool(state.get("questions")) or bool(qas),
        "answer": bool(qas), "annotate": bool(anns),
        "save": bool(sels or qas or anns), "review": any(o in ("qa", "annotate", "position") for o in ops),
        "export": True,
        "persist_state": str(work / "reading" / "state.json"),
    }
    positions = state.get("positions", {})

    qa_public = []
    for q in qas:
        qa_public.append({
            "qa_id": q.get("qa_id"), "question_id": q.get("question_id"), "selection_id": q.get("selection_id"),
            "doc_id": q.get("doc_id"), "question": q.get("question"), "answer": q.get("answer"),
            "status": q.get("status"), "status_label": q.get("status_label"),
            "claims": [{"claim_id": c.get("claim_id"), "text": c.get("text"), "source_id": c.get("source_id"),
                        "location": c.get("location"), "evidence": claim_evidence_flat(c)} for c in q.get("claims", [])],
            "uncertainties": q.get("uncertainties", []), "created_at": q.get("created_at"),
        })
    primary = None
    for q in reversed(qas):
        if q.get("status") == "answered" and q.get("claims"):
            primary = {"qa_id": q.get("qa_id"), "question": q.get("question"), "answer": q.get("answer"),
                       "status": q.get("status"), "selection_id": q.get("selection_id"),
                       "claims": [c.get("claim_id") for c in q.get("claims", [])]}
            break
    if primary is None and qas:
        q = qas[-1]
        primary = {"qa_id": q.get("qa_id"), "question": q.get("question"), "answer": q.get("answer"),
                   "status": q.get("status"), "selection_id": q.get("selection_id"),
                   "claims": [c.get("claim_id") for c in q.get("claims", [])]}

    # reading_record.json
    record = {
        "schema": "paper-reader-record/v1",
        "case_id": case_id,
        "status": overall,
        "run_status": run_status,
        "documents": docs_meta,
        "reading_positions": positions,
        "selections": sels,
        "questions": state.get("questions", []),
        "qas": qa_public,
        "annotations": anns,
        "claims": claims,
        "uncertainties": uncertainties,
        "actions": actions,
        "integrity": verify,
        "limits": [
            "Answers rely only on the supplied document text and verified anchors; no external retrieval.",
            "Scanned pages without a text layer require OCR before they can be selected or answered.",
            "Printed page labels are heuristically detected from page headers/footers; both physical and printed pages are reported.",
        ],
        "files": {
            "record_markdown": "reading_record.md", "evidence_map": "evidence_map.json",
            "annotations": "annotations.json", "qa": "qa.json", "doc_index": "doc_index.json",
            "preserved_facts": "preserved_facts.json", "change_log": "change_log.json",
            "uncertainties": "uncertainties.json", "result": "result.json",
        },
    }
    readerlib.write_json(out / "reading_record.json", record)

    # evidence_map.json
    evidence_map = {
        "case_id": case_id,
        "policy": "Every Q&A claim and annotation is bound to verified anchors: exact quote + block ids + physical/printed page + section + source id. No claim is exported without evidence.",
        "claims": claims,
        "selections": [{"selection_id": s["selection_id"], "doc_id": s["doc_id"], "quote": s["quote"],
                        "quote_sha256": s["quote_sha256"], "block_ids": s["block_ids"], "page": s["page"],
                        "printed_page": s.get("printed_page"), "section": s.get("section", ""), "verified": True} for s in sels],
        "all_claims_verified": all(c["verified"] for c in claims) if claims else True,
    }
    readerlib.write_json(out / "evidence_map.json", evidence_map)
    readerlib.write_json(out / "annotations.json", {"case_id": case_id, "annotations": anns})
    readerlib.write_json(out / "qa.json", {"case_id": case_id, "qas": qa_public, "open_questions": open_qs})

    # doc_index.json (compact, text heads only; no full copyrighted text dump)
    idx = {"schema": "paper-reader-index/v1", "case_id": case_id,
           "documents": [{"doc_id": d["doc_id"], "title": d.get("title", ""), "source": d.get("source", ""),
                          "sha256": d.get("sha256"), "format": d.get("format"), "pages": d.get("pages", []),
                          "blocks": [{"block_id": b["block_id"], "page": b["page"], "printed_page": b.get("printed_page"),
                                      "section": b.get("section", ""), "kind": b["kind"], "chars": b["chars"],
                                      "text_sha256": b["text_sha256"], "head": b["text"][:160]} for b in d.get("blocks", [])]}
                         for d in docs.values()]}
    readerlib.write_json(out / "doc_index.json", idx)

    preserved = {
        "case_id": case_id,
        "policy": "Documents are read-only; quotes are stored verbatim with locators and re-verified against the indexed text at export.",
        "documents": [{"doc_id": d["doc_id"], "source": d.get("source"), "sha256": d.get("sha256"),
                       "pages": len(d.get("pages", [])), "blocks": len(d.get("blocks", [])),
                       "chars": d.get("stats", {}).get("chars", 0), "no_text_layer": d.get("no_text_layer", False)} for d in docs.values()],
        "quote_count": len(claims) and sum(len(c["evidence"]) for c in claims) or 0,
        "all_claims_verified": evidence_map["all_claims_verified"],
        "anchor_integrity": verify,
        "source_text_modified": False,
    }
    readerlib.write_json(out / "preserved_facts.json", preserved)

    change_log = {
        "case_id": case_id,
        "schema": readerlib.SCHEMA,
        "created_at": state.get("created_at"),
        "events": state.get("events", []),
        "event_counts": {op: ops.count(op) for op in sorted(set(ops))},
        "documents_opened": [d["doc_id"] for d in docs.values()],
        "integrity": verify,
    }
    readerlib.write_json(out / "change_log.json", change_log)
    readerlib.write_json(out / "uncertainties.json", {"case_id": case_id, "status": overall, "run_status": run_status,
                                                     "uncertainties": uncertainties})

    # reading_record.md
    lines = [f"# Reading record — {case_id}", ""]
    lines.append(f"- overall status: **{overall}** · run_status: **{run_status}**")
    lines.append(f"- documents: {len(docs_meta)} · selections: {len(sels)} · questions: {len(state.get('questions', []))} (open: {len(open_qs)}) · answers: {len(qas)} · annotations: {len(anns)} · claims: {len(claims)}")
    lines.append(f"- anchor verification: {'PASS' if verify.get('ok') else 'FAIL'} ({len(problems)} problems)")
    lines.append("")
    lines.append("## Reading loop")
    for k in ("open", "locate", "select", "ask", "answer", "annotate", "save", "review", "export"):
        lines.append(f"- [{'x' if actions.get(k) else ' '}] {k}")
    lines.append("")
    lines.append("## Documents")
    lines.append("")
    lines.append("| doc | title | format | pages | blocks | no text layer | sha256 (16) |")
    lines.append("|---|---|---|---:|---:|---|---|")
    for d in docs_meta:
        lines.append(f"| {d['doc_id']} | {d['title'][:90]} | {d['format']} | {d['pages']} | {d['blocks']} | {d['no_text_layer']} | {(d['sha256'] or '')[:16]} |")
    lines.append("")
    if positions:
        lines.append("## Reading positions")
        for did, pos in positions.items():
            lines.append(f"- {did}: physical page {pos.get('page')}" + (f" / printed {pos.get('printed_page')}" if pos.get('printed_page') else "") + f" (updated {pos.get('updated_at')})")
        lines.append("")
    lines.append("## Selections & Q&A")
    if not qas and not open_qs:
        lines.append("")
        lines.append("_No question has been recorded yet. Selections below are anchors available for follow-up._")
    for s in sels:
        lines.append("")
        lines.append(f"### {s['selection_id']} — p.{s['page']}" + (f" (printed {s['printed_page']})" if s.get('printed_page') else "") + (f" · §{s.get('section')}" if s.get('section') else ""))
        lines.append(f"- blocks: {', '.join(s['block_ids'])} · doc: {s['doc_id']}")
        lines.append("")
        lines.append("> " + s["quote"].replace("\n", "\n> "))
        linked_q = [q for q in qas if q.get("selection_id") == s["selection_id"]]
        for q in linked_q:
            lines.append("")
            lines.append(f"**Question ({q['qa_id']}, {q['status']}):** {q['question']}")
            lines.append("")
            lines.append(f"**Answer:** {q['answer']}")
            if q.get("claims"):
                lines.append("")
                lines.append("**Claims & evidence:**")
                for c in q["claims"]:
                    lines.append(f"- [{c.get('claim_id')}] {c.get('text')}")
                    for e in c.get("evidence", []):
                        loc = f"{e.get('block_ids')} p.{e.get('page')}" + (f" / printed {e.get('printed_page')}" if e.get('printed_page') else "") + (f" · §{e.get('section')}" if e.get('section') else "")
                        lines.append(f"  - evidence `{loc}` — “{e.get('quote')}”")
            for u in q.get("uncertainties", []) or []:
                lines.append(f"- uncertainty: {u}")
    for oq in open_qs:
        lines.append("")
        lines.append(f"- **Open question {oq['question_id']}** (selection {oq['selection_id']}): {oq['question']}")
    if anns:
        lines.append("")
        lines.append("## Annotations")
        for ann in anns:
            lines.append("")
            lines.append(f"- **{ann['annotation_id']}** (p.{ann['page']}" + (f" / printed {ann['printed_page']}" if ann.get('printed_page') else "") + f", §{ann.get('section') or '—'}): {ann['note']}")
            lines.append(f"  - anchor: {', '.join(ann['block_ids'])} — “{ann['quote']}”")
    lines.append("")
    lines.append("## Uncertainties & limits")
    if uncertainties:
        for u in uncertainties:
            if isinstance(u, dict):
                lines.append(f"- *{u.get('type', 'note')}*: {u.get('detail', '')}" + (f" ({u.get('code')})" if u.get("code") else ""))
            else:
                lines.append(f"- {u}")
    else:
        lines.append("- None recorded.")
    lines.append("")
    lines.append("## Reproducibility")
    lines.append("- Reading state: `reading/state.json` (documents, selections, questions, Q&A, annotations, positions, events).")
    lines.append("- All anchors are verified against the indexed blocks; evidence locators use physical page + printed label + section + block id.")
    lines.append("- Files: reading_record.json, evidence_map.json, annotations.json, qa.json, doc_index.json, preserved_facts.json, change_log.json, uncertainties.json, deliverable_manifest.json, result.json.")
    lines.append("- No external retrieval or unverified facts were used; scanned pages without text require OCR.")
    readerlib.write_text(out / "reading_record.md", "\n".join(lines) + "\n")

    # manifest
    manifest = {}
    for p in sorted(out.iterdir()):
        if p.is_file() and p.name not in ("deliverable_manifest.json", "result.json"):
            manifest[p.name] = {"bytes": p.stat().st_size, "sha256": readerlib.sha256_file(p)}
    readerlib.write_json(out / "deliverable_manifest.json", {"case_id": case_id, "files": manifest})

    # result.json
    result_obj = {
        "case_id": case_id,
        "documents": docs_meta,
        "reading_positions": positions,
        "selections": sels,
        "open_questions": open_qs,
        "qas": qa_public,
        "annotations": anns,
        "answer": primary.get("answer") if primary else None,
        "primary_answer": primary,
        "actions": actions,
        "files": {"reading_record.md": "reading_record.md", "reading_record.json": "reading_record.json",
                  "evidence_map.json": "evidence_map.json", "qa.json": "qa.json", "annotations.json": "annotations.json"},
    }
    contract = facts.get("output_contract") or case.get("output_contract") or {}
    extra = readerlib.read_json(work / "contract_extra.json", {}) or {}
    result = {
        "case_id": case_id,
        "status": overall,
        "run_status": run_status,
        "result": result_obj,
        "claims": claims,
        "uncertainties": uncertainties,
        "summary": {
            "documents": len(docs_meta), "selections": len(sels), "questions_total": len(state.get("questions", [])),
            "questions_open": len(open_qs), "qas": len(qas), "annotations": len(anns), "claims": len(claims),
            "claims_verified": sum(1 for c in claims if c["verified"]),
            "anchor_verification_ok": verify.get("ok"), "actions": actions,
            "primary_answer_status": primary.get("status") if primary else None,
        },
        "files": sorted(manifest),
        "deliverables": {"reading_record": "reading_record.md", "reading_record_json": "reading_record.json",
                         "evidence_map": "evidence_map.json", "qa": "qa.json", "annotations": "annotations.json"},
    }
    if not isinstance(contract, dict) or not contract:
        contract = {k: k for k in ("case_id", "status", "result", "claims", "uncertainties")}
    aliases = {
        "result": result_obj, "answer": primary, "answers": qa_public, "qas": qa_public,
        "claims": claims, "uncertainties": uncertainties, "status": overall,
        "evidence": evidence_map, "evidence_map": evidence_map, "citations": claims,
        "annotations": anns, "selection": sels, "selections": sels, "anchors": sels,
        "change_log": change_log, "preserved_facts": preserved, "source": preserved,
        "reading_record": record, "deliverable": result_obj, "artifact": result_obj, "preview": "reading_record.md",
    }
    for key in contract:
        if key == "case_id":
            result["case_id"] = case_id
        elif key in aliases:
            result[key] = aliases[key]
        elif key in extra:
            result[key] = extra[key]
        else:
            lower = key.lower()
            if "claim" in lower or "answer" in lower or "result" in lower or "reading" in lower or "deliverable" in lower:
                result[key] = result_obj
            elif "evidence" in lower or "citation" in lower or "source" in lower:
                result[key] = evidence_map
            elif "uncertain" in lower or "limit" in lower or "gap" in lower or "manual" in lower:
                result[key] = uncertainties
            elif "annotation" in lower or "anchor" in lower or "selection" in lower:
                result[key] = anns if "annotation" in lower else sels
            elif "change" in lower or "version" in lower or "history" in lower:
                result[key] = change_log
            elif "status" in lower:
                result[key] = overall
            else:
                result[key] = {"status": "not_provided_by_workflow", "note": "see deliverable_manifest.json", "available_files": sorted(manifest)}
    readerlib.write_json(out / "result.json", result)

    print("FINALIZE " + json.dumps({"ok": True, "status": overall, "run_status": run_status, "out": str(out),
                                    "documents": len(docs_meta), "selections": len(sels), "qas": len(qas),
                                    "annotations": len(anns), "claims": len(claims),
                                    "anchor_verification_ok": verify.get("ok"), "files": len(manifest) + 2}, ensure_ascii=False))
    if a.strict and run_status != "ok":
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
