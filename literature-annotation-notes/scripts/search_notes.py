#!/usr/bin/env python3
"""Search structured notes (and their source annotations) for retrieval questions, with hard filters.

Reads  <work>/notes.json, annotations.json, associations.json, library/documents.json, versions.json,
       questions.json, case_notes.json, optional <work>/query_plan.json
Writes <work>/search_results.json, appends <work>/operations.jsonl

Query plan: {"questions":[{"id":"Q1","question":"...",
   "concepts":[{"name":"buffer recipe","variants":["buffer recipe","Tris","缓冲液配方"]}],
   "filters":{"project":"PRJ-A","note_type":"method","tag":"buffer","color":"yellow","year":2023},
   "required_aspects":["..."], "must_include_all":["Tris"], "candidate_notes":["N003"]}]}

Filters are hard constraints (missing field = field_missing; never assumed, never silently relaxed).
Hits are note-level with annotation/page/quote anchors; copies/old versions are marked independent=false;
a filtered-out relaxation preview is emitted with used_as_answer=false and must never be cited.
"""
from __future__ import annotations

import argparse
import fnmatch
import json
import math
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from skilllib import (append_op, find_quote_span, first_sentence, norm_key, norm_text, read_json, tokens,
                      truncate, term_tokens, utcnow, write_json)  # noqa: E402

FILTER_ALIASES = {
    "project_id": "project", "program": "project", "study": "project",
    "type": "note_type", "kind": "note_type", "note_kind": "note_type", "note": "note_type",
    "annotation_type": "annotation_type", "annot_type": "annotation_type", "annotation_kind": "annotation_type",
    "color": "color", "colour": "color", "highlight_color": "color",
    "tag": "tags", "tags": "tags", "keyword": "tags", "label": "tags",
    "entity": "entities", "entities": "entities", "term": "entities",
    "author": "authors", "authors": "authors", "creator": "authors",
    "file_type": "file_type", "ext": "file_type", "format": "file_type",
    "doc_type": "doc_type", "document_type": "doc_type", "category": "doc_type",
    "version": "version", "edition": "version", "revision": "version",
    "access": "permission", "visibility": "permission",
    "year": "year", "date": "year", "publication_year": "year",
    "work_id": "work_id", "work": "work_id", "doc_id": "doc_id", "document": "doc_id",
    "path": "path", "file": "path", "filename": "path",
    "question": "question_ids", "question_id": "question_ids", "qid": "question_ids",
    "confidence": "confidence", "min_confidence": "min_confidence",
    "page": "page", "status": "status", "language": "language", "title": "title",
}


def norm_filter_key(k):
    k = str(k).strip().lower().replace("-", "_").replace(" ", "_")
    return FILTER_ALIASES.get(k, k)


def norm_value(v):
    if isinstance(v, bool):
        return "true" if v else "false"
    if isinstance(v, (int, float)):
        return str(v)
    return norm_text(str(v)).lower()


def norm_version(v):
    s = str(v).strip().lower()
    m = re.match(r"^v?\.?\s*(\d+(?:\.\d+)?)$", s)
    return m.group(1) if m else norm_value(v)


def doc_view(doc, membership):
    m = (doc or {}).get("metadata") or {}
    v = dict(m)
    v.update({
        "doc_id": doc.get("doc_id"), "path": doc.get("path"), "title": doc.get("title") or m.get("title"),
        "file_type": (doc.get("ext") or Path(doc.get("path", "")).suffix).lstrip(".").lower(),
        "doc_type": m.get("doc_type") or doc.get("type"),
        "year": m.get("year"), "project": m.get("project"), "batch": m.get("batch"),
        "authors": m.get("authors") if isinstance(m.get("authors"), list) else ([str(m.get("authors"))] if m.get("authors") else []),
        "permission": m.get("permission") or "",
        "status": doc.get("status"), "readable": bool(doc.get("readable")),
        "version": (membership or {}).get("version") or m.get("version"),
        "work_id": (membership or {}).get("work_id"), "canonical_doc_id": (membership or {}).get("canonical_doc_id"),
        "role": (membership or {}).get("role"), "independent": bool((membership or {}).get("independent")),
        "sha256": doc.get("sha256"), "doc_tags": m.get("tags") if isinstance(m.get("tags"), list) else (
            [x.strip() for x in str(m.get("tags") or "").split(",") if x.strip()] if m.get("tags") else []),
        "_membership": membership or {},
    })
    return v


