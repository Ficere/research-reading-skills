#!/usr/bin/env python3
"""Build explainable, over-connection-controlled knowledge associations between notes.

Reads  <work>/notes.json, <work>/annotations.json, <work>/library/documents.json, versions.json,
       <work>/case_notes.json (explicit_links), optional <work>/note_plan.json (links)
Writes <work>/associations.json, appends <work>/operations.jsonl

Link rules (to avoid "shared keyword = linked"):
  * explicit links from case/note_plan (with basis) are always kept (explicit=true);
  * automatic link requires a specific combination (same_author/same_project alone are support signals only):
      - shared tag  + (shared entity | same work | lexical_jaccard >= 0.35)
      - shared entity + (same work | same project | lexical_jaccard >= 0.35)
      - same work + (shared tag | shared entity | lexical_jaccard >= 0.35)
      - shared tag + shared entity ; shared tag/entity + lexical >= 0.5
  * anything with only a single weak signal (e.g. one shared term, same project only) goes to
    candidate_links and is NOT counted as a link.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from skilllib import (append_op, norm_key, read_json, tokens, utcnow, write_json)  # noqa: E402


def jaccard(a, b):
    if not a or not b:
        return 0.0
    return len(a & b) / len(a | b)


def doc_authors(doc):
    m = (doc or {}).get("metadata") or {}
    a = m.get("authors")
    if isinstance(a, str):
        a = [a]
    out = []
    for x in a or []:
        s = str(x).strip().lower()
        if s:
            out.append(s)
            parts = re.split(r"[,;\s]+", s)
            if len(parts) >= 2 and parts[-1] not in out:
                out.append(parts[-1])
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--work", default="/app/work")
    args = ap.parse_args()
    work = Path(args.work)
    notes_obj = read_json(work / "notes.json", {}) or {}
    notes = notes_obj.get("notes") or []
    ann_obj = read_json(work / "annotations.json", {}) or {}
    docs = {d["doc_id"]: d for d in (read_json(work / "library" / "documents.json", {}) or {}).get("documents") or []}
    case_notes = read_json(work / "case_notes.json", {}) or {}
    plan = read_json(work / "note_plan.json", {}) or {}

    # per-note signals
    info = {}
    for n in notes:
        d = docs.get(n.get("doc_id")) or {}
        meta = d.get("metadata") or {}
        text = " ".join([n.get("summary") or "", n.get("excerpt") or ""] + [c.get("text") or "" for c in (n.get("claims") or [])]
                        + [s.get("comment") or "" for s in (n.get("source_annotations") or [])])
        info[n["note_id"]] = {
            "note": n,
            "tags": {norm_key(t) for t in (n.get("tags") or []) if norm_key(t)},
            "entities": {norm_key(e) for e in (n.get("entities") or []) if norm_key(e)},
            "work_id": n.get("work_id"), "project": norm_key(meta.get("project") or ""),
            "authors": set(doc_authors(d)), "year": meta.get("year"),
            "annotations": set(n.get("annotation_ids") or []),
            "tokens": set(tokens(text)),
            "text": text,
        }

    # explicit links
    explicit = []
    for l in case_notes.get("explicit_links") or []:
        explicit.append({"from": str(l.get("from")), "to": str(l.get("to")), "basis": l.get("basis") or ["case.links"],
                         "type": l.get("type") or "explicit_case_link", "source": "case_notes"})
    for k in ("links", "note_links", "explicit_links", "relations"):
        for l in plan.get(k) or [] if isinstance(plan.get(k), list) else []:
            if isinstance(l, (list, tuple)) and len(l) >= 2:
                explicit.append({"from": str(l[0]), "to": str(l[1]), "basis": [str(x) for x in l[2:]] or ["note_plan.links"],
                                 "type": "explicit_plan_link", "source": "note_plan"})
            elif isinstance(l, dict):
                a = l.get("from") or l.get("source") or l.get("a") or l.get("note") or l.get("note_id")
                b = l.get("to") or l.get("target") or l.get("b") or l.get("related") or l.get("related_note")
                if a and b:
                    basis = l.get("basis") or l.get("reason") or l.get("reasons") or ["note_plan.links"]
                    if isinstance(basis, str):
                        basis = [basis]
                    explicit.append({"from": str(a), "to": str(b), "basis": [str(x) for x in basis],
                                     "type": str(l.get("type") or "explicit_plan_link"), "source": "note_plan"})

    # annotation id -> note ids (for explicit links given as annotation ids)
    aid_to_notes = {}
    for n in notes:
        for a in n.get("annotation_ids") or []:
            aid_to_notes.setdefault(a, []).append(n["note_id"])
    note_ids = [n["note_id"] for n in notes]
    unresolved_explicit = []
    explicit_pairs = {}
    for l in explicit:
        def resolve(x):
            if x in info:
                return [x]
            if x in aid_to_notes:
                return aid_to_notes[x]
            # annotation id might belong to annotation not in any note? ignore
            return []
        A, B = resolve(l["from"]), resolve(l["to"])
        if not A or not B:
            unresolved_explicit.append(l)
            continue
        for a in A:
            for b in B:
                if a == b:
                    continue
                pair = tuple(sorted([a, b]))
                rec = explicit_pairs.setdefault(pair, {"basis": [], "types": [], "sources": []})
                rec["basis"] = list(dict.fromkeys(rec["basis"] + [str(x) for x in (l.get("basis") or [])]))
                rec["types"] = list(dict.fromkeys(rec["types"] + [l.get("type") or "explicit"]))
                rec["sources"] = list(dict.fromkeys(rec["sources"] + [l.get("source") or ""]))

    links, candidates = [], []
    scored = 0
    for i in range(len(note_ids)):
        for j in range(i + 1, len(note_ids)):
            a, b = note_ids[i], note_ids[j]
            A, B = info[a], info[b]
            shared_tags = sorted(A["tags"] & B["tags"])
            shared_entities = sorted(A["entities"] & B["entities"])
            same_work = bool(A["work_id"] and A["work_id"] == B["work_id"])
            shared_authors = sorted(A["authors"] & B["authors"])
            same_project = bool(A["project"] and A["project"] == B["project"])
            shared_ann = sorted(A["annotations"] & B["annotations"])
            lex = round(jaccard(A["tokens"], B["tokens"]), 3)
            signals = []

            def sig(typ, values, weight):
                if values:
                    signals.append({"type": typ, "values": values if isinstance(values, list) else [values], "weight": weight})
            sig("shared_tag", shared_tags, 0.35)
            sig("shared_entity", shared_entities, 0.35)
            sig("same_work", [A["work_id"]] if same_work else [], 0.25)
            sig("shared_author", shared_authors, 0.15)
            sig("same_project", [A["project"]] if same_project else [], 0.1)
            sig("shared_annotation", shared_ann, 0.3)
            if lex >= 0.25:
                sig("lexical_neighbor", [str(lex)], round(lex * 0.5, 3))
            pair = (a, b)
            explicit_rec = explicit_pairs.get(pair)
            strong = sum(1 for s in signals if s["type"] in ("shared_tag", "shared_entity", "same_work", "shared_annotation"))
            support = sum(1 for s in signals if s["type"] in ("shared_author", "same_project", "lexical_neighbor"))
            ok = False
            if explicit_rec:
                ok = True
            elif shared_ann:
                ok = True
            elif shared_tags and (shared_entities or same_work or lex >= 0.35):
                ok = True
            elif shared_entities and (same_work or same_project or lex >= 0.35):
                ok = True
            elif same_work and (shared_tags or shared_entities or lex >= 0.35):
                ok = True
            elif (shared_tags or shared_entities) and lex >= 0.5:
                ok = True
            weight = min(1.0, round(sum(s["weight"] for s in signals), 3))
            def values_str(s):
                return ",".join(str(x) for x in s["values"][:4])
            explain = "; ".join("%s=%s" % (s["type"], values_str(s)) for s in signals)
            if explicit_rec:
                explain = ("explicit[" + ",".join(explicit_rec["types"]) + "] basis=" + ",".join(explicit_rec["basis"]) +
                           ("; " + explain if explain else ""))
            if ok:
                links.append({"from": a, "to": b, "signals": signals, "signal_types": [s["type"] for s in signals],
                              "weight": weight, "explanation": explain or "explicit link",
                              "explicit": bool(explicit_rec),
                              "explicit_basis": explicit_rec["basis"] if explicit_rec else [],
                              "explicit_types": explicit_rec["types"] if explicit_rec else [],
                              "strong_signals": strong, "support_signals": support})
            elif signals:
                # not enough for a link: record as candidate (never counted as a link)
                candidates.append({"from": a, "to": b, "signals": signals, "signal_types": [s["type"] for s in signals],
                                   "weight": weight,
                                   "reason": "single_or_weak_signal_only" if (len(signals) == 1 or strong == 0) else "combination_below_link_rule",
                                   "explanation": explain})
            if signals:
                scored += 1
    links.sort(key=lambda l: (-l["weight"], l["from"], l["to"]))
    for i, l in enumerate(links, start=1):
        l["link_id"] = "L%03d" % i
    for i, c in enumerate(candidates, start=1):
        c["candidate_id"] = "C%03d" % i

    # note -> doc/author/project/entity/tag indexes (direct provenance, not auto-similarity)
    note_document_links, tag_index, entity_index, author_index, project_index = [], {}, {}, {}, {}
    for n in notes:
        nid = n["note_id"]
        d = docs.get(n.get("doc_id")) or {}
        meta = d.get("metadata") or {}
        note_document_links.append({
            "note_id": nid, "doc_id": n.get("doc_id"), "path": n.get("path"), "work_id": n.get("work_id"),
            "canonical_doc_id": n.get("canonical_doc_id"), "version": n.get("version"), "role": n.get("role"),
            "independent": n.get("independent"), "annotation_ids": n.get("annotation_ids") or [],
            "basis": ["source_annotation", "doc_id"], "anchor": n.get("anchor"),
        })
        for t in n.get("tags") or []:
            tag_index.setdefault(norm_key(t), []).append(nid)
        for e in n.get("entities") or []:
            entity_index.setdefault(norm_key(e), []).append(nid)
        for au in doc_authors(d):
            author_index.setdefault(au, []).append(nid)
        if meta.get("project"):
            project_index.setdefault(str(meta.get("project")), []).append(nid)
    for idx in (tag_index, entity_index, author_index, project_index):
        for k in list(idx):
            idx[k] = sorted(set(idx[k]))

    def by_type(field):
        out = {}
        for l in links:
            for t in l.get(field) or []:
                out[t] = out.get(t, 0) + 1
        return out
    stats = {
        "notes": len(notes), "pairs_scored": len(note_ids) * (len(note_ids) - 1) // 2,
        "links": len(links), "candidate_links": len(candidates),
        "explicit_links": sum(1 for l in links if l["explicit"]),
        "auto_links": sum(1 for l in links if not l["explicit"]),
        "by_signal_type": by_type("signal_types"),
        "unresolved_explicit_links": len(unresolved_explicit),
        "tags_indexed": len(tag_index), "entities_indexed": len(entity_index),
        "authors_indexed": len(author_index), "projects_indexed": len(project_index),
        "links_blocked_as_candidates": len(candidates),
    }
    out = {
        "case_id": notes_obj.get("case_id"), "generated_at": utcnow(), "stats": stats,
        "policy": {"min_condition": "specific combination: shared tag/entity/work plus a second signal; single shared term or same project alone is only a candidate",
                   "candidates_are_not_links": True},
        "links": links, "candidate_links": candidates,
        "note_document_links": note_document_links,
        "indexes": {"tags": tag_index, "entities": entity_index, "authors": author_index, "projects": project_index},
        "unresolved_explicit_links": unresolved_explicit,
    }
    write_json(work / "associations.json", out)
    for l in links:
        append_op(work, "link", "link", "%s<->%s" % (l["from"], l["to"]), "ok",
                  "weight=%.2f explicit=%s signals=%s" % (l["weight"], l["explicit"], ",".join(l["signal_types"])))
    append_op(work, "link", "associations", "notes", "ok", json.dumps(stats, ensure_ascii=False))
    print("LINKS:", len(links), "| candidates:", len(candidates), "| explicit:", stats["explicit_links"],
          "| unresolved_explicit:", len(unresolved_explicit))
    print("SIGNAL TYPES:", stats["by_signal_type"])
    print("INDEXES: tags=%d entities=%d authors=%d projects=%d" % (len(tag_index), len(entity_index), len(author_index), len(project_index)))
    print("WROTE:", work / "associations.json")
    return 0


if __name__ == "__main__":
    sys.exit(main())
