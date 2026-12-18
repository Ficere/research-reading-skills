#!/usr/bin/env python3
"""Freeze the known-relevant reference set (the coverage denominator).

  python3 refset.py --work /app/work

Reads work/inputs.json (or work/reference_candidates.json if you authored/curated one)
and writes work/reference_set.json with deduplicated, frozen entries:
  included[]    eligible known-relevant references (the denominator)
  unavailable[] withdrawn / retracted / full-text-unavailable (reported, not counted)
  excluded[]    explicitly excluded with a reason (not counted)
Deduplicates by identifier (DOI/PMID/PMCID/arXiv/OpenAlex/S2) then by title+year;
flags identifier conflicts.  Refuses a denominator derived from the search results
(E_REF_DENOMINATOR_FROM_RESULTS).

Optional work/reference_selection.json:
  {"exclude": [{"ref_id": "R004", "reason": "not relevant: wrong population"}]}
or per-item "include": false + "exclusion_reason" in work/reference_candidates.json.
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import qslib as Q
import ingest as IG


def load_candidates(work: Path):
    inputs = Q.read_json(work / "inputs.json")
    custom = Q.read_json(work / "reference_candidates.json")
    if custom is not None:
        if isinstance(custom, dict):
            items = custom.get("reference_candidates") or custom.get("references") or custom.get("known_relevant") or []
            origin = custom.get("origin") or {}
        else:
            items, origin = custom, {}
        cands = []
        for i, it in enumerate(items):
            if not isinstance(it, dict):
                continue
            rid = str(it.get("ref_id") or it.get("id") or f"R{i + 1:03d}")
            ref = IG.normalize_paper(it, rid, "work/reference_candidates.json", f"candidates[{i}]")
            # carry selection / provenance fields
            for k in ("include", "exclusion_reason", "source_locator", "source_quote", "self_check"):
                if k in it:
                    ref[k] = it[k]
            ref["inclusion_basis"] = str(it.get("inclusion_basis") or it.get("reason") or ref.get("inclusion_basis") or "").strip()
            ref["origin_file"] = str(it.get("origin_file") or "work/reference_candidates.json")
            cands.append(ref)
        origin_files = origin.get("files") or sorted({c.get("origin_file") for c in cands})
        from_results = bool(origin.get("derived_from_results") or origin.get("from_results"))
        role = str(origin.get("role") or "curated_reference_candidates")
    else:
        if not inputs:
            Q.die("work/inputs.json missing; run ingest.py first")
        cands = inputs.get("reference_candidates", [])
        ro = inputs.get("reference_origin", {})
        origin_files = ro.get("files", [])
        from_results = bool(ro.get("from_results"))
        role = str(ro.get("role") or "reference_set")
    return inputs or {}, cands, {"files": origin_files, "from_results": from_results, "role": role}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--work", default="/app/work")
    args = ap.parse_args()
    work = Path(args.work)
    inputs, cands, origin = load_candidates(work)
    if origin["from_results"] or any(x in origin["role"].lower() for x in ("record", "result", "hit")):
        Q.die("E_REF_DENOMINATOR_FROM_RESULTS: the reference set (coverage denominator) must not be derived "
              "from the search results. Use the organizer-provided known-relevant set, review/guideline "
              "reference list, or reference graph with an explicit inclusion basis.")
    if not cands:
        Q.die("no reference candidates found. Provide work/reference_candidates.json built from the supplied "
              "review/guideline/reference graph (title/identifiers, inclusion_basis, source_locator); never "
              "build the denominator from retrieval records.")
    selection = Q.read_json(work / "reference_selection.json", {}) or {}
    exclude_ids = {}
    for e in selection.get("exclude", []) or []:
        rid = e.get("ref_id") or e.get("id")
        if rid:
            exclude_ids[str(rid)] = str(e.get("reason") or "")
    include_ids = {str(x) for x in (selection.get("include") or [])}

    errors, warnings = [], []
    for c in cands:
        inc = c.get("include", True)
        if include_ids and c["ref_id"] not in include_ids:
            inc = False
        if c["ref_id"] in exclude_ids:
            inc = False
            c["exclusion_reason"] = exclude_ids[c["ref_id"]]
        c["_include"] = inc
        if not c.get("title") and not c.get("identifiers"):
            errors.append(f"{c['ref_id']}: no title and no identifier")
        if not c.get("inclusion_basis"):
            warnings.append(f"{c['ref_id']}: inclusion_basis empty")

    # dedup
    groups, order = {}, []
    for c in cands:
        key = None
        for k in ("doi", "pmid", "arxiv", "pmcid", "openalex", "s2"):
            if c["identifiers"].get(k):
                key = f"{k}:{c['identifiers'][k]}"
                break
        if not key:
            key = "title:" + Q.norm_title(c.get("title", "")) + "|" + str(c.get("year") or "")
        if not key or key == "title:|None":
            key = "id:" + c["ref_id"]
        groups.setdefault(key, []).append(c)
        if key not in order:
            order.append(key)

    eligible, unavailable, excluded, dup_groups = [], [], [], []
    for key in order:
        grp = groups[key]
        keep = next((g for g in grp if g.get("_include", True)), grp[0])
        if not keep.get("_include", True):
            for g in grp:
                excluded.append({"ref_id": g["ref_id"], "title": g.get("title", ""),
                                 "reason": g.get("exclusion_reason") or exclude_ids.get(g["ref_id"]) or "excluded by selection",
                                 "identifiers": g.get("identifiers", {})})
            continue
        merged = dict(keep)
        merged["identifiers"] = dict(keep.get("identifiers", {}))
        merged["merged_from"] = []
        for g in grp:
            if g is keep:
                continue
            merged["merged_from"].append({"ref_id": g["ref_id"], "identifiers": g.get("identifiers", {})})
            for k, v in g.get("identifiers", {}).items():
                merged["identifiers"].setdefault(k, v)
            if g.get("_include", True) is False:
                merged["merged_from"][-1]["excluded"] = True
        if len(grp) > 1:
            titles = [Q.norm_title(g.get("title", "")) for g in grp if g.get("title")]
            ratio = Q.seq_ratio(titles[0], titles[1]) if len(titles) >= 2 else 1.0
            conflict = ratio < 0.75
            if conflict:
                merged["identifier_conflict"] = True
                merged["conflict_detail"] = f"merged duplicates have different titles (similarity {ratio:.2f})"
            dup_groups.append({"key": key, "kept": keep["ref_id"],
                               "merged": [g["ref_id"] for g in grp if g is not keep],
                               "title_similarity": round(ratio, 3), "identifier_conflict": conflict})
        merged.pop("_include", None)
        merged.setdefault("unavailable", False)
        merged.setdefault("unavailable_reason", "")
        merged["ref_id"] = keep["ref_id"]
        if merged.get("unavailable"):
            unavailable.append(merged)
        else:
            eligible.append(merged)

    if not eligible and not unavailable:
        errors.append("reference set is empty after selection/dedup")
    if errors:
        for e in errors:
            print("ERROR:", e)
        Q.die("E_REF_INVALID: reference set validation failed")

    # renumber eligible/unavailable in original input order (first-appearance in candidates)
    rank = {c["ref_id"]: i for i, c in enumerate(cands)}
    eligible.sort(key=lambda r: rank.get(r["ref_id"], 1e9))
    unavailable.sort(key=lambda r: rank.get(r["ref_id"], 1e9))
    frozen = {
        "schema": "frozen-reference-set/v1",
        "set_id": "REF-" + Q.sha256_text("|".join(r["ref_id"] + ":" + Q.norm_title(r.get("title", "")) for r in eligible + unavailable))[:12],
        "version": "frozen-1",
        "frozen_at": Q.now(),
        "origin": origin,
        "counts": {
            "candidates": len(cands),
            "included_total": len(eligible) + len(unavailable),
            "eligible": len(eligible),
            "unavailable": len(unavailable),
            "excluded": len(excluded),
            "duplicates_merged": len(dup_groups),
            "denominator": len(eligible),
        },
        "denominator_note": "coverage denominator = eligible known-relevant references (included, not withdrawn/"
                            "unavailable/excluded). Unavailable records are reported separately and never counted as misses.",
        "included": eligible,
        "unavailable": unavailable,
        "excluded": excluded,
        "duplicate_groups": dup_groups,
        "warnings": warnings,
    }
    frozen["sha256"] = Q.sha256_text(Q.json.dumps({k: frozen[k] for k in ("included", "unavailable", "excluded")}, sort_keys=True, ensure_ascii=False))
    Q.write_json(work / "reference_set.json", frozen)
    print(f"REFSET OK: set={frozen['set_id']} eligible={len(eligible)} unavailable={len(unavailable)} "
          f"excluded={len(excluded)} duplicates_merged={len(dup_groups)}")
    for w in warnings:
        print("  WARN:", w)
    for d in dup_groups:
        print(f"  dedup: {d['key']} kept={d['kept']} merged={d['merged']} "
              f"title_sim={d['title_similarity']} conflict={d['identifier_conflict']}")


if __name__ == "__main__":
    main()