def note_view(note, annotations, docv, case_notes):
    anns = [annotations[i] for i in note.get("annotation_ids", []) if i in annotations]
    legend = case_notes.get("color_legend") or {}
    colors = sorted({a.get("color") for a in anns if a.get("color")})
    atypes = sorted({a.get("type") for a in anns if a.get("type")})
    meanings = [a.get("color_meaning") or legend.get(a.get("color")) or "" for a in anns]
    v = dict(docv)
    v.update({
        "note_id": note["note_id"], "note_type": note.get("type"), "type": note.get("type"),
        "tags": [str(t) for t in (note.get("tags") or [])] + [str(t) for t in (docv.get("doc_tags") or [])],
        "entities": [str(e) for e in (note.get("entities") or [])],
        "colors": colors, "color_meanings": [m for m in meanings if m],
        "annotation_types": atypes,
        "question_ids": [str(q) for q in (note.get("question_ids") or [])],
        "confidence": note.get("confidence") or "medium",
        "page": next((a.get("page") for a in anns if a.get("page") is not None), None),
        "text": " ".join([note.get("summary") or "", " ".join(c.get("text") or "" for c in note.get("claims") or []),
                          note.get("excerpt") or "", " ".join((a.get("comment") or "") + " " + (a.get("quote") or "") for a in anns),
                          note.get("title") or (docv.get("title") or ""), " ".join(note.get("tags") or []),
                          " ".join(note.get("entities") or [])]),
    })
    return v


def value_matches(v, key, required, legend):
    reqs = required if isinstance(required, list) else [required]
    reqs = [r for r in reqs if r not in (None, "", [], {})]
    if not reqs:
        return True, "", None
    actual = v.get(key)
    if key == "tags":
        tags = [norm_value(t) for t in (v.get("tags") or []) if str(t).strip()]
        if not tags:
            return False, "field_missing", None
        return all(any(fnmatch.fnmatch(t, norm_value(r)) or norm_value(r) in t for t in tags) for r in reqs), "", actual
    if key == "entities":
        ents = [norm_value(e) for e in (v.get("entities") or []) if str(e).strip()]
        if not ents:
            return False, "field_missing", None
        return all(any(fnmatch.fnmatch(e, norm_value(r)) or norm_value(r) in e for e in ents) for r in reqs), "", actual
    if key == "color":
        colors = [norm_value(c) for c in (v.get("colors") or [])]
        meanings = [norm_value(m) for m in (v.get("color_meanings") or [])]
        if not colors and not meanings:
            return False, "field_missing", None
        for r in reqs:
            rv = norm_value(r)
            if any(rv == c or fnmatch.fnmatch(c, rv) for c in colors):
                return True, "", actual
            if any(rv in m for m in meanings):
                return True, "", actual
        return False, "value_mismatch", actual
    if key == "annotation_type":
        types = [norm_value(t) for t in (v.get("annotation_types") or [])]
        if not types:
            return False, "field_missing", None
        return any(any(fnmatch.fnmatch(t, norm_value(r)) or norm_value(r) == t for t in types) for r in reqs), "", actual
    if key == "authors":
        auths = [norm_value(a) for a in (v.get("authors") or [])]
        if not auths:
            return False, "field_missing", None
        return any(any(norm_value(r) in a for a in auths) for r in reqs), "", actual
    if key == "year":
        if actual in (None, ""):
            return False, "field_missing", None
        try:
            ay = int(str(actual)[:4])
        except Exception:
            return False, "value_mismatch", actual
        for r in reqs:
            if isinstance(r, str) and re.match(r"^(19|20)\d{2}$", r.strip()):
                if ay == int(r.strip()):
                    return True, "", actual
            else:
                try:
                    if ay == int(r):
                        return True, "", actual
                except Exception:
                    pass
            rs = str(r)
            if "-" in rs or ".." in rs:
                try:
                    a, b = re.split(r"\.\.|-", rs)[:2]
                    if int(a) <= ay <= int(b):
                        return True, "", actual
                except Exception:
                    pass
        return False, "value_mismatch", actual
    if key == "version":
        return version_matches(v, reqs)
    if key == "permission":
        return permission_matches(v, reqs)
    if key == "min_confidence":
        order = {"low": 1, "medium": 2, "high": 3}
        return order.get(norm_value(v.get("confidence")), 0) >= order.get(norm_value(reqs[0]), 2), "", v.get("confidence")
    if key == "path":
        p = str(v.get("path") or "").lower()
        return any(fnmatch.fnmatch(p, norm_value(r).lower()) or norm_value(r).lower() in p for r in reqs), "", actual
    if key == "page":
        if actual is None:
            return False, "field_missing", None
        return any(str(actual) == str(r) for r in reqs), "", actual
    if actual in (None, "", [], {}):
        return False, "field_missing", None
    if isinstance(actual, list):
        acts = [norm_value(x) for x in actual]
        return any(any(fnmatch.fnmatch(a, norm_value(r)) or norm_value(r) == a for a in acts) for r in reqs), "", actual
    act = norm_value(actual)
    for r in reqs:
        rv = norm_value(r)
        if "*" in rv or "?" in rv:
            if fnmatch.fnmatch(act, rv):
                return True, "", actual
        elif rv == act:
            return True, "", actual
    return False, "value_mismatch", actual


