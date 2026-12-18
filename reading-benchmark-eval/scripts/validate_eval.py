#!/usr/bin/env python3
"""Gate for the benchmark/evaluation deliverables.

Usage:
  python3 scripts/validate_eval.py --work /app/work --output /app/output [--cards PATH]

Checks:
  * required outputs exist (cards, question bank manifest/md, scores, summary, failures,
    run_config, result_panel, result.json)
  * cards: coverage of workorder items, required fields, rubric 0/1/2, evidence quotes grounded
    in provided sources, element kinds valid, checksums match manifest
  * scores: every (run, question) pair scored exactly once; score/auto_score in {0,1,2};
    basis present; card_checksum matches the card; raw_output_path exists for scored rows;
    no technical checker log is used as a run/score
  * summary matches recomputation from scores.jsonl
  * failures: each references an existing score id, question, run, raw output; exactly one
    failure per score < 2
  * manual overrides: score == manual_score and disputed == (manual != auto) when applied
  * version diff: needs_rescore == added ∪ changed, comparable == unchanged, recompute plan agrees
  * result.json has case_id + every output_contract key and consistent counts
  * deterministic recomputation: re-scoring candidate answers reproduces auto_score and elements
Exit 0 = PASS, 1 = FAIL.
"""
from __future__ import annotations

import argparse
import json
import sys
from collections import Counter, defaultdict
from pathlib import Path

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))
import build_cards as BC  # noqa: E402
import score as SC  # noqa: E402


def _load_lines(p: Path):
    if not p.is_file():
        return []
    return [json.loads(x) for x in p.read_text(encoding="utf-8").splitlines() if x.strip()]


