#!/usr/bin/env python3
"""Score candidate runs against versioned cards (rule-based 0/1/2 + manual override) and build
the result panel, failure library and result.json.

Usage:
  python3 scripts/score.py --work /app/work --output /app/output [--cards /app/output/cards_v1.json]
                           [--manual /app/work/manual_review.json] [--run-id RUN]

Reads the card set, <work>/runs.json (+ <work>/candidates/<run_id>/<item_id>.json, plus any
candidate dir not listed in runs.json), <work>/source_index.json and optional manual_review.json.
Writes:
  <output>/scores.jsonl         one row per (run, card): auto_score, score, basis, matched/missing
                                elements, citation checks, raw_output_path, card checksum, rules
  <output>/summary.json         per-run / per-type / per-difficulty panel (0/1/2 counts, mean,
                                pass rate, needs_human, strengths/weaknesses, run comparison)
  <output>/failures.json        failure library (question, raw output, reason, missing elements,
                                suggested targeted question)
  <output>/run_config.json      fixed run conditions (card version/checksum, tools, budget, format)
  <output>/result_panel.md      human-readable panel
  <output>/result.json          case_id + output_contract keys + summary/scores/failures/validation
Scoring rules: element matching (phrase/number+unit/pattern) -> base 0 (none) / 1 (some) /
2 (all); expected citation missing downgrades 2->1; a fabricated citation downgrades by 1 and
flags needs_human; partial (1) and disputed rows flag needs_human. Manual scores override and
are marked disputed when they differ from auto. Technical checker logs are NEVER counted as scores.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))
import read_workorder as RW  # noqa: E402

SCORING_RULES = ["SR-0/1/2", "SR-ELEMENT", "SR-NUMBER-UNIT", "SR-CITATION", "SR-FABRICATED",
                 "SR-MANUAL"]
NUM_RE = re.compile(r"[-+]?\d+(?:[.,]\d+)?(?:[eE][-+]?\d+)?")
IDREF_RE = re.compile(r"([A-Za-z][A-Za-z0-9_\-]*#[A-Za-z0-9][A-Za-z0-9_\-]*(?:#[A-Za-z0-9_\-]+)?)")


def _norm_text(s: str) -> str:
    s = (s or "").replace("μ", "u").replace("µ", "u").replace("−", "-").replace("–", "-").replace("—", "-")
    s = re.sub(r"\s+", " ", s).strip().lower()
    return s


def _norm_unit(u: str) -> str:
    u = (u or "").replace("μ", "u").replace("µ", "u").strip().lower()
    u = re.sub(r"\s+", "", u).replace("per", "/")
    u = re.sub(r"(?<=[a-z])l(?![a-z])", "l", u)
    return u


def _loose(s: str) -> str:
    return re.sub(r"\s+", "", _norm_text(s))


def _parse_numbers(s: str) -> list:
    out = []
    for m in NUM_RE.finditer(s or ""):
        try:
            out.append(float(m.group(0).replace(",", "")))
        except ValueError:
            pass
    return out


def _load_sources(model: dict) -> dict:
    by_source = defaultdict(list)
    for s in model.get("sources") or []:
        for r in s.get("records") or []:
            by_source[r["source_id"]].append(r)
    return by_source


def _record_index(by_source: dict) -> dict:
    idx = {}
    for sid, recs in by_source.items():
        for r in recs:
            idx[r["record_id"]] = r
            pid = r.get("locator", {}).get("paragraph_id")
            if pid:
                idx.setdefault(pid, r)
    return idx


def check_citations(cand: dict, index: dict, by_source: dict, answer_text: str) -> dict:
    citations = cand.get("citations")
    if isinstance(citations, dict):
        citations = [citations]
    if not isinstance(citations, list):
        citations = []
    grounded, fabricated, unknown_loc = [], [], []
    for c in citations:
        if isinstance(c, str):
            c = {"quote": c}
        if not isinstance(c, dict):
            continue
        sid = c.get("source_id") or c.get("source")
        pid = c.get("paragraph_id") or c.get("record_id") or c.get("location")
        quote = str(c.get("quote") or c.get("text") or "").strip()
        recs = by_source.get(sid, []) if sid else [r for rs in by_source.values() for r in rs]
        rec = None
        if pid:
            rec = index.get(str(pid))
            if rec is None and sid:
                rec = next((r for r in recs if r["record_id"] == pid), None)
        if rec is None and pid:
            unknown_loc.append({"source_id": sid, "paragraph_id": pid, "quote": quote[:120]})
        if quote:
            cands = [rec] if rec is not None else recs
            ok = any(RW.record_match(r, quote) for r in cands if r)
            if not ok and rec is not None:
                # quote may come from another record of the same source
                ok = any(RW.record_match(r, quote) for r in recs)
                if ok:
                    grounded.append({"source_id": sid, "quote": quote[:120], "note": "quote found in another record of the source"})
                    continue
            if ok:
                grounded.append({"source_id": sid, "paragraph_id": pid, "quote": quote[:120]})
            else:
                fabricated.append({"source_id": sid, "paragraph_id": pid, "quote": quote[:120]})
        elif rec is not None:
            grounded.append({"source_id": rec["source_id"], "paragraph_id": rec["record_id"], "quote": ""})
    # id references inside the answer text (e.g. [S1#p1-1], S1#r2)
    for m in IDREF_RE.finditer(answer_text or ""):
        ref = m.group(1)
        rec = index.get(ref)
        if rec is None:
            # try matching by locator
            rec = next((r for r in index.values() if r.get("locator", {}).get("paragraph_id") == ref), None)
        if rec is not None:
            grounded.append({"source_id": rec["source_id"], "paragraph_id": rec["record_id"], "ref": ref})
        else:
            unknown_loc.append({"ref": ref})
    ok = len(grounded) > 0
    return {"ok": ok, "grounded": grounded[:8], "grounded_count": len(grounded),
            "fabricated": fabricated[:8], "fabricated_count": len(fabricated),
            "unknown_location": unknown_loc[:8], "unknown_location_count": len(unknown_loc)}


def match_element(e: dict, answer_norm: str, answer_raw: str, numbers: list, citation: dict) -> dict:
    kind = e.get("kind")
    eid = e.get("element_id")
    if kind == "citation":
        return {"element_id": eid, "kind": kind, "match": "matched" if citation.get("ok") else "missing",
                "detail": "citation present" if citation.get("ok") else "no grounded citation"}
    if kind == "pattern":
        try:
            if re.search(e.get("pattern") or "", answer_raw, flags=re.IGNORECASE):
                return {"element_id": eid, "kind": kind, "match": "matched"}
        except re.error:
            pass
        return {"element_id": eid, "kind": kind, "match": "missing"}
    if kind == "number":
        target = e.get("value")
        if target is None:
            return {"element_id": eid, "kind": kind, "match": "missing", "detail": "no target value"}
        abs_tol = e.get("tolerance")
        if abs_tol is None:
            abs_tol = 0.0
        rel_tol = e.get("tolerance_rel")
        if rel_tol is None:
            rel_tol = 1e-6
        hit = any(abs(n - target) <= max(float(abs_tol), abs(float(target)) * float(rel_tol)) for n in numbers)
        if not hit:
            return {"element_id": eid, "kind": kind, "match": "missing",
                    "detail": f"number {target} not found"}
        unit = e.get("unit")
        if unit:
            u = _norm_unit(unit)
            au = _norm_unit(answer_raw)
            if u and u not in au:
                return {"element_id": eid, "kind": kind, "match": "partial",
                        "detail": f"number {target} found but unit {unit!r} not in answer"}
        return {"element_id": eid, "kind": kind, "match": "matched"}
    # phrase
    texts = [e.get("text") or ""] + list(e.get("aliases") or [])
    for t in texts:
        if not t:
            continue
        if _norm_text(t) in answer_norm or _loose(t) in _loose(answer_raw):
            return {"element_id": eid, "kind": kind, "match": "matched"}
    return {"element_id": eid, "kind": kind, "match": "missing"}


def score_one(card: dict, cand: dict | None, index: dict, by_source: dict,
              manual: dict | None = None) -> dict:
    if cand is None:
        return {"question_id": card["card_id"], "auto_score": 0, "score": 0, "status": "missing_output",
                "basis": "no candidate output found for this question",
                "matched_elements": [], "partial_elements": [], "missing_elements":
                    [e["element_id"] for e in card.get("required_elements") or []],
                "citation_ok": False, "fabricated_citations": 0, "flags": ["missing_output"],
                "needs_human": False, "disputed": False}
    answer_raw = cand.get("answer") or cand.get("output") or cand.get("response") or ""
    if not isinstance(answer_raw, str):
        answer_raw = json.dumps(answer_raw, ensure_ascii=False)
    answer_norm = _norm_text(answer_raw)
    numbers = _parse_numbers(answer_raw)
    citation = check_citations(cand, index, by_source, answer_raw)
    elements = card.get("required_elements") or []
    matches = [match_element(e, answer_norm, answer_raw, numbers, citation) for e in elements]
    matched = [m for m in matches if m["match"] == "matched"]
    partial = [m for m in matches if m["match"] == "partial"]
    missing = [m for m in matches if m["match"] == "missing"]
    total = len(elements)
    if total == 0:
        base = 0
    elif len(matched) == total:
        base = 2
    elif len(matched) + len(partial) * 0.5 > 0:
        base = 1
    else:
        base = 0
    flags = []
    if partial:
        flags.append("unit_missing_or_incomplete")
    if not (answer_raw or "").strip():
        flags.append("empty_answer")
        base = 0
    # citation rules
    if card.get("expected_citation"):
        if base == 2 and not citation["ok"]:
            base = 1
            flags.append("citation_missing")
        elif base == 2 and citation["fabricated_count"] > 0:
            flags.append("citation_fabricated")
    if citation["fabricated_count"] > 0:
        base = max(0, base - 1)
        flags.append("citation_fabricated")
    auto = int(base)
    final = auto
    manual_score = None
    disputed = False
    basis_manual = ""
    if isinstance(manual, dict) and manual.get("score") in (0, 1, 2):
        manual_score = int(manual["score"])
        final = manual_score
        disputed = manual_score != auto
        basis_manual = str(manual.get("basis") or manual.get("reason") or "")
    needs_human = bool(final == 1 or disputed or citation["fabricated_count"] > 0
                       or (manual is None and auto == 1))
    basis_parts = [f"elements {len(matched)}/{total} matched",
                   f"partial={[m['element_id'] for m in partial]}" if partial else "",
                   f"missing={[m['element_id'] for m in missing]}" if missing else "",
                   f"citation_ok={citation['ok']}",
                   f"fabricated_citations={citation['fabricated_count']}" if citation["fabricated_count"] else "",
                   f"auto_score={auto}"]
    if manual_score is not None:
        basis_parts.append(f"manual_score={manual_score}" + (f" ({basis_manual})" if basis_manual else ""))
    return {"question_id": card["card_id"], "auto_score": auto, "score": final,
            "status": "scored", "basis": "; ".join(p for p in basis_parts if p),
            "matched_elements": [m["element_id"] for m in matched],
            "partial_elements": [{"element_id": m["element_id"], "detail": m.get("detail", "")} for m in partial],
            "missing_elements": [m["element_id"] for m in missing],
            "element_details": matches,
            "citation_ok": citation["ok"], "fabricated_citations": citation["fabricated_count"],
            "flags": flags, "needs_human": needs_human, "disputed": disputed,
            "manual_score": manual_score, "manual_basis": basis_manual}


def load_cards(path: Path) -> dict:
    obj = json.loads(path.read_text(encoding="utf-8"))
    return obj


def load_candidates(work: Path, model: dict) -> list:
    runs_path = work / "runs.json"
    runs = []
    if runs_path.is_file():
        runs = json.loads(runs_path.read_text(encoding="utf-8")).get("runs") or []
    known = {r["run_id"] for r in runs}
    croot = work / "candidates"
    if croot.is_dir():
        for d in sorted(croot.iterdir()):
            if d.is_dir() and d.name not in known:
                runs.append({"run_id": d.name, "agent": d.name, "model": None, "source": "work/candidates",
                             "outputs": {}})
    out = []
    for r in runs:
        rid = r["run_id"]
        d = croot / rid
        outputs = {}
        if d.is_dir():
            for p in sorted(d.glob("*.json")):
                try:
                    obj = json.loads(p.read_text(encoding="utf-8"))
                except Exception:  # noqa: BLE001
                    continue
                qid = obj.get("question_id") or p.stem
                outputs[str(qid)] = {"cand": obj, "path": str(p)}
        r2 = dict(r)
        r2["outputs_resolved"] = outputs
        out.append(r2)
    return out


def _aggregate(rows: list) -> dict:
    n = len(rows)
    dist = Counter(int(r["score"]) for r in rows)
    total = sum(int(r["score"]) for r in rows)
    return {"n": n, "counts": {"0": dist.get(0, 0), "1": dist.get(1, 0), "2": dist.get(2, 0)},
            "score_sum": total, "score_max": 2 * n,
            "mean": round(total / n, 4) if n else None,
            "pass_rate": round(dist.get(2, 0) / n, 4) if n else None,
            "needs_human": sum(1 for r in rows if r.get("needs_human")),
            "disputed": sum(1 for r in rows if r.get("disputed")),
            "missing_outputs": sum(1 for r in rows if r.get("status") == "missing_output"),
            "citation_ok": sum(1 for r in rows if r.get("citation_ok"))}


def build_summary(rows: list, runs: list) -> dict:
    by_run = defaultdict(list)
    for r in rows:
        by_run[r["run_id"]].append(r)
    runs_summary = {}
    for rid, rs in by_run.items():
        meta = next((x for x in runs if x["run_id"] == rid), {})
        agg = _aggregate(rs)
        by_type = {}
        for t in sorted({r["question_type"] for r in rs}):
            by_type[t] = _aggregate([r for r in rs if r["question_type"] == t])
        by_diff = {}
        for d in sorted({str(r["difficulty"]) for r in rs}):
            by_diff[d] = _aggregate([r for r in rs if str(r["difficulty"]) == d])
        elem_miss = Counter()
        for r in rs:
            for e in r.get("missing_elements") or []:
                elem_miss[e] += 1
        strengths = [t for t, a in by_type.items() if a["mean"] is not None and a["mean"] >= 1.5]
        weaknesses = [t for t, a in by_type.items() if a["mean"] is not None and a["mean"] < 1.0]
        runs_summary[rid] = {"run_id": rid, "agent": meta.get("agent"), "model": meta.get("model"),
                             "source": meta.get("source"), **agg,
                             "by_question_type": by_type, "by_difficulty": by_diff,
                             "top_missing_elements": [{"element_id": k, "count": v} for k, v in elem_miss.most_common(10)],
                             "strengths": strengths, "weaknesses": weaknesses}
    overall = _aggregate(rows) if rows else _aggregate([])
    ranked = sorted([{"run_id": rid, "agent": s["agent"], "mean": s["mean"]} for rid, s in runs_summary.items()],
                    key=lambda x: (-(x["mean"] or 0), x["run_id"]))
    comparison = None
    if len(ranked) >= 2:
        base = ranked[-1]
        comparison = {"baseline_run": base["run_id"], "ranking": ranked,
                      "deltas": [{"run_id": x["run_id"], "mean_delta_vs_baseline":
                                  round((x["mean"] or 0) - (base["mean"] or 0), 4)} for x in ranked]}
    return {"schema_version": "eval-summary/v1", "overall": overall, "runs": runs_summary,
            "run_comparison": comparison,
            "note": "Scores are 0/1/2 per question from the deterministic rule scorer; rows with score 1, "
                    "disputes or fabricated citations are flagged needs_human. Technical synthetic checker "
                    "logs are NOT agent scores and are excluded."}


def build_failures(rows: list, cards_by: dict, cand_by_run: dict) -> list:
    failures = []
    for r in rows:
        if int(r["score"]) >= 2 and not r.get("disputed"):
            continue
        card = cards_by.get(r["question_id"], {})
        els = {e["element_id"]: e for e in card.get("required_elements") or []}
        missing_txt = [els[e].get("text") or str(els[e].get("value")) for e in r.get("missing_elements") or [] if e in els]
        cand = (cand_by_run.get(r["run_id"]) or {}).get(r["question_id"], {})
        raw_answer = ""
        if isinstance(cand, dict):
            c = cand.get("cand") or {}
            raw_answer = str(c.get("answer") or "")
        reasons = []
        if r.get("status") == "missing_output":
            reasons.append("no candidate output for this question")
        if r.get("missing_elements"):
            reasons.append("missing elements: " + ", ".join(r["missing_elements"]))
        if r.get("partial_elements"):
            reasons.append("partial elements (e.g. number without unit): " + ", ".join(
                str(p.get("element_id")) for p in r["partial_elements"]))
        if card.get("expected_citation") and not r.get("citation_ok"):
            reasons.append("expected citation missing or ungrounded")
        if r.get("fabricated_citations"):
            reasons.append("fabricated/ungrounded citation")
        if r.get("disputed"):
            reasons.append("manual review disputed the auto score")
        failures.append({
            "failure_id": f"F{len(failures) + 1:04d}",
            "question_id": r["question_id"], "question_type": r["question_type"],
            "card_version": r["card_version"], "run_id": r["run_id"], "agent": r["agent"],
            "score": r["score"], "auto_score": r["auto_score"], "score_id": r["score_id"],
            "raw_output_path": r.get("raw_output_path"),
            "raw_answer_excerpt": raw_answer[:400],
            "reason": "; ".join(reasons),
            "missing_elements": r.get("missing_elements") or [],
            "partial_elements": r.get("partial_elements") or [],
            "citation_ok": r.get("citation_ok"), "fabricated_citations": r.get("fabricated_citations", 0),
            "suggested_targeted_question": {
                "based_on": r["question_id"],
                "focus": missing_txt,
                "draft": (f"Targeted practice for {r['question_id']}: answer the same task while explicitly covering "
                          + (", ".join(missing_txt) if missing_txt else "all required elements and a verifiable citation")),
            },
            "needs_human": r.get("needs_human", False),
        })
    return failures


def render_panel(summary: dict, rows: list, failures: list, card_version: str) -> str:
    lines = [f"# Result panel — card set {card_version}", "",
             f"- questions: **{summary['overall']['n'] // max(1, len(summary['runs'])) if summary['runs'] else 0}** per run; "
             f"runs: **{len(summary['runs'])}**; score rows: **{len(rows)}**; failures: **{len(failures)}**",
             f"- overall mean: **{summary['overall']['mean']}** / 2; distribution: {summary['overall']['counts']}", ""]
    lines += ["## Runs", "", "| run | agent | model | n | mean/2 | 0 | 1 | 2 | pass(2) | needs_human |",
              "|---|---|---|---:|---:|---:|---:|---:|---:|---:|"]
    for rid, s in summary["runs"].items():
        lines.append(f"| {rid} | {s.get('agent')} | {s.get('model')} | {s['n']} | {s['mean']} | "
                     f"{s['counts']['0']} | {s['counts']['1']} | {s['counts']['2']} | {s['pass_rate']} | {s['needs_human']} |")
    if summary.get("run_comparison"):
        lines += ["", "### Run comparison", ""]
        for d in summary["run_comparison"]["deltas"]:
            lines.append(f"- `{d['run_id']}`: Δmean vs `{summary['run_comparison']['baseline_run']}` = {d['mean_delta_vs_baseline']}")
    lines += ["", "## By question type", ""]
    for rid, s in summary["runs"].items():
        lines += [f"### {rid}", "", "| type | n | mean/2 | 0 | 1 | 2 |", "|---|---:|---:|---:|---:|---:|"]
        for t, a in s["by_question_type"].items():
            lines.append(f"| {t} | {a['n']} | {a['mean']} | {a['counts']['0']} | {a['counts']['1']} | {a['counts']['2']} |")
        if s.get("strengths"):
            lines.append(f"\n- strengths (mean ≥ 1.5): {', '.join(s['strengths'])}")
        if s.get("weaknesses"):
            lines.append(f"- weaknesses (mean < 1.0): {', '.join(s['weaknesses'])}")
        if s.get("top_missing_elements"):
            lines.append("- top missing elements: " + ", ".join(
                f"{x['element_id']}×{x['count']}" for x in s["top_missing_elements"]))
        lines.append("")
    lines += ["## Per-question scores", "",
              "| run | question | score | auto | manual | basis |", "|---|---|---:|---:|---:|---|"]
    for r in rows:
        lines.append(f"| {r['run_id']} | {r['question_id']} | {r['score']} | {r['auto_score']} | "
                     f"{r.get('manual_score') if r.get('manual_score') is not None else '—'} | {str(r['basis'])[:180]} |")
    lines += ["", "## Failure library (top 30)", ""]
    for f in failures[:30]:
        lines.append(f"- **{f['failure_id']}** {f['run_id']}/{f['question_id']} score={f['score']}: {f['reason']}"
                     f" (raw: `{f['raw_output_path']}`)")
    return "\n".join(lines) + "\n"


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--work", default="/app/work")
    ap.add_argument("--output", default="/app/output")
    ap.add_argument("--cards", default=None)
    ap.add_argument("--manual", default=None)
    a = ap.parse_args(argv)
    work, out = Path(a.work), Path(a.output)
    out.mkdir(parents=True, exist_ok=True)
    model_path = work / "workorder_model.json"
    if not model_path.is_file():
        print(f"ERROR: {model_path} missing; run read_workorder.py first", file=sys.stderr)
        return 2
    model = json.loads(model_path.read_text(encoding="utf-8"))
    cards_path = Path(a.cards) if a.cards else None
    if cards_path is None:
        cands = sorted(out.glob("cards_v*.json"))
        if not cands:
            print("ERROR: no cards_v*.json in output; run build_cards.py first", file=sys.stderr)
            return 2
        cards_path = cands[-1]
    cards_obj = load_cards(cards_path)
    cards = cards_obj.get("cards") or []
    card_version = cards_obj.get("card_set_version") or "v1"
    by_source = _load_sources(model)
    index = _record_index(by_source)

    manual_path = Path(a.manual) if a.manual else work / "manual_review.json"
    manual = json.loads(manual_path.read_text(encoding="utf-8")) if manual_path.is_file() else {}
    runs = load_candidates(work, model)
    manual_pair, manual_bare = {}, {}
    if isinstance(manual, dict):
        ms = manual.get("scores")
        if isinstance(ms, dict):
            for k, v in ms.items():
                if isinstance(v, dict):
                    if ":" in k:
                        r_, q_ = k.split(":", 1)
                        manual_pair[(r_, q_)] = v
                    else:
                        manual_bare[k] = v
        for e in (manual.get("entries") or manual.get("reviews") or []):
            if isinstance(e, dict) and e.get("run_id") and e.get("question_id"):
                manual_pair[(str(e["run_id"]), str(e["question_id"]))] = e
    rows = []
    cand_by_run = {}
    for run in runs:
        rid = run["run_id"]
        cand_by_run[rid] = {}
        for card in cards:
            qid = card["card_id"]
            cand_entry = (run.get("outputs_resolved") or {}).get(qid)
            cand = cand_entry["cand"] if cand_entry else None
            cand_by_run[rid][qid] = cand_entry
            m = manual_pair.get((rid, qid))
            if m is None and len(runs) == 1:
                m = manual_bare.get(qid)
            sc = score_one(card, cand, index, by_source, m)
            row = {
                "score_id": f"S{len(rows) + 1:04d}",
                "question_id": qid, "question_type": card.get("question_type"),
                "difficulty": card.get("difficulty"),
                "card_version": card_version, "card_checksum": card.get("checksum"),
                "run_id": rid, "agent": run.get("agent"), "model": run.get("model"),
                "score": sc["score"], "auto_score": sc["auto_score"],
                "manual_score": sc.get("manual_score"), "disputed": sc.get("disputed", False),
                "basis": sc["basis"],
                "matched_elements": sc.get("matched_elements", []),
                "partial_elements": sc.get("partial_elements", []),
                "missing_elements": sc.get("missing_elements", []),
                "citation_ok": sc.get("citation_ok"), "fabricated_citations": sc.get("fabricated_citations", 0),
                "flags": sc.get("flags", []), "needs_human": sc.get("needs_human", False),
                "status": sc.get("status", "scored"),
                "raw_output_path": (cand_entry or {}).get("path"),
                "run_config_ref": f"run_config.json#{rid}",
                "scoring_rules": SCORING_RULES,
            }
            rows.append(row)

    summary = build_summary(rows, runs)
    cards_by = {c["card_id"]: c for c in cards}
    failures = build_failures(rows, cards_by, cand_by_run)

    # write outputs
    (out / "scores.jsonl").write_text(
        "\n".join(json.dumps(r, ensure_ascii=False) for r in rows) + ("\n" if rows else ""), encoding="utf-8")
    failures_obj = {"schema_version": "failure-library/v1", "count": len(failures), "items": failures}
    (out / "failures.json").write_text(json.dumps(failures_obj, ensure_ascii=False, indent=2), encoding="utf-8")
    (out / "summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    manifest_path = out / f"question_bank_{card_version}.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8")) if manifest_path.is_file() else {}
    run_config = {
        "schema_version": "run-config/v1", "card_set_version": card_version,
        "cards_checksum": cards_obj.get("checksum"),
        "fixed_conditions": {
            "tool_permissions": "read-only input + task-provided tools; no network",
            "prompt_version": f"card task text ({card_version})",
            "resource_budget": "64 model requests, 900 s, 16384 tokens per response including reasoning",
            "output_format": "work/candidates/<run_id>/<item_id>.json {question_id, answer, citations[], status}",
            "scoring": "rule-based 0/1/2 (required elements + citation) with optional manual override",
        },
        "runs": [{"run_id": r["run_id"], "agent": r.get("agent"), "model": r.get("model"),
                  "source": r.get("source"), "outputs": sorted((r.get("outputs_resolved") or {}).keys())}
                 for r in runs],
    }
    (out / "run_config.json").write_text(json.dumps(run_config, ensure_ascii=False, indent=2), encoding="utf-8")
    (out / "result_panel.md").write_text(render_panel(summary, rows, failures, card_version), encoding="utf-8")
    checker = model.get("checker_logs") or []
    if checker:
        (out / "checker_logs.json").write_text(json.dumps(
            {"note": "Technical/synthetic checker logs from the workorder — NOT agent scores and NOT "
                     "independent semantic validation; preserved for provenance only.", "items": checker},
            ensure_ascii=False, indent=2), encoding="utf-8")

    # ---- result.json
    contract = model.get("output_contract")
    if not isinstance(contract, dict) or not contract:
        contract = {"case_id": "", "status": "", "result": ""}
    n_expected = len(cards) * max(1, len(runs))
    missing_out = sum(1 for r in rows if r["status"] == "missing_output")
    status = "input_error" if not cards or not runs else ("partial" if missing_out else "completed")
    result_obj = {"summary": summary["overall"],
                  "outputs": {"cards": cards_path.name,
                              "question_bank": f"question_bank_{card_version}.json",
                              "scores": "scores.jsonl", "summary": "summary.json",
                              "failures": "failures.json", "run_config": "run_config.json",
                              "result_panel": "result_panel.md"},
                  "run_count": len(runs), "expected_score_rows": n_expected,
                  "score_rows": len(rows)}
    payload = {}
    for key in contract:
        if key == "case_id":
            payload[key] = model.get("case_id")
        elif key == "status":
            payload[key] = status
        elif key in ("result", "results", "scores", "summary"):
            payload[key] = result_obj if key in ("result", "results") else (
                rows if key == "scores" else summary)
        elif key in ("failures", "failure_library"):
            payload[key] = failures
        elif key in ("cards", "question_bank"):
            payload[key] = manifest or {"cards_file": cards_path.name, "card_count": len(cards)}
        elif key in ("run_config", "runs"):
            payload[key] = run_config
        else:
            payload[key] = None
    payload.setdefault("case_id", model.get("case_id"))
    payload["status"] = status
    payload["result"] = result_obj
    payload["summary"] = summary
    payload["scores"] = rows
    payload["failures"] = failures
    payload["question_bank"] = manifest or {"cards_file": cards_path.name, "card_count": len(cards)}
    payload["run_config"] = run_config
    payload["technical_checker_logs"] = {"count": len(checker),
                                         "note": "not scores; not independent semantic validation"}
    payload["version_diff"] = (json.loads((out / "version_diff.json").read_text(encoding="utf-8"))
                               if (out / "version_diff.json").is_file() else None)
    payload["recompute_plan"] = (json.loads((out / "recompute_plan.json").read_text(encoding="utf-8"))
                                 if (out / "recompute_plan.json").is_file() else None)
    payload["source"] = model.get("source") or {}
    payload["run"] = {"generated_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
                      "scorer": "score.py/v1", "skill": "reading-benchmark-eval"}

    # write result.json before validation (the gate checks its presence/keys), then re-write with the report
    (out / "result.json").write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import validate_eval as VE  # noqa: E402
    report = VE.validate(model, cards_path, out, work)
    payload["validation"] = {"ok": report["ok"], "errors": report["errors"], "checks": report.get("checks", {})}
    (out / "result.json").write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")

    print(json.dumps({"card_version": card_version, "runs": [r["run_id"] for r in runs],
                      "score_rows": len(rows), "status": status,
                      "overall": summary["overall"],
                      "failures": len(failures), "validation_ok": report["ok"],
                      "errors": report["errors"][:10]}, ensure_ascii=False, indent=2))
    print("RESULT:", "PASS" if report["ok"] else "FAIL")
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