def version_matches(v, reqs):
    version = v.get("version")
    is_canonical = v.get("doc_id") == v.get("canonical_doc_id")
    role = (v.get("_membership") or {}).get("role")
    for r in reqs:
        rv = norm_value(r)
        if rv in ("latest", "current", "newest", "最新", "最新版"):
            if is_canonical:
                return True, "", version
            continue
        if rv in ("old", "previous", "older", "旧版", "旧版本"):
            if not is_canonical and role in ("version", "alias", "duplicate"):
                return True, "", version
            continue
        if rv in ("any", "all", "*"):
            return True, "", version
        if version in (None, ""):
            return False, "field_missing", None
        if norm_version(version) == norm_version(r):
            return True, "", version
        if fnmatch.fnmatch(norm_value(version), rv):
            return True, "", version
    return False, "value_mismatch", version


def permission_matches(v, reqs):
    actual = v.get("permission")
    readable = v.get("readable")
    out = []
    for r in reqs:
        rv = norm_value(r)
        if rv in ("readable", "accessible", "可读", "可访问", "public", "open"):
            if not readable:
                return False, "permission_denied", actual
            if norm_value(actual) in ("restricted", "private", "denied", "no_access", "confidential", "受限", "私有"):
                return False, "permission_denied", actual
            out.append(True)
        elif rv in ("restricted", "private", "confidential", "limited", "受限", "私有", "内部"):
            if norm_value(actual) in ("restricted", "private", "confidential", "limited", "受限", "私有", "内部"):
                out.append(True)
            elif actual in (None, ""):
                return False, "field_missing", None
            else:
                return False, "value_mismatch", actual
        elif rv in ("any", "all", "*"):
            out.append(True)
        else:
            if actual in (None, ""):
                return False, "field_missing", None
            out.append(norm_value(actual) == rv)
    return any(out), "", actual


def apply_filters(cands, filters, legend):
    filters = {norm_filter_key(k): v for k, v in (filters or {}).items() if v not in (None, "", [], {})}
    passed, excluded, by_reason = [], [], {}
    for c in cands:
        v = c["view"]
        fails = []
        for key, req in filters.items():
            ok, reason, actual = value_matches(v, key, req, legend)
            if not ok:
                fails.append({"filter": key, "required": req, "doc_value": actual, "reason": reason})
        if fails:
            excluded.append({"note_id": c["note"]["note_id"], "doc_id": c["note"].get("doc_id"), "fails": fails})
            for f in fails:
                k = f["filter"] + ":" + f["reason"]
                by_reason[k] = by_reason.get(k, 0) + 1
        else:
            passed.append(c)
    return passed, {"filters": filters, "total_candidates": len(cands), "passed": len(passed),
                    "excluded_count": len(excluded), "excluded": excluded, "excluded_by_reason": by_reason}


# --------------------------------------------------------------------------- #