def validate(model: dict, cards_path: Path, out_dir: Path, work_dir: Path | None = None) -> dict:
    out = Path(out_dir)
    work = Path(work_dir) if work_dir else None
    errors: list[str] = []
    checks: dict = {}

    def err(m):
        errors.append(m)

    if not cards_path.is_file():
        return {"ok": False, "errors": [f"cards file {cards_path} missing"], "checks": {}}
    cards_obj = json.loads(cards_path.read_text(encoding="utf-8"))
    cards = cards_obj.get("cards") or []
    version = cards_obj.get("card_set_version") or "v1"
    required = [cards_path.name, f"question_bank_{version}.json", "question_bank.md", "scores.jsonl",
                "summary.json", "failures.json", "run_config.json", "result_panel.md", "result.json"]
    for f in required:
        if not (out / f).is_file():
            err(f"missing output file {f}")
    if errors:
        return {"ok": False, "errors": errors, "checks": checks}

    # ---- cards
    index = BC.build_index(model)
    card_report = BC.validate_cards(cards, model, index)
    for e in card_report["errors"]:
        err("card: " + e)
    checks["cards"] = len(cards)
    checks["card_errors"] = len(card_report["errors"])
    manifest = json.loads((out / f"question_bank_{version}.json").read_text(encoding="utf-8"))
    if manifest.get("cards_checksum") != cards_obj.get("checksum"):
        err("question bank manifest cards_checksum != cards checksum")
    for c in cards:
        if manifest.get("card_checksums", {}).get(c["card_id"]) != c.get("checksum"):
            err(f"manifest checksum mismatch for card {c.get('card_id')}")
    checks["sources"] = len(model.get("sources") or [])

    # ---- scores
    rows = _load_lines(out / "scores.jsonl")
    cards_by = {c["card_id"]: c for c in cards}
    run_config = json.loads((out / "run_config.json").read_text(encoding="utf-8"))
    run_ids = [r["run_id"] for r in run_config.get("runs") or []]
    if any(any(k in str(r.get("source") or "").lower() for k in ("checker", "verify", "technical"))
           for r in run_config.get("runs") or []):
        err("a technical/checker file is listed as a run (checker logs are not scores)")
    seen_pairs = Counter()
    for r in rows:
        q = r.get("question_id")
        rid = r.get("run_id")
        seen_pairs[(rid, q)] += 1
        if q not in cards_by:
            err(f"score {r.get('score_id')} references unknown question {q}")
            continue
        if r.get("card_checksum") != cards_by[q].get("checksum"):
            err(f"score {r.get('score_id')} card_checksum does not match card {q}")
        if r.get("card_version") != version:
            err(f"score {r.get('score_id')} card_version {r.get('card_version')} != {version}")
        if r.get("score") not in (0, 1, 2) or r.get("auto_score") not in (0, 1, 2):
            err(f"score {r.get('score_id')} has non-0/1/2 value ({r.get('score')}, {r.get('auto_score')})")
        if not str(r.get("basis") or "").strip():
            err(f"score {r.get('score_id')} has empty basis")
        if rid not in run_ids:
            err(f"score {r.get('score_id')} run_id {rid} not in run_config runs")
        if r.get("status") == "scored":
            p = r.get("raw_output_path")
            if not p or not Path(p).is_file():
                err(f"score {r.get('score_id')} raw_output_path missing or not a file: {p!r}")
            if f"scores.jsonl" and not r.get("scoring_rules"):
                err(f"score {r.get('score_id')} has no scoring_rules")
        if r.get("manual_score") is not None:
            if r.get("score") != r.get("manual_score"):
                err(f"score {r.get('score_id')} final score != manual_score")
        exp_disputed = bool(r.get("manual_score") is not None and r.get("manual_score") != r.get("auto_score"))
        if bool(r.get("disputed")) != exp_disputed:
            err(f"score {r.get('score_id')} disputed flag inconsistent with manual vs auto")
    for rid in run_ids:
        for c in cards:
            if seen_pairs[(rid, c["card_id"])] != 1:
                err(f"expected exactly one score row for ({rid}, {c['card_id']}), got {seen_pairs[(rid, c['card_id'])]}")
    checks["scores"] = len(rows)
    checks["runs"] = len(run_ids)
    checks["expected_rows"] = len(run_ids) * len(cards)

    # ---- summary consistency
    summary = json.loads((out / "summary.json").read_text(encoding="utf-8"))
    by_run = defaultdict(list)
    for r in rows:
        by_run[r["run_id"]].append(r)
    agg = SC._aggregate(rows) if rows else SC._aggregate([])
    ov = summary.get("overall") or {}
    for k in ("n", "counts", "score_sum", "mean", "pass_rate", "needs_human"):
        if ov.get(k) != agg.get(k):
            err(f"summary.overall.{k} {ov.get(k)!r} != recomputed {agg.get(k)!r}")
    for rid, rs in by_run.items():
        s = (summary.get("runs") or {}).get(rid)
        if not s:
            err(f"summary missing run {rid}")
            continue
        a = SC._aggregate(rs)
        for k in ("n", "counts", "score_sum", "mean", "pass_rate", "needs_human"):
            if s.get(k) != a.get(k):
                err(f"summary.runs[{rid}].{k} {s.get(k)!r} != recomputed {a.get(k)!r}")

    # ---- failures
    fails = json.loads((out / "failures.json").read_text(encoding="utf-8")).get("items") or []
    score_by_id = {r["score_id"]: r for r in rows}
    for f in fails:
        r = score_by_id.get(f.get("score_id"))
        if not r:
            err(f"failure {f.get('failure_id')} references unknown score_id {f.get('score_id')}")
            continue
        if int(r["score"]) >= 2 and not r.get("disputed"):
            err(f"failure {f.get('failure_id')} refers to a score >= 2 without dispute")
        if f.get("question_id") != r.get("question_id") or f.get("run_id") != r.get("run_id"):
            err(f"failure {f.get('failure_id')} question/run mismatch with its score")
        if f.get("raw_output_path") != r.get("raw_output_path"):
            err(f"failure {f.get('failure_id')} raw_output_path mismatch")
        if not str(f.get("reason") or "").strip():
            err(f"failure {f.get('failure_id')} has empty reason")
    low = [r["score_id"] for r in rows if int(r["score"]) < 2 or r.get("disputed")]
    if {f.get("score_id") for f in fails} != set(low):
        err(f"failures do not exactly cover scores < 2 or disputed ({len(fails)} vs {len(low)})")
    checks["failures"] = len(fails)

    # ---- manual override file consistency
    manual_path = (work / "manual_review.json") if work else None
    if manual_path and manual_path.is_file():
        manual = json.loads(manual_path.read_text(encoding="utf-8"))
        ms = manual.get("scores") if isinstance(manual, dict) else {}
        if isinstance(ms, dict):
            for k, m in ms.items():
                if not isinstance(m, dict) or m.get("score") not in (0, 1, 2):
                    continue
                for r in rows:
                    if ":" in k:
                        rid_, q_ = k.split(":", 1)
                        hit = r["run_id"] == rid_ and r["question_id"] == q_
                    else:
                        hit = r["question_id"] == k and len(run_ids) == 1
                    if hit and r.get("manual_score") != int(m["score"]):
                        err(f"manual score for {k} not applied to {r['score_id']}")

    # ---- version diff / recompute plan
    vd_path = out / "version_diff.json"
    if vd_path.is_file():
        vd = json.loads(vd_path.read_text(encoding="utf-8"))
        if set(vd.get("needs_rescore") or []) != set(vd.get("added") or []) | set(vd.get("changed") or []):
            err("version_diff.needs_rescore != added ∪ changed")
        if set(vd.get("comparable") or []) & set(vd.get("needs_rescore") or []):
            err("version_diff.comparable overlaps needs_rescore")
        rp_path = out / "recompute_plan.json"
        if rp_path.is_file():
            rp = json.loads(rp_path.read_text(encoding="utf-8"))
            if set(rp.get("needs_rescore") or []) != set(vd.get("needs_rescore") or []):
                err("recompute_plan.needs_rescore != version_diff.needs_rescore")
        checks["needs_rescore"] = len(vd.get("needs_rescore") or [])

    # ---- result.json
    result = json.loads((out / "result.json").read_text(encoding="utf-8"))
    contract = model.get("output_contract") if isinstance(model.get("output_contract"), dict) else {}
    for k in contract:
        if k not in result:
            err(f"result.json missing output_contract key {k!r}")
    if str(result.get("case_id")) != str(model.get("case_id")):
        err("result.json case_id != input case_id")
    if (result.get("result") or {}).get("score_rows") != len(rows):
        err("result.json result.score_rows != scores.jsonl rows")
    if result.get("technical_checker_logs") is None:
        err("result.json missing technical_checker_logs provenance note")

    # ---- deterministic recomputation of auto_score
    by_source = SC._load_sources(model)
    idx = SC._record_index(by_source)
    rechecked = 0
    for r in rows:
        if r.get("status") != "scored":
            continue
        p = r.get("raw_output_path")
        if not p or not Path(p).is_file():
            continue
        cand = json.loads(Path(p).read_text(encoding="utf-8"))
        card = cards_by.get(r["question_id"])
        if card is None:
            continue
        sc = SC.score_one(card, cand, idx, by_source, None)
        rechecked += 1
        if sc["auto_score"] != r["auto_score"]:
            err(f"recomputed auto_score {sc['auto_score']} != recorded {r['auto_score']} for {r['score_id']}")
        if set(sc.get("missing_elements") or []) != set(r.get("missing_elements") or []):
            err(f"recomputed missing_elements differ for {r['score_id']}")
    checks["recomputed_rows"] = rechecked
    return {"ok": len(errors) == 0, "errors": errors, "checks": checks}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--work", default="/app/work")
    ap.add_argument("--output", default="/app/output")
    ap.add_argument("--cards", default=None)
    a = ap.parse_args(argv)
    work = Path(a.work)
    model_path = work / "workorder_model.json"
    if not model_path.is_file():
        print(f"ERROR: {model_path} missing; run read_workorder.py first", file=sys.stderr)
        return 2
    model = json.loads(model_path.read_text(encoding="utf-8"))
    cards_path = Path(a.cards) if a.cards else None
    if cards_path is None:
        cands = sorted(Path(a.output).glob("cards_v*.json"))
        if not cands:
            print("ERROR: no cards_v*.json in output; run build_cards.py first", file=sys.stderr)
            return 2
        cards_path = cands[-1]
    report = validate(model, cards_path, Path(a.output), work)
    print(json.dumps(report, ensure_ascii=False, indent=2))
    print("RESULT:", "PASS" if report["ok"] else "FAIL")
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
