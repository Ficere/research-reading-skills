#!/usr/bin/env python3
"""Evaluate supplementary retrieval iterations (marginal gain, stop rule, next queries).

  python3 supplement.py --work /app/work

Only organizer-local incremental import states are used: no live remote search is
performed. For every state transition it compares coverage / new hits / added records,
so a supplementary round only counts as a gain when NEW records actually add NEW hits.
A plan in work/supplement_plan.json proposes targeted follow-up queries for residual
misses; they are recorded as PROPOSED (not executed) unless their query_id appears in
the supplied query log of a later state.

Writes work/supplement_log.json.
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import qslib as Q


def load_plan(work, residual_ids, executed_qids):
    raw = Q.read_json(work / "supplement_plan.json", None)
    if raw is None:
        return [], []
    items = raw.get("proposed_queries") or raw.get("queries") or raw.get("supplements") if isinstance(raw, dict) else raw
    errors, plan = [], []
    for i, it in enumerate(items or []):
        if not isinstance(it, dict):
            continue
        qid = str(it.get("query_id") or f"NEXT-{i + 1}")
        expr = str(it.get("expression") or it.get("query") or "").strip()
        targets = [str(x) for x in (it.get("targets_misses") or it.get("targets") or [])]
        rationale = str(it.get("rationale") or it.get("reason") or "").strip()
        cat = it.get("category_targeted")
        status = str(it.get("status") or "proposed_not_executed")
        if not expr:
            errors.append(f"plan query {qid}: expression is empty")
        if not targets:
            errors.append(f"plan query {qid}: targets_misses is empty")
        for t in targets:
            if t not in residual_ids:
                errors.append(f"plan query {qid}: target {t} is not a residual miss")
        if len(rationale) < 20:
            errors.append(f"plan query {qid}: rationale must be concrete (>=20 chars)")
        if cat not in Q.MISS_CATEGORIES:
            errors.append(f"plan query {qid}: category_targeted must be one of {Q.MISS_CATEGORIES}")
        if status == "executed" and qid not in executed_qids:
            errors.append(f"plan query {qid}: marked executed but query_id is not in the supplied query log "
                          f"(cannot claim execution without organizer-local records)")
        plan.append({
            "query_id": qid, "expression": expr,
            "source": it.get("source") or it.get("database") or "unspecified",
            "fields": it.get("fields") or ["unspecified"],
            "date_from": it.get("date_from"), "date_to": it.get("date_to"),
            "targets_misses": targets, "category_targeted": cat,
            "rationale": rationale, "status": status,
        })
    return plan, errors


def auto_suggestion(i, miss):
    ev = miss["evidence"]
    cat = miss["category"]
    if cat == "synonym_or_term_gap":
        terms = ev.get("missing_terms") or []
        expr = " OR ".join(f'"{t}"' for t in terms[:6]) if terms else f'"{miss["title"]}"'
        fields = ["title", "abstract"]
        src = (ev.get("sources") or ["unspecified"])[0]
    elif cat == "time_window_cutoff":
        expr = miss["title"] or f'"{miss["title"]}"'
        fields = ["title", "abstract"]
        src = (ev.get("sources") or ["unspecified"])[0]
    elif cat == "field_restriction":
        terms = ev.get("missing_terms") or []
        expr = " OR ".join(f'"{t}"' for t in terms[:6]) if terms else f'"{miss["title"]}"'
        fields = ["title", "abstract"]
        src = (ev.get("sources") or ["unspecified"])[0]
    elif cat == "source_not_indexed":
        expr = f'"{miss["title"]}"'
        fields = ["title", "abstract"]
        src = ",".join(ev.get("reference_sources") or ["unspecified"])
    else:
        return None
    return {
        "query_id": f"AUTO-{i:02d}", "expression": expr, "source": src, "fields": fields,
        "date_from": 1900 if cat == "time_window_cutoff" else None,
        "date_to": 2100 if cat == "time_window_cutoff" else None,
        "targets_misses": [miss["ref_id"]], "category_targeted": cat,
        "rationale": f"Targets the {cat} attribution of {miss['ref_id']} with the concrete evidence terms "
                     f"from the miss record (auto-suggested from attribution; not executed).",
        "status": "proposed_not_executed", "source_origin": "auto_suggested_from_attribution",
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--work", default="/app/work")
    args = ap.parse_args()
    work = Path(args.work)
    inputs = Q.read_json(work / "inputs.json")
    cov = Q.read_json(work / "coverage.json")
    att = Q.read_json(work / "attribution.json")
    if not (inputs and cov and att):
        Q.die("run ingest.py, refset.py, coverage.py and gaps.py before supplement.py")
    states = cov["states"]
    residual = att["residual_misses"]
    residual_ids = {m["ref_id"] for m in residual}
    executed_qids = {q["query_id"] for q in inputs.get("queries", [])}

    iterations = []
    for prev, cur in zip(states, states[1:]):
        added_records = cur["records_added"]
        added_hits = len(cur["new_hits"])
        if added_hits > 0 and added_records == 0:
            Q.die(f"E_INCONSISTENT: state {cur['state_id']} reports {added_hits} new hits without new records")
        detail = []
        for nh in cur["new_hits"]:
            detail.append({"ref_id": nh["ref_id"], "title": nh["title"],
                           "record_ids": nh["record_ids"], "sources": nh["sources"],
                           "query_ids": nh["query_ids"]})
        iterations.append({
            "from_state": prev["state_id"], "to_state": cur["state_id"],
            "new_queries": cur["queries_new"], "added_records": added_records,
            "added_hits": added_hits, "new_hits_detail": detail,
            "coverage_before": prev["coverage"], "coverage_before_percent": prev["coverage_percent"],
            "coverage_after": cur["coverage"], "coverage_after_percent": cur["coverage_percent"],
            "marginal_gain_refs": added_hits,
            "marginal_hit_rate": round(added_hits / added_records, 4) if added_records else 0.0,
            "marginal_hits_per_new_query": round(added_hits / len(cur["queries_new"]), 3) if cur["queries_new"] else 0.0,
            "zero_new_records": added_records == 0,
            "zero_marginal_gain": added_hits == 0,
            "note": ("No new records were imported in this iteration; coverage cannot increase." if added_records == 0
                     else ("New records were imported but added no new reference hits." if added_hits == 0
                           else f"{added_hits} new reference hit(s) from {added_records} newly imported record(s).")),
        })

    plan, plan_errors = load_plan(work, residual_ids, executed_qids)
    if plan_errors:
        for e in plan_errors:
            print("ERROR:", e)
        Q.die("E_PLAN_INVALID: supplement plan failed validation")

    planned_targets = {t for p in plan if p["status"] != "executed" for t in p["targets_misses"]}
    auto = []
    for i, m in enumerate(residual):
        if m["ref_id"] in planned_targets:
            continue
        s = auto_suggestion(i, m)
        if s:
            auto.append(s)
    proposed = plan + auto

    # stop rule
    final = states[-1] if states else {}
    cats = sorted({m["category"] for m in residual})
    budget = inputs.get("budget") if isinstance(inputs.get("budget"), dict) else {}
    query_budget = budget.get("query_budget") or budget.get("max_queries") or inputs.get("query_budget")
    used_queries = len(inputs.get("queries", []))
    stop_criteria = [
        "all eligible references in the frozen reference set are covered",
        "a supplementary import state adds 0 new reference hits (zero marginal gain)",
        "no further organizer-local import state is available (no live remote search)",
        "remaining misses are not search-addressable (identifier anomaly / unavailable / manual review only)",
        "query budget exhausted (if a budget is supplied)",
    ]
    if not residual:
        stop = {"code": "complete", "reason": "All eligible references are covered; no further supplement needed.",
                "residual_count": 0}
    elif isinstance(query_budget, (int, float)) and used_queries >= query_budget:
        stop = {"code": "budget_exhausted",
                "reason": f"Query budget reached ({used_queries}/{query_budget}); residual misses require manual follow-up.",
                "residual_count": len(residual)}
    elif residual and all(m["category"] in ("record_identifier_anomaly", "record_unavailable", "not_retrieved_unknown")
                          for m in residual) and not any(i["added_hits"] > 0 for i in iterations[-1:]):
        stop = {"code": "residual_not_search_addressable",
                "reason": "Residual misses are attributed to identifier anomaly / unavailable record / manual review; "
                          "further query expansion of the same kind is not predicted to help. Fix identifiers or record "
                          "the limitation instead of claiming coverage improvement.",
                "residual_count": len(residual)}
    elif iterations and iterations[-1]["added_hits"] == 0:
        stop = {"code": "zero_marginal_gain",
                "reason": f"The last supplementary import ({iterations[-1]['to_state']}) added 0 new reference hits "
                          f"from {iterations[-1]['added_records']} new record(s); stop supplementing.",
                "residual_count": len(residual)}
    elif not iterations or states[-1]["state_id"] == states[-1]["state_id"]:
        stop = {"code": "no_further_local_state",
                "reason": f"No further organizer-local import state is available after {final.get('state_id')}; "
                          f"residual misses ({len(residual)}) are classified ({', '.join(cats)}). Targeted follow-up "
                          f"queries are listed as PROPOSED and NOT executed; no live remote search was performed.",
                "residual_count": len(residual)}
    else:
        stop = {"code": "no_further_local_state", "reason": "No further local import state.", "residual_count": len(residual)}

    log = {
        "schema": "supplement-log/v1",
        "case_id": inputs.get("case_id"),
        "generated_at": Q.now(),
        "remote_search_performed": False,
        "scope_note": "Only organizer-local import states supplied in /input were evaluated. No live Crossref/"
                      "EuropePMC/publisher queries were executed; no global novelty or latest-publication claims "
                      "are made. Proposed queries are plans, not results.",
        "iterations": iterations,
        "stop_criteria": stop_criteria,
        "stop_decision": stop,
        "final": {"state_id": final.get("state_id"), "coverage": final.get("coverage"),
                  "coverage_percent": final.get("coverage_percent"), "hits": final.get("hits"),
                  "misses": final.get("misses"), "eligible": final.get("eligible"),
                  "residual_misses": [{"ref_id": m["ref_id"], "title": m["title"], "category": m["category"],
                                       "why": m["why"], "next_action": m["next_action"]} for m in residual]},
        "proposed_next_queries": proposed,
        "proposed_query_count": len(proposed),
        "executed_plan_queries": [p["query_id"] for p in plan if p["status"] == "executed"],
        "budget": {"query_budget": query_budget, "queries_used": used_queries},
    }
    Q.write_json(work / "supplement_log.json", log)
    print(f"SUPPLEMENT OK: iterations={len(iterations)} "
          + "; ".join(f"{i['from_state']}->{i['to_state']} +{i['added_hits']} hits/{i['added_records']} recs "
                      f"({i['coverage_before_percent']}%->{i['coverage_after_percent']}%)" for i in iterations))
    print(f"  stop: [{stop['code']}] {stop['reason'][:160]}")
    print(f"  proposed next queries: {len(proposed)} (not executed unless in the query log)")


if __name__ == "__main__":
    main()