def load_plan(work, questions):
    plan = read_json(Path(work) / "query_plan.json", None)
    plan_qs = []
    if isinstance(plan, list):
        plan_qs = plan
    elif isinstance(plan, dict):
        for k in ("questions", "queries", "tasks", "plan"):
            if isinstance(plan.get(k), list):
                plan_qs = plan.get(k)
                break
    by_id = {q["id"]: q for q in plan_qs if isinstance(q, dict) and q.get("id")}
    merged, seen = [], set()
    for q in questions:
        qq = dict(q)
        if q["id"] in by_id:
            qq = merge_question(qq, by_id[q["id"]])
        merged.append(qq)
        seen.add(qq["id"])
    seq = 0
    for pq in plan_qs:
        if not isinstance(pq, dict):
            continue
        seq += 1
        qid = str(pq.get("id") or pq.get("qid") or "P%d" % seq)
        if qid in seen:
            continue
        ptext = str(pq.get("question") or pq.get("text") or pq.get("query") or "").strip()
        match = next((i for i, q in enumerate(merged) if ptext and norm_key(q.get("question") or "") == norm_key(ptext)), None)
        if match is not None:
            merged[match] = merge_question(merged[match], pq)
            continue
        merged.append(merge_question({"id": qid, "question": "", "filters": {}, "required_aspects": []}, pq))
        seen.add(qid)
    used = set()
    for q in merged:
        base = q["id"]
        k = 1
        while q["id"] in used:
            q["id"] = "%s-%d" % (base, k)
            k += 1
        used.add(q["id"])
    return merged, plan is not None


def merge_question(base, pq):
    q = dict(base)
    for k in ("question", "text", "query"):
        if isinstance(pq.get(k), str) and pq.get(k).strip():
            q["question"] = pq[k].strip()
            break
    if isinstance(pq.get("filters"), dict):
        f = dict(q.get("filters") or {})
        f.update(pq["filters"])
        q["filters"] = f
    if isinstance(pq.get("required_aspects"), list):
        q["required_aspects"] = [str(x) for x in pq["required_aspects"]]
    for k in ("concepts", "must_include_all", "must_include_any", "candidate_notes", "candidate_annotations", "notes"):
        if k in pq:
            q[k] = pq[k]
    if "keywords" in pq and "concepts" not in pq and isinstance(pq["keywords"], (list, str)):
        q["concepts"] = pq["keywords"]
    return q


def build_concepts(q):
    raw = q.get("concepts")
    concepts = []
    if isinstance(raw, dict):
        raw = [{"name": k, "variants": v if isinstance(v, list) else [v]} for k, v in raw.items()]
    elif isinstance(raw, str):
        raw = [{"name": raw, "variants": [raw]}]
    if isinstance(raw, list):
        for it in raw:
            if isinstance(it, str):
                concepts.append({"name": it.strip(), "variants": [it.strip()]})
            elif isinstance(it, dict):
                name = str(it.get("name") or it.get("concept") or it.get("term") or "").strip()
                variants = it.get("variants") or it.get("synonyms") or it.get("terms") or it.get("aliases") or []
                if isinstance(variants, str):
                    variants = [variants]
                variants = [str(x).strip() for x in variants if str(x).strip()]
                if name and name not in variants:
                    variants.insert(0, name)
                if name or variants:
                    concepts.append({"name": name or variants[0], "variants": variants or [name]})
    if not concepts:
        toks = []
        for t in tokens(q.get("question") or ""):
            if t.startswith("phrase:"):
                continue
            if t not in toks:
                toks.append(t)
        toks = sorted(toks, key=lambda x: (-len(x), x))[:10]
        concepts = [{"name": t, "variants": [t]} for t in toks]
    out = []
    for c in concepts:
        phrases, toks = [], set()
        for v in c["variants"]:
            nv = norm_key(v)
            if nv and len(nv) >= 2:
                phrases.append(nv)
            for t in term_tokens(v):
                if t.startswith("phrase:"):
                    p = t[len("phrase:"):]
                    if p and p not in phrases:
                        phrases.append(p)
                else:
                    toks.add(t)
        out.append({"name": c["name"], "variants": c["variants"], "phrases": phrases, "tokens": sorted(toks)})
    return out


def concept_match(con, ntext, naux, block_toks):
    hits, strong = [], False
    for v in con["variants"]:
        nv = norm_key(v)
        if nv and (nv in ntext or nv in naux):
            hits.append(v)
            if nv in ntext:
                strong = True
            continue
        tt = [t for t in term_tokens(v) if not t.startswith("phrase:")]
        if tt and any(t in block_toks for t in tt):
            hits.append(v)
    return bool(hits), strong, hits[:4]


