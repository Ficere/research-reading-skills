#!/usr/bin/env python3
"""Turn the benchmark-draft workorder + agent answers into versioned, source-grounded cards.

Usage:
  python3 scripts/build_cards.py --work /app/work --output /app/output \
          [--answers /app/work/answers.json] [--version v1] [--prev /app/output/cards_v1.json]

Reads <work>/workorder_model.json and <work>/answers.json (per item: reference_answer,
required_elements, rubric 0/1/2, evidence quotes, question_type, difficulty, license) and writes:
  <output>/cards_<version>.json           finalized cards (deterministic checksums)
  <output>/question_bank_<version>.json   manifest (cards checksum, source hashes, item ids)
  <output>/question_bank.md               human-readable bank
  <output>/version_diff.json              when --prev is given: changed/added/removed items,
                                          comparable vs needs_rescore question ids (+ recompute_plan)
Validation (blocks with exit 1):
  every workorder item has exactly one card; task/reference answer/elements/rubric 0-2 present;
  each evidence quote is grounded in a supplied source record; element kinds valid; number
  elements parseable; pattern elements compile; source_ids exist; checksum matches.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from pathlib import Path

sys.dont_write_bytecode = True

sys.path.insert(0, str(Path(__file__).resolve().parent))
import read_workorder as RW  # noqa: E402

CARD_SCHEMA = "question-cards/v1"
ELEMENT_KINDS = {"phrase", "number", "pattern", "citation"}
DEFAULT_RUBRIC = {
    "0": "No required element is correct, the answer contradicts the provided source(s), or it is empty/off-task.",
    "1": "Partially correct: some required elements match the reference answer; missing/incorrect elements or unsupported claims remain.",
    "2": "Fully correct: every required element matches the reference answer (units/conditions preserved) and, when required, the answer cites a verifiable source location.",
}


def _sha_json(obj) -> str:
    return hashlib.sha256(json.dumps(obj, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")).hexdigest()


def _norm_ws(s: str) -> str:
    return re.sub(r"\s+", " ", s or "").strip()


def _norm_key(s: str) -> str:
    return re.sub(r"[\s_\-]+", "", (s or "").strip().lower())


def _num_from_text(text: str):
    m = re.search(r"[-+]?\d+(?:[.,]\d+)?(?:[eE][-+]?\d+)?", str(text or ""))
    if not m:
        return None
    try:
        return float(m.group(0).replace(",", ""))
    except ValueError:
        return None


def normalize_element(e, idx: int) -> dict:
    if isinstance(e, str):
        e = {"text": e}
    e = dict(e or {})
    kind = str(e.get("kind") or e.get("type") or "phrase").lower()
    if kind not in ELEMENT_KINDS:
        kind = "phrase"
    out = {"element_id": str(e.get("element_id") or e.get("id") or f"E{idx + 1}"),
           "kind": kind,
           "text": str(e.get("text") or e.get("description") or e.get("label") or e.get("value") or ""),
           "required": bool(e.get("required", True))}
    if "aliases" in e and isinstance(e["aliases"], list):
        out["aliases"] = [str(x) for x in e["aliases"] if str(x).strip()]
    if e.get("weight") is not None:
        out["weight"] = e["weight"]
    if kind == "number":
        v = e.get("value")
        if v is None:
            v = _num_from_text(e.get("text") or e.get("number"))
        if v is not None:
            out["value"] = float(str(v).replace(",", ""))
        if e.get("unit") is not None:
            out["unit"] = str(e["unit"])
        if e.get("tolerance") is not None:
            try:
                out["tolerance"] = float(e["tolerance"])
            except (TypeError, ValueError):
                pass
        if e.get("tolerance_rel") is not None:
            try:
                out["tolerance_rel"] = float(e["tolerance_rel"])
            except (TypeError, ValueError):
                pass
    if kind == "pattern":
        out["pattern"] = str(e.get("pattern") or e.get("regex") or "")
    return out


def normalize_answers(answers) -> dict:
    """Accept {cards:[...]}, {items:[...]}, {item_id: {...}} or list."""
    if isinstance(answers, list):
        items = answers
    elif isinstance(answers, dict):
        items = None
        for k in ("cards", "items", "answers", "questions"):
            if isinstance(answers.get(k), list):
                items = answers[k]
                break
        if items is None:
            items = []
            for k, v in answers.items():
                if isinstance(v, dict):
                    d = dict(v)
                    d.setdefault("item_id", k)
                    items.append(d)
    else:
        items = []
    out = {}
    for a in items:
        if not isinstance(a, dict):
            continue
        iid = a.get("item_id") or a.get("question_id") or a.get("qid") or a.get("id")
        if iid in (None, ""):
            continue
        out[str(iid)] = a
    return out


def _rubric(a: dict, elements: list) -> dict:
    r = a.get("rubric")
    if isinstance(r, list) and len(r) == 3:
        r = {"0": str(r[0]), "1": str(r[1]), "2": str(r[2])}
    if isinstance(r, dict):
        out = {}
        for k in ("0", "1", "2"):
            v = r.get(k, r.get(int(k)) if isinstance(r.get(int(k), None), str) else None)
            if v is not None and str(v).strip():
                out[k] = str(v).strip()
        if set(out) == {"0", "1", "2"}:
            return out
    # fall back to a filled default template (flagged in the card)
    base = dict(DEFAULT_RUBRIC)
    if elements:
        base["1"] = "Partially correct: matches some of the required elements (" + "; ".join(
            (e.get("text") or str(e.get("value", "")))[:60] for e in elements)[:400] + ")."
        base["2"] = "Fully correct: matches all required elements (" + "; ".join(
            (e.get("text") or str(e.get("value", "")))[:60] for e in elements)[:400] + ")" + \
            " and cites a verifiable source location when required."
    return base


def build_cards(model: dict, answers, version: str = "v1") -> tuple[list, list]:
    items = model.get("items") or []
    ans_by = normalize_answers(answers)
    items_by = {it["item_id"]: it for it in items}
    cards = []
    warnings = []
    for it in items:
        iid = it["item_id"]
        a = ans_by.get(iid, {})
        task = (a.get("task") or it.get("task") or "").strip()
        elements = [normalize_element(e, i) for i, e in enumerate(a.get("required_elements") or [])]
        rubric = _rubric(a, elements)
        if "rubric" not in a and not it.get("draft_rubric"):
            warnings.append(f"{iid}: rubric missing in answers.json; filled default rubric template")
        elif not (isinstance(a.get("rubric"), (dict, list))):
            warnings.append(f"{iid}: rubric missing in answers.json; filled default rubric template")
        evidence = []
        for ev in (a.get("evidence") or []):
            if isinstance(ev, str):
                ev = {"quote": ev}
            if not isinstance(ev, dict):
                continue
            e = dict(ev)
            quote = str(e.get("quote") or e.get("text") or "").strip()
            sid = e.get("source_id") or e.get("source")
            pid = e.get("paragraph_id") or e.get("record_id") or e.get("location")
            if not sid and isinstance(pid, str) and "#" in pid:
                sid = pid.split("#", 1)[0]
            evidence.append({"source_id": sid, "paragraph_id": pid, "quote": quote})
        card = {
            "card_id": iid,
            "item_id": iid,
            "version": version,
            "task": task,
            "question_type": str(a.get("question_type") or it.get("question_type") or "general"),
            "difficulty": str(a.get("difficulty") or it.get("difficulty") or "unspecified"),
            "source_ids": list(a.get("source_ids") or it.get("source_ids") or []),
            "reference_answer": str(a.get("reference_answer") or a.get("answer") or it.get("draft_answer") or "").strip(),
            "required_elements": elements,
            "rubric": rubric,
            "rubric_source": "agent" if isinstance(a.get("rubric"), (dict, list)) else "default-template",
            "evidence": evidence,
            "expected_citation": bool(a.get("expected_citation", True)),
            "license": str(a.get("license") or "organizer-provided; evaluation-use only"),
            "status": str(a.get("status") or "final"),
            "notes": a.get("notes") or "",
        }
        if not card["source_ids"] and evidence:
            card["source_ids"] = sorted({e["source_id"] for e in evidence if e.get("source_id")})
        if not card["evidence"] and not card["expected_citation"]:
            warnings.append(f"{iid}: no evidence and expected_citation=false; source grounding unverified")
        card["checksum"] = _sha_json({k: v for k, v in card.items() if k not in ("checksum", "version")})
        cards.append(card)
    for iid in ans_by:
        if iid not in items_by:
            warnings.append(f"{iid}: answers.json has an item_id not present in the workorder")
    return cards, warnings


def build_index(model: dict) -> dict:
    records = []
    for s in model.get("sources") or []:
        for r in s.get("records") or []:
            records.append({"record_id": r["record_id"], "source_id": r["source_id"],
                            "kind": r.get("kind", "paragraph"), "text": r.get("text", ""),
                            "locator": r.get("locator", {})})
    return {"records": records}


def _find_source(index: dict, source_id: str) -> list:
    return [r for r in index["records"] if r["source_id"] == source_id]


def validate_cards(cards: list, model: dict, index: dict) -> dict:
    errors, warnings = [], []
    items = model.get("items") or []
    item_ids = [it["item_id"] for it in items]
    seen = {}
    src_ids = {s["source_id"] for s in model.get("sources") or []}
    for c in cards:
        iid = c.get("card_id") or c.get("item_id")
        if iid in seen:
            errors.append(f"duplicate card for item {iid}")
        seen[iid] = c
    for iid in item_ids:
        if iid not in seen:
            errors.append(f"workorder item {iid} has no card")
    for iid in seen:
        if iid not in item_ids:
            errors.append(f"card {iid} is not a workorder item")
    for c in cards:
        iid = c.get("card_id")
        if not str(c.get("task", "")).strip():
            errors.append(f"{iid}: empty task")
        if not str(c.get("reference_answer", "")).strip():
            errors.append(f"{iid}: empty reference_answer")
        els = c.get("required_elements") or []
        if not els:
            errors.append(f"{iid}: no required_elements (cannot score 0/1/2)")
        ids = set()
        for e in els:
            eid = e.get("element_id")
            if not eid or eid in ids:
                errors.append(f"{iid}: missing/duplicate element_id {eid!r}")
            ids.add(eid)
            kind = e.get("kind")
            if kind not in ELEMENT_KINDS:
                errors.append(f"{iid}/{eid}: unknown element kind {kind!r}")
            if kind == "phrase" and not str(e.get("text", "")).strip():
                errors.append(f"{iid}/{eid}: phrase element has no text")
            if kind == "number":
                if e.get("value") is None:
                    errors.append(f"{iid}/{eid}: number element has no parseable value")
                if not str(e.get("text", "")).strip() and e.get("value") is None:
                    errors.append(f"{iid}/{eid}: number element has no text/value")
            if kind == "pattern":
                try:
                    re.compile(e.get("pattern") or "")
                except re.error as exc:
                    errors.append(f"{iid}/{eid}: invalid regex: {exc}")
                if not e.get("pattern"):
                    errors.append(f"{iid}/{eid}: pattern element without pattern")
        rb = c.get("rubric") or {}
        for k in ("0", "1", "2"):
            if not str(rb.get(k, "")).strip():
                errors.append(f"{iid}: rubric level {k} missing")
        for sid in c.get("source_ids") or []:
            if sid not in src_ids:
                errors.append(f"{iid}: source_id {sid} not in provided sources {sorted(src_ids)}")
        if c.get("expected_citation") and not c.get("evidence"):
            errors.append(f"{iid}: expected_citation=true but no evidence entries")
        for j, ev in enumerate(c.get("evidence") or []):
            quote = str(ev.get("quote", "")).strip()
            sid = ev.get("source_id")
            pid = ev.get("paragraph_id")
            if not quote:
                errors.append(f"{iid}: evidence[{j}] has empty quote")
                continue
            pool = _find_source(index, sid) if sid else index["records"]
            if sid and sid not in src_ids:
                errors.append(f"{iid}: evidence[{j}] source_id {sid} not in provided sources")
            if pid:
                cited = [r for r in pool if r["record_id"] == pid or r.get("locator", {}).get("paragraph_id") == pid]
                if cited:
                    if not any(RW.record_match(r, quote) for r in cited):
                        hits = [r["record_id"] for r in pool if RW.record_match(r, quote)]
                        if hits:
                            errors.append(f"{iid}: evidence[{j}] quote not in cited {pid}; found in {hits[:3]}")
                        else:
                            errors.append(f"{iid}: evidence[{j}] quote not found in source {sid}")
                else:
                    if not any(RW.record_match(r, quote) for r in pool):
                        errors.append(f"{iid}: evidence[{j}] quote not found in source {sid} (and paragraph_id {pid} unknown)")
                    else:
                        warnings.append(f"{iid}: evidence[{j}] paragraph_id {pid} not in index; quote located")
            else:
                if not any(RW.record_match(r, quote) for r in pool):
                    errors.append(f"{iid}: evidence[{j}] quote not found in source {sid}")
        # checksum
        want = _sha_json({k: v for k, v in c.items() if k not in ("checksum", "version")})
        if c.get("checksum") != want:
            errors.append(f"{iid}: checksum mismatch (card was edited after build?)")
    return {"ok": len(errors) == 0, "errors": errors, "warnings": warnings,
            "card_count": len(cards), "item_count": len(item_ids)}


def card_fingerprint(c: dict) -> dict:
    """Fields whose change makes previous scores incomparable for this item."""
    return {
        "task": c.get("task"),
        "question_type": c.get("question_type"),
        "source_ids": c.get("source_ids"),
        "reference_answer": c.get("reference_answer"),
        "required_elements": c.get("required_elements"),
        "rubric": c.get("rubric"),
        "evidence": c.get("evidence"),
        "expected_citation": c.get("expected_citation"),
    }


def diff_cards(prev: list, cur: list) -> dict:
    p = {c["card_id"]: c for c in prev}
    q = {c["card_id"]: c for c in cur}
    added = sorted(set(q) - set(p))
    removed = sorted(set(p) - set(q))
    changed, unchanged = [], []
    details = {}
    for iid in sorted(set(p) & set(q)):
        fp, fq = card_fingerprint(p[iid]), card_fingerprint(q[iid])
        diffs = [k for k in fp if fp[k] != fq[k]]
        if diffs:
            changed.append(iid)
            details[iid] = diffs
        else:
            unchanged.append(iid)
    return {"added": added, "removed": removed, "changed": changed, "unchanged": unchanged,
            "changed_fields": details,
            "needs_rescore": sorted(set(added) | set(changed)),
            "comparable": unchanged,
            "note": "Scores for unchanged items (same task/answer/elements/rubric/evidence/sources) remain comparable; "
                    "only added/changed items need re-scoring."}


def render_markdown(cards: list, version: str, model: dict) -> str:
    lines = [f"# Question bank {version} — {model.get('case_id')}", "",
             f"- cards: **{len(cards)}**; workorder: `{model.get('workorder_file')}`",
             f"- sources: {', '.join(s['source_id'] for s in model.get('sources') or [])}", "",
             "| card | type | difficulty | task | elements | evidence |",
             "|---|---|---|---|---:|---:|"]
    for c in cards:
        task = _norm_ws(c.get("task", ""))[:140].replace("|", "\\|")
        lines.append(f"| {c['card_id']} | {c.get('question_type')} | {c.get('difficulty')} | {task} | "
                     f"{len(c.get('required_elements') or [])} | {len(c.get('evidence') or [])} |")
    lines += ["", "## Cards", ""]
    for c in cards:
        lines += [f"### {c['card_id']} ({c.get('question_type')}, {c.get('difficulty')}) — `{c['checksum'][:16]}`", "",
                  f"**Task**: {c.get('task')}", "",
                  f"**Reference answer**: {c.get('reference_answer')}", "",
                  "**Scoring rubric (0/1/2)**:", ""]
        for k in ("0", "1", "2"):
            lines.append(f"- **{k}**: {c['rubric'].get(k)}")
        lines += ["", "**Required elements**:", ""]
        for e in c.get("required_elements") or []:
            extra = ""
            if e.get("kind") == "number":
                extra = f" (value={e.get('value')}, unit={e.get('unit') or '—'}, tolerance={e.get('tolerance', 0)})"
            elif e.get("aliases"):
                extra = f" (aliases: {', '.join(e['aliases'])})"
            lines.append(f"- `{e['element_id']}` [{e.get('kind')}] {e.get('text')}{extra}")
        lines += ["", "**Evidence**:", ""]
        for ev in c.get("evidence") or []:
            lines.append(f"- {ev.get('source_id')} / {ev.get('paragraph_id') or '?'}: \"{ev.get('quote')}\"")
        lines.append("")
    return "\n".join(lines) + "\n"


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--work", default="/app/work")
    ap.add_argument("--output", default="/app/output")
    ap.add_argument("--answers", default=None)
    ap.add_argument("--version", default="v1")
    ap.add_argument("--prev", default=None, help="previous cards json for version diff")
    ap.add_argument("--scores", default=None, help="previous scores.jsonl for comparability mapping")
    a = ap.parse_args(argv)
    work, out = Path(a.work), Path(a.output)
    out.mkdir(parents=True, exist_ok=True)
    model_path = work / "workorder_model.json"
    if not model_path.is_file():
        print(f"ERROR: {model_path} missing; run read_workorder.py first", file=sys.stderr)
        return 2
    model = json.loads(model_path.read_text(encoding="utf-8"))
    answers_path = Path(a.answers) if a.answers else work / "answers.json"
    if not answers_path.is_file():
        print(f"ERROR: {answers_path} missing; write per-item answers (reference_answer, required_elements, "
              "rubric 0/1/2, evidence quotes) first. Template: reference/answers_template.json", file=sys.stderr)
        return 2
    answers = json.loads(answers_path.read_text(encoding="utf-8"))
    cards, warnings = build_cards(model, answers, a.version)
    index = build_index(model)
    report = validate_cards(cards, model, index)
    report["warnings"] = warnings + report.get("warnings", [])
    cards_obj = {"schema_version": CARD_SCHEMA, "card_set_version": a.version,
                 "case_id": model.get("case_id"), "cards": cards,
                 "checksum": _sha_json([{k: v for k, v in c.items() if k not in ("checksum", "version")} for c in cards])}
    cards_path = out / f"cards_{a.version}.json"
    cards_path.write_text(json.dumps(cards_obj, ensure_ascii=False, indent=2), encoding="utf-8")
    manifest = {
        "schema_version": "question-bank/v1", "card_set_version": a.version,
        "case_id": model.get("case_id"),
        "card_count": len(cards), "question_ids": [c["card_id"] for c in cards],
        "cards_file": cards_path.name, "cards_checksum": cards_obj["checksum"],
        "card_checksums": {c["card_id"]: c["checksum"] for c in cards},
        "source_hashes": [{"source_id": s["source_id"], "sha256": s.get("sha256"),
                           "record_count": len(s.get("records") or [])} for s in model.get("sources") or []],
        "workorder_file": model.get("workorder_file"),
        "validation": {"ok": report["ok"], "errors": report["errors"], "warnings": report["warnings"]},
    }
    (out / f"question_bank_{a.version}.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    (out / "question_bank.md").write_text(render_markdown(cards, a.version, model), encoding="utf-8")

    if a.prev:
        prev_path = Path(a.prev)
        if prev_path.is_file():
            prev_cards = json.loads(prev_path.read_text(encoding="utf-8")).get("cards") or []
            diff = diff_cards(prev_cards, cards)
            (out / "version_diff.json").write_text(json.dumps(diff, ensure_ascii=False, indent=2), encoding="utf-8")
            plan = {"from_version": json.loads(prev_path.read_text(encoding="utf-8")).get("card_set_version"),
                    "to_version": a.version, "needs_rescore": diff["needs_rescore"],
                    "comparable": diff["comparable"], "removed": diff["removed"]}
            if a.scores:
                sp = Path(a.scores)
                if sp.is_file():
                    rows = [json.loads(x) for x in sp.read_text(encoding="utf-8").splitlines() if x.strip()]
                    comp, stale = [], []
                    for r in rows:
                        q = r.get("question_id")
                        if q in diff["comparable"] and r.get("card_checksum") == next(
                                (c["checksum"] for c in cards if c["card_id"] == q), None):
                            comp.append(r.get("score_id"))
                        else:
                            stale.append(r.get("score_id"))
                    plan["comparable_score_ids"] = comp
                    plan["stale_score_ids"] = stale
            (out / "recompute_plan.json").write_text(json.dumps(plan, ensure_ascii=False, indent=2), encoding="utf-8")
            report["version_diff"] = {k: diff[k] for k in ("added", "removed", "changed", "needs_rescore")}
        else:
            report["warnings"].append(f"previous cards file {prev_path} not found; no version diff")

    print(json.dumps({"version": a.version, "cards": len(cards), "cards_file": str(cards_path),
                      "checksum": cards_obj["checksum"], "ok": report["ok"],
                      "errors": report["errors"][:20], "warnings": report["warnings"][:20],
                      "version_diff": report.get("version_diff")}, ensure_ascii=False, indent=2))
    print("RESULT:", "PASS" if report["ok"] else "FAIL")
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
