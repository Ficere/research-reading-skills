#!/usr/bin/env python3
"""Turn extracted annotations into structured notes (question / method / finding / reusable / caveat / context).

Reads  <work>/annotations.json, <work>/library/documents.json, blocks.jsonl, versions.json,
       <work>/case_notes.json, optional <work>/note_plan.json
Writes <work>/notes.json, <work>/note_annotation_map.json, appends <work>/operations.jsonl

note_plan.json (agent-written; optional but recommended):
{"notes":[
  {"note_id":"N1", "annotation_ids":["A003","A004"], "type":"method",
   "summary":"二甲双胍处理方案（5 mM, 24 h）", "claim":"Cells were treated with 5 mM metformin for 24 h.",
   "basis_annotation_ids":["A003"], "tags":["metformin"], "entities":["Metformin"],
   "question_ids":["Q1"], "notes":"..."}
]}

Without a plan: every annotation becomes one heuristic note (type inferred from color legend + keywords,
summary = comment/quote, tags/entities from controlled vocabulary + acronyms). Plan coverage and
unknown ids are reported; never invents sources.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from skilllib import (append_op, norm_key, norm_text, read_json, read_jsonl, truncate, utcnow, write_json)  # noqa: E402

ALLOWED_TYPES = ["question", "method", "finding", "reusable", "caveat", "context", "other"]
STOP = set("""
the a an and or of to in on at for from by with without within into over under between among is are was were be been
being this that these those it its their they them we our you your as if then than so such not no nor but also more
most less very only just about what which who whom whose when where why how there here all any each every both few
many much some can could may might must will would shall should using used use show shows showed shown after before
during while against because until unless per via etc et al fig figure table section page study result results
method methods we observed observed observed significant increase decrease higher lower measured
""".split())


def sha_text(s):
    return hashlib.sha256((s or "").encode("utf-8")).hexdigest()


def heuristic_type(ann):
    text = (" " + (ann.get("comment") or "") + " " + (ann.get("quote") or "") + " ").lower()
    meaning = (ann.get("color_meaning") or "").lower()
    if re.search(r"\?|？|\b(question|whether|unknown|verify|check|confirm|test|hypothesis)\b|待验证|疑点|是否|为什么|验证|确认|待核", text) or \
            re.search(r"\bquestion|verify|question\b", meaning):
        return "question"
    if re.search(r"\b(caveat|limitation|caution|warning|careful|risk|avoid|not|contradict|issue|problem)\b|注意|局限|谨慎|风险|矛盾|问题|不足", text) or \
            re.search(r"caveat|limit|caution|risk|warning", meaning):
        return "caveat"
    if re.search(r"\b(reuse|reusable|re-use|keep|save|recall|use this)\b|可复用|复用|备用|以后用|保存", text) or re.search(r"reus|reuse", meaning):
        return "reusable"
    if re.search(r"\b(method|protocol|procedure|incubat|treat|culture|assay|measure|centrifug|stain|western|pcr|sequenc)\w*|方法|流程|步骤|孵育|处理|培养|检测|离心|染色", text) or \
            re.search(r"method|protocol|procedure", meaning):
        return "method"
    if re.search(r"\b(result|finding|conclude|conclusion|found|show|shows|shown|improved|increased|decreased|reduced|boost|enhanc|significantly|evidence|suggest)\w*|结果|发现|结论|提高|降低|升高|增强|表明|证明|证据", text) or \
            re.search(r"result|claim|finding", meaning):
        return "finding"
    if re.search(r"context|background|introduc|review|定义|背景", text) or re.search(r"context|background", meaning):
        return "context"
    return "context"


def extract_tags_entities(ann, vocab):
    text = " ".join([ann.get("quote") or "", ann.get("comment") or "", ann.get("title") or ""])
    low = text.lower()
    tags, entities = [], []
    for t in ann.get("tags") or []:
        if t and t not in tags:
            tags.append(str(t))
    for k in ("tags", "topics", "subjects", "methods"):
        for v in vocab.get(k) or []:
            if v and norm_key(v) in norm_key(low) and v not in tags:
                tags.append(v)
    for k in ("entities", "projects", "authors", "methods"):
        for v in vocab.get(k) or []:
            if v and norm_key(v) in norm_key(low) and v not in entities:
                entities.append(v)
    # acronyms / gene-like tokens
    for m in re.finditer(r"\b([A-Z][A-Z0-9]{1,7}(?:-[A-Za-z0-9]+)?)\b", text):
        tok = m.group(1)
        if tok in ("The", "This", "We", "In", "A", "An", "And", "For", "With", "Results", "Methods", "Figure", "Table", "Abstract"):
            continue
        if tok not in entities:
            entities.append(tok)
    # capitalized multiword phrases
    for m in re.finditer(r"\b([A-Z][a-z]+(?:\s+[A-Z][a-z]+){1,2})\b", text):
        ph = m.group(1)
        if ph not in entities and len(ph) <= 50:
            entities.append(ph)
    # content words as tags (max 6)
    for w in re.findall(r"[A-Za-z][A-Za-z\-]{3,}", low):
        if w in STOP or w in ("treatment", "cells", "cell", "using", "used"):
            continue
        if len(tags) >= 6:
            break
        if w not in tags:
            tags.append(w)
    return tags[:8], entities[:8]


def load_plan(work):
    raw = read_json(Path(work) / "note_plan.json", None)
    if raw is None:
        return [], False
    items = []
    if isinstance(raw, list):
        items = raw
    elif isinstance(raw, dict):
        for k in ("notes", "items", "note_plan", "entries"):
            if isinstance(raw.get(k), list):
                items = raw[k]
                break
            if isinstance(raw.get(k), dict):
                items = [dict(v, note_id=kk) if isinstance(v, dict) else {"note_id": kk, "summary": str(v)}
                         for kk, v in raw[k].items()]
                break
        if not items and all(isinstance(v, dict) for v in raw.values()):
            items = [dict(v, note_id=kk) for kk, v in raw.items()]
    return [it for it in items if isinstance(it, dict)], True


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--work", default="/app/work")
    args = ap.parse_args()
    work = Path(args.work)
    ann = read_json(work / "annotations.json", {}) or {}
    annotations = ann.get("annotations") or []
    by_id = {a["annotation_id"]: a for a in annotations}
    docobj = read_json(work / "library" / "documents.json", {}) or {}
    docs = {d["doc_id"]: d for d in docobj.get("documents") or []}
    notes_case = read_json(work / "case_notes.json", {}) or {}
    vocab = notes_case.get("vocab") or {}
    plan_items, plan_present = load_plan(work)

    plan_errors = []
    used_ann = set()
    notes = []
    seq = 0
    # pre-validate plan annotation ids
    for it in plan_items:
        for aid in it.get("annotation_ids") or []:
            if aid not in by_id:
                plan_errors.append({"type": "unknown_annotation_id", "note": it.get("note_id"), "annotation_id": aid})

    def base_fields(aid):
        a = by_id.get(aid) or {}
        return a

    def build_from_plan(it):
        nonlocal seq
        seq += 1
        nid = str(it.get("note_id") or "N%03d" % seq)
        aids = [str(x) for x in (it.get("annotation_ids") or []) if str(x) in by_id]
        if not aids:
            # maybe basis only
            aids = [str(x) for x in (it.get("basis_annotation_ids") or []) if str(x) in by_id]
        primary = base_fields(aids[0]) if aids else {}
        anns = [by_id[x] for x in aids]
        # excerpt: plan excerpt if verbatim in an annotation quote / its block, else primary quote
        excerpt = str(it.get("excerpt") or "").strip()
        excerpt_source = "plan"
        if excerpt:
            ok = False
            for a in anns:
                if excerpt and (excerpt in (a.get("quote") or "") or (a.get("comment") or "") == excerpt):
                    ok = True
                    break
            if not ok:
                # maybe spans block text
                for a in anns:
                    if a.get("anchor", {}).get("block_id"):
                        pass
            if not ok:
                excerpt_source = "fallback_annotation_quote"
                excerpt = primary.get("quote") or ""
                plan_errors.append({"type": "excerpt_not_verbatim", "note": nid})
        else:
            excerpt = primary.get("quote") or ""
            excerpt_source = "annotation_quote"
        if not excerpt:
            # comment only
            excerpt = primary.get("comment") or ""
            excerpt_source = "annotation_comment"
        # type
        typ = str(it.get("type") or "").strip().lower()
        if typ not in ALLOWED_TYPES:
            if typ:
                plan_errors.append({"type": "invalid_note_type", "note": nid, "type": typ})
            typ = heuristic_type(primary) if primary else "context"
        summary = str(it.get("summary") or it.get("claim") or "").strip()
        if not summary:
            summary = primary.get("comment") or truncate(excerpt, 200)
        tags = [str(x) for x in (it.get("tags") or []) if str(x).strip()]
        entities = [str(x) for x in (it.get("entities") or []) if str(x).strip()]
        if not tags or not entities:
            ht, he = extract_tags_entities(primary, vocab) if primary else ([], [])
            tags = tags or ht
            entities = entities or he
        claim = str(it.get("claim") or "").strip()
        claims = it.get("claims")
        if isinstance(claims, list):
            norm_claims = [{"text": str(c.get("text") if isinstance(c, dict) else c),
                            "annotation_ids": [str(x) for x in ((c.get("annotation_ids") or c.get("basis_annotation_ids") or aids) if isinstance(c, dict) else aids)]}
                           for c in claims]
        else:
            norm_claims = [{"text": claim, "annotation_ids": [str(x) for x in (it.get("basis_annotation_ids") or aids)]}] if claim else []
        basis = [str(x) for x in (it.get("basis_annotation_ids") or aids) if str(x) in by_id]
        anchor = dict(primary.get("anchor") or {})
        note = {
            "note_id": nid, "type": typ, "summary": summary, "claims": norm_claims,
            "excerpt": excerpt, "excerpt_source": excerpt_source, "excerpt_sha256": sha_text(excerpt) if excerpt else None,
            "annotation_ids": aids, "basis_annotation_ids": basis,
            "question_ids": [str(x) for x in (it.get("question_ids") or [])],
            "tags": tags[:10], "entities": entities[:10], "notes": str(it.get("notes") or ""),
            "confidence": str(it.get("confidence") or (primary.get("extraction") or {}).get("confidence") or "medium"),
            "doc_id": primary.get("doc_id"), "path": primary.get("path"), "title": primary.get("title"),
            "work_id": primary.get("work_id"), "canonical_doc_id": primary.get("canonical_doc_id"),
            "version": primary.get("version"), "role": primary.get("role"),
            "independent": primary.get("independent"),
            "color": primary.get("color"), "color_meaning": primary.get("color_meaning"),
            "anchor": anchor, "source_annotations": [{"annotation_id": a["annotation_id"], "doc_id": a.get("doc_id"),
                                                       "page": a.get("page"), "quote": a.get("quote"),
                                                       "comment": a.get("comment"), "anchor": a.get("anchor"),
                                                       "independent": a.get("independent")} for a in anns],
            "provenance": {"generated_by": "note_plan" if plan_present else "heuristic", "plan_note_id": it.get("note_id")},
            "created_at": utcnow(),
        }
        for aid in aids:
            used_ann.add(aid)
        return note

    def build_from_annotation(a):
        nonlocal seq
        seq += 1
        nid = "N%03d" % seq
        typ = heuristic_type(a)
        excerpt = a.get("quote") or a.get("comment") or ""
        source = "annotation_quote" if a.get("quote") else "annotation_comment"
        summary = a.get("comment") or truncate(excerpt, 200)
        tags, entities = extract_tags_entities(a, vocab)
        note = {
            "note_id": nid, "type": typ, "summary": summary, "claims": [],
            "excerpt": excerpt, "excerpt_source": source, "excerpt_sha256": sha_text(excerpt) if excerpt else None,
            "annotation_ids": [a["annotation_id"]], "basis_annotation_ids": [a["annotation_id"]],
            "question_ids": [], "tags": tags, "entities": entities, "notes": "",
            "confidence": (a.get("extraction") or {}).get("confidence") or "medium",
            "doc_id": a.get("doc_id"), "path": a.get("path"), "title": a.get("title"), "work_id": a.get("work_id"),
            "canonical_doc_id": a.get("canonical_doc_id"), "version": a.get("version"), "role": a.get("role"),
            "independent": a.get("independent"), "color": a.get("color"), "color_meaning": a.get("color_meaning"),
            "anchor": dict(a.get("anchor") or {}),
            "source_annotations": [{"annotation_id": a["annotation_id"], "doc_id": a.get("doc_id"), "page": a.get("page"),
                                    "quote": a.get("quote"), "comment": a.get("comment"), "anchor": a.get("anchor"),
                                    "independent": a.get("independent")}],
            "provenance": {"generated_by": "heuristic", "plan_note_id": None},
            "created_at": utcnow(),
        }
        used_ann.add(a["annotation_id"])
        return note

    for it in plan_items:
        notes.append(build_from_plan(it))
    for a in annotations:
        if a["annotation_id"] in used_ann:
            continue
        if a.get("doc_id") == "UNRESOLVED" or a.get("unresolved_target"):
            # unresolved sidecar annotation: kept in annotations.json/issues, but it cannot support a note
            continue
        notes.append(build_from_annotation(a))

    # unique ids
    seen = set()
    for i, n in enumerate(notes, start=1):
        if n["note_id"] in seen or not n["note_id"]:
            n["note_id"] = "N%03d" % (max([seq, i]) + 1 + i)
        seen.add(n["note_id"])

    mapping = {}
    for n in notes:
        for aid in n["annotation_ids"]:
            mapping.setdefault(aid, []).append(n["note_id"])
    by_type = {}
    for n in notes:
        by_type[n["type"]] = by_type.get(n["type"], 0) + 1
    uncovered = [a["annotation_id"] for a in annotations if a["annotation_id"] not in used_ann]
    stats = {
        "annotations": len(annotations), "notes": len(notes), "by_type": by_type,
        "from_plan": sum(1 for n in notes if n["provenance"]["generated_by"] == "note_plan"),
        "heuristic": sum(1 for n in notes if n["provenance"]["generated_by"] == "heuristic"),
        "annotations_covered": len([a for a in annotations if a["annotation_id"] in used_ann]),
        "annotations_without_note": len(uncovered),
        "annotations_in_multiple_notes": sum(1 for k, v in mapping.items() if len(v) > 1),
        "plan_errors": len(plan_errors),
        "claims": sum(len(n["claims"]) for n in notes),
        "with_anchor": sum(1 for n in notes if (n.get("anchor") or {}).get("block_id")),
    }
    out = {"case_id": ann.get("case_id"), "generated_at": utcnow(), "note_plan_used": plan_present,
           "allowed_types": ALLOWED_TYPES, "stats": stats, "plan_errors": plan_errors,
           "annotation_to_notes": mapping, "notes": notes}
    write_json(work / "notes.json", out)
    write_json(work / "note_annotation_map.json", mapping)
    for n in notes:
        append_op(work, "notes", "note", n["note_id"], "ok",
                  "type=%s annotations=%s from=%s anchor=%s" % (n["type"], ",".join(n["annotation_ids"]),
                                                             n["provenance"]["generated_by"],
                                                             (n.get("anchor") or {}).get("block_id")))
    if plan_errors:
        for e in plan_errors:
            append_op(work, "notes", "plan_error", str(e.get("note")), "error", json.dumps(e, ensure_ascii=False))
    print("NOTES:", len(notes), "| by_type:", by_type, "| from_plan:", stats["from_plan"], "| heuristic:", stats["heuristic"])
    print("ANNOTATIONS COVERED:", stats["annotations_covered"], "/", len(annotations), "| UNCOVERED:", uncovered[:10])
    print("PLAN:", "used" if plan_present else "absent", "| errors:", plan_errors[:5])
    print("WROTE:", work / "notes.json", "|", work / "note_annotation_map.json")
    return 0


if __name__ == "__main__":
    sys.exit(main())