def build_index(cands):
    index, df, lens = [], {}, []
    for c in cands:
        v = c["view"]
        text = v.get("text") or ""
        toks = tokens(text)
        tf = {}
        for t in toks:
            tf[t] = tf.get(t, 0) + 1
        for t in set(tf):
            df[t] = df.get(t, 0) + 1
        lens.append(max(1, len(toks)))
        aux = norm_key(" ".join((c["note"].get("tags") or []) + (c["note"].get("entities") or []) + [(c["note"].get("title") or "")]))
        index.append({"cand": c, "note": c["note"], "view": v, "ntext": norm_key(text), "naux": aux,
                      "toks": set(tf), "tf": tf, "len": max(1, len(toks))})
    avgdl = (sum(lens) / len(lens)) if lens else 1.0
    return index, df, avgdl, len(index)


def search_cands(q, index, df, avgdl, N, top_k=8, max_per_doc=3):
    concepts = build_concepts(q)
    must_all = [norm_key(x) for x in (q.get("must_include_all") or []) if str(x).strip()]
    must_any = [norm_key(x) for x in (q.get("must_include_any") or []) if str(x).strip()]
    cand_notes = set(q.get("candidate_notes") or [])
    cand_anns = set(q.get("candidate_annotations") or [])
    k1, b = 1.5, 0.75
    scored = []
    for item in index:
        note = item["note"]
        v = item["view"]
        ntext, naux = item["ntext"], item["naux"]
        if must_all and not all(x in ntext or x in naux for x in must_all):
            continue
        if must_any and not any(x in ntext or x in naux for x in must_any):
            continue
        q_tokens = set()
        for c in concepts:
            q_tokens.update(c["tokens"])
        bm25 = 0.0
        for t in q_tokens:
            tf = item["tf"].get(t, 0)
            if not tf:
                continue
            idf = math.log(1 + (N - df.get(t, 0) + 0.5) / (df.get(t, 0) + 0.5))
            bm25 += idf * (tf * (k1 + 1)) / (tf + k1 * (1 - b + b * item["len"] / max(1.0, avgdl)))
        matched, strong, variants = [], [], []
        for c in concepts:
            m, s, hv = concept_match(c, ntext, naux, item["toks"])
            if m:
                matched.append(c["name"])
            if s:
                strong.append(c["name"])
            variants.extend(hv)
        coverage = (len(matched) / len(concepts)) if concepts else 0.0
        phrase_bonus = 0.0
        for c in concepts:
            for ph in c["phrases"]:
                if ph and ph in ntext:
                    phrase_bonus += 1.0
                    break
            if c["name"] in matched and any(ph and ph in naux for ph in c["phrases"]):
                phrase_bonus += 0.4
        cand = note["note_id"] in cand_notes or any(a in cand_anns for a in note.get("annotation_ids") or [])
        score = bm25 + 3.0 * coverage + 1.2 * phrase_bonus + (2.0 if cand else 0.0)
        if not cand and not (coverage >= 0.34 or phrase_bonus > 0 or bm25 >= 2.0):
            continue
        scored.append({"item": item, "bm25": round(bm25, 3), "coverage": round(coverage, 3),
                       "phrase_bonus": round(phrase_bonus, 3), "candidate": cand, "matched_concepts": matched,
                       "matched_variants": sorted(set(variants))[:6], "score": round(score, 3)})
    scored.sort(key=lambda s: (-s["score"], -s["item"]["view"].get("independent", False), s["item"]["note"]["note_id"]))
    picked, seen_doc = [], {}
    for s in scored:
        d = s["item"]["view"].get("doc_id")
        if seen_doc.get(d, 0) >= max_per_doc:
            continue
        picked.append(s)
        seen_doc[d] = seen_doc.get(d, 0) + 1
        if len(picked) >= top_k:
            break
    return picked, concepts, {"must_include_all": must_all, "must_include_any": must_any,
                              "candidate_notes": len(cand_notes), "candidate_annotations": len(cand_anns)}


