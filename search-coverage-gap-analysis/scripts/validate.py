#!/usr/bin/env python3
"""Quality gate for the search-coverage & gap-analysis workflow.

  python3 validate.py --work /app/work [--outputs /app/output] [--strict]

Recomputes matching/coverage from the frozen reference set + normalised records and
checks that coverage.json, hit_matrix.json, attribution.json, supplement_log.json and
the exported report/result agree with it.  Rejects: denominator derived from results,
hits without a matching record, residual misses without concrete attribution evidence,
supplement gains without new records, executed plan queries absent from the query log,
report numbers that disagree with the computation, and missing output_contract fields.
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import qslib as Q
import coverage as CV


def recompute(inputs, refset, adj):
    states = Q.ordered_states(inputs)
    eligible = refset.get("included", [])
    out = {}
    for s in states:
        sid = s["state_id"]
        avail = Q.records_available(inputs, sid)
        per = {}
        for ref in eligible:
            matched = []
            for rec in avail:
                m = CV.match_pair(ref, rec, adj)
                if m:
                    matched.append((rec["record_id"], m[0], rec.get("state_id")))
            per[ref["ref_id"]] = matched
        out[sid] = {"hits": sum(1 for v in per.values() if v), "per": per,
                    "records_available": len(avail)}
    return states, eligible, out


def validate_work(work: Path, strict=True):
    errs, warns = [], []
    inputs = Q.read_json(work / "inputs.json")
    refset = Q.read_json(work / "reference_set.json")
    cov = Q.read_json(work / "coverage.json")
    hm = Q.read_json(work / "hit_matrix.json")
    att = Q.read_json(work / "attribution.json")
    sup = Q.read_json(work / "supplement_log.json")
    for name, obj in (("inputs.json", inputs), ("reference_set.json", refset), ("coverage.json", cov),
                      ("hit_matrix.json", hm), ("attribution.json", att), ("supplement_log.json", sup)):
        if not obj:
            errs.append(f"work/{name} missing; run the workflow steps in order")
    if errs:
        return errs, warns, {}
    origin = refset.get("origin", {})
    if origin.get("from_results") or any(x in str(origin.get("role", "")).lower() for x in ("record", "result", "hit")):
        errs.append("E_REF_DENOMINATOR_FROM_RESULTS: reference set origin is the search results")
    eligible = refset.get("included", [])
    if not eligible:
        errs.append("reference set has no eligible references")
    ref_ids = {r["ref_id"] for r in eligible}
    # frozen sha
    sha = Q.sha256_text(__import__("json").dumps({k: refset[k] for k in ("included", "unavailable", "excluded")},
                                                 sort_keys=True, ensure_ascii=False))
    if sha != refset.get("sha256"):
        errs.append("reference_set.sha256 does not match its content (frozen set was modified)")
    if cov["reference_set"]["eligible"] != len(eligible):
        errs.append("coverage.reference_set.eligible != number of eligible references")
    if len(set(r["ref_id"] for r in eligible)) != len(eligible):
        errs.append("duplicate ref_id in eligible reference set")

    adj, adj_w = CV.load_adjudications(work, inputs, refset)
    states, _, recomputed = recompute(inputs, refset, adj)
    expected_order = [s["state_id"] for s in states]
    if [s["state_id"] for s in cov["states"]] != expected_order:
        errs.append("coverage.states does not match the ordered import states")
    prev_hits = -1
    for st in cov["states"]:
        sid = st["state_id"]
        if sid not in recomputed:
            errs.append(f"coverage state {sid} is not in inputs.states")
            continue
        r = recomputed[sid]
        if st["hits"] != r["hits"] or st["eligible"] != len(eligible):
            errs.append(f"coverage state {sid}: recorded hits={st['hits']} but recomputed {r['hits']}/{len(eligible)}")
        if st["misses"] != len(eligible) - r["hits"]:
            errs.append(f"coverage state {sid}: misses do not equal eligible - hits")
        exp_cov = r["hits"] / len(eligible) if eligible else 0.0
        if abs(st["coverage"] - exp_cov) > 1e-9:
            errs.append(f"coverage state {sid}: recorded coverage {st['coverage']} != recomputed {exp_cov:.6f}")
        if st["hits"] < prev_hits:
            errs.append(f"coverage decreased at state {sid} (cumulative import states cannot lose hits)")
        prev_hits = st["hits"]
        if st["records_added"] < 0:
            errs.append(f"state {sid}: negative added records")
        if st["new_hits"] and st["records_added"] == 0:
            errs.append(f"state {sid}: reports new hits without newly added records")
        if len(st["new_hits"]) != st["hits"] - (cov["states"][cov["states"].index(st) - 1]["hits"]
                                                if cov["states"].index(st) > 0 else 0):
            errs.append(f"state {sid}: new_hits count does not equal the hit delta")

    # hit matrix consistency
    rows = {r["ref_id"]: r for r in hm.get("rows", [])}
    if set(rows) != ref_ids:
        errs.append("hit_matrix rows do not match eligible reference ids")
    for rid, row in rows.items():
        for st in cov["states"]:
            sid = st["state_id"]
            cell = row["per_state"].get(sid)
            if not cell:
                errs.append(f"hit_matrix {rid} missing state {sid}")
                continue
            rec_hit = bool(recomputed[sid]["per"].get(rid))
            if (cell["status"] == "hit") != rec_hit:
                errs.append(f"hit_matrix {rid}@{sid}: status {cell['status']} != recomputed "
                            f"{'hit' if rec_hit else 'miss'}")
            for mrid in cell.get("matched_record_ids", []):
                recs = {x["record_id"]: x for x in inputs["records"]}
                if mrid not in recs:
                    errs.append(f"hit_matrix {rid}@{sid}: matched record {mrid} does not exist")
                elif recs[mrid]["state_id"] not in {s["state_id"] for s in states if s["order"] <= st["order"]}:
                    errs.append(f"hit_matrix {rid}@{sid}: matched record {mrid} is not available at that state")
        finals = [s["state_id"] for s in cov["states"] if rows[rid]["per_state"].get(s["state_id"], {}).get("status") == "hit"]
        if row["first_state"] and finals and row["first_state"] != finals[0]:
            errs.append(f"hit_matrix {rid}: first_state {row['first_state']} != first hit state {finals[0]}")

    # attribution
    final = cov["final"]
    residual = att.get("residual_misses", [])
    if len(residual) != final["misses"]:
        errs.append(f"attribution residual misses ({len(residual)}) != final misses ({final['misses']})")
    res_ids = [m["ref_id"] for m in residual]
    if len(set(res_ids)) != len(res_ids):
        errs.append("duplicate residual miss entries")
    if not set(res_ids) <= ref_ids:
        errs.append("residual miss ref_id not in eligible reference set")
    for m in residual:
        if m["category"] not in Q.MISS_CATEGORIES:
            errs.append(f"miss {m['ref_id']}: invalid category {m['category']}")
        ev = m.get("evidence") or {}
        concrete = [k for k in ("queries_checked", "fields", "date_windows", "sources", "missing_terms",
                                "ref_identifiers") if ev.get(k)]
        if len(concrete) < 2:
            errs.append(f"miss {m['ref_id']}: evidence is not concrete enough (needs >=2 of queries/fields/"
                        f"date_windows/sources/missing_terms/identifiers)")
        for k in ("queries_checked",):
            for qid in ev.get(k, []) or []:
                if qid not in {q["query_id"] for q in inputs["queries"]}:
                    errs.append(f"miss {m['ref_id']}: evidence names unknown query {qid}")
        if not str(m.get("why", "")).strip() or len(m["why"]) < 25:
            errs.append(f"miss {m['ref_id']}: why is too generic/empty")
        if not str(m.get("next_action", "")).strip():
            errs.append(f"miss {m['ref_id']}: next_action missing")
        if m["category"] == "not_retrieved_unknown" and not m.get("requires_review"):
            errs.append(f"miss {m['ref_id']}: not_retrieved_unknown must set requires_review=true")
        if m["category"] == "synonym_or_term_gap" and not ev.get("missing_terms"):
            errs.append(f"miss {m['ref_id']}: synonym_or_term_gap needs missing_terms")
        if m["category"] == "time_window_cutoff" and not any(w.get("from") or w.get("to") for w in ev.get("date_windows", [])):
            errs.append(f"miss {m['ref_id']}: time_window_cutoff needs date_windows evidence")
        if m["category"] == "field_restriction" and not ev.get("fields"):
            errs.append(f"miss {m['ref_id']}: field_restriction needs fields evidence")
        if m.get("override") and not str(ev.get("override_note", "")).strip():
            errs.append(f"miss {m['ref_id']}: override evidence missing override_note")
    # residual refs must be final misses; hit refs must not be residual
    for rid in res_ids:
        if rows.get(rid, {}).get("final_status") != "miss":
            errs.append(f"attribution lists {rid} as residual miss but final status is hit")
    # per-state entries for every miss
    for st in cov["states"]:
        sid = st["state_id"]
        ps = att.get("per_state", {}).get(sid)
        if ps is None:
            errs.append(f"attribution missing per_state {sid}")
            continue
        misses_expected = {rid for rid in ref_ids if not recomputed[sid]["per"].get(rid)}
        if {e["ref_id"] for e in ps} != misses_expected:
            errs.append(f"attribution per_state {sid} does not cover exactly the misses")

    # supplement
    iterations = sup.get("iterations", [])
    if len(iterations) != max(0, len(cov["states"]) - 1):
        errs.append("supplement iterations count != states-1")
    for i, it in enumerate(iterations):
        cur = cov["states"][i + 1]
        if it["to_state"] != cur["state_id"]:
            errs.append(f"supplement iteration {i}: to_state mismatch")
        if it["added_hits"] != len(cur["new_hits"]):
            errs.append(f"supplement iteration {i}: added_hits != coverage new_hits")
        if it["added_records"] != cur["records_added"]:
            errs.append(f"supplement iteration {i}: added_records mismatch")
        if abs(it["coverage_before"] - cov["states"][i]["coverage"]) > 1e-9 or abs(it["coverage_after"] - cur["coverage"]) > 1e-9:
            errs.append(f"supplement iteration {i}: coverage before/after mismatch")
        if it["added_hits"] > 0 and it["added_records"] == 0:
            errs.append(f"supplement iteration {i}: gain claimed without new records")
        if it["added_records"] == 0 and it["coverage_after"] != it["coverage_before"]:
            errs.append(f"supplement iteration {i}: coverage changed with zero new records")
    if sup.get("remote_search_performed") is not False:
        errs.append("supplement_log must state remote_search_performed=false (no live remote search)")
    stop = sup.get("stop_decision") or {}
    if not stop.get("code") or not stop.get("reason"):
        errs.append("supplement stop_decision missing code/reason")
    executed_qids = {q["query_id"] for q in inputs["queries"]}
    res_set = set(res_ids)
    for pq in sup.get("proposed_next_queries", []):
        if pq.get("status") == "executed" and pq.get("query_id") not in executed_qids:
            errs.append(f"proposed query {pq.get('query_id')} marked executed but absent from the query log")
        for t in pq.get("targets_misses", []):
            if t not in res_set:
                errs.append(f"proposed query {pq.get('query_id')} targets non-residual miss {t}")
        if pq.get("rationale") and len(pq["rationale"]) < 20:
            errs.append(f"proposed query {pq.get('query_id')} rationale too short")

    stats = {
        "case_id": inputs.get("case_id"), "reference_eligible": len(eligible),
        "unavailable": len(refset.get("unavailable", [])),
        "states": len(cov["states"]), "final_state": cov["final_state"],
        "final_hits": final["hits"], "final_coverage": final["coverage"],
        "residual_misses": len(residual),
        "residual_categories": [m["category"] for m in residual],
        "supplement_iterations": len(iterations),
        "proposed_next_queries": len(sup.get("proposed_next_queries", [])),
        "stop_code": stop.get("code"),
    }
    return errs, warns, stats


def validate_outputs(work: Path, out: Path):
    errs, warns = [], []
    inputs = Q.read_json(work / "inputs.json")
    refset = Q.read_json(work / "reference_set.json")
    cov = Q.read_json(work / "coverage.json")
    att = Q.read_json(work / "attribution.json")
    sup = Q.read_json(work / "supplement_log.json")
    for f in ("coverage_report.md", "coverage.json", "reference_set.json", "hit_matrix.json", "misses.json",
              "attribution.json", "supplement_log.json", "candidates.json", "evidence.json", "status.json",
              "result.json", "query_log.json"):
        if not (out / f).exists():
            errs.append(f"required output missing: {f}")
    if errs:
        return errs, warns
    for f in ("coverage.json", "reference_set.json", "hit_matrix.json", "attribution.json",
              "supplement_log.json", "candidates.json", "misses.json"):
        wp, op = work / f, out / f
        if wp.exists() and op.exists() and Q.sha256_bytes(wp.read_bytes()) != Q.sha256_bytes(op.read_bytes()):
            errs.append(f"output {f} differs from the validated work/{f} (was it edited after export?)")
    rep = Q.read_text(out / "coverage_report.md")
    final = cov["final"]
    pct = f"{final['coverage_percent']:.1f}%"
    if pct not in rep:
        errs.append(f"coverage_report.md does not state the final coverage {pct}")
    if f"{final['hits']}/{final['eligible']}" not in rep:
        errs.append(f"coverage_report.md does not state the final fraction {final['hits']}/{final['eligible']}")
    for m in att["residual_misses"]:
        if m["ref_id"] not in rep:
            errs.append(f"coverage_report.md omits residual miss {m['ref_id']}")
        if m["category"] not in rep:
            errs.append(f"coverage_report.md omits category {m['category']} for {m['ref_id']}")
    for it in sup["iterations"]:
        if f"{it['coverage_before_percent']:.1f}% → {it['coverage_after_percent']:.1f}%" not in rep and \
           f"{it['coverage_before_percent']:.1f}% -> {it['coverage_after_percent']:.1f}%" not in rep:
            errs.append(f"coverage_report.md omits iteration coverage {it['from_state']}->{it['to_state']}")
    # misses.json matches attribution
    mj = Q.read_json(out / "misses.json", {})
    if mj.get("residual_count") != len(att["residual_misses"]):
        errs.append("misses.json residual_count != attribution residual_count")
    if sorted(m.get("ref_id") for m in mj.get("misses", [])) != sorted(m["ref_id"] for m in att["residual_misses"]):
        errs.append("misses.json entries differ from attribution residual misses")
    # candidates
    cand = Q.read_json(out / "candidates.json", {})
    if cand.get("count") != len(cand.get("candidates", [])):
        errs.append("candidates.json count mismatch")
    # evidence
    ev = Q.read_json(out / "evidence.json", {})
    if ev.get("remote_search_performed") is not False:
        errs.append("evidence.json must state remote_search_performed=false")
    if not ev.get("queries") and inputs.get("queries"):
        errs.append("evidence.json has no query records")
    # status
    st = Q.read_json(out / "status.json", {})
    if st.get("status") not in ("ok", "partial", "failed"):
        errs.append("status.json status invalid")
    if st.get("residual_misses") != len(att["residual_misses"]):
        errs.append("status.json residual_misses mismatch")
    # result.json contract
    res = Q.read_json(out / "result.json", {})
    if not isinstance(res, dict):
        errs.append("result.json missing/invalid")
        return errs, warns
    if res.get("case_id") != inputs.get("case_id"):
        errs.append("result.json case_id mismatch")
    if res.get("status") not in ("ok", "partial", "failed"):
        errs.append("result.json status invalid")
    for key in (inputs.get("output_contract") or {}):
        if key == "case_id":
            continue
        val = res.get(key)
        if val in (None, ""):
            errs.append(f"result.json missing output_contract field {key!r}")
        elif isinstance(val, str) and not (out / val).exists():
            errs.append(f"result.json field {key!r} -> missing file {val!r}")
    if res.get("remote_search_performed") is not False:
        errs.append("result.json must state remote_search_performed=false")
    return errs, warns


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--work", default="/app/work")
    ap.add_argument("--outputs", default=None)
    ap.add_argument("--strict", action="store_true")
    args = ap.parse_args()
    errs, warns, stats = validate_work(Path(args.work))
    if args.outputs:
        oerrs, owarns = validate_outputs(Path(args.work), Path(args.outputs))
        errs += oerrs
        warns += owarns
    print(__import__("json").dumps(stats, ensure_ascii=False, indent=2))
    for w in warns:
        print("WARN:", w)
    for e in errs:
        print("ERROR:", e)
    print("VALIDATE " + ("PASS" if not errs else f"FAIL ({len(errs)} errors)"))
    sys.exit(0 if not errs else 2)


if __name__ == "__main__":
    main()
