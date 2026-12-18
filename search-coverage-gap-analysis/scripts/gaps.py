#!/usr/bin/env python3
"""Classify every missed reference with actionable, evidence-bearing causes.

  python3 gaps.py --work /app/work

For each import state every eligible reference that is not hit gets a category from
work/adjudications.json (optional overrides) or deterministic rules over the queries
actually executed up to that state:
  synonym_or_term_gap, field_restriction, time_window_cutoff, source_not_indexed,
  record_identifier_anomaly, record_unavailable, not_retrieved_unknown.
Each miss records concrete evidence (queries checked, fields, date windows, sources,
missing/overlapping terms, reference identifiers) and a next_action.  Overrides in
work/attribution_overrides.json must name a residual miss, a valid category, a reason
(>=20 chars) and concrete evidence; overrides never drop the computed evidence.

Writes work/attribution.json (and work/misses.json for the final state).
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import qslib as Q

GENERIC_REASON_WORDS = {"database", "keyword", "keywords", "query", "search", "not found", "unknown", "bad"}


def load_overrides(work):
    raw = Q.read_json(work / "attribution_overrides.json", {}) or {}
    items = raw.get("overrides") if isinstance(raw, dict) else raw
    return items or []


def classify(ref, state_queries, state_id):
    ref_tokens = set(Q.title_tokens(ref.get("title", ""))) | set(Q.tokens(ref.get("abstract", "") or ""))
    q_infos = []
    for q in state_queries:
        qt = set(Q.tokens(q.get("expression", "")))
        q_infos.append({"query_id": q["query_id"], "tokens": qt, "fields": q.get("fields", ["unspecified"]),
                        "source": q.get("source", "unspecified"),
                        "date_from": q.get("date_from"), "date_to": q.get("date_to"),
                        "expression": q.get("expression", "")})
    all_q_tokens = set()
    for qi in q_infos:
        all_q_tokens |= qi["tokens"]
    overlap = sorted(ref_tokens & all_q_tokens)
    missing = sorted(ref_tokens - all_q_tokens)
    overlap_ratio = len(overlap) / max(1, len(ref_tokens))
    fields_union = sorted({f for qi in q_infos for f in qi["fields"]})
    restricted = all(qi["fields"] and qi["fields"] != ["all"]
                     and not (set(qi["fields"]) - {"title", "keyword", "keywords", "ti"}) for qi in q_infos)
    year = ref.get("year")
    date_restricted = any(qi["date_from"] or qi["date_to"] for qi in q_infos)
    covering = [qi["query_id"] for qi in q_infos
                if year is None or ((qi["date_from"] is None or year >= qi["date_from"]) and
                                    (qi["date_to"] is None or year <= qi["date_to"]))]
    excluded_by_time = bool(year and date_restricted and not covering)
    queried_sources = sorted({qi["source"] for qi in q_infos if qi["source"] != "unspecified"})
    ref_sources = ref.get("indexed_in") or ref.get("databases") or ref.get("sources") or []
    if isinstance(ref_sources, str):
        ref_sources = [ref_sources]
    ref_sources = [str(s) for s in ref_sources if s]
    source_not_indexed = bool(ref_sources and queried_sources and
                              not ({s.lower() for s in ref_sources} & {s.lower() for s in queried_sources}))
    ids = ref.get("identifiers", {})
    valid_ids = {k: v for k, v in ids.items() if k in ("doi", "pmid", "pmcid", "arxiv", "openalex", "s2")}
    invalid_ids = {k: v for k, v in ids.items() if k not in ("doi", "pmid", "pmcid", "arxiv", "openalex", "s2", "url")}
    strong_anomaly = bool(ref.get("identifier_conflict") or invalid_ids or ref.get("identifier_anomaly"))
    weak_anomaly = not valid_ids
    ref_label = ref.get("title") or ref["ref_id"]

    scores = {}
    if strong_anomaly:
        scores["record_identifier_anomaly"] = 5.0
    if excluded_by_time:
        scores["time_window_cutoff"] = 4.0
    if restricted and (missing or ref.get("abstract")):
        scores["field_restriction"] = 3.2
        # stronger when a query term exists only in the reference abstract
        abs_tokens = set(Q.tokens(ref.get("abstract", "") or "")) - set(Q.title_tokens(ref.get("title", "")))
        if abs_tokens & all_q_tokens:
            scores["field_restriction"] = 3.8
    if missing and overlap_ratio < 0.5:
        scores["synonym_or_term_gap"] = 3.0 + (0.5 if overlap_ratio == 0 else 0.0)
    if source_not_indexed:
        scores["source_not_indexed"] = 2.5
    if weak_anomaly:
        scores["record_identifier_anomaly"] = max(scores.get("record_identifier_anomaly", 0), 2.0)
    if not scores:
        scores["not_retrieved_unknown"] = 0.5
    category = sorted(scores.items(), key=lambda kv: (-kv[1], Q.MISS_CATEGORIES.index(kv[0])))[0][0]

    evidence = {
        "state_id": state_id,
        "queries_checked": [qi["query_id"] for qi in q_infos],
        "fields": fields_union,
        "fields_restricted_to_non_abstract": restricted,
        "date_windows": [{"query_id": qi["query_id"], "from": qi["date_from"], "to": qi["date_to"]} for qi in q_infos],
        "date_window_excludes_ref": excluded_by_time,
        "covering_queries_by_date": covering,
        "sources": queried_sources,
        "reference_sources": ref_sources,
        "missing_terms": missing[:12],
        "overlapping_terms": overlap[:12],
        "overlap_ratio": round(overlap_ratio, 3),
        "ref_year": year,
        "ref_identifiers": valid_ids,
        "invalid_identifiers": invalid_ids,
        "identifier_conflict": bool(ref.get("identifier_conflict")),
    }
    qids = ", ".join(evidence["queries_checked"]) or "(none)"
    if category == "record_identifier_anomaly":
        why = (f"Reference identifiers are abnormal (invalid: {invalid_ids or 'none'}, "
               f"conflict flag={evidence['identifier_conflict']}, valid ids={valid_ids or 'none'}); the "
               f"record cannot be aligned by identifier or title against the retrieved records of state {state_id}.")
        next_action = ("Resolve the identifier (find the canonical DOI/PMID from the supplied review or publisher "
                       "record), re-import/normalise the record, then re-run the match; record the decision.")
        conf = "medium" if not strong_anomaly else "high"
    elif category == "time_window_cutoff":
        wins = "; ".join(f"{w['query_id']}:{w['from']}-{w['to']}" for w in evidence["date_windows"])
        why = (f"Reference year {year} is outside every date window used up to state {state_id} "
               f"({wins}); no query could return it even if terms matched.")
        next_action = (f"Re-run the term-compatible queries without the lower/upper date bound (or extend the "
                       f"window to include {year}) and record the added hits.")
        conf = "high"
    elif category == "field_restriction":
        why = (f"All queries up to state {state_id} restrict the searched fields to {fields_union}; the "
               f"distinctive terms {missing[:5]} are not covered by the searched field, so a title-only/field-"
               f"restricted query cannot retrieve it.")
        next_action = ("Re-run the queries on wider fields (title+abstract, or all fields) with the missing "
                       f"terms {missing[:5]} and record the added hits.")
        conf = "medium"
    elif category == "synonym_or_term_gap":
        why = (f"Queries up to state {state_id} ({qids}) do not contain the distinctive reference terms "
               f"{missing[:6]} (term overlap {len(overlap)}/{len(ref_tokens)}); the reference expression lacks "
               f"the synonyms/orthographic variants needed to retrieve '{ref_label}'.")
        next_action = (f"Add a query using the missing terms/synonyms {missing[:6]}"
                       + (f" over sources {queried_sources}" if queried_sources else "") + " and record the added hits.")
        conf = "medium"
    elif category == "source_not_indexed":
        why = (f"The reference is recorded as indexed in {ref_sources}, while queries up to state {state_id} "
               f"only queried {queried_sources}; the source covering this reference was not searched.")
        next_action = f"Query the missing source(s) {ref_sources} with the reference terms and record the added hits."
        conf = "medium"
    elif category == "record_unavailable":
        why = f"Reference is flagged unavailable/withdrawn: {ref.get('unavailable_reason', '')}."
        next_action = "Keep excluded from the eligible denominator; report as unavailable, do not count as a coverage miss."
        conf = "high"
    else:
        why = (f"Queries up to state {state_id} ({qids}) overlap the reference terms {overlap[:6]} "
               f"(ratio {overlap_ratio:.2f}) and no time/field/source/identifier rule explains the miss; "
               f"the cause is not determinable from the supplied query log and records.")
        next_action = (f"Manually inspect the raw exports for '{ref_label}' (check truncation, deleted records, "
                       f"missing metadata) and record the finding before designing a query.")
        conf = "low"
    return {
        "ref_id": ref["ref_id"], "title": ref.get("title", ""), "year": ref.get("year"),
        "identifiers": ref.get("identifiers", {}),
        "category": category, "category_label": Q.CATEGORY_LABELS[category],
        "evidence": evidence, "why": why, "next_action": next_action,
        "confidence": conf, "requires_review": category == "not_retrieved_unknown",
        "override": False,
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--work", default="/app/work")
    args = ap.parse_args()
    work = Path(args.work)
    inputs = Q.read_json(work / "inputs.json")
    refset = Q.read_json(work / "reference_set.json")
    cov = Q.read_json(work / "coverage.json")
    hm = Q.read_json(work / "hit_matrix.json")
    if not (inputs and refset and cov and hm):
        Q.die("run ingest.py, refset.py and coverage.py before gaps.py")
    states = Q.ordered_states(inputs)
    eligible = refset.get("included", [])
    ref_by_id = {r["ref_id"]: r for r in eligible}
    rows = {r["ref_id"]: r for r in hm["rows"]}
    final_state = cov["final_state"]

    overrides = load_overrides(work)
    ov_by_ref = {}
    errors = []
    for o in overrides:
        if not isinstance(o, dict):
            continue
        rid = o.get("ref_id")
        if rid not in ref_by_id:
            errors.append(f"override references unknown/eligible-miss ref_id {rid!r}")
            continue
        row = rows.get(rid, {})
        if row.get("final_status") != "miss":
            errors.append(f"override for {rid} but that reference is not a residual miss")
            continue
        cat = o.get("category")
        if cat not in Q.MISS_CATEGORIES:
            errors.append(f"override for {rid}: invalid category {cat!r}")
            continue
        why = str(o.get("why") or "").strip()
        if len(why) < 20:
            errors.append(f"override for {rid}: why must be concrete (>=20 chars)")
            continue
        ev = o.get("evidence")
        if not isinstance(ev, dict) or not any(k in ev for k in ("queries_checked", "queries", "fields",
                                                                 "date_windows", "sources", "missing_terms", "identifiers")):
            errors.append(f"override for {rid}: evidence must name concrete queries/fields/date_windows/sources/"
                          f"missing_terms/identifiers")
            continue
        ov_by_ref[rid] = o
    if errors:
        for e in errors:
            print("ERROR:", e)
        Q.die("E_OVERRIDE_INVALID: attribution overrides failed validation")

    all_per_state, residual, resolved_later = {}, [], []
    state_cat_counts = {}
    for s in states:
        sid = s["state_id"]
        q_state = Q.queries_available(inputs, sid)
        entries = []
        for ref in eligible:
            st = rows[ref["ref_id"]]["per_state"].get(sid, {"status": "miss"})
            if st.get("status") == "hit":
                continue
            e = classify(ref, q_state, sid)
            later = [s2["state_id"] for s2 in states
                     if s2["order"] > s["order"] and rows[ref["ref_id"]]["per_state"].get(s2["state_id"], {}).get("status") == "hit"]
            if later:
                e["resolved_in_state"] = later[0]
                e["transient"] = True
            if ref["ref_id"] in ov_by_ref:
                o = ov_by_ref[ref["ref_id"]]
                e["computed_category"] = e["category"]
                e["category"] = o["category"]
                e["category_label"] = Q.CATEGORY_LABELS[o["category"]]
                e["why"] = o["why"].strip()
                e["next_action"] = o.get("next_action") or e["next_action"]
                e["evidence"].update(o["evidence"])
                e["evidence"]["override_note"] = o["why"].strip()
                e["override"] = True
                e["requires_review"] = bool(o.get("requires_review", False))
                if o.get("confidence") in ("high", "medium", "low"):
                    e["confidence"] = o["confidence"]
            entries.append(e)
        all_per_state[sid] = entries
        state_cat_counts[sid] = {}
        for e in entries:
            state_cat_counts[sid][e["category"]] = state_cat_counts[sid].get(e["category"], 0) + 1
        if sid == final_state:
            residual = entries
        else:
            for e in entries:
                if e.get("resolved_in_state"):
                    resolved_later.append({
                        "ref_id": e["ref_id"], "title": e["title"],
                        "first_miss_state": sid, "resolved_in_state": e["resolved_in_state"],
                        "category_at_miss": e["category"],
                        "evidence": {"missing_terms": e["evidence"]["missing_terms"],
                                     "queries_checked": e["evidence"]["queries_checked"],
                                     "date_windows": e["evidence"]["date_windows"],
                                     "fields": e["evidence"]["fields"]},
                        "note": "Missed at this state and hit after a later import state; kept for the audit trail.",
                    })

    final_counts = {}
    for e in residual:
        final_counts[e["category"]] = final_counts.get(e["category"], 0) + 1
    out = {
        "schema": "miss-attribution/v1",
        "case_id": inputs.get("case_id"),
        "generated_at": Q.now(),
        "final_state": final_state,
        "eligible": len(eligible),
        "residual_misses": residual,
        "residual_count": len(residual),
        "per_state": all_per_state,
        "resolved_later": resolved_later,
        "categories_summary": {"final": final_counts, "per_state": state_cat_counts},
        "overrides_applied": len(ov_by_ref),
        "category_labels": Q.CATEGORY_LABELS,
    }
    Q.write_json(work / "attribution.json", out)
    Q.write_json(work / "misses.json", {
        "case_id": inputs.get("case_id"), "final_state": final_state,
        "eligible": len(eligible), "residual_count": len(residual),
        "misses": residual, "categories_summary": final_counts,
    })
    print(f"GAPS OK: final_state={final_state} residual_misses={len(residual)} "
          f"categories={final_counts} overrides={len(ov_by_ref)} resolved_later={len(resolved_later)}")
    for e in residual:
        print(f"  {e['ref_id']} [{e['category']}] {e['title'][:70]} | next: {e['next_action'][:90]}")


if __name__ == "__main__":
    main()