def make_hit(idx, s, q, concepts, annotations, legend):
    note = s["item"]["note"]
    v = s["item"]["view"]
    anns = [annotations[i] for i in note.get("annotation_ids") or [] if i in annotations]
    qtext = norm_key(q.get("question") or "")
    q_toks = set(tokens(q.get("question") or ""))
    for c in concepts:
        for var in c.get("variants") or []:
            q_toks.update(tokens(var))
    # quote: prefer the annotation quote with most query overlap; else excerpt
    best_quote, best_score, best_ann = "", -1, None
    for a in anns:
        q_ = a.get("quote") or ""
        if not q_:
            continue
        sc = len(set(tokens(q_)) & q_toks) + (2 if norm_key(q_) and norm_key(q_) in qtext else 0)
        if sc > best_score:
            best_quote, best_score, best_ann = q_, sc, a
    if not best_quote:
        best_quote = note.get("excerpt") or ""
        best_ann = anns[0] if anns else None
    anchors = []
    for a in anns:
        an = a.get("anchor") or {}
        anchors.append({"annotation_id": a["annotation_id"], "page": a.get("page"), "block_id": an.get("block_id"),
                        "section": an.get("section"), "char_start": an.get("char_start"), "char_end": an.get("char_end"),
                        "match": an.get("match"), "rect": a.get("rect"), "type": a.get("type"), "color": a.get("color"),
                        "color_meaning": a.get("color_meaning"), "quote": a.get("quote"), "comment": a.get("comment"),
                        "ocr_derived": (a.get("extraction") or {}).get("ocr_derived")})
    also_in = []
    for a in anns:
        also_in.extend(a.get("also_in") or [])
    hit = {
        "hit_id": "%s-H%d" % (q["id"], idx), "rank": idx,
        "note_id": note["note_id"], "note_type": note.get("type"), "summary": note.get("summary"),
        "claims": note.get("claims") or [], "excerpt": note.get("excerpt"), "excerpt_source": note.get("excerpt_source"),
        "annotation_ids": note.get("annotation_ids") or [], "annotations": anchors,
        "tags": note.get("tags") or [], "entities": note.get("entities") or [],
        "doc_id": note.get("doc_id"), "path": note.get("path"), "title": note.get("title"),
        "sha256": v.get("sha256"), "work_id": note.get("work_id"), "canonical_doc_id": note.get("canonical_doc_id"),
        "version": note.get("version"), "role": note.get("role"), "independent": bool(note.get("independent")),
        "evidence_group": note.get("work_id") or note.get("doc_id"),
        "page": (best_ann or {}).get("page") if best_ann else None,
        "sections": sorted({a.get("section") for a in anchors if a.get("section")}),
        "block_ids": sorted({a.get("block_id") for a in anchors if a.get("block_id")}),
        "quote": best_quote, "comment": (best_ann or {}).get("comment") or (anns[0].get("comment") if anns else ""),
        "color": (best_ann or {}).get("color") if best_ann else None,
        "color_meaning": (best_ann or {}).get("color_meaning") if best_ann else None,
        "confidence": note.get("confidence"), "ocr_derived": any(((a.get("extraction") or {}).get("ocr_derived")) for a in anns),
        "also_in": also_in,
        "score": s["score"], "score_breakdown": {"bm25": s["bm25"], "coverage": s["coverage"],
                                                 "phrase_bonus": s["phrase_bonus"], "candidate": s["candidate"]},
        "concept_matches": s["matched_concepts"], "matched_variants": s["matched_variants"],
    }
    return hit


def aspect_coverage(q, hits):
    aspects = q.get("required_aspects") or []
    if not aspects:
        return [], []
    all_text = norm_key(" ".join(" ".join([h.get("quote") or "", h.get("comment") or "", h.get("summary") or "",
                                           " ".join(h.get("sections") or []), h.get("title") or "",
                                           h.get("color_meaning") or "", " ".join(h.get("tags") or []),
                                           " ".join(h.get("entities") or [])]) for h in hits))
    hit_toks = set(tokens(all_text))
    covered, missing = [], []
    for a in aspects:
        atoks = [t for t in tokens(str(a)) if not t.startswith("phrase:")]
        if not atoks:
            missing.append({"aspect": str(a), "reason": "no_terms"})
            continue
        uniq = set(atoks)
        present = [t for t in uniq if t in hit_toks or t in all_text]
        ratio = len(present) / max(1, len(uniq))
        rec = {"aspect": str(a), "covered_ratio": round(ratio, 2), "matched_terms": present[:8],
               "evidence_hits": [h["hit_id"] for h in hits if any(t in norm_key((h.get("quote") or "") + " " + (h.get("summary") or "")) for t in present[:8])][:5]}
        if ratio >= 0.5 or (len(uniq) == 1 and present):
            covered.append(rec)
        else:
            missing.append(rec)
    return covered, missing


