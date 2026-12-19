#!/usr/bin/env python3
"""Evidence / answer gate for the literature-annotation-notes skill.

Checks:
  E1 questions/results integrity
  E2 annotation integrity: real doc + sha, anchor block/page/section, quote verbatim, unresolved exports flagged
  E3 note integrity: allowed type, annotation_ids + basis valid, excerpt verbatim in an annotation/block,
     claim/summary numbers supported by cited annotations (or source blocks)
  E4 associations: explainable basis, no single-term/same-project-only auto links, candidates are not links,
     no duplicate pairs, explicit links carry basis
  E5 retrieval hits: note exists, hard filters satisfied, independent/canonical consistency, answer_plan claims
     cite existing hits and numbers are supported, relaxation preview never used as an answer
  E6 status/hits consistency
  E7 independent source count = distinct works
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from skilllib import (contains_quote, find_quote_span, norm_key, norm_text, read_json, read_jsonl, tokens)  # noqa: E402
from search_notes import apply_filters, doc_view, note_view  # noqa: E402

ALLOWED_NOTE_TYPES = {"question", "method", "finding", "reusable", "caveat", "context", "other"}


def numbers_in(text):
    return set(re.findall(r"(?<!\w)\d+(?:\.\d+)?%?", str(text or "")))


def load_answer_plan(work):
    plan = read_json(Path(work) / "answer_plan.json", None)
    if plan is None:
        return {}, False
    items = []
    if isinstance(plan, list):
        items = plan
    elif isinstance(plan, dict):
        for k in ("answers", "questions", "answers_by_question", "results", "answer_plan"):
            if isinstance(plan.get(k), list):
                items = plan[k]
                break
            if isinstance(plan.get(k), dict):
                items = [dict(v, id=kk) if isinstance(v, dict) else {"id": kk, "answer": v} for kk, v in plan[k].items()]
                break
        if not items and all(isinstance(v, dict) for v in plan.values()):
            items = [dict(v, id=kk) for kk, v in plan.items()]
    by_id = {}
    for it in items:
        if isinstance(it, dict):
            qid = str(it.get("id") or it.get("question_id") or it.get("qid") or "")
            if qid:
                by_id[qid] = it
    return by_id, True


def verify(work, verbose=True):
    work = Path(work)
    errors, warnings, checks = [], [], []

    def err(code, msg):
        errors.append({"code": code, "message": msg})

    def warn(code, msg):
        warnings.append({"code": code, "message": msg})

    ann_obj = read_json(work / "annotations.json", {}) or {}
    annotations = {a["annotation_id"]: a for a in ann_obj.get("annotations") or []}
    notes_obj = read_json(work / "notes.json", {}) or {}
    notes = {n["note_id"]: n for n in notes_obj.get("notes") or []}
    assoc = read_json(work / "associations.json", {}) or {}
    docs_obj = read_json(work / "library" / "documents.json", {}) or {}
    docs = {d["doc_id"]: d for d in docs_obj.get("documents") or []}
    blocks = read_jsonl(work / "library" / "blocks.jsonl")
    bmap = {b["block_id"]: b for b in blocks}
    versions = read_json(work / "library" / "versions.json", {}) or {}
    membership = versions.get("doc_membership") or {}
    works = {w["work_id"]: w for w in versions.get("works") or []}
    case_notes = read_json(work / "case_notes.json", {}) or {}
    legend = case_notes.get("color_legend") or {}
    sr = read_json(work / "search_results.json", {}) or {}
    results = {r["id"]: r for r in sr.get("questions") or []}
    qobj = read_json(work / "questions.json", {}) or {}
    case_qs = qobj.get("questions") or []
    manifest = read_json(work / "input_manifest.json", {}) or {}
    plan, plan_present = load_answer_plan(work)

    # E1
    for q in case_qs:
        if q["id"] not in results:
            err("E1_missing_question", "question %s has no search result" % q["id"])
    if not results:
        warn("E1_no_results", "search_results.json has no questions (run search_notes.py)")
    checks.append("E1 questions/results: %d case questions, %d results" % (len(case_qs), len(results)))

    # E2 annotations
    checked_ann = set()
    for aid, a in annotations.items():
        did = a.get("doc_id")
        if did == "UNRESOLVED" or a.get("unresolved_target"):
            continue
        d = docs.get(did)
        if not d:
            err("E2_annotation_unknown_doc", "%s: doc %s not in library" % (aid, did))
            continue
        if a.get("sha256") and d.get("sha256") and a["sha256"] != d.get("sha256"):
            err("E2_annotation_sha_mismatch", "%s: annotation sha != document sha" % aid)
        an = a.get("anchor") or {}
        bid = an.get("block_id")
        quote = a.get("quote") or ""
        if bid:
            b = bmap.get(bid)
            if not b:
                err("E2_annotation_unknown_block", "%s: anchor block %s missing" % (aid, bid))
            else:
                if b.get("doc_id") != did:
                    err("E2_annotation_block_doc_mismatch", "%s: block %s belongs to %s not %s" % (aid, bid, b.get("doc_id"), did))
                if an.get("section") != b.get("section"):
                    err("E2_annotation_section_mismatch", "%s: anchor section != block section" % aid)
                if an.get("page") is not None and b.get("page") is not None and an.get("page") != b.get("page"):
                    err("E2_annotation_page_mismatch", "%s: anchor page %s != block page %s" % (aid, an.get("page"), b.get("page")))
                if quote:
                    if not contains_quote(b.get("text") or "", quote):
                        err("E2_annotation_quote_not_in_block", "%s: quote not verbatim in anchor block %s" % (aid, bid))
                    span = find_quote_span(b.get("text") or "", quote)
                    if span and an.get("char_start") is not None and (an.get("char_start"), an.get("char_end")) != span:
                        # tolerate normalized-equal stored span
                        cs, ce = an.get("char_start"), an.get("char_end")
                        try:
                            if not (norm_text((b.get("text") or "")[cs:ce]) == norm_text(quote)):
                                err("E2_annotation_span", "%s: anchor char span does not delimit the quote" % aid)
                        except Exception:
                            err("E2_annotation_span", "%s: invalid anchor char span" % aid)
        else:
            if quote and not an.get("match") in ("comment_only", "unanchored"):
                warn("E2_annotation_unanchored", "%s: quote without block anchor (match=%s)" % (aid, an.get("match")))
        checked_ann.add(aid)
    checks.append("E2 annotations checked: %d (of %d)" % (len(checked_ann), len(annotations)))

    # E3 notes
    claim_checked = 0
    for nid, n in notes.items():
        aids = n.get("annotation_ids") or []
        if not aids:
            err("E3_note_no_annotation", "%s: note has no annotation_ids" % nid)
        for aid in aids:
            if aid not in annotations:
                err("E3_note_unknown_annotation", "%s: annotation %s not found" % (nid, aid))
            elif annotations[aid].get("doc_id") == "UNRESOLVED":
                warn("E3_note_unresolved_annotation", "%s: annotation %s has unresolved target" % (nid, aid))
        if not n.get("type") or n["type"] not in ALLOWED_NOTE_TYPES:
            err("E3_note_bad_type", "%s: invalid type %r" % (nid, n.get("type")))
        excerpt = n.get("excerpt") or ""
        if not excerpt.strip():
            err("E3_note_no_excerpt", "%s: empty excerpt" % nid)
        else:
            ok = False
            texts = []
            for aid in aids:
                a = annotations.get(aid) or {}
                texts.extend([a.get("quote") or "", a.get("comment") or ""])
                if a.get("anchor", {}).get("block_id") in bmap:
                    texts.append(bmap[a["anchor"]["block_id"]].get("text") or "")
            if any(contains_quote(t, excerpt) or (t and (t == excerpt or excerpt in t)) for t in texts if t):
                ok = True
            if not ok:
                err("E3_note_excerpt_not_verbatim", "%s: excerpt not found in source annotations/blocks" % nid)
        # claims / summary support
        source_texts = []
        for aid in aids:
            a = annotations.get(aid) or {}
            source_texts.append(a.get("quote") or "")
            source_texts.append(a.get("comment") or "")
            if a.get("anchor", {}).get("block_id") in bmap:
                source_texts.append(bmap[a["anchor"]["block_id"]].get("text") or "")
        src_all = " ".join(source_texts)
        src_nums = numbers_in(src_all)
        claims = n.get("claims") or []
        if not claims and n.get("summary"):
            claims = [{"text": n["summary"], "annotation_ids": aids}]
        for ci, c in enumerate(claims, start=1):
            if not isinstance(c, dict):
                err("E3_claim_shape", "%s claim %d: not an object" % (nid, ci))
                continue
            ctext = str(c.get("text") or "").strip()
            cids = c.get("annotation_ids") or []
            if not ctext:
                err("E3_claim_empty", "%s claim %d: empty text" % (nid, ci))
                continue
            claim_checked += 1
            if not cids:
                err("E3_claim_no_basis", "%s claim %d: no annotation_ids" % (nid, ci))
            for cid in cids:
                if cid not in annotations:
                    err("E3_claim_unknown_annotation", "%s claim %d: annotation %s not found" % (nid, ci, cid))
                elif cid not in aids:
                    warn("E3_claim_basis_outside_note", "%s claim %d: basis %s not in note annotation_ids" % (nid, ci, cid))
                elif annotations[cid].get("doc_id") == "UNRESOLVED":
                    err("E3_claim_unresolved_annotation", "%s claim %d: basis %s is unresolved" % (nid, ci, cid))
            nums = numbers_in(ctext)
            missing = [x for x in nums if x not in src_nums]
            if missing:
                err("E3_claim_unsupported_number", "%s claim %d: numbers %s not found in source annotations/block" % (nid, ci, missing))
            if not (set(tokens(ctext)) & set(tokens(src_all))):
                warn("E3_claim_low_overlap", "%s claim %d: no lexical overlap with source (check cross-lingual synthesis)" % (nid, ci))
    checks.append("E3 notes checked: %d; claims checked: %d" % (len(notes), claim_checked))

    # E4 associations
    link_pairs = set()
    strong_types = {"shared_tag", "shared_entity", "same_work", "shared_annotation"}
    for l in assoc.get("links") or []:
        a, b = l.get("from"), l.get("to")
        if a not in notes or b not in notes:
            err("E4_link_unknown_note", "%s: link endpoints %r/%r not in notes" % (l.get("link_id"), a, b))
            continue
        pair = tuple(sorted([a, b]))
        if pair in link_pairs:
            err("E4_duplicate_link", "%s: duplicate pair %s" % (l.get("link_id"), pair))
        link_pairs.add(pair)
        sigs = l.get("signals") or []
        types = [s.get("type") for s in sigs if isinstance(s, dict)]
        if l.get("explicit"):
            if not (l.get("explicit_basis") or []):
                err("E4_explicit_link_no_basis", "%s: explicit link without basis" % l.get("link_id"))
            continue
        strong = [t for t in types if t in strong_types]
        support = [t for t in types if t in ("shared_author", "same_project", "lexical_neighbor")]
        lex = 0.0
        for s in sigs:
            if s.get("type") == "lexical_neighbor":
                try:
                    lex = float((s.get("values") or ["0"])[0])
                except Exception:
                    lex = 0.0
        shared_tags = "shared_tag" in types
        shared_ents = "shared_entity" in types
        same_work = "same_work" in types
        shared_auth = "shared_author" in types
        same_proj = "same_project" in types
        ok = False
        if "shared_annotation" in types:
            ok = True
        elif shared_tags and (shared_ents or same_work or lex >= 0.35):
            ok = True
        elif shared_ents and (same_work or same_proj or lex >= 0.35):
            ok = True
        elif same_work and (shared_tags or shared_ents or lex >= 0.35):
            ok = True
        elif (shared_tags or shared_ents) and lex >= 0.5:
            ok = True
        if not ok:
            err("E4_over_connected_link", "%s: auto link %s-%s lacks required multi-signal basis (%s)" % (l.get("link_id"), a, b, ",".join(types)))
        if len(types) < 2 and not ok:
            err("E4_single_signal_link", "%s: link based on a single signal only" % l.get("link_id"))
    for c in assoc.get("candidate_links") or []:
        pair = tuple(sorted([c.get("from"), c.get("to")]))
        if pair in link_pairs:
            err("E4_candidate_also_link", "%s: candidate pair %s also listed as a link" % (c.get("candidate_id"), pair))
    checks.append("E4 links checked: %d; candidates: %d" % (len(assoc.get("links") or []), len(assoc.get("candidate_links") or [])))

    # views for filter recomputation
    docviews = {did: doc_view(d, membership.get(did) or {}) for did, d in docs.items()}
    cands = []
    for n in notes.values():
        dv = docviews.get(n.get("doc_id")) or doc_view({"doc_id": n.get("doc_id"), "path": n.get("path"), "title": n.get("title"), "status": "unknown"}, {})
        cands.append({"note": n, "view": note_view(n, annotations, dv, case_notes)})

    # E5/E6/E7 search results + answer plan
    n_hits = 0
    for rid, r in results.items():
        hits = r.get("hits") or []
        hit_ids = {h.get("hit_id") for h in hits}
        filters = r.get("filters") or {}
        passed, audit = apply_filters(cands, filters, legend)
        passed_ids = {c["note"]["note_id"] for c in passed}
        fa = r.get("filter_audit") or {}
        if fa and fa.get("passed") != len(passed):
            err("E5_audit_passed", "%s: filter_audit.passed=%s but recomputation gives %d" % (rid, fa.get("passed"), len(passed)))
        for h in hits:
            n_hits += 1
            hid = h.get("hit_id") or "?"
            nid = h.get("note_id")
            if nid not in notes:
                err("E5_unknown_note", "%s: note %s not found" % (hid, nid))
                continue
            n = notes[nid]
            if nid not in passed_ids:
                err("E5_filter_violation", "%s: hit %s (%s) violates hard filters %s" % (rid, hid, n.get("title"), json.dumps(filters, ensure_ascii=False)))
            mem = membership.get(n.get("doc_id")) or {}
            if h.get("doc_id") != n.get("doc_id"):
                err("E5_hit_doc_mismatch", "%s: hit doc != note doc" % hid)
            if bool(h.get("independent")) != bool(n.get("independent")):
                err("E5_hit_independence_mismatch", "%s: hit independent != note independent" % hid)
            if h.get("independent") and h.get("doc_id") != mem.get("canonical_doc_id") and mem.get("canonical_doc_id"):
                err("E5_independent_not_canonical", "%s: hit marked independent but doc is not canonical" % hid)
            if h.get("evidence_group") != (n.get("work_id") or n.get("doc_id")):
                err("E5_evidence_group", "%s: evidence_group should be %s" % (hid, n.get("work_id") or n.get("doc_id")))
            for aid in h.get("annotation_ids") or []:
                if aid not in annotations:
                    err("E5_hit_unknown_annotation", "%s: annotation %s missing" % (hid, aid))
                elif annotations[aid].get("doc_id") == "UNRESOLVED":
                    err("E5_hit_unresolved_annotation", "%s: hit cites annotation %s with unresolved target" % (hid, aid))
            # quote must be verbatim in some annotation quote/comment or block text
            q = h.get("quote") or ""
            if q:
                ok = False
                for a in h.get("annotations") or []:
                    if contains_quote(a.get("quote") or "", q) or (a.get("comment") or "") == q:
                        ok = True
                        break
                if not ok:
                    for a in h.get("annotations") or []:
                        bid = a.get("block_id")
                        if bid in bmap and contains_quote(bmap[bid].get("text") or "", q):
                            ok = True
                            break
                if not ok:
                    err("E5_hit_quote_not_found", "%s: hit quote not verbatim in its annotations/blocks" % hid)
        st = r.get("status")
        if not hits and st == "answered":
            err("E6_status_without_hits", "%s: answered with no hits" % rid)
        if hits and st in ("not_found", "needs_review"):
            err("E6_hits_with_notfound", "%s: status=%s but hits exist" % (rid, st))
        rp = r.get("relaxation_preview")
        if rp is not None:
            if rp.get("used_as_answer") is not False:
                err("E5_relaxation_marked_answer", "%s: relaxation_preview.used_as_answer must be false" % rid)
            for c in rp.get("candidates") or []:
                if c.get("note_id") in passed_ids:
                    # a candidate that still passes filters is not a relaxation (shouldn't be flagged)
                    continue
                if c.get("note_id") in (h.get("note_id") for h in hits):
                    err("E5_relaxation_in_answers", "%s: filter-violating relaxation candidate cited in hits" % rid)
        indep_works = sorted({h.get("work_id") for h in hits if h.get("independent")})
        ie = r.get("independent_evidence") or {}
        if ie.get("count") != len(indep_works) or sorted(ie.get("distinct_works") or []) != indep_works:
            err("E7_independent_count", "%s: independent_evidence %r != recomputed %r" % (rid, ie, indep_works))
        # answer plan
        pa = plan.get(rid)
        if pa:
            claims = pa.get("claims") or []
            if isinstance(claims, str):
                claims = [{"text": claims}]
            if not isinstance(claims, list):
                err("E5_claims_shape", "%s: claims must be a list" % rid)
                claims = []
            qnums = numbers_in(r.get("question") or "") | numbers_in(json.dumps(filters, ensure_ascii=False))
            for ci, c in enumerate(claims, start=1):
                if not isinstance(c, dict):
                    err("E5_claim_shape", "%s claim %d: must be object" % (rid, ci))
                    continue
                ctext = str(c.get("text") or c.get("claim") or "").strip()
                cids = c.get("hit_ids") or c.get("note_ids") or c.get("citations") or []
                if isinstance(cids, str):
                    cids = [cids]
                if not ctext:
                    err("E5_claim_empty", "%s claim %d: empty text" % (rid, ci))
                if not cids:
                    err("E5_claim_no_hit", "%s claim %d: missing hit_ids/note_ids" % (rid, ci))
                hit_ids_all = hit_ids | {h.get("note_id") for h in hits}
                for cid in cids:
                    if cid not in hit_ids_all:
                        err("E5_claim_bad_hit", "%s claim %d: %s not among this question's hits/notes" % (rid, ci, cid))
                cited = [h for h in hits if h.get("hit_id") in set(cids) or h.get("note_id") in set(cids)]
                if cited:
                    support = " ".join((h.get("quote") or "") + " " + (h.get("comment") or "") + " " + (h.get("summary") or "")
                                       + " " + " ".join(h.get("sections") or []) + " " + (h.get("title") or "") for h in cited)
                    nums = numbers_in(ctext)
                    support_nums = numbers_in(support)
                    missing = [x for x in nums if x not in support_nums and x not in qnums]
                    if missing:
                        err("E5_claim_unsupported_number", "%s claim %d: numbers %s not in cited notes" % (rid, ci, missing))
                    if not (set(tokens(ctext)) & set(tokens(support))):
                        warn("E5_claim_low_overlap", "%s claim %d: no lexical overlap with cited notes" % (rid, ci))
            pstatus = pa.get("status")
            if pstatus and pstatus not in ("answered", "partial", "not_found", "needs_review"):
                err("E6_plan_status", "%s: unknown plan status %r" % (rid, pstatus))
            if pstatus in ("answered", "partial") and not hits:
                err("E6_plan_answered_no_hits", "%s: plan says %s but no hits" % (rid, pstatus))
        elif plan_present:
            warn("E5_plan_missing_question", "%s: answer_plan has no entry; compose will emit evidence-only answer" % rid)
    for pid in plan:
        if pid not in results:
            err("E5_plan_unknown_id", "answer_plan id %s is not a question in search_results.json" % pid)
    checks.append("E5 hits checked: %d" % n_hits)
    out = {"errors": errors, "warnings": warnings, "checks": checks, "hits": n_hits,
           "questions": len(results), "notes": len(notes), "annotations": len(annotations),
           "links": len(assoc.get("links") or []), "answer_plan_present": plan_present}
    if verbose:
        for e in errors:
            print("ERROR [%s] %s" % (e["code"], e["message"]))
        for w in warnings:
            print("WARN  [%s] %s" % (w["code"], w["message"]))
        for c in checks:
            print("CHECK:", c)
        print("VERIFY:", "PASS" if not errors else "FAIL", "(%d errors, %d warnings)" % (len(errors), len(warnings)))
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--work", default="/app/work")
    args = ap.parse_args()
    res = verify(args.work)
    return 0 if not res["errors"] else 1


if __name__ == "__main__":
    sys.exit(main())
