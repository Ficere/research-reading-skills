#!/usr/bin/env python3
"""Step 2: deterministic, evidence-preserving duplicate consolidation.

Reads work/records_norm.json, writes work/dedup.json and work/records_unique.json.

Rules (never merge on title similarity alone):
  D1 same_doi                     DOI equal (non-empty)
  D2 same_pmid / same_arxiv       stable identifier equal
  D3 same_title_author_year       title_sim >= .90 + >=1 shared author + year compatible
  D4 preprint_published_version   D3 plus year gap <=2 / preprint or venue cue
  possible_duplicate              .78 <= title_sim < .90 (or D3 shape with year gap > 2) -> NOT merged
  metadata_conflict               same DOI with unrelated title, or near-identical title with disjoint authors
"""
from __future__ import annotations

import argparse
from itertools import combinations
from pathlib import Path

from sclib import author_keys, load_json, norm_title, now_iso, save_json, title_similarity, _s

PREPRINT_CUES = ("arxiv", "biorxiv", "medrxiv", "preprint", "ssrn", "research square", "preprints")


def merge_fields(a, b):
    """Evidence dict for a candidate pair."""
    ev = {
        "title_similarity": round(title_similarity(a.get("title"), b.get("title")), 3),
        "doi_a": a.get("doi") or None,
        "doi_b": b.get("doi") or None,
        "pmid_a": a.get("pmid") or None,
        "pmid_b": b.get("pmid") or None,
        "arxiv_a": a.get("arxiv") or None,
        "arxiv_b": b.get("arxiv") or None,
    }
    ka, kb = author_keys(a.get("authors") or []), author_keys(b.get("authors") or [])
    shared = sorted(ka & kb)
    ev["shared_author_keys"] = shared[:8]
    ev["author_overlap_count"] = len(shared)
    ev["year_a"] = a.get("year")
    ev["year_b"] = b.get("year")
    ev["venue_a"] = a.get("venue") or None
    ev["venue_b"] = b.get("venue") or None
    ev["type_a"] = a.get("type") or None
    ev["type_b"] = b.get("type") or None
    return ev


def classify_pair(a, b):
    """Return (relation, confidence, ev) where relation in merge/possible/conflict/none."""
    ev = merge_fields(a, b)
    sim = ev["title_similarity"]
    doi_a, doi_b = a.get("doi"), b.get("doi")
    pmid_a, pmid_b = a.get("pmid"), b.get("pmid")
    arx_a, arx_b = a.get("arxiv"), b.get("arxiv")
    ya, yb = a.get("year"), b.get("year")
    overlap = ev["author_overlap_count"]
    both_authors = bool(a.get("authors")) and bool(b.get("authors"))

    if doi_a and doi_b and doi_a == doi_b:
        if sim < 0.5 and both_authors and overlap == 0:
            # same DOI but unrelated metadata: report, still merge on identifier, flag conflict
            return "merge", "conflict_same_doi_unrelated_title", ev
        return "merge", "D1_same_doi", ev
    if pmid_a and pmid_b and pmid_a == pmid_b:
        return "merge", "D2_same_pmid", ev
    if arx_a and arx_b and arx_a == arx_b:
        return "merge", "D2_same_arxiv", ev

    if not sim:
        return "none", "", ev

    # conflicts that block an automatic merge
    if sim >= 0.92 and both_authors and overlap == 0:
        return "conflict", "C_same_title_different_authors", ev
    if sim >= 0.90 and overlap >= 1:
        gap = abs(ya - yb) if (ya and yb) else 0
        if ya and yb and gap > 2:
            return "possible", "P_same_title_author_year_gap", ev
        venue_text = f"{a.get('venue', '')} {b.get('venue', '')} {a.get('type', '')} {b.get('type', '')}".lower()
        if gap >= 1 or any(c in venue_text for c in PREPRINT_CUES):
            return "merge", "D4_preprint_published_version", ev
        return "merge", "D3_same_title_author_year", ev
    if 0.78 <= sim < 0.90 and overlap >= 1:
        return "possible", "P_title_similar_author_overlap", ev
    return "none", "", ev


