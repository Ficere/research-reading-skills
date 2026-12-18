#!/usr/bin/env python3
"""Compute reference-set coverage per import state (deterministic, re-runnable).

  python3 coverage.py --work /app/work

Matching rules (in order):
  1. shared normalised identifier (DOI/PMID/PMCID/arXiv/OpenAlex/S2)
  2. identical normalised title (+/- 1 year)
  3. fuzzy title: SequenceMatcher >= 0.92, or token Jaccard >= 0.8 with ratio >= 0.65
     (+/- 0 year, compatible first-author surname)
  4. manual adjudication from work/adjudications.json ({ref_id|ref_title, record_id|record_title,
     decision: match|no_match, reason})
Coverage(state) = #eligible refs with >=1 matching record available at that state / #eligible refs.
The denominator is the frozen reference set, never the retrieved records.

Writes work/coverage.json, work/hit_matrix.json, work/candidates.json.
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import qslib as Q


def load_adjudications(work, inputs, refset):
    raw = Q.read_json(work / "adjudications.json", {}) or {}
    items = raw.get("adjudications") if isinstance(raw, dict) else raw
    out, warns = {}, []
    refs = refset.get("included", []) + refset.get("unavailable", [])
    recs = inputs.get("records", [])
    for it in items or []:
        if not isinstance(it, dict):
            continue
        reason = str(it.get("reason") or "").strip()
        decision = it.get("decision")
        if decision not in ("match", "no_match"):
            warns.append(f"adjudication decision invalid: {decision!r}")
            continue
        if len(reason) < 10:
            warns.append(f"adjudication without a substantive reason ignored: {it}")
            continue
        ref = None
        if it.get("ref_id"):
            ref = next((r for r in refs if r["ref_id"] == it["ref_id"]), None)
        if ref is None and it.get("ref_title"):
            nt = Q.norm_title(it["ref_title"])
            ref = next((r for r in refs if Q.norm_title(r.get("title", "")) == nt), None)
        rec = None
        if it.get("record_id"):
            rec = next((r for r in recs if r["record_id"] == it["record_id"]), None)
        if rec is None and it.get("record_title"):
            nt = Q.norm_title(it["record_title"])
            rec = next((r for r in recs if Q.norm_title(r.get("title", "")) == nt), None)
        if ref is None or rec is None:
            warns.append(f"adjudication not resolvable: ref={it.get('ref_id') or it.get('ref_title')!r} "
                         f"record={it.get('record_id') or it.get('record_title')!r}")
            continue
        out[(ref["ref_id"], rec["record_id"])] = {"decision": decision, "reason": reason,
                                                  "reviewer": it.get("reviewer", "agent")}
    return out, warns


def match_pair(ref, rec, adjud):
    adj = adjud.get((ref["ref_id"], rec["record_id"]))
    if adj:
        if adj["decision"] == "match":
            return ("adjudicated", "manual", adj["reason"])
        return None
    m = Q.match_ref_record(ref, rec)
    if m:
        return m
    return None


def build_candidates(inputs):
    groups, order = {}, []
    for r in inputs.get("records", []):
        key = None
        for k in ("doi", "pmid", "arxiv", "pmcid", "openalex", "s2"):
            if r.get("identifiers", {}).get(k):
                key = f"{k}:{r['identifiers'][k]}"; break
        if not key:
            key = "title:" + Q.norm_title(r.get("title", "")) + "|" + str(r.get("year") or "")
        if not key or key == "title:|None":
            key = "rec:" + r["record_id"]
        groups.setdefault(key, []).append(r)
        if key not in order:
            order.append(key)
    cands = []
    for i, key in enumerate(order):
        grp = groups[key]
        best = max(grp, key=lambda x: len(x.get("title") or ""))
        cand = {
            "candidate_id": f"C{i + 1:03d}",
            "title": best.get("title", ""),
            "authors": best.get("authors", [])[:6],
            "year": best.get("year"),
            "venue": best.get("venue", ""),
            "identifiers": {},
            "sources": sorted({r.get("source") for r in grp if r.get("source")}),
            "query_ids": sorted({r.get("query_id") for r in grp if r.get("query_id")}),
            "states": sorted({r.get("state_id") for r in grp if r.get("state_id")}),
            "record_ids": [r["record_id"] for r in grp],
            "rank": min([r["rank"] for r in grp if r.get("rank") is not None], default=None),
            "score": max([r["score"] for r in grp if r.get("score") is not None], default=None),
            "in_reference_set": [],
            "candidate_match_methods": [],
        }
        for r in grp:
            for k, v in r.get("identifiers", {}).items():
                cand["identifiers"].setdefault(k, v)
        cands.append(cand)
    return cands


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--work", default="/app/work")
    args = ap.parse_args()
    work = Path(args.work)
    inputs = Q.read_json(work / "inputs.json")
    refset = Q.read_json(work / "reference_set.json")
    if not inputs or not refset:
        Q.die("work/inputs.json and work/reference_set.json are required (run ingest.py and refset.py)")
    adjud, adj_warnings = load_adjudications(work, inputs, refset)
    states = Q.ordered_states(inputs)
    eligible = refset.get("included", [])
    records = inputs.get("records", [])
    smap = Q.state_order_map(inputs)
    warnings = list(adj_warnings)
    for r in records:
        if r.get("state_id") not in smap:
            warnings.append(f"record {r['record_id']} has unknown state {r.get('state_id')!r}; assigned to first state")
            r["state_id"] = states[0]["state_id"]
    if len(states) > 1:
        orders = [s["order"] for s in states]
        if len(set(orders)) != len(orders):
            warnings.append("duplicate state orders; ordering by list position")

    def hit_for(ref, rec, available_ids):
        if rec["record_id"] not in available_ids:
            return None
        return match_pair(ref, rec, adjud)

    state_rows = []
    per_ref_state = {r["ref_id"]: {} for r in eligible}
    first_hit = {}
    for s in states:
        sid = s["state_id"]
        avail_recs = Q.records_available(inputs, sid)
        avail_ids = {r["record_id"] for r in avail_recs}
        qs_avail = Q.queries_available(inputs, sid)
        prev = [x for x in states if x["order"] < s["order"]]
        prev_ids = set()
        if prev:
            prev_ids = {r["record_id"] for r in Q.records_available(inputs, prev[-1]["state_id"])}
        added = [r for r in avail_recs if r["record_id"] not in prev_ids]
        hits = 0
        new_hits = []
        for ref in eligible:
            matched = []
            for rec in avail_recs:
                m = match_pair(ref, rec, adjud)
                if m:
                    matched.append({"record_id": rec["record_id"], "title": rec.get("title", ""),
                                    "source": rec.get("source"), "query_id": rec.get("query_id"),
                                    "state_id": rec.get("state_id"), "method": m[0],
                                    "confidence": m[1], "detail": m[2]})
            per_ref_state[ref["ref_id"]][sid] = {"status": "hit" if matched else "miss",
                                                 "matched": matched}
            if matched:
                hits += 1
                if ref["ref_id"] not in first_hit:
                    first_hit[ref["ref_id"]] = {"state_id": sid, "matches": matched}
                    new_hits.append({"ref_id": ref["ref_id"], "title": ref.get("title", ""),
                                     "record_ids": [m["record_id"] for m in matched],
                                     "sources": sorted({m["source"] for m in matched if m["source"]}),
                                     "query_ids": sorted({m["query_id"] for m in matched if m["query_id"]})})
        denom = len(eligible)
        cov = (hits / denom) if denom else 0.0
        state_rows.append({
            "state_id": sid, "label": s.get("label", sid), "order": s.get("order"),
            "description": s.get("description", ""),
            "records_available": len(avail_recs), "records_added": len(added),
            "queries_available": [q["query_id"] for q in qs_avail],
            "queries_new": [q["query_id"] for q in Q.queries_at_state(inputs, sid)],
            "hits": hits, "misses": denom - hits, "eligible": denom,
            "coverage": round(cov, 6), "coverage_percent": round(cov * 100, 2),
            "new_hits": new_hits,
        })

    final_state = state_rows[-1]["state_id"] if state_rows else None
    # first-hit attribution
    by_source, by_query = {}, {}
    attributed_refs = set()
    for ref_id, fh in first_hit.items():
        srcs = sorted({m["source"] for m in fh["matches"] if m.get("source") and m["source"] != "unspecified"})
        qids = sorted({m["query_id"] for m in fh["matches"] if m.get("query_id")})
        for src in srcs:
            by_source[src] = by_source.get(src, 0) + 1
        for qid in qids:
            by_query[qid] = by_query.get(qid, 0) + 1
        if srcs or qids:
            attributed_refs.add(ref_id)
    unattributed = [r["ref_id"] for r in eligible if r["ref_id"] in first_hit and r["ref_id"] not in attributed_refs]

    cov_doc = {
        "schema": "coverage/v1",
        "case_id": inputs.get("case_id"),
        "generated_at": Q.now(),
        "reference_set": {"set_id": refset.get("set_id"), "sha256": refset.get("sha256"),
                          "eligible": len(eligible), "unavailable": len(refset.get("unavailable", [])),
                          "included_total": len(eligible) + len(refset.get("unavailable", [])),
                          "excluded": len(refset.get("excluded", []))},
        "research_question": inputs.get("research_question", ""),
        "matching_rules": [
            "identifier: exact match on normalised DOI / PMID / PMCID / arXiv / OpenAlex / S2",
            "title_exact: identical normalised title with compatible year (+/-1)",
            "title_fuzzy: SequenceMatcher >= 0.92 or (token Jaccard >= 0.8 and ratio >= 0.65), same year, compatible first-author surname",
            "adjudicated: manual decision in work/adjudications.json with a reason",
        ],
        "adjudications_applied": len(adjud),
        "states": state_rows,
        "final_state": final_state,
        "final": state_rows[-1] if state_rows else {"hits": 0, "misses": 0, "eligible": len(eligible), "coverage": 0.0},
        "first_hit_attribution": {"by_source": by_source, "by_query": by_query,
                                  "unattributed_refs": unattributed,
                                  "note": "By source/query counts unique references whose FIRST hit came from "
                                          "a matched record from that source/query; a reference may be counted "
                                          "under several sources when it was found by more than one."},
        "unavailable": [{"ref_id": r["ref_id"], "title": r.get("title", ""),
                         "reason": r.get("unavailable_reason", "")} for r in refset.get("unavailable", [])],
        "warnings": warnings,
    }
    Q.write_json(work / "coverage.json", cov_doc)

    rows = []
    for ref in eligible:
        row = {"ref_id": ref["ref_id"], "title": ref.get("title", ""), "year": ref.get("year"),
               "identifiers": ref.get("identifiers", {}),
               "first_state": (first_hit.get(ref["ref_id"]) or {}).get("state_id"),
               "final_status": per_ref_state[ref["ref_id"]][final_state]["status"] if final_state else "miss",
               "per_state": {}}
        for s in states:
            st = per_ref_state[ref["ref_id"]][s["state_id"]]
            row["per_state"][s["state_id"]] = {
                "status": st["status"],
                "matched_record_ids": [m["record_id"] for m in st["matched"]],
                "methods": sorted({m["method"] for m in st["matched"]}),
                "sources": sorted({m["source"] for m in st["matched"] if m.get("source")}),
                "query_ids": sorted({m["query_id"] for m in st["matched"] if m.get("query_id")}),
            }
        rows.append(row)
    Q.write_json(work / "hit_matrix.json", {
        "case_id": inputs.get("case_id"), "generated_at": Q.now(),
        "states": [s["state_id"] for s in states], "state_labels": {s["state_id"]: s.get("label", s["state_id"]) for s in states},
        "eligible": len(eligible), "rows": rows,
        "unavailable": [r["ref_id"] for r in refset.get("unavailable", [])],
    })

    cands = build_candidates(inputs)
    # annotate candidates with matched refs (from final state)
    rec_to_refs = {}
    for ref_id, fh in first_hit.items():
        for m in fh["matches"]:
            rec_to_refs.setdefault(m["record_id"], set()).add(ref_id)
    for c in cands:
        refs_found = set()
        for rid in c["record_ids"]:
            refs_found |= rec_to_refs.get(rid, set())
        c["in_reference_set"] = sorted(refs_found)
    Q.write_json(work / "candidates.json", {
        "case_id": inputs.get("case_id"), "generated_at": Q.now(),
        "note": "Deduplicated retrieved records across all supplied import states. in_reference_set lists "
                "eligible reference ids matched by this candidate (identifier/title/adjudication).",
        "count": len(cands), "candidates": cands,
    })

    final = state_rows[-1] if state_rows else {}
    print(f"COVERAGE OK: states={len(state_rows)} final={final.get('state_id')} "
          f"hits={final.get('hits')}/{final.get('eligible')} coverage={final.get('coverage_percent')}% "
          f"candidates={len(cands)} adjudications={len(adjud)}")
    for w in warnings:
        print("  WARN:", w)


if __name__ == "__main__":
    main()
