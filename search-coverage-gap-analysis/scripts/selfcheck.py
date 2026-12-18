#!/usr/bin/env python3
"""End-to-end self check on a synthetic search-coverage case (never a hidden case).

Synthetic fixture: 11 known-relevant references (10 eligible + 1 retracted), 2 organizer-local
import states, 4 queries, 26 records, 1 manual adjudication, 1 attribution override, 1
supplement plan.  Runs ingest -> refset -> coverage -> gaps -> supplement -> export -> gate
and negative tests.

Usage: python3 selfcheck.py --work <scratch dir>
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import qslib as Q
import validate as V

SCRIPTS = Path(__file__).resolve().parent
CHECKS = []


def check(cond, msg):
    CHECKS.append((bool(cond), msg))
    print(("  ok   " if cond else "  FAIL ") + msg)


def run(argv, expect=0):
    env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1")
    p = subprocess.run([sys.executable, *[str(a) for a in argv]], capture_output=True, text=True, env=env)
    if expect is not None and p.returncode != expect:
        print("COMMAND FAILED:", " ".join(map(str, argv)))
        print(p.stdout[-3000:])
        print(p.stderr[-3000:])
        raise SystemExit(1)
    return p


REFS = [
    {"doi": "10.1000/a1", "title": "Thermostability of engineered enzymes in aqueous buffers", "authors": ["Alpha A"], "year": 2018, "inclusion_basis": "review section 2.1"},
    {"doi": "10.1000/a2", "pmid": "10000002", "title": "Kinetic stability of industrial lipases", "authors": ["Beta B"], "year": 2019, "inclusion_basis": "review section 2.2"},
    {"doi": "10.1000/a3", "title": "Residual activity assays for hydrolases", "authors": ["Gamma G"], "year": 2015, "inclusion_basis": "guideline assay list"},
    {"doi": "10.1000/a4", "title": "High-temperature catalysis by thermophilic esterases", "authors": ["Delta D"], "year": 2020, "inclusion_basis": "review section 3.1"},
    {"doi": "10.1000/a5", "title": "Solvent effects on enzyme half-life", "authors": ["Epsilon E"], "year": 2012, "inclusion_basis": "review section 2.4"},
    {"doi": "10.1000/a6", "title": "A review of thermostable biocatalysts", "authors": ["Zeta Z"], "year": 2017, "inclusion_basis": "expert list"},
    {"doi": "10.1000/a7", "title": "Quenching protocols in colorimetric assays", "authors": ["Eta E"], "year": 2016, "inclusion_basis": "methods appendix"},
    {"doi": "10.1000/a8", "title": "Buffer composition and enzyme stability", "authors": ["Theta T"], "year": 2014, "inclusion_basis": "review section 2.6"},
    {"doi": "not-a-doi", "title": "Upper stability limits of synthetic enzymes", "authors": ["Iota I"], "year": 2021, "inclusion_basis": "expert list; identifier malformed in supplied metadata"},
    {"doi": "10.1000/a10", "title": "Enzyme immobilization for reuse", "authors": ["Lambda L"], "year": 2013, "status": "retracted", "unavailable_reason": "retracted in 2022", "inclusion_basis": "original review list (later retracted)"},
    {"doi": "10.1000/a11", "title": "Chromatographic purification of thermostable enzymes", "authors": ["Kappa K"], "year": 2019,
     "abstract": "Includes a size-exclusion chromatography protocol for thermostable enzymes.",
     "indexed_in": ["Scopus"], "inclusion_basis": "review section 4; indexed only in Scopus"},
]


def rec(qid, source, title, year, authors, doi=None, pmid=None, rank=1):
    d = {"query_id": qid, "source": source, "title": title, "year": year, "authors": authors, "rank": rank}
    if doi:
        d["doi"] = doi
    if pmid:
        d["pmid"] = pmid
    return d


DISTRACTORS_1 = [
    ("Protein folding under cold stress in bacterial chaperones", 2016),
    ("Catalytic promiscuity of lipases in non-aqueous media", 2018),
    ("Enzyme kinetics in organic solvents: a microcalorimetry study", 2019),
    ("Directed evolution of transaminases for chiral amines", 2020),
    ("Metabolic engineering of microbial terpene production", 2021),
    ("Single-cell transcriptomics of heat-shock responses", 2022),
    ("Molecular dynamics of lipid bilayer phase transitions", 2017),
    ("Electrochemical biosensors based on redox polymers", 2015),
    ("Crystallization of membrane proteins in lipidic cubic phase", 2014),
    ("Protease stability in detergent formulations", 2013),
    ("NMR relaxation of hydrated protein powders", 2011),
    ("Machine learning for enzyme commission number prediction", 2023),
]
DISTRACTORS_2 = [
    ("Ion mobility mass spectrometry of glycans", 2020),
    ("CRISPR screening of metabolic enzymes", 2022),
    ("Microfluidic droplet assays for directed evolution", 2021),
    ("Hydrogel encapsulation of whole-cell biocatalysts", 2019),
    ("Adsorption isotherms of industrial enzymes on silica", 2018),
    ("Thermal unfolding of de novo designed proteins", 2023),
]

CASE = {
    "case_id": "SYNTH-SEARCH-01",
    "research_question": "Which known-relevant studies on thermostable enzyme assays are retrieved by the supplied queries, which are missed, and why?",
    "scope": {"population": "thermostable enzymes / hydrolases", "outcome": "residual activity and stability",
              "note": "synthetic self-check fixture, NOT a hidden/organizer case"},
    "task_instruction": "Compute reference-set coverage per import state, classify every miss with concrete evidence, and evaluate supplementary retrieval.",
    "output_contract": {
        "case_id": "原样保留",
        "retrieval_results": "候选文献、排序/筛选结果、元数据和来源定位",
        "evidence_record": "查询、筛选、排序或追踪依据",
        "status_notes": "状态说明：空结果、冲突、权限或接口异常",
    },
}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--work", default="")
    args = ap.parse_args()
    base = Path(args.work).resolve() if args.work else (SCRIPTS.parent.parent / "work").resolve()
    root = base / "_selfcheck"
    if root.exists():
        shutil.rmtree(root)
    inp, work, out = root / "input", root / "work", root / "outputs"
    inp.mkdir(parents=True)
    work.mkdir(parents=True)

    # ---------------- fixture
    Q.write_json(inp / "case.json", CASE)
    Q.write_text(inp / "task.md", "# Synthetic task\n\nCompute coverage, classify misses, evaluate supplements.\n")
    Q.write_json(inp / "reference_set.json", {"known_relevant": REFS})
    Q.write_text(inp / "research_question.md", CASE["research_question"] + "\n")
    Q1 = {"query_id": "Q1", "expression": "thermostability enzyme half-life", "source": "EuropePMC",
          "fields": ["title"], "date_from": 2015, "date_to": 2024}
    Q2 = {"query_id": "Q2", "expression": "residual activity assay hydrolase quenching", "source": "Crossref",
          "fields": ["title", "abstract"], "date_from": 2015, "date_to": 2024}
    Q3 = {"query_id": "Q3", "expression": "esterase high temperature catalysis", "source": "EuropePMC",
          "fields": ["title", "abstract"], "date_from": 2010, "date_to": 2024}
    Q4 = {"query_id": "Q4", "expression": "buffer composition enzyme stability", "source": "Crossref",
          "fields": ["title", "abstract"], "date_from": 2010, "date_to": 2024}
    recs1 = [
        rec("Q1", "EuropePMC", "Thermostability of engineered enzymes in aqueous buffers", 2018, ["Alpha A"], doi="10.1000/a1"),
        rec("Q1", "EuropePMC", "Kinetic stability of industrial lipases", 2019, ["Beta B"], pmid="10000002"),
        rec("Q2", "Crossref", "Residual activity assays for hydrolases", 2015, ["Gamma G"], doi="10.1000/a3"),
        rec("Q2", "Crossref", "Solvent effects on enzyme half-life", 2012, ["Epsilon E"], doi="10.1000/a5"),
        rec("Q1", "EuropePMC", "Thermostable biocatalysts: a review", 2017, ["Zeta Z"]),
        rec("Q2", "Crossref", "Quenching procedures for colorimetric assays", 2016, ["Eta E"]),
    ]
    for i, (t, y) in enumerate(DISTRACTORS_1):
        recs1.append(rec("Q1" if i % 2 == 0 else "Q2", "EuropePMC" if i % 2 == 0 else "Crossref", t, y,
                         [f"Author{i} X"], doi=f"10.9999/d{i + 1}"))
    recs2 = [
        rec("Q3", "EuropePMC", "High-temperature catalysis by thermophilic esterases", 2020, ["Delta D"], doi="10.1000/a4"),
        rec("Q4", "Crossref", "Buffer composition and enzyme stability", 2014, ["Theta T"], doi="10.1000/a8"),
    ]
    for i, (t, y) in enumerate(DISTRACTORS_2):
        recs2.append(rec("Q3" if i % 2 == 0 else "Q4", "EuropePMC" if i % 2 == 0 else "Crossref", t, y,
                         [f"Other{i} Y"], doi=f"10.9999/e{i + 1}"))
    Q.write_json(inp / "search_state1.json", {"states": [{
        "state_id": "state-1", "label": "initial organizer import (2 queries, 2 sources)",
        "order": 1, "queries": [Q1, Q2], "records": recs1}]})
    Q.write_json(inp / "search_state2.json", {"states": [{
        "state_id": "state-2", "label": "supplementary organizer import (2 new queries)",
        "order": 2, "queries": [Q3, Q4], "records": recs2}]})
    Q.write_json(inp / "adjudications.json", {"adjudications": [{
        "ref_id": "R007", "record_title": "Quenching procedures for colorimetric assays", "decision": "match",
        "reason": "Same first author and year; 'protocols' vs 'procedures' and 'in' vs 'for' are title variants, "
                  "confirmed by the reference DOI 10.1000/a7 in the reference-set metadata."}]})
    Q.write_json(work / "adjudications.json", Q.read_json(inp / "adjudications.json"))
    Q.write_json(work / "attribution_overrides.json", {"overrides": [{
        "ref_id": "R011", "category": "source_not_indexed",
        "why": "The reference metadata states it is indexed only in Scopus, while the executed queries Q1-Q4 only "
               "covered EuropePMC and Crossref; it could not be retrieved regardless of terms or fields.",
        "evidence": {"queries_checked": ["Q1", "Q2", "Q3", "Q4"],
                     "sources": ["EuropePMC", "Crossref"], "reference_sources": ["Scopus"],
                     "note": "Reference metadata indexed_in=[Scopus]; no query targeted Scopus."},
        "next_action": "Run a query for the distinctive title terms on Scopus and record any added hits.",
        "confidence": "medium"}]})
    Q.write_json(work / "supplement_plan.json", {"proposed_queries": [{
        "query_id": "Q5", "expression": "chromatographic purification thermostable enzymes", "source": "Scopus",
        "fields": ["title", "abstract"], "date_from": 2000, "date_to": 2026,
        "targets_misses": ["R011"], "category_targeted": "source_not_indexed",
        "rationale": "R011 is indexed only in Scopus; query the missing source with its distinctive title terms.",
        "status": "proposed_not_executed"}]})

    print("[1] probe + ingest")
    p = run([SCRIPTS / "probe_env.py", inp])
    check(p.returncode == 0 and "input_files" in p.stdout, "probe_env runs")
    p = run([SCRIPTS / "ingest.py", "--input", inp, "--work", work])
    inputs = Q.read_json(work / "inputs.json")
    check("INGEST OK" in p.stdout and len(inputs["reference_candidates"]) == 11,
          f"ingest extracts 11 reference candidates ({len(inputs['reference_candidates'])})")
    check(len(inputs["queries"]) == 4, "ingest extracts 4 queries")
    check(len(inputs["records"]) == 26, f"ingest extracts 26 records ({len(inputs['records'])})")
    check([s["state_id"] for s in inputs["states"]] == ["state-1", "state-2"], "ingest extracts 2 ordered import states")
    check(all(r.get("state_id") in ("state-1", "state-2") for r in inputs["records"]), "every record assigned to a state")

    print("[2] freeze reference set")
    p = run([SCRIPTS / "refset.py", "--work", work])
    refset = Q.read_json(work / "reference_set.json")
    check("REFSET OK" in p.stdout, "refset freezes")
    check(refset["counts"]["eligible"] == 10 and refset["counts"]["unavailable"] == 1,
          "10 eligible references + 1 unavailable (retracted) excluded from denominator")
    check(refset["unavailable"][0]["ref_id"] == "R010" and "retract" in refset["unavailable"][0]["unavailable_reason"].lower(),
          "R010 marked unavailable with reason")
    check(refset["origin"]["from_results"] is False and refset["counts"]["denominator"] == 10,
          "denominator comes from the known-relevant set, not from results")

    print("[3] coverage per state")
    p = run([SCRIPTS / "coverage.py", "--work", work])
    cov = Q.read_json(work / "coverage.json")
    hm = Q.read_json(work / "hit_matrix.json")
    cands = Q.read_json(work / "candidates.json")
    s1, s2 = cov["states"][0], cov["states"][1]
    check("COVERAGE OK" in p.stdout and len(cov["states"]) == 2, "coverage computes 2 states")
    check(s1["hits"] == 6 and s1["eligible"] == 10 and abs(s1["coverage"] - 0.6) < 1e-9,
          f"state-1 coverage 6/10 = 60% ({s1['hits']}/{s1['eligible']})")
    check(s2["hits"] == 8 and abs(s2["coverage"] - 0.8) < 1e-9, f"state-2 coverage 8/10 = 80% ({s2['hits']}/{s2['eligible']})")
    check(s2["records_added"] == 8 and s2["records_available"] == 26, "state-2 adds 8 records to 18 available")
    rows = {r["ref_id"]: r for r in hm["rows"]}
    check(rows["R001"]["final_status"] == "hit" and rows["R001"]["per_state"]["state-1"]["methods"] == ["identifier"],
          "R001 hit by identifier at state-1")
    check(rows["R006"]["final_status"] == "hit" and rows["R006"]["per_state"]["state-1"]["methods"] == ["title_fuzzy"],
          "R006 hit by fuzzy title match")
    check(rows["R007"]["final_status"] == "hit" and rows["R007"]["per_state"]["state-1"]["methods"] == ["adjudicated"],
          "R007 hit by manual adjudication with reason")
    check(rows["R004"]["first_state"] == "state-2", "R004 first hit in the supplementary state")
    check(rows["R009"]["final_status"] == "miss" and rows["R011"]["final_status"] == "miss", "R009 and R011 residual misses")
    check(cands["count"] == 26 and sum(1 for c in cands["candidates"] if c["in_reference_set"]) >= 6,
          f"candidates deduplicated across records ({cands['count']})")
    check(cov["first_hit_attribution"]["by_source"].get("EuropePMC", 0) >= 3
          and cov["first_hit_attribution"]["by_query"].get("Q1", 0) >= 3, "first-hit attribution by source and query")

    print("[4] miss classification")
    p = run([SCRIPTS / "gaps.py", "--work", work])
    att = Q.read_json(work / "attribution.json")
    res = {m["ref_id"]: m for m in att["residual_misses"]}
    check("GAPS OK" in p.stdout and att["residual_count"] == 2, "2 residual misses classified")
    check(res["R009"]["category"] == "record_identifier_anomaly" and res["R009"]["evidence"]["invalid_identifiers"],
          "R009 classified as record_identifier_anomaly with invalid identifier evidence")
    check(res["R011"]["category"] == "source_not_indexed" and res["R011"]["override"] is True,
          "R011 attribution override applied (source_not_indexed)")
    check(res["R011"]["computed_category"] == "synonym_or_term_gap", "override keeps the computed fallback category")
    st1 = {m["ref_id"]: m for m in att["per_state"]["state-1"]}
    check(st1["R004"]["category"] == "synonym_or_term_gap" and st1["R004"]["evidence"]["missing_terms"],
          "state-1 R004 classified synonym_or_term_gap with missing terms")
    check(st1["R008"]["category"] == "time_window_cutoff" and any(
        w.get("from") == 2015 for w in st1["R008"]["evidence"]["date_windows"]),
        "state-1 R008 classified time_window_cutoff with date-window evidence")
    check({x["ref_id"] for x in att["resolved_later"]} == {"R004", "R008"},
          "R004/R008 recorded as transient misses resolved by supplement")
    for m in att["residual_misses"]:
        check(len(m["why"]) >= 25 and m["next_action"] and m["evidence"].get("queries_checked"),
              f"residual miss {m['ref_id']} has concrete why/next_action/evidence")

    print("[5] supplement iterations")
    p = run([SCRIPTS / "supplement.py", "--work", work])
    sup = Q.read_json(work / "supplement_log.json")
    it = sup["iterations"][0]
    check("SUPPLEMENT OK" in p.stdout and len(sup["iterations"]) == 1, "one supplementary iteration evaluated")
    check(it["from_state"] == "state-1" and it["to_state"] == "state-2", "iteration runs state-1 -> state-2")
    check(it["added_records"] == 8 and it["added_hits"] == 2 and abs(it["marginal_hit_rate"] - 0.25) < 1e-9,
          "added 8 records -> 2 new hits (marginal rate 0.25)")
    check(abs(it["coverage_before"] - 0.6) < 1e-9 and abs(it["coverage_after"] - 0.8) < 1e-9,
          "iteration coverage 0.6 -> 0.8")
    check({h["ref_id"] for h in it["new_hits_detail"]} == {"R004", "R008"}, "new hits attributed to R004 and R008")
    check(sup["remote_search_performed"] is False and "No live" in sup["scope_note"], "supplement log states no live search")
    check(sup["stop_decision"]["code"] == "no_further_local_state" and sup["stop_decision"]["reason"],
          f"stop decision recorded ({sup['stop_decision']['code']})")
    pq = sup["proposed_next_queries"]
    check(len(pq) == 1 and pq[0]["query_id"] == "Q5" and pq[0]["targets_misses"] == ["R011"],
          "proposed query Q5 targets residual miss R011")
    check(pq[0]["status"] == "proposed_not_executed", "proposed query is labelled not executed")

    print("[6] export + gate")
    p = run([SCRIPTS / "export.py", "--work", work, "--outputs", out])
    check("EXPORT PASS" in p.stdout, "export PASS")
    for f in ("coverage_report.md", "coverage.json", "reference_set.json", "hit_matrix.json", "misses.json",
              "attribution.json", "supplement_log.json", "candidates.json", "query_log.json", "evidence.json",
              "status.json", "result.json", "query_log.json"):
        check((out / f).exists(), f"output {f} exists")
    res_json = Q.read_json(out / "result.json")
    check(res_json["case_id"] == "SYNTH-SEARCH-01" and res_json["status"] == "ok", "result.json case_id/status correct")
    contract = CASE["output_contract"]
    check(all(k == "case_id" or (out / res_json[k]).exists() for k in contract), "result.json maps every output_contract field")
    check(res_json["retrieval_results"] == "candidates.json" and res_json["evidence_record"] == "evidence.json"
          and res_json["status_notes"] == "status.json", "contract fields mapped to candidates/evidence/status")
    check(res_json["remote_search_performed"] is False, "result.json states remote_search_performed=false")
    rep = Q.read_text(out / "coverage_report.md")
    for s in ("80.0%", "8/10", "60.0% → 80.0%", "R009", "R011", "record_identifier_anomaly", "source_not_indexed",
              "no_further_local_state"):
        check(s in rep, f"coverage_report.md contains {s!r}")
    st = Q.read_json(out / "status.json")
    check(st["residual_misses"] == 2 and st["status"] == "ok", "status.json reports 2 residual misses, status ok")
    ql = Q.read_json(out / "query_log.json")
    check(ql["count"] == 4 and all("retrieved_records" in q for q in ql["queries"]), "query_log has 4 queries with counts")
    ev = Q.read_json(out / "evidence.json")
    check(ev["remote_search_performed"] is False and len(ev["coverage_computation"]["states"]) == 2,
          "evidence.json has computation and no-live-search flag")

    print("[7] negative tests")
    neg_work_src = [f for f in ("inputs.json", "reference_set.json", "coverage.json", "hit_matrix.json",
                                "attribution.json", "supplement_log.json", "candidates.json", "ingest_report.json",
                                "adjudications.json")]

    def copy_work(name):
        d = root / name
        if d.exists():
            shutil.rmtree(d)
        d.mkdir(parents=True)
        for f in neg_work_src:
            if (work / f).exists():
                shutil.copy2(work / f, d / f)
        return d

    # 7a denominator derived from results
    nw = copy_work("work_bad_origin")
    inp_bad = Q.read_json(nw / "inputs.json")
    inp_bad["reference_origin"]["from_results"] = True
    Q.write_json(nw / "inputs.json", inp_bad)
    p = run([SCRIPTS / "refset.py", "--work", nw], expect=2)
    check("E_REF_DENOMINATOR_FROM_RESULTS" in (p.stdout + p.stderr), "refset rejects a denominator derived from results")

    # 7b fake hit in coverage.json
    nw = copy_work("work_bad_hit")
    c = Q.read_json(nw / "coverage.json")
    c["states"][1]["hits"] = 9
    c["final"] = dict(c["states"][1])
    c["states"][1]["coverage"] = 0.9
    c["final"]["coverage"] = 0.9
    Q.write_json(nw / "coverage.json", c)
    p = run([SCRIPTS / "validate.py", "--work", nw], expect=2)
    check("recomputed" in (p.stdout + p.stderr), "gate rejects a coverage number that differs from recomputation")

    # 7c generic miss attribution
    nw = copy_work("work_bad_attribution")
    a = Q.read_json(nw / "attribution.json")
    for m in a["residual_misses"]:
        m["why"] = "database coverage is bad"
        m["evidence"] = {"queries_checked": [], "fields": [], "missing_terms": []}
    Q.write_json(nw / "attribution.json", a)
    p = run([SCRIPTS / "validate.py", "--work", nw], expect=2)
    check("evidence is not concrete enough" in (p.stdout + p.stderr) or "too generic/empty" in (p.stdout + p.stderr),
          "gate rejects generic/unsubstantiated miss attribution")

    # 7d supplement gain without new records / tampered gain
    nw = copy_work("work_bad_supplement")
    s = Q.read_json(nw / "supplement_log.json")
    s["iterations"][0]["added_hits"] = 5
    Q.write_json(nw / "supplement_log.json", s)
    p = run([SCRIPTS / "validate.py", "--work", nw], expect=2)
    check("added_hits != coverage new_hits" in (p.stdout + p.stderr) or "supplement iteration" in (p.stdout + p.stderr),
          "gate rejects a supplement gain that does not match coverage")

    # 7e executed plan query absent from the query log
    nw = copy_work("work_bad_plan")
    pl = Q.read_json(work / "supplement_plan.json")
    pl["proposed_queries"][0]["status"] = "executed"
    Q.write_json(nw / "supplement_plan.json", pl)
    p = run([SCRIPTS / "supplement.py", "--work", nw], expect=2)
    check("marked executed but query_id is not in the supplied query log" in (p.stdout + p.stderr),
          "supplement rejects an 'executed' plan query absent from the query log")

    # 7f report number mismatch
    bad_out = root / "outputs_bad_report"
    if bad_out.exists():
        shutil.rmtree(bad_out)
    shutil.copytree(out, bad_out)
    Q.write_text(bad_out / "coverage_report.md", rep.replace("80.0%", "95.0%"))
    p = run([SCRIPTS / "validate.py", "--work", work, "--outputs", bad_out], expect=2)
    check("does not state the final coverage" in (p.stdout + p.stderr), "gate rejects a report claiming a different coverage")

    # 7g tampered hit matrix in outputs
    bad_out2 = root / "outputs_bad_hitmatrix"
    if bad_out2.exists():
        shutil.rmtree(bad_out2)
    shutil.copytree(out, bad_out2)
    hm_bad = Q.read_json(bad_out2 / "hit_matrix.json")
    for row in hm_bad["rows"]:
        if row["ref_id"] == "R009":
            row["per_state"]["state-2"]["status"] = "hit"
            row["final_status"] = "hit"
    Q.write_json(bad_out2 / "hit_matrix.json", hm_bad)
    p = run([SCRIPTS / "validate.py", "--work", work, "--outputs", bad_out2], expect=2)
    check("differs from the validated work/hit_matrix.json" in (p.stdout + p.stderr),
          "gate rejects an output hit matrix edited after export")

    # 7h empty reference set
    nw = copy_work("work_empty_refset")
    inp_e = Q.read_json(nw / "inputs.json")
    inp_e["reference_candidates"] = []
    Q.write_json(nw / "inputs.json", inp_e)
    p = run([SCRIPTS / "refset.py", "--work", nw], expect=2)
    check("no reference candidates found" in (p.stdout + p.stderr), "refset rejects an empty reference set")

    passed = sum(1 for c, _ in CHECKS if c)
    failed = [m for c, m in CHECKS if not c]
    print()
    for m in failed:
        print("FAILED:", m)
    print(f"RESULT: {'PASS' if not failed else 'FAIL'} ({passed}/{len(CHECKS)} checks)")
    sys.exit(0 if not failed else 2)


if __name__ == "__main__":
    main()
