#!/usr/bin/env python3
"""Identify duplicate files, renamed copies, aliases and version chains in a research library.

Reads  : <work>/library/documents.json, <work>/library/blocks.jsonl, <work>/case_notes.json
Writes : <work>/library/versions.json, appends <work>/operations.jsonl

Design:
  * exact duplicate = same sha256
  * work grouping = DOI / explicit alias / normalized title(+first author) / content similarity
  * version = explicit version token (v2, rev3, final, preprint...) from case metadata or filename,
    or a supersedes/replaces instruction in the administrative notes
  * copies and old versions are still searchable, but `independent` is true only for the canonical
    (latest readable) member of a work; every member carries its work_id + canonical_doc_id.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from skilllib import (append_op, norm_key, norm_text, read_json, read_jsonl, tokens, utcnow, write_json)  # noqa: E402

GENERIC_TITLES = {"notes", "note", "data", "protocol", "report", "manuscript", "draft", "document", "readme",
                  "index", "metadata", "manifest", "results", "figures", "supplementary", "appendix", "unknown"}

VERSION_RANK = {"draft": 10, "preprint": 40, "preprint?": 40, "submitted": 50, "under review": 55,
                "accepted": 80, "in press": 85, "published": 90, "final": 99, "camera-ready": 95, "corrected": 92,
                "erratum": 93, "retracted": 200}

COPY_RE = re.compile(r"(?:cop(?:y|ied)|副本|复制|backup|备份|\(\d+\)|（\d+）|[\s_-]dup(?:licate)?\b|[\s_-]old\b|old[\s_-]|"
                     r"[\s_-]copy\b|~$|\.bak$)", re.I)
VERSION_TOKEN_RE = re.compile(r"(?:^|[_\-\s.])(?:v(?:er)?\.?\s*(\d+(?:\.\d+)?)|rev(?:ision)?\.?\s*(\d+)|"
                              r"第\s*(\d+)\s*版|(draft|preprint|accepted|published|final|camera-ready))(?:$|[_\-\s.])", re.I)


def version_key(v):
    """Return sortable tuple for a version value like '2', '1.2', 'v3', 'final'."""
    if v is None:
        return None
    s = str(v).strip().lower()
    if s in VERSION_RANK:
        return (VERSION_RANK[s], 0, 0)
    m = re.match(r"^v?\.?\s*(\d+)(?:\.(\d+))?$", s)
    if m:
        return (1, int(m.group(1)), int(m.group(2) or 0))
    m = re.search(r"(\d+)", s)
    if m:
        return (1, int(m.group(1)), 0)
    return None


def vstr(v):
    if v is None:
        return ""
    s = str(v).strip().lower()
    m = re.match(r"^v?\.?\s*(\d+(?:\.\d+)?)$", s)
    if m:
        return m.group(1)
    return s


def normalize_title(t, fallback=""):
    s = norm_text(t or "")
    if not s:
        return ""
    # strip leading numbering and version/copy markers
    s = re.sub(r"^\[?\s*(?:draft|final|accepted|preprint|copy)\s*\]?\s*[-:_]?\s*", "", s, flags=re.I)
    s = re.sub(r"\s*[\(\[（【]\s*(?:v?\d+(?:\.\d+)?|copy|副本|final|draft)\s*[\)\]）】]\s*$", "", s, flags=re.I)
    s = re.sub(r"\s*[-_]\s*(?:v?\d+(?:\.\d+)?|final|draft|accepted|published|preprint|copy|副本)\s*$", "", s, flags=re.I)
    s = re.sub(r"\s+", " ", s).strip(" ._-")
    # filename-like title: strip extension-ish tail
    if "." in s and " " not in s:
        s = s.rsplit(".", 1)[0]
    return s


def core_title_doc(doc):
    meta = doc.get("metadata") or {}
    title = str(meta.get("title") or doc.get("title") or "")
    prov = (doc.get("metadata_provenance") or {}).get("title")
    # if title derives from the first heading and looks like a section, it's still a reasonable work key
    t = normalize_title(title)
    if not t:
        t = normalize_title(Path(doc.get("path", "")).stem)
    return t


def token_set(doc_id, blocks_by_doc, max_tokens=6000):
    s = set()
    for b in blocks_by_doc.get(doc_id, []):
        s.update(tokens(b.get("text", "")))
        if len(s) >= max_tokens:
            break
    return s


def jaccard(a, b):
    if not a or not b:
        return 0.0
    inter = len(a & b)
    if inter == 0:
        return 0.0
    return inter / max(1, len(a | b))


def parse_version_notes(notes, docs):
    """Return list of parsed directives {kind, a_doc, b_doc, raw} from version_notes + notes_files."""
    name_to_id = {}
    for d in docs:
        name_to_id[d["path"]] = d["doc_id"]
        name_to_id[Path(d["path"]).name] = d["doc_id"]
        name_to_id[Path(d["path"]).stem] = d["doc_id"]
    raw_lines = []
    for n in notes.get("version_notes") or []:
        if isinstance(n, str):
            raw_lines.append(n)
        elif isinstance(n, dict):
            for k in ("note", "text", "description", "detail", "content"):
                if isinstance(n.get(k), str):
                    raw_lines.append(n[k])
                    break
            else:
                raw_lines.append(json.dumps(n, ensure_ascii=False))
    # free-text note files: only lines mentioning a known filename
    for nf in notes.get("notes_files") or {}:
        txt = (notes.get("notes_files") or {}).get(nf) or ""
        if nf.lower().endswith((".md", ".txt", ".json", ".yaml", ".yml")):
            for line in txt.splitlines():
                if any(name and name in line for name, _ in name_to_id.items() if len(name) > 3):
                    raw_lines.append(line.strip())
    directives = []
    seen = set()
    for line in raw_lines:
        line = re.sub(r"\s+", " ", line).strip()
        if not line or line in seen:
            continue
        seen.add(line)
        # find mentioned filenames (longest first)
        mentioned = []
        for name in sorted(name_to_id, key=len, reverse=True):
            if len(name) > 3 and name in line and name_to_id[name] not in mentioned:
                mentioned.append(name_to_id[name])
        low = line.lower()
        kind = None
        if re.search(r"\b(alias|same file|same as|renamed|formerly|formerly known|又名|别名|曾用名|同文件)\b|别名", low):
            kind = "alias"
        elif re.search(r"\b(supersed|replaces?|replaced|latest version|newest version|takes precedence|取代|替代|更新|最新版)\b", low):
            kind = "supersedes"
        elif re.search(r"\b(copy|duplicate|duplicated|identical|副本|复制)\b", low):
            kind = "copy"
        elif re.search(r"\b(previous version|older version|prior version|旧版|旧版本|上一版)\b", low):
            kind = "older"
        elif re.search(r"\b(retract|withdraw|obsolete|deprecated|作废|撤回|废弃)\b", low):
            kind = "obsolete"
        elif re.search(r"\b(v\d+(?:\.\d+)?|rev(?:ision)?\s*\d+)\b", low) and re.search(r"\b(version|版本)\b", low):
            kind = "version"
        if kind is None:
            continue
        directives.append({"kind": kind, "docs": mentioned, "raw": line})
    return directives, raw_lines


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--work", default="/app/work")
    args = ap.parse_args()
    work = Path(args.work)
    docobj = read_json(work / "library" / "documents.json", {}) or {}
    docs = docobj.get("documents") or []
    blocks = read_jsonl(work / "library" / "blocks.jsonl")
    notes = read_json(work / "case_notes.json", {}) or {}
    blocks_by_doc = {}
    for b in blocks:
        blocks_by_doc.setdefault(b["doc_id"], []).append(b)
    by_id = {d["doc_id"]: d for d in docs}

    # ---------------- aliases ----------------
    alias_records = []
    name_to_id = {}
    for d in docs:
        name_to_id[d["path"]] = d["doc_id"]
        name_to_id[Path(d["path"]).name] = d["doc_id"]
        name_to_id[Path(d["path"]).stem] = d["doc_id"]
    alias_map = {}
    for a, t in (notes.get("aliases") or {}).items():
        ta = name_to_id.get(str(a)) or name_to_id.get(Path(str(a)).name)
        tt = name_to_id.get(str(t)) or name_to_id.get(Path(str(t)).name)
        if ta and tt and ta != tt:
            alias_map[ta] = tt
            alias_records.append({"alias": str(a), "target": str(t), "alias_doc": ta, "target_doc": tt,
                                  "source": "case.aliases", "resolved": True})
        else:
            alias_records.append({"alias": str(a), "target": str(t), "alias_doc": ta, "target_doc": tt,
                                  "source": "case.aliases", "resolved": bool(ta and tt)})
    directives, raw_lines = parse_version_notes(notes, docs)
    # alias directives found in free-text notes also become alias edges
    for dr in directives:
        ids = dr.get("docs") or []
        if dr.get("kind") == "alias" and len(ids) >= 2:
            a_id, t_id = ids[0], ids[1]
            if a_id not in alias_map and a_id != t_id:
                alias_map[a_id] = t_id
                alias_records.append({"alias": by_id[a_id]["path"], "target": by_id[t_id]["path"],
                                      "alias_doc": a_id, "target_doc": t_id, "source": "version_notes",
                                      "resolved": True})

    # ---------------- work grouping ----------------
    tok = {d["doc_id"]: token_set(d["doc_id"], blocks_by_doc) for d in docs if d["status"] in ("indexed", "needs_ocr", "empty_text")}
    parent = {d["doc_id"]: d["doc_id"] for d in docs}

    def find(x):
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    def union(a, b):
        ra, rb = find(a), find(b)
        if ra != rb:
            parent[rb] = ra

    # explicit alias edges
    for a, t in alias_map.items():
        union(a, t)

    # key-based grouping
    keys = {}
    for d in docs:
        meta = d.get("metadata") or {}
        did = d["doc_id"]
        wkey = None
        doi = meta.get("doi")
        if isinstance(doi, str) and doi.strip():
            wkey = "doi:" + re.sub(r"^https?://(dx\.)?doi\.org/", "", doi.strip().lower())
        if wkey is None:
            title = core_title_doc(d)
            author = meta.get("authors")
            auth = ""
            if isinstance(author, list) and author:
                auth = norm_key(str(author[0]).split(",")[0])[:30]
            elif isinstance(author, str):
                auth = norm_key(author.split(";")[0].split(",")[0])[:30]
            title_key = norm_key(title)
            if title_key and title_key not in GENERIC_TITLES and len(title_key) >= 4:
                wkey = "title:" + title_key + (("|a:" + auth) if auth else "")
        if wkey is None:
            stem = normalize_title(Path(d["path"]).stem)
            stem = re.sub(r"(?:^|[_\-\s])v?\d+(?:\.\d+)?(?:$|[_\-\s])", " ", stem, flags=re.I)
            stem = re.sub(r"(?:^|[_\-\s])(?:final|draft|accepted|published|preprint|copy)(?:$|[_\-\s])", " ", stem, flags=re.I)
            wkey = "path:" + norm_key(stem)
        keys.setdefault(wkey, []).append(did)
    for wk, ids in keys.items():
        for x in ids[1:]:
            union(ids[0], x)

    # explicit version directives merge mentioned docs
    for dr in directives:
        ids = dr.get("docs") or []
        if dr["kind"] in ("supersedes", "older", "version") and len(ids) >= 2:
            for x in ids[1:]:
                union(ids[0], x)
        if dr["kind"] == "copy" and len(ids) >= 2:
            for x in ids[1:]:
                union(ids[0], x)

    # content-similarity grouping for remaining singletons / renamed copies
    ids_all = [d["doc_id"] for d in docs if d["doc_id"] in tok]
    sim_pairs = []
    for i in range(len(ids_all)):
        for j in range(i + 1, len(ids_all)):
            a, b = ids_all[i], ids_all[j]
            if find(a) == find(b):
                continue
            ja = jaccard(tok[a], tok[b])
            if ja >= 0.85 and min(len(tok[a]), len(tok[b])) >= 30:
                union(a, b)
                sim_pairs.append({"a": a, "b": b, "jaccard": round(ja, 3), "action": "merged_works"})
            elif ja >= 0.6:
                sim_pairs.append({"a": a, "b": b, "jaccard": round(ja, 3), "action": "near_duplicate_not_merged"})

    # ---------------- build works ----------------
    groups = {}
    for d in docs:
        groups.setdefault(find(d["doc_id"]), []).append(d)
    works, doc_to_work, doc_meta = [], {}, {}
    work_no = 0
    for root, members in sorted(groups.items(), key=lambda kv: min(m["doc_id"] for m in kv[1])):
        work_no += 1
        wid = "W%03d" % work_no
        # version values
        for m in members:
            meta = m.get("metadata") or {}
            m["_version"] = vstr(meta.get("version")) or None
            m["_version_key"] = version_key(m["_version"])
        # explicit edge hints from notes: [old -> new]
        supersede_edges = []  # (older_doc, newer_doc)
        for dr in directives:
            ids = [x for x in (dr.get("docs") or []) if x in {m["doc_id"] for m in members}]
            if dr["kind"] == "supersedes" and len(ids) >= 2:
                # "A supersedes B": the first mentioned is usually the newer; pick by version if possible
                a, b = ids[0], ids[1]
                ka, kb = by_id[a].get("_version_key"), by_id[b].get("_version_key")
                if ka and kb and ka < kb:
                    a, b = b, a
                supersede_edges.append((b, a, dr["raw"]))
            elif dr["kind"] == "older" and len(ids) >= 2:
                supersede_edges.append((ids[0], ids[1], dr["raw"]))
        # sort members: explicit edges first, then version key, then year, then name
        def member_sort_key(m):
            vk = m.get("_version_key") or (0, 0, 0)
            yr = m.get("metadata", {}).get("year")
            try:
                yr = int(yr)
            except Exception:
                yr = 0
            return (vk, yr, m.get("doc_id"))
        ordered = sorted(members, key=member_sort_key)
        # if explicit edges disagree with sort, put the newer endpoint last
        for old, new, _raw in supersede_edges:
            o = next((m for m in ordered if m["doc_id"] == old), None)
            n = next((m for m in ordered if m["doc_id"] == new), None)
            if o and n and ordered.index(n) < ordered.index(o):
                ordered.remove(n)
                ordered.insert(ordered.index(o) + 1, n)
        # canonical: last in order that is readable and not a pure copy with identical content
        shas = {}
        for m in ordered:
            shas.setdefault(m.get("sha256"), []).append(m["doc_id"])
        copies = set()
        for sha, ids in shas.items():
            if sha and len(ids) > 1:
                # keep one "primary" (first non-copy-ish name, preferably reachable) and mark others as copies
                primaries = [i for i in ids if not COPY_RE.search(Path(by_id[i]["path"]).name)] or ids
                for i in ids:
                    if i != primaries[0]:
                        copies.add(i)
        # explicit alias docs mark as alias of target
        alias_docs = set(alias_map.keys())
        # canonical choice: prefer explicit alias target, then latest version readable not copy, then readable
        candidate = None
        targets = {t for a, t in alias_map.items() if t in {m["doc_id"] for m in members}}
        for m in reversed(ordered):
            if m["status"] in ("indexed", "needs_ocr", "empty_text") and m["doc_id"] not in alias_docs and m["doc_id"] not in copies:
                candidate = m["doc_id"]
                break
        if candidate is None:
            for m in reversed(ordered):
                if m["status"] in ("indexed", "needs_ocr", "empty_text"):
                    candidate = m["doc_id"]
                    break
        if candidate is None:
            candidate = ordered[-1]["doc_id"]
        if targets:
            # explicit alias target wins if readable
            for t in targets:
                if by_id[t]["status"] in ("indexed", "needs_ocr", "empty_text"):
                    candidate = t
                    break
        # assign roles and chain
        member_records = []
        prev_doc = None
        version_notes_for_work = []
        for idx, m in enumerate(ordered):
            did = m["doc_id"]
            role = "canonical" if did == candidate else ("duplicate" if did in copies else "version")
            if did in alias_docs and did != candidate:
                role = "alias"
            # supersedes links
            sup = None
            sup_by = None
            if did == candidate and prev_doc:
                sup = prev_doc
            elif prev_doc and did not in copies:
                sup = prev_doc
            if did in {old for old, new, _ in supersede_edges}:
                sup = next((old for old, new, _ in supersede_edges if old == did), sup)
            if did in {new for old, new, _ in supersede_edges}:
                sup_by = next((new for old, new, _ in supersede_edges if new == did), sup_by)
            member_records.append({
                "doc_id": did, "path": m["path"], "sha256": m.get("sha256"), "version": m.get("_version"),
                "work_id": wid, "canonical_doc_id": candidate,
                "version_key": list(m["_version_key"]) if m.get("_version_key") else None,
                "role": role, "status": m["status"], "readable": m.get("readable"),
                "independent": bool(did == candidate and m["status"] in ("indexed", "needs_ocr", "empty_text")),
                "supersedes": sup, "superseded_by": sup_by,
                "content_copy_of": (next((x for x in shas.get(m.get("sha256"), []) if x != did), None)) if did in copies else None,
            })
            prev_doc = did if did not in copies else prev_doc
        # workspace metadata conflicts
        conflicts = []
        for field in ("year", "authors", "journal", "doi", "project", "batch", "version"):
            vals = {}
            for m in ordered:
                v = (m.get("metadata") or {}).get(field)
                if v not in (None, "", [], {}):
                    vals[m["doc_id"]] = v
            uniq = {json.dumps(v, ensure_ascii=False, sort_keys=True) for v in vals.values()}
            if len(uniq) > 1:
                conflicts.append({"field": field, "values": vals,
                                  "resolution": "work-level metadata prefers canonical doc %s; others kept for audit" % candidate})
        # title for work
        cdoc = by_id[candidate]
        wtitle = str((cdoc.get("metadata") or {}).get("title") or cdoc.get("title") or Path(cdoc["path"]).stem)
        work_rec = {
            "work_id": wid, "title": wtitle, "canonical_doc_id": candidate,
            "latest_doc_id": candidate,
            "members": member_records,
            "version_order": [m["doc_id"] for m in ordered if m["doc_id"] not in copies],
            "duplicates": [m["doc_id"] for m in ordered if m["doc_id"] in copies],
            "conflicts": conflicts,
            "explicit_notes": [c for c in notes.get("version_notes") or []
                               if any(x.get("doc_id") in json.dumps(c, ensure_ascii=False) for x in members)],
            "sim_pairs": [p for p in sim_pairs if p["a"] in {m["doc_id"] for m in members} or p["b"] in {m["doc_id"] for m in members}],
        }
        works.append(work_rec)
        for m in member_records:
            doc_to_work[m["doc_id"]] = wid
            doc_meta[m["doc_id"]] = m

    # duplicate / alias / unresolved summaries
    dup_groups = []
    shas = {}
    for d in docs:
        if d.get("sha256"):
            shas.setdefault(d["sha256"], []).append(d["doc_id"])
    for sha, ids in shas.items():
        if len(ids) > 1:
            canon = ids[0]
            for w in works:
                mids = [m["doc_id"] for m in w["members"]]
                if ids[0] in mids:
                    canon = w["canonical_doc_id"]
                    break
            dup_groups.append({"sha256": sha, "docs": ids, "canonical": canon})
    unresolved = [d for d in directives if not d.get("docs")]
    out = {
        "generated_at": utcnow(),
        "works": works,
        "doc_to_work": doc_to_work,
        "doc_membership": doc_meta,
        "duplicates": dup_groups,
        "aliases": alias_records,
        "note_directives": directives,
        "unresolved_notes": unresolved,
        "similarity_pairs": sim_pairs,
        "stats": {
            "documents": len(docs), "works": len(works),
            "canonical": sum(1 for w in works if any(m["role"] == "canonical" for m in w["members"])),
            "duplicates": len(dup_groups), "aliases": len(alias_records),
            "versioned_works": sum(1 for w in works if len(w["version_order"]) > 1),
            "conflicts": sum(len(w["conflicts"]) for w in works),
        },
    }
    write_json(work / "library" / "versions.json", out)
    for w in works:
        roles = ", ".join("%s=%s%s" % (m["doc_id"], m["role"], "" if m["independent"] else " (not independent)")
                          for m in w["members"])
        append_op(work, "organize", "work_group", w["work_id"], "ok",
                  "canonical=%s members=[%s]" % (w["canonical_doc_id"], roles))
    for a in alias_records:
        append_op(work, "organize", "alias", a.get("alias"), "ok" if a.get("resolved") else "unresolved",
                  "target=%s alias_doc=%s target_doc=%s" % (a.get("target"), a.get("alias_doc"), a.get("target_doc")))
    for d in directives:
        append_op(work, "organize", "version_note", ",".join(d.get("docs") or []) or "(unresolved)", "ok", d["kind"] + ": " + d["raw"][:180])

    print("WORKS:", len(works), "| DUPLICATES:", len(dup_groups), "| ALIASES:", len(alias_records),
          "| VERSIONED:", out["stats"]["versioned_works"], "| CONFLICTS:", out["stats"]["conflicts"])
    for w in works:
        ms = " ".join("%s:%s%s" % (m["doc_id"], m["role"], "" if m["independent"] else "*") for m in w["members"])
        print("  %s canonical=%s [%s] %s" % (w["work_id"], w["canonical_doc_id"], ms, w["title"][:80]))
        if w["conflicts"]:
            print("     conflicts:", [c["field"] for c in w["conflicts"]])
    if unresolved:
        print("  UNRESOLVED NOTES:", len(unresolved))
    print("WROTE:", work / "library" / "versions.json")
    return 0


if __name__ == "__main__":
    sys.exit(main())