def run_question(q, cands, index, df, avgdl, N, annotations, legend, docs_summary, top_k, allow_relaxed=True):
    passed, audit = apply_filters(cands, q.get("filters") or {}, legend)
    passed_ids = {c["note"]["note_id"] for c in passed}
    passed_docs = {c["note"].get("doc_id") for c in passed}
    sub_index = [it for it in index if it["note"]["note_id"] in passed_ids]
    picked, concepts, qmeta = search_cands(q, sub_index, df, avgdl, max(1, len(sub_index)), top_k=top_k)
    hits = [make_hit(i, s, q, concepts, annotations, legend) for i, s in enumerate(picked, start=1)]
    covered, missing = aspect_coverage(q, hits)
    # recall gaps: notes among passed candidates have no annotations? documents passing doc-level filters with no annotations
    notes_with_ann = {c["note"]["note_id"] for c in passed if c["note"].get("annotation_ids")}
    gap_docs = []
    for d in docs_summary:
        if d.get("annotations", 0) == 0 and (not passed_docs or d.get("doc_id") in passed_docs or True):
            gap_docs.append({"doc_id": d.get("doc_id"), "path": d.get("path"), "status": d.get("status"),
                             "reason": "no_annotations_extracted" if d.get("status") in ("indexed", "empty_text") else d.get("status")})
    indep_works = sorted({h["work_id"] for h in hits if h["independent"] and h["work_id"]})
    res = {
        "id": q["id"], "question": q.get("question") or "",
        "filters": audit["filters"], "filter_audit": audit,
        "query": {"concepts": [{"name": c["name"], "variants": c["variants"]} for c in concepts],
                  "must_include_all": qmeta["must_include_all"], "must_include_any": qmeta["must_include_any"],
                  "candidate_notes": qmeta["candidate_notes"], "candidate_annotations": qmeta["candidate_annotations"],
                  "searched_notes": sorted(passed_ids)},
        "hits": hits,
        "coverage": {"concepts_total": len(concepts),
                     "concepts_matched_in_hits": sorted({m for h in hits for m in h["concept_matches"]}),
                     "required_aspects": covered, "missing_aspects": missing},
        "independent_evidence": {"distinct_works": indep_works, "count": len(indep_works),
                                 "documents": sorted({h["doc_id"] for h in hits if h["independent"]})},
        "recall": {"notes_passed_filters": len(passed), "notes_with_annotations": len(notes_with_ann),
                   "documents_without_annotations": gap_docs,
                   "low_confidence_hits": sum(1 for h in hits if h.get("confidence") == "low"),
                   "ocr_derived_hits": sum(1 for h in hits if h.get("ocr_derived"))},
    }
    if hits:
        res["status"] = "answered" if not missing else "partial"
        res["reason"] = "hits_found" if not missing else "partial_aspect_coverage"
    else:
        if audit["passed"] == 0:
            res["status"] = "not_found"
            res["reason"] = "filters_excluded_all_notes"
            res["filter_blockers"] = audit["excluded_by_reason"]
        elif not sub_index:
            res["status"] = "needs_review"
            res["reason"] = "no_searchable_notes_after_filter"
        else:
            res["status"] = "not_found" if not gap_docs else "needs_review"
            res["reason"] = "no_note_matched_query" if not gap_docs else "no_match_but_documents_without_annotations"
    if allow_relaxed and audit["filters"] and (not hits or res["status"] != "answered"):
        q2 = dict(q)
        q2["filters"] = {}
        p2, _ = apply_filters(cands, {}, legend)
        sub2 = [it for it in index if it["note"]["note_id"] in {c["note"]["note_id"] for c in p2}]
        pk2, concepts2, _ = search_cands(q2, sub2, df, avgdl, max(1, len(sub2)), top_k=3)
        prev = []
        for s in pk2:
            nid = s["item"]["note"]["note_id"]
            violated = [f for ex in audit["excluded"] if ex["note_id"] == nid for f in ex["fails"]]
            prev.append({"note_id": nid, "doc_id": s["item"]["note"].get("doc_id"), "summary": s["item"]["note"].get("summary"),
                         "excerpt": s["item"]["note"].get("excerpt"), "violated_filters": violated})
        if prev:
            res["relaxation_preview"] = {"used_as_answer": False,
                                          "warning": "Filters ignored for diagnosis only; these notes do NOT satisfy the hard filters and must not be cited as answers.",
                                          "candidates": prev}
    return res


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--work", default="/app/work")
    ap.add_argument("--top-k", type=int, default=8)
    args = ap.parse_args()
    work = Path(args.work)
    notes_obj = read_json(work / "notes.json", {}) or {}
    notes = notes_obj.get("notes") or []
    ann_obj = read_json(work / "annotations.json", {}) or {}
    annotations = {a["annotation_id"]: a for a in ann_obj.get("annotations") or []}
    docs = (read_json(work / "library" / "documents.json", {}) or {}).get("documents") or []
    versions = read_json(work / "library" / "versions.json", {}) or {}
    membership = versions.get("doc_membership") or {}
    case_notes = read_json(work / "case_notes.json", {}) or {}
    legend = case_notes.get("color_legend") or {}
    qobj = read_json(work / "questions.json", {}) or {}
    manifest = read_json(work / "input_manifest.json", {}) or {}
    docviews = {}
    for d in docs:
        docviews[d["doc_id"]] = doc_view(d, membership.get(d["doc_id"]) or {})
    cands = []
    for n in notes:
        dv = docviews.get(n.get("doc_id")) or doc_view({"doc_id": n.get("doc_id"), "path": n.get("path"),
                                                         "title": n.get("title"), "status": "unknown"}, {})
        cands.append({"note": n, "view": note_view(n, annotations, dv, case_notes)})
    questions, plan_used = load_plan(work, qobj.get("questions") or [])
    if not questions:
        print("ERROR: no questions found in questions.json/query_plan.json — write <work>/query_plan.json with questions[]")
        return 2
    index, df, avgdl, N = build_index(cands)
    docs_summary = ann_obj.get("documents") or []
    results = []
    for q in questions:
        r = run_question(q, cands, index, df, avgdl, N, annotations, legend, docs_summary, args.top_k)
        results.append(r)
        append_op(work, "search", "question", q["id"], r["status"],
                  "filters=%s passed=%d hits=%d distinct_works=%d" % (json.dumps(r["filters"], ensure_ascii=False),
                                                                     r["filter_audit"]["passed"], len(r["hits"]),
                                                                     r["independent_evidence"]["count"]))
    out = {"generated_at": utcnow(), "case_id": manifest.get("case_id"), "query_plan_used": plan_used,
           "corpus": {"documents": len(docs), "annotations": len(annotations), "notes": len(notes),
                      "notes_indexed": N, "documents_with_annotations": sum(1 for d in docs_summary if d.get("annotations"))},
           "questions": results}
    write_json(work / "search_results.json", out)
    print("QUESTIONS:", len(results), "| plan_used:", plan_used)
    for r in results:
        print("  %s [%s/%s] hits=%d passed=%d/%d distinct_works=%d%s" % (
            r["id"], r["status"], r["reason"], len(r["hits"]), r["filter_audit"]["passed"],
            r["filter_audit"]["total_candidates"], r["independent_evidence"]["count"],
            (" RELAXED_PREVIEW=" + str(len(r["relaxation_preview"]["candidates"]))) if r.get("relaxation_preview") else ""))
        for h in r["hits"]:
            print("     #%d %.2f %s %s note=%s p=%s sec=%s indep=%s: %s" % (
                h["rank"], h["score"], h["hit_id"], h["path"], h["note_id"], h["page"], ",".join(h["sections"])[:40],
                h["independent"], (h["quote"] or h["summary"] or "")[:100].replace("\n", " ")))
        if r.get("filter_blockers"):
            print("     FILTER_BLOCKERS:", r["filter_blockers"])
    print("WROTE:", work / "search_results.json")
    return 0


if __name__ == "__main__":
    sys.exit(main())