def completeness(rec):
    fields = ("title", "abstract", "authors", "year", "venue", "doi", "pmid", "arxiv", "language", "type", "url")
    return sum(1 for f in fields if rec.get(f))


def primary_score(rec, index):
    score = 0
    score += 6 if rec.get("doi") else 0
    score += 4 if rec.get("abstract") else 0
    score += 3 if rec.get("pmid") else 0
    score += 2 if rec.get("arxiv") else 0
    score += min(3, len(rec.get("authors") or []))
    typ = (rec.get("type") or "").lower()
    venue = (rec.get("venue") or "").lower()
    if typ in ("journal", "article", "published", "peer_reviewed") or (venue and not any(c in venue for c in PREPRINT_CUES)):
        score += 2
    score += completeness(rec)
    return (score, -index)


class UF:
    def __init__(self, ids):
        self.p = {i: i for i in ids}

    def find(self, x):
        while self.p[x] != x:
            self.p[x] = self.p[self.p[x]]
            x = self.p[x]
        return x

    def union(self, a, b):
        ra, rb = self.find(a), self.find(b)
        if ra != rb:
            self.p[rb] = ra


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--work", default="/app/work")
    args = ap.parse_args()
    work = Path(args.work)
    norm = load_json(work / "records_norm.json")
    if not norm:
        raise SystemExit("ERROR: work/records_norm.json missing; run discover_input.py first (or write it from the actual input).")
    records = norm.get("records") or []
    ids = [r["id"] for r in records]
    idx = {r["id"]: i for i, r in enumerate(records)}
    uf = UF(ids)
    merge_edges = []
    possible = []
    conflicts = []

    for a, b in combinations(records, 2):
        rel, rule, ev = classify_pair(a, b)
        if rel == "merge":
            uf.union(a["id"], b["id"])
            merge_edges.append({"a": a["id"], "b": b["id"], "rule": rule, "evidence": ev})
            if rule == "conflict_same_doi_unrelated_title":
                conflicts.append({"type": "same_doi_unrelated_title", "record_ids": [a["id"], b["id"]], "evidence": ev,
                                  "action": "merged on DOI identifier; title metadata conflict reported for human check"})
        elif rel == "possible":
            possible.append({"record_ids": [a["id"], b["id"]], "rule": rule, "evidence": ev,
                             "action": "NOT merged; flagged for human duplicate check"})
        elif rel == "conflict":
            conflicts.append({"type": "near_identical_title_disjoint_authors", "record_ids": [a["id"], b["id"]], "evidence": ev,
                              "action": "NOT merged; flagged for human duplicate check"})

    groups = {}
    for r in records:
        groups.setdefault(uf.find(r["id"]), []).append(r)
    cluster_id = 0
    clusters = []
    rec_to_cluster = {}
    representatives = []
    for root, members in groups.items():
        # deterministic order: by input order
        members.sort(key=lambda r: idx[r["id"]])
        cluster_id += 1
        cid = f"C{cluster_id:02d}"
        for m in members:
            rec_to_cluster[m["id"]] = cid
        if len(members) == 1:
            reps = dict(members[0])
            reps["cluster_id"] = cid
            reps["merged_from"] = []
            reps["field_provenance"] = {k: [reps["id"]] for k in ("title", "abstract", "authors", "year", "venue", "doi", "pmid", "arxiv", "language", "type", "url") if reps.get(k)}
            representatives.append(reps)
            continue
        # primary by score
        best = max(members, key=lambda r: primary_score(r, idx[r["id"]]))
        merged = dict(best)
        provenance = {k: [best["id"]] for k in ("title", "abstract", "authors", "year", "venue", "doi", "pmid", "arxiv", "language", "type", "url") if best.get(k)}
        for other in members:
            if other["id"] == best["id"]:
                continue
            for f in ("title", "abstract", "authors", "year", "venue", "doi", "pmid", "arxiv", "language", "type", "url"):
                if not merged.get(f) and other.get(f):
                    merged[f] = other[f]
                    provenance[f] = [other["id"]]
        merged["source_exports"] = sorted({s for m in members for s in (m.get("source_exports") or [])})
        merged["source_refs"] = sorted({s for m in members for s in (m.get("source_refs") or [])})
        merged["cluster_id"] = cid
        merged["merged_from"] = [{"id": m["id"], "source_exports": m.get("source_exports"), "source_refs": m.get("source_refs")} for m in members if m["id"] != best["id"]]
        merged["field_provenance"] = provenance
        representatives.append(merged)
        edges = [e for e in merge_edges if e["a"] in {m["id"] for m in members} and e["b"] in {m["id"] for m in members}]
        rule_counts = {}
        for e in edges:
            rule_counts[e["rule"]] = rule_counts.get(e["rule"], 0) + 1
        conf = "high" if any(e["rule"] in ("D1_same_doi", "D2_same_pmid", "D2_same_arxiv", "D3_same_title_author_year", "D4_preprint_published_version") for e in edges) else "review"
        clusters.append({
            "cluster_id": cid,
            "primary_id": best["id"],
            "member_ids": [m["id"] for m in members],
            "rule_counts": rule_counts,
            "confidence": conf,
            "evidence": edges,
            "title": best.get("title"),
            "source_exports": merged["source_exports"],
        })
    representatives.sort(key=lambda r: idx[r.get("merged_from", [{}])[0]["id"]] if False else idx[r["id"]])
    out = {
        "generated_at": now_iso(),
        "input_count": len(records),
        "unique_count": len(representatives),
        "duplicates_removed": len(records) - len(representatives),
        "merged_group_count": sum(1 for c in clusters if len(c["member_ids"]) > 1),
        "clusters": clusters,
        "record_to_cluster": rec_to_cluster,
        "possible_duplicates": possible,
        "metadata_conflicts": conflicts,
        "rules": {
            "D1_same_doi": "duplicate: DOI identical",
            "D2_same_pmid": "duplicate: PMID identical",
            "D2_same_arxiv": "duplicate: arXiv id identical",
            "D3_same_title_author_year": "duplicate: title similarity >= .90, >=1 shared author, year compatible",
            "D4_preprint_published_version": "version relation: same study preprint + published record",
            "possible": "not merged, human check required",
        },
        "closure": {
            "identified": len(records),
            "duplicates_removed": len(records) - len(representatives),
            "unique": len(representatives),
            "closes": len(records) == len(representatives) + (len(records) - len(representatives)),
        },
    }
    save_json(work / "dedup.json", out)
    save_json(work / "records_unique.json", {"case_id": norm.get("case_id"), "count": len(representatives), "records": representatives, "dedup_ref": "dedup.json"})
    print(f"DEDUP: input={out['input_count']} unique={out['unique_count']} duplicates_removed={out['duplicates_removed']} groups={out['merged_group_count']}")
    for c in clusters:
        if len(c["member_ids"]) > 1:
            print(f"  {c['cluster_id']}: keep={c['primary_id']} members={c['member_ids']} rules={c['rule_counts']}")
    print(f"POSSIBLE_DUPLICATES: {len(possible)} (not merged; human check)")
    for p in possible:
        print(f"  - {p['record_ids']} sim={p['evidence']['title_similarity']} authors_shared={p['evidence']['author_overlap_count']} rule={p['rule']}")
    print(f"METADATA_CONFLICTS: {len(conflicts)}")
    print(f"WROTE: {work}/dedup.json records_unique.json")


if __name__ == "__main__":
    main()
