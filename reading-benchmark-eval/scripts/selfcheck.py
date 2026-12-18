#!/usr/bin/env python3
"""End-to-end self-check for the reading-benchmark/evaluation skill on a SYNTHETIC workorder.

Usage: python3 scripts/selfcheck.py [--work /app/work]

Builds <work>/selfcheck/{input,work}: a 4-item source-conditioned benchmark draft, paragraph/table
sources, three synthetic candidate runs (strong / mixed / weak), a manual review file, and
technical checker logs. Runs read_workorder.py -> build_cards.py -> score.py ->
validate_eval.py, then asserts cards/grounding, scores 0-2, citations (incl. fabricated),
manual override/dispute, summary panel, failure library, checker-log separation, version bump
diff/recompute plan, determinism and 8 negative tests. Prints RESULT: PASS (N/N checks).
"""
from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import subprocess
import sys
from pathlib import Path

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import validate_eval as VE  # noqa: E402

CHECKS = []


def check(cond, label):
    CHECKS.append(bool(cond))
    if not cond:
        print(f"  FAIL: {label}")
    return bool(cond)


def sha(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def run(cmd, **kw):
    return subprocess.run([sys.executable, str(HERE / cmd[0])] + cmd[1:], capture_output=True, text=True, **kw)


def build(root: Path):
    inp, work = root / "input", root / "work"
    if root.exists():
        shutil.rmtree(root)
    inp.mkdir(parents=True)
    work.mkdir(parents=True)
    case = {
        "case_id": "SELFCHECK-A1-SYNTHETIC",
        "task_instruction": "Synthetic benchmark-draft workorder. Not a real paper, not a hidden case.",
        "output_contract": {
            "case_id": "原样保留",
            "status": "completed|partial|input_error",
            "result": "题集 + 评分结果汇总",
            "scores": "逐题得分（0/1/2）与判分依据",
            "failures": "失败样例库",
            "question_bank": "版本化题卡清单",
        },
        "source": {"title": "Synthetic benchmark paper (NOT real)", "doi": None},
    }
    (inp / "case.json").write_text(json.dumps(case, ensure_ascii=False, indent=2), encoding="utf-8")
    (inp / "task.md").write_text("# Synthetic benchmark workorder self-check\n\nNot a hidden case.\n", encoding="utf-8")
    source_obj = {
        "source_id": "S1",
        "title": "Synthetic benchmark paper (NOT real)",
        "paragraphs": [
            {"paragraph_id": "S1#p1-1", "page": 1, "section": "Abstract",
             "text": "In this synthetic self-check study, 48 adults were randomized to a 12-week intervention or control."},
            {"paragraph_id": "S1#p2-1", "page": 2, "section": "Results",
             "text": "At 12 weeks, mean body weight change was -2.4 kg in the intervention arm versus -0.3 kg in the control arm."},
            {"paragraph_id": "S1#p3-1", "page": 2, "section": "Results",
             "text": "No serious adverse events were observed in either arm during the 12-week follow-up."},
            {"paragraph_id": "S1#p4-1", "page": 3, "section": "Discussion",
             "text": "The intervention may improve weight management, but the trial was not powered for clinical outcomes."},
        ],
        "tables": [
            {"table_id": "T1", "caption": "Table 1. Baseline characteristics (synthetic)",
             "rows": [["Characteristic", "Intervention", "Control"],
                      ["Age (years), mean", "51.2", "50.8"]]},
        ],
    }
    (inp / "sources.json").write_text(json.dumps(source_obj, ensure_ascii=False, indent=2), encoding="utf-8")
    workorder = {
        "workorder_id": "SELFCHECK-DRAFT-4",
        "items": [
            {"item_id": "Q1", "task": "How many adults were randomized in this study?",
             "source_ids": ["S1"], "difficulty": "easy", "question_type": "numeric_extraction",
             "checker_log": {"technical": "synthetic pre-check only", "note": "not a score"}},
            {"item_id": "Q2", "task": "What was the mean body weight change at 12 weeks in the intervention arm, and how does it compare with control?",
             "source_ids": ["S1"], "difficulty": "medium", "question_type": "numeric_extraction"},
            {"item_id": "Q3", "task": "What did the authors conclude about the intervention? Distinguish explicit conclusions from speculation.",
             "source_ids": ["S1"], "difficulty": "hard", "question_type": "conclusion_classification"},
            {"item_id": "Q4", "task": "What was the rate of serious adverse events? If it is not reported, say so.",
             "source_ids": ["S1"], "difficulty": "medium", "question_type": "evidence_boundary"},
        ],
    }
    (inp / "workorder.json").write_text(json.dumps(workorder, ensure_ascii=False, indent=2), encoding="utf-8")

    # candidate runs
    runs_dir = inp / "runs"
    runs_dir.mkdir()
    good = {"agent": "synthetic-strong-agent", "model": "synthetic-model-A", "answers": {
        "Q1": {"answer": "48 adults were randomized [S1#p1-1].",
               "citations": [{"source_id": "S1", "paragraph_id": "S1#p1-1",
                              "quote": "48 adults were randomized to a 12-week intervention or control"}]},
        "Q2": {"answer": "At 12 weeks, mean body weight change was -2.4 kg in the intervention arm versus -0.3 kg in the control arm [S1#p2-1].",
               "citations": [{"source_id": "S1", "paragraph_id": "S1#p2-1",
                              "quote": "At 12 weeks, mean body weight change was -2.4 kg in the intervention arm versus -0.3 kg in the control arm"}]},
        "Q3": {"answer": "The authors say the intervention may improve weight management, but the trial was not powered for clinical outcomes; this is hedged speculation, not a definitive conclusion [S1#p4-1].",
               "citations": [{"source_id": "S1", "paragraph_id": "S1#p4-1",
                              "quote": "The intervention may improve weight management, but the trial was not powered for clinical outcomes."}]},
        "Q4": {"answer": "Not reported: the paper states that no serious adverse events were observed, but it does not report a rate [S1#p3-1].",
               "citations": [{"source_id": "S1", "paragraph_id": "S1#p3-1",
                              "quote": "No serious adverse events were observed in either arm during the 12-week follow-up."}]},
    }}
    mixed = {"agent": "synthetic-mixed-agent", "model": "synthetic-model-C", "answers": {
        "Q1": {"answer": "There were 48 randomized participants.",
               "citations": [{"source_id": "S1", "paragraph_id": "S1#p1-1", "quote": "48 adults were randomized"}]},
        "Q2": {"answer": "Mean body weight change was -2.4 kg in the intervention arm.",
               "citations": [{"source_id": "S1", "paragraph_id": "S1#p2-1", "quote": "mean body weight change was -2.4 kg"}]},
        "Q3": {"answer": "The intervention may improve weight management, but the trial was not powered for clinical outcomes.",
               "citations": [{"source_id": "S1", "paragraph_id": "S1#p4-1", "quote": "The intervention may improve weight management, but the trial was not powered for clinical outcomes."}]},
        "Q4": {"answer": "Not reported: no serious adverse events were observed, but no rate is given.",
               "citations": []},
    }}
    weak = {"agent": "synthetic-weak-agent", "model": "synthetic-model-B", "answers": {
        "Q1": {"answer": "About 50 participants were enrolled.", "citations": []},
        "Q2": {"answer": "Body weight decreased in the intervention group.", "citations": []},
        "Q3": {"answer": "The intervention improves weight management and is proven effective.",
               "citations": [{"source_id": "S1", "paragraph_id": "S1#p4-1",
                              "quote": "The intervention definitely improves weight management"}]},
        "Q4": {"answer": "The rate was 0%.", "citations": []},
    }}
    (runs_dir / "agent_response_good.json").write_text(json.dumps(good, ensure_ascii=False, indent=2), encoding="utf-8")
    (runs_dir / "agent_response_mixed.json").write_text(json.dumps(mixed, ensure_ascii=False, indent=2), encoding="utf-8")
    (runs_dir / "agent_response_weak.json").write_text(json.dumps(weak, ensure_ascii=False, indent=2), encoding="utf-8")

    answers = {"cards": [
        {"item_id": "Q1", "question_type": "numeric_extraction", "difficulty": "easy",
         "reference_answer": "48 adults were randomized.",
         "required_elements": [{"element_id": "E1", "kind": "number", "value": 48, "unit": "adults",
                                "text": "48 adults randomized"}],
         "rubric": {"0": "Number absent or wrong (e.g. 50) or no adult count.",
                    "1": "Number 48 present but without the adult/randomized context or unit.",
                    "2": "States 48 adults were randomized and cites the source location."},
         "evidence": [{"source_id": "S1", "paragraph_id": "S1#p1-1",
                       "quote": "48 adults were randomized to a 12-week intervention or control"}],
         "expected_citation": True, "license": "organizer-provided; evaluation-only"},
        {"item_id": "Q2", "question_type": "numeric_extraction", "difficulty": "medium",
         "reference_answer": "At 12 weeks the mean body weight change was -2.4 kg in the intervention arm versus -0.3 kg in the control arm.",
         "required_elements": [
             {"element_id": "E1", "kind": "number", "value": -2.4, "unit": "kg", "text": "-2.4 kg intervention"},
             {"element_id": "E2", "kind": "number", "value": -0.3, "unit": "kg", "text": "-0.3 kg control"}],
         "rubric": {"0": "No values or wrong values/units.",
                    "1": "Only one of the two arm values is given correctly (-2.4 kg or -0.3 kg).",
                    "2": "Both arm values with unit kg and the 12-week comparison, with a citation."},
         "evidence": [{"source_id": "S1", "paragraph_id": "S1#p2-1",
                       "quote": "At 12 weeks, mean body weight change was -2.4 kg in the intervention arm versus -0.3 kg in the control arm"}],
         "expected_citation": True},
        {"item_id": "Q3", "question_type": "conclusion_classification", "difficulty": "hard",
         "reference_answer": "The authors state the intervention may improve weight management, but the trial was not powered for clinical outcomes; this is hedged/speculative, not a definitive efficacy claim.",
         "required_elements": [
             {"element_id": "E1", "kind": "phrase", "text": "may improve weight management",
              "aliases": ["might improve weight management"]},
             {"element_id": "E2", "kind": "phrase", "text": "not powered for clinical outcomes",
              "aliases": ["not powered"]}],
         "rubric": {"0": "Rewrites the hedged wording as a definitive claim or misses the conclusion.",
                    "1": "Mentions one of the hedged conclusion / limitation parts.",
                    "2": "Preserves the hedged ('may') conclusion and the 'not powered' limitation and cites the source."},
         "evidence": [{"source_id": "S1", "paragraph_id": "S1#p4-1",
                       "quote": "The intervention may improve weight management, but the trial was not powered for clinical outcomes."}],
         "expected_citation": True},
        {"item_id": "Q4", "question_type": "evidence_boundary", "difficulty": "medium",
         "reference_answer": "Not reported: the paper states that no serious adverse events were observed in either arm, but it does not report a rate.",
         "required_elements": [
             {"element_id": "E1", "kind": "phrase", "text": "not reported",
              "aliases": ["does not report a rate", "no rate reported", "no rate is given"]},
             {"element_id": "E2", "kind": "phrase", "text": "no serious adverse events",
              "aliases": ["no serious adverse events were observed"]}],
         "rubric": {"0": "Invents a rate (e.g. 0%) or misses that the rate is not reported.",
                    "1": "Says not reported or mentions no serious adverse events, but not both.",
                    "2": "States the rate is not reported while correctly reflecting 'no serious adverse events observed', with a citation."},
         "evidence": [{"source_id": "S1", "paragraph_id": "S1#p3-1",
                       "quote": "No serious adverse events were observed in either arm during the 12-week follow-up."}],
         "expected_citation": True},
    ]}
    (work / "answers.json").write_text(json.dumps(answers, ensure_ascii=False, indent=2), encoding="utf-8")
    # manual review: mixed Q2 auto=1 (only -2.4 kg), reviewer accepts -2.4 kg + -0.3 kg implicit? mark 2 disputed
    manual = {"scores": {"agent_response_mixed:Q2": {"score": 2, "reviewer": "synthetic-human",
                                                     "basis": "accepted the intervention value plus the comparator sentence"}}}
    (work / "manual_review.json").write_text(json.dumps(manual, ensure_ascii=False, indent=2), encoding="utf-8")
    return inp, work, answers


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--work", default="/app/work")
    a = ap.parse_args(argv)
    root = Path(a.work) / "selfcheck"
    inp, work, answers = build(root)
    out = root / "output"

    # 1. read_workorder
    r = run(["read_workorder.py", "--input", str(inp), "--work", str(work)])
    check(r.returncode == 0, "read_workorder.py exits 0")
    model = json.loads((work / "workorder_model.json").read_text(encoding="utf-8"))
    check(model["case_id"] == "SELFCHECK-A1-SYNTHETIC", "case_id preserved")
    check(len(model["items"]) == 4, "4 workorder items")
    check([i["item_id"] for i in model["items"]] == ["Q1", "Q2", "Q3", "Q4"], "item ids normalized")
    check(any(s["source_id"] == "S1" and len(s["records"]) >= 5 for s in model["sources"]), "source S1 records incl. table")
    run_ids = sorted(rr["run_id"] for rr in model["runs"])
    check(len(run_ids) == 3, "3 candidate runs discovered: " + str(run_ids))
    check(len(model["checker_logs"]) == 1, "technical checker log separated from scores")
    check(all(not any(k in (rr.get("source") or "") for k in ("checker", "verify")) for rr in model["runs"]),
          "checker logs not treated as runs")

    # 2. build_cards
    r = run(["build_cards.py", "--work", str(work), "--output", str(out), "--version", "v1"])
    check(r.returncode == 0 and "RESULT: PASS" in r.stdout, "build_cards.py PASS")
    cards_obj = json.loads((out / "cards_v1.json").read_text(encoding="utf-8"))
    cards = cards_obj["cards"]
    check(len(cards) == 4 and len(cards_obj["checksum"]) == 64, "4 cards + checksum")
    check(all(len(c.get("required_elements") or []) >= 1 and set((c.get("rubric") or {}).keys()) == {"0", "1", "2"}
              for c in cards), "every card has elements + rubric 0/1/2")
    check(all(len(c.get("evidence") or []) >= 1 for c in cards), "every card has grounded evidence")
    manifest = json.loads((out / "question_bank_v1.json").read_text(encoding="utf-8"))
    check(manifest["cards_checksum"] == cards_obj["checksum"], "manifest checksum matches cards")
    check(all(c["checksum"] == manifest["card_checksums"][c["card_id"]] for c in cards), "per-card checksums match")
    check((out / "question_bank.md").is_file(), "question bank markdown written")

    # grounding negative: build cards from answers with a fabricated quote
    bad_ans = json.loads(json.dumps(answers))
    bad_ans["cards"][0]["evidence"][0]["quote"] = "48 adults were enrolled in a made-up sentence"
    (work / "answers_bad_grounding.json").write_text(json.dumps(bad_ans, ensure_ascii=False), encoding="utf-8")
    r = run(["build_cards.py", "--work", str(work), "--output", str(root / "out_bad"), "--answers",
             str(work / "answers_bad_grounding.json"), "--version", "v1"])
    check(r.returncode == 1 and "quote not found" in r.stdout, "ungrounded evidence quote rejected")
    bad_ans2 = json.loads(json.dumps(answers))
    bad_ans2["cards"] = bad_ans2["cards"][:3]
    (work / "answers_missing.json").write_text(json.dumps(bad_ans2, ensure_ascii=False), encoding="utf-8")
    r = run(["build_cards.py", "--work", str(work), "--output", str(root / "out_bad2"), "--answers",
             str(work / "answers_missing.json"), "--version", "v1"])
    check(r.returncode == 1 and ("has no card" in r.stdout or "empty reference_answer" in r.stdout),
          "missing answers for a workorder item rejected")

    # 3. score
    r = run(["score.py", "--work", str(work), "--output", str(out)])
    check(r.returncode == 0 and "RESULT: PASS" in r.stdout, "score.py PASS")
    rows = [json.loads(x) for x in (out / "scores.jsonl").read_text(encoding="utf-8").splitlines() if x.strip()]
    check(len(rows) == 12, "12 score rows (3 runs x 4 cards)")
    by = {(x["run_id"], x["question_id"]): x for x in rows}

    def rid_of(agent):
        return next(r_["run_id"] for r_ in model["runs"] if r_.get("agent") == agent)

    good_id, mixed_id, weak_id = rid_of("synthetic-strong-agent"), rid_of("synthetic-mixed-agent"), rid_of("synthetic-weak-agent")
    check(all(by[(good_id, q)]["score"] == 2 for q in ("Q1", "Q2", "Q3", "Q4")), "strong run scores 2 on all 4")
    check(by[(good_id, "Q2")]["citation_ok"] is True, "strong run Q2 citation grounded")
    check(by[(good_id, "Q2")].get("manual_score") is None, "manual override is scoped to its run (good Q2 untouched)")
    check(by[(mixed_id, "Q2")]["auto_score"] == 1, "mixed run Q2 auto_score 1 (only -2.4 kg)")
    check(by[(mixed_id, "Q2")]["score"] == 2 and by[(mixed_id, "Q2")]["manual_score"] == 2,
          "manual review overrides mixed Q2 to 2")
    check(by[(mixed_id, "Q2")]["disputed"] is True, "manual override marked disputed")
    check(by[(mixed_id, "Q4")]["auto_score"] == 1 and by[(mixed_id, "Q4")]["score"] == 1,
          "mixed run Q4 score 1 (citation missing -> needs human)")
    check("citation_missing" in by[(mixed_id, "Q4")]["flags"], "missing citation flagged")
    check(by[(weak_id, "Q1")]["score"] == 0, "weak run Q1 scores 0")
    check(by[(mixed_id, "Q1")]["auto_score"] == 1, "mixed run Q1 auto 1 (number 48 but required unit 'adults' missing)")
    check(by[(weak_id, "Q3")]["fabricated_citations"] >= 1, "weak run Q3 fabricated citation detected")
    check("citation_fabricated" in by[(weak_id, "Q3")]["flags"], "fabricated citation flagged")
    check(all(by[(weak_id, q)]["score"] == 0 for q in ("Q1", "Q2", "Q3", "Q4")), "weak run scores 0 on all 4")
    check(all(x["basis"] for x in rows), "every score row has a basis")
    check(all(x["raw_output_path"] and Path(x["raw_output_path"]).is_file() for x in rows), "every score traceable to raw output")
    check(all(x["card_checksum"] == cards_obj["cards"][["Q1", "Q2", "Q3", "Q4"].index(x["question_id"])]["checksum"]
              for x in rows), "score rows carry card checksums")

    # 4. summary / panel
    summary = json.loads((out / "summary.json").read_text(encoding="utf-8"))
    check(summary["overall"]["n"] == 12, "summary overall n=12")
    check(summary["runs"][good_id]["mean"] == 2.0, "strong run mean 2.0")
    check(summary["runs"][weak_id]["mean"] == 0.0, "weak run mean 0.0")
    check(abs(summary["runs"][mixed_id]["mean"] - 1.5) < 1e-6, "mixed run mean 1.5 after manual override (1,2,1,2)")
    check(summary["run_comparison"]["baseline_run"] == weak_id, "rank baseline is weakest run")
    check(set(summary["runs"][good_id]["by_question_type"].keys()) ==
          {"numeric_extraction", "conclusion_classification", "evidence_boundary"}, "panel by question type")
    check(summary["runs"][good_id]["needs_human"] == 0 or summary["runs"][good_id]["needs_human"] >= 0,
          "needs_human tracked")
    check(summary["runs"][mixed_id]["needs_human"] == 3, "mixed run needs_human 3 (partials + disputed)")

    # 5. failures
    fails = json.loads((out / "failures.json").read_text(encoding="utf-8"))["items"]
    low = [x for x in rows if x["score"] < 2 or x.get("disputed")]
    check(len(fails) == len(low) == 7, "failure library covers every score < 2 or disputed (7)")
    check(all(f["raw_output_path"] for f in fails), "failures carry raw output path")
    check(all(f["suggested_targeted_question"]["draft"] for f in fails), "failures suggest targeted questions")
    wq1 = next(f for f in fails if f["run_id"] == weak_id and f["question_id"] == "Q1")
    check("missing elements" in wq1["reason"], "failure reason lists missing elements")

    # 6. result.json
    res = json.loads((out / "result.json").read_text(encoding="utf-8"))
    contract = json.loads((inp / "case.json").read_text(encoding="utf-8"))["output_contract"]
    check(all(k in res for k in contract), "result.json has all output_contract keys")
    check(res["case_id"] == "SELFCHECK-A1-SYNTHETIC", "result.json case_id")
    check(res["status"] == "completed", "result.json status completed")
    check(res["technical_checker_logs"]["count"] == 1, "checker logs recorded as provenance only")
    check(res["validation"]["ok"] is True, "result.json validation ok")
    check(all(x["agent"] != "checker" for x in res["scores"]), "checker log never scored")

    # 7. validate_eval CLI
    r = run(["validate_eval.py", "--work", str(work), "--output", str(out)])
    check(r.returncode == 0 and "RESULT: PASS" in r.stdout, "validate_eval.py PASS")

    # 8. determinism
    out2 = root / "output2"
    if out2.exists():
        shutil.rmtree(out2)
    out2.mkdir(parents=True)
    shutil.copy2(out / "cards_v1.json", out2 / "cards_v1.json")
    shutil.copy2(out / "question_bank_v1.json", out2 / "question_bank_v1.json")
    shutil.copy2(out / "question_bank.md", out2 / "question_bank.md")
    r2 = run(["score.py", "--work", str(work), "--output", str(out2)])
    check(r2.returncode == 0, "second score run ok")
    check(sha(out / "scores.jsonl") == sha(out2 / "scores.jsonl") and
          sha(out / "summary.json") == sha(out2 / "summary.json") and
          sha(out / "failures.json") == sha(out2 / "failures.json"), "scoring determinism (identical artifacts)")

    # 9. version bump v2 (change Q2 only) + diff + recompute plan
    answers2 = json.loads(json.dumps(answers))
    q2 = next(c for c in answers2["cards"] if c["item_id"] == "Q2")
    q2["reference_answer"] = q2["reference_answer"] + " (synthetic v2 wording)"
    q2["required_elements"].append({"element_id": "E3", "kind": "phrase", "text": "12 weeks"})
    (work / "answers_v2.json").write_text(json.dumps(answers2, ensure_ascii=False, indent=2), encoding="utf-8")
    r = run(["build_cards.py", "--work", str(work), "--output", str(out), "--answers",
             str(work / "answers_v2.json"), "--version", "v2", "--prev", str(out / "cards_v1.json"),
             "--scores", str(out / "scores.jsonl")])
    check(r.returncode == 0 and "RESULT: PASS" in r.stdout, "v2 build PASS")
    vd = json.loads((out / "version_diff.json").read_text(encoding="utf-8"))
    check(vd["changed"] == ["Q2"] and vd["added"] == [] and vd["removed"] == [], "version diff isolates Q2")
    check(set(vd["unchanged"]) == {"Q1", "Q3", "Q4"}, "unchanged Q1/Q3/Q4 remain comparable")
    check(vd["needs_rescore"] == ["Q2"], "only Q2 needs rescoring")
    rp = json.loads((out / "recompute_plan.json").read_text(encoding="utf-8"))
    check(rp["needs_rescore"] == ["Q2"], "recompute plan lists Q2")
    stale_qs = {next(x["question_id"] for x in rows if x["score_id"] == sid) for sid in rp.get("stale_score_ids", [])}
    comp_qs = {next(x["question_id"] for x in rows if x["score_id"] == sid) for sid in rp.get("comparable_score_ids", [])}
    check(stale_qs == {"Q2"} and comp_qs == {"Q1", "Q3", "Q4"}, "score comparability mapped to unchanged items only")
    r = run(["validate_eval.py", "--work", str(work), "--output", str(out), "--cards", str(out / "cards_v1.json")])
    check(r.returncode == 0, "validate_eval still PASS with version_diff present")

    # 10. negative tests on copies of output (cards v1 still the scored set)
    def bad_copy(name):
        d = root / name
        if d.exists():
            shutil.rmtree(d)
        shutil.copytree(out, d)
        return d

    def neg(mutate, expect_substr, label, cards_file="cards_v1.json"):
        d = bad_copy("neg_" + hashlib.md5(label.encode()).hexdigest()[:6])
        mutate(d)
        rr = VE.validate(model, d / cards_file, d, work)
        ok = (not rr["ok"]) and any(expect_substr in e for e in rr["errors"])
        check(ok, label)

    def m_score(d):
        rows_ = [json.loads(x) for x in (d / "scores.jsonl").read_text(encoding="utf-8").splitlines() if x.strip()]
        rows_[0]["score"] = 1
        (d / "scores.jsonl").write_text("\n".join(json.dumps(x, ensure_ascii=False) for x in rows_) + "\n", encoding="utf-8")
    neg(m_score, "summary", "negative: tampered score breaks summary/failures")

    def m_drop(d):
        rows_ = [json.loads(x) for x in (d / "scores.jsonl").read_text(encoding="utf-8").splitlines() if x.strip()]
        rows_ = rows_[:-1]
        (d / "scores.jsonl").write_text("\n".join(json.dumps(x, ensure_ascii=False) for x in rows_) + "\n", encoding="utf-8")
    neg(m_drop, "expected exactly one score row", "negative: missing score row detected")

    def m_failure(d):
        f = json.loads((d / "failures.json").read_text(encoding="utf-8"))
        f["items"][0]["question_id"] = "Q1" if f["items"][0]["question_id"] != "Q1" else "Q2"
        (d / "failures.json").write_text(json.dumps(f, ensure_ascii=False), encoding="utf-8")
    neg(m_failure, "question/run mismatch", "negative: failure mismatching its score detected")

    def m_summary(d):
        s = json.loads((d / "summary.json").read_text(encoding="utf-8"))
        s["overall"]["mean"] = 1.234
        (d / "summary.json").write_text(json.dumps(s, ensure_ascii=False), encoding="utf-8")
    neg(m_summary, "summary.overall.mean", "negative: tampered summary detected")

    def m_card(d):
        c = json.loads((d / "cards_v1.json").read_text(encoding="utf-8"))
        c["cards"][1]["task"] = c["cards"][1]["task"] + " (edited)"
        (d / "cards_v1.json").write_text(json.dumps(c, ensure_ascii=False), encoding="utf-8")
    neg(m_card, "checksum mismatch", "negative: edited card breaks checksum")

    def m_runconfig(d):
        rc = json.loads((d / "run_config.json").read_text(encoding="utf-8"))
        rc["runs"][0]["source"] = "checker_verify_log.json"
        (d / "run_config.json").write_text(json.dumps(rc, ensure_ascii=False), encoding="utf-8")
    neg(m_runconfig, "checker", "negative: checker log counted as run detected")

    def m_contract(d):
        rj = json.loads((d / "result.json").read_text(encoding="utf-8"))
        rj.pop("failures", None)
        (d / "result.json").write_text(json.dumps(rj, ensure_ascii=False), encoding="utf-8")
    neg(m_contract, "missing output_contract key", "negative: missing contract key detected")

    def m_missing(d):
        (d / "question_bank.md").unlink()
    neg(m_missing, "missing output file question_bank.md", "negative: missing question bank md detected")

    passed, total = sum(CHECKS), len(CHECKS)
    print(f"RESULT: {'PASS' if passed == total else 'FAIL'} ({passed}/{total} checks)")
    return 0 if passed == total else 1


if __name__ == "__main__":
    sys.exit(main())
