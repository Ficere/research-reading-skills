#!/usr/bin/env python3
"""validate_result.py -- strict schema + evidence integrity gate for the
literature-QA result.json.  Run before finishing; a non-zero exit means the
deliverable must be fixed (do not ship a failing result).

Checks (errors):
  * metadata: case_id / paper_id / material_version present (when case has them)
  * every case question answered exactly once (no missing / duplicate / unknown)
  * status in {answered, partial, insufficient_evidence, input_error}
  * answered claims: non-empty answer, claims[] present, reported claims carry
    >=1 evidence item with an existing paragraph_id and a verbatim quote that
    occurs inside that paragraph (whitespace-normalised substring)
  * partial / insufficient_evidence: unanswered_parts non-empty, each with a
    reason; answer text non-empty
  * input_error: answer explains the read failure; claims may be empty
  * quote sanity: 8..400 chars, no "..." / ellipsis splicing, no leading/
    trailing broken word boundary not required
  * claim_id / question_id uniqueness; coverage block present
Warnings (do not fail):
  * inferred claim without evidence
  * answer text suspiciously short
  * uncovered sub-parts (question has "(1)(2)" or explicit sub_parts)
  * conditions empty for an answered non-theoretical question
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import caseio  # noqa: E402

STATUSES = {"answered", "partial", "insufficient_evidence", "input_error"}
KINDS = {"reported", "inferred"}
MIN_QUOTE = 8
MAX_QUOTE = 400


def nws(s: str) -> str:
    return re.sub(r"\s+", " ", s or "").strip()


def quote_in_paragraph(quote: str, paragraph_text: str) -> bool:
    q = nws(quote)
    t = nws(paragraph_text)
    return bool(q) and q in t


def strip_quotes(q: str) -> str:
    """Remove optional surrounding quotation marks the agent may add."""
    q = q.strip()
    for a, b in (("“", "”"), ("\"", "\""), ("'", "'"), ("‘", "’")):
        if q.startswith(a) and q.endswith(b) and len(q) > 2:
            q = q[1:-1].strip()
    return q


def validate(result: dict, case: dict | None) -> tuple[list[str], list[str]]:
    errors: list[str] = []
    warnings: list[str] = []
    if not isinstance(result, dict):
        return ["result must be a JSON object"], []

    meta = (case or {}).get("meta", {})
    paras = {p["id"]: p["text"] for p in (case or {}).get("paragraphs", [])}
    qs = (case or {}).get("questions", [])
    qids = [q["id"] for q in qs]
    qtexts = {q["id"]: q for q in qs}

    for k in ("case_id", "paper_id", "material_version"):
        if meta.get(k) not in (None, ""):
            if str(result.get(k, "")) != str(meta.get(k)):
                errors.append(f"top-level {k} must equal input case {k!r} (got {result.get(k)!r})")
        elif not result.get(k):
            warnings.append(f"top-level {k} missing (input case also had none)")

    answers = result.get("answers")
    if not isinstance(answers, list) or not answers:
        return errors + ["answers[] must be a non-empty list"], warnings

    seen_q = []
    seen_claim = set()
    for ai, a in enumerate(answers):
        where = f"answers[{ai}]"
        if not isinstance(a, dict):
            errors.append(f"{where}: must be an object")
            continue
        qid = a.get("question_id")
        if not isinstance(qid, str) or not qid:
            errors.append(f"{where}: question_id required")
            qid = f"<missing:{ai}>"
        where = f"answer {qid}"
        seen_q.append(qid)
        if case is not None and qids and qid not in qids:
            errors.append(f"{where}: unknown question_id (case has {qids})")
        status = a.get("status")
        if status not in STATUSES:
            errors.append(f"{where}: status must be one of {sorted(STATUSES)}, got {status!r}")
        answer = a.get("answer")
        if not isinstance(answer, str) or not answer.strip():
            errors.append(f"{where}: answer text required")
            answer = ""
        elif status in ("answered", "partial") and len(answer.strip()) < 30:
            warnings.append(f"{where}: answer is very short ({len(answer.strip())} chars)")
        conds = a.get("conditions")
        if conds is None:
            errors.append(f"{where}: conditions[] required (may be empty list)")
            conds = []
        elif not isinstance(conds, list) or any(not isinstance(c, str) or not c.strip() for c in conds):
            errors.append(f"{where}: conditions must be a list of non-empty strings")
            conds = [c for c in conds if isinstance(c, str)] if isinstance(conds, list) else []

        claims = a.get("claims")
        if claims is None:
            claims = []
            errors.append(f"{where}: claims[] required (may be empty only for input_error)")
        if not isinstance(claims, list):
            errors.append(f"{where}: claims must be a list")
            claims = []

        unanswered = a.get("unanswered_parts")
        if unanswered is None:
            errors.append(f"{where}: unanswered_parts[] required (empty list when none)")
            unanswered = []
        if not isinstance(unanswered, list):
            errors.append(f"{where}: unanswered_parts must be a list")
            unanswered = []
        for ui, u in enumerate(unanswered):
            if isinstance(u, dict):
                if not str(u.get("part", "")).strip() or not str(u.get("reason", "")).strip():
                    errors.append(f"{where}: unanswered_parts[{ui}] needs non-empty part and reason")
            elif isinstance(u, str):
                if len(u.strip()) < 8:
                    errors.append(f"{where}: unanswered_parts[{ui}] too vague")
            else:
                errors.append(f"{where}: unanswered_parts[{ui}] must be object or string")

        if status == "input_error":
            if not answer.strip():
                errors.append(f"{where}: input_error needs an explanatory answer")
            if claims:
                for c in claims:
                    if isinstance(c, dict) and c.get("kind") == "reported":
                        errors.append(f"{where}: input_error must not carry reported paper claims")
        else:
            if not claims and status in ("answered", "partial"):
                errors.append(f"{where}: {status} requires at least one claim")
            if status in ("partial", "insufficient_evidence") and not unanswered:
                errors.append(f"{where}: {status} requires non-empty unanswered_parts with reasons")
            if status == "answered" and unanswered:
                errors.append(f"{where}: answered must have empty unanswered_parts "
                              f"(use partial/insufficient_evidence instead)")
            if status == "answered" and not answer.strip():
                errors.append(f"{where}: answered requires answer text")
            if status == "answered" and not conds:
                warnings.append(f"{where}: answered with empty conditions[] - "
                                f"record sample/comparison/scope conditions")

        reported = 0
        for ci, c in enumerate(claims):
            cw = f"{where}.claims[{ci}]"
            if not isinstance(c, dict):
                errors.append(f"{cw}: must be an object")
                continue
            cid = c.get("claim_id")
            if not isinstance(cid, str) or not cid:
                errors.append(f"{cw}: claim_id required")
            elif cid in seen_claim:
                errors.append(f"{cw}: duplicate claim_id {cid}")
            else:
                seen_claim.add(cid)
            if not isinstance(c.get("text"), str) or len(c["text"].strip()) < 8:
                errors.append(f"{cw}: claim text required (>=8 chars)")
            kind = c.get("kind")
            if kind not in KINDS:
                errors.append(f"{cw}: kind must be 'reported' or 'inferred', got {kind!r}")
            ev = c.get("evidence")
            if ev is None:
                errors.append(f"{cw}: evidence[] required (may be empty for inferred with a rationale)")
                ev = []
            if not isinstance(ev, list):
                errors.append(f"{cw}: evidence must be a list")
                ev = []
            if kind == "reported":
                reported += 1
                if not ev:
                    errors.append(f"{cw}: reported claim requires >=1 evidence item")
            elif kind == "inferred" and not ev and not str(c.get("rationale", "")).strip():
                warnings.append(f"{cw}: inferred claim without evidence or rationale")
            for ei, e in enumerate(ev):
                ew = f"{cw}.evidence[{ei}]"
                if not isinstance(e, dict):
                    errors.append(f"{ew}: must be an object with paragraph_id and quote")
                    continue
                pid = e.get("paragraph_id")
                quote = strip_quotes(str(e.get("quote", "")))
                if not pid or not isinstance(pid, str):
                    errors.append(f"{ew}: paragraph_id required")
                elif case is not None and pid not in paras:
                    errors.append(f"{ew}: paragraph_id {pid!r} not in input paragraphs")
                if not quote:
                    errors.append(f"{ew}: quote required")
                    continue
                if len(nws(quote)) < MIN_QUOTE:
                    errors.append(f"{ew}: quote too short (<{MIN_QUOTE} chars) - not checkable")
                if len(nws(quote)) > MAX_QUOTE:
                    warnings.append(f"{ew}: quote is long ({len(nws(quote))} chars); prefer a short snippet")
                if "..." in quote or "…" in quote:
                    errors.append(f"{ew}: quote must be one contiguous verbatim substring (no ellipsis)")
                if case is not None and isinstance(pid, str) and pid in paras:
                    if not quote_in_paragraph(quote, paras[pid]):
                        errors.append(f"{ew}: quote is not a verbatim substring of paragraph {pid}: "
                                      f"{nws(quote)[:90]!r}")
            else:
                pass
        if status in ("answered", "partial") and reported == 0 and claims:
            warnings.append(f"{where}: no 'reported' claim; make sure conditions/numbers are not only inferred")

    if case is not None and qids:
        missing = [q for q in qids if q not in seen_q]
        dup = sorted({q for q in seen_q if seen_q.count(q) > 1})
        if missing:
            errors.append(f"missing answers for questions: {missing}")
        if dup:
            errors.append(f"duplicate answers for questions: {dup}")
        for q in qs:
            a = next((x for x in answers if isinstance(x, dict) and x.get("question_id") == q["id"]), None)
            if a is None:
                continue
            if q.get("sub_parts"):
                txt = (a.get("answer") or "") if isinstance(a.get("answer"), str) else ""
                blob = txt + " " + " ".join(c.get("text", "") for c in a.get("claims", []) if isinstance(c, dict))
                for sp in q["sub_parts"]:
                    key = nws(sp)[:24]
                    if key and key.lower() not in blob.lower():
                        warnings.append(f"{q['id']}: sub-part may be uncovered: {sp[:60]}")

    cov = result.get("coverage")
    if not isinstance(cov, dict):
        errors.append("coverage object required (read_sections, unread_sections, notes)")
    else:
        rs = cov.get("read_sections")
        if not isinstance(rs, list) or not rs:
            errors.append("coverage.read_sections must be a non-empty list")
        us = cov.get("unread_sections", [])
        if not isinstance(us, list):
            errors.append("coverage.unread_sections must be a list")
        if us and not str(cov.get("notes", "")).strip():
            warnings.append("coverage.unread_sections present but notes empty")

    return errors, warnings


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--result", default="/app/output/result.json")
    ap.add_argument("--case", default="/input/case.json")
    args = ap.parse_args(argv)
    try:
        with open(args.result, "r", encoding="utf-8") as f:
            result = json.load(f)
    except Exception as exc:  # noqa: BLE001
        print(f"RESULT: FAIL - cannot read {args.result}: {exc}")
        return 1
    case = None
    try:
        case = caseio.load_case(args.case)
    except Exception as exc:  # noqa: BLE001
        print(f"note: case not readable ({exc}); validating schema only")
    errors, warnings = validate(result, case)
    for w in warnings:
        print(f"WARN  {w}")
    for e in errors:
        print(f"ERROR {e}")
    if errors:
        print(f"RESULT: FAIL ({len(errors)} errors, {len(warnings)} warnings)")
        return 1
    n_ans = len(result.get("answers", []))
    n_claims = sum(len(a.get("claims", [])) for a in result.get("answers", []) if isinstance(a, dict))
    n_ev = sum(len(c.get("evidence", [])) for a in result.get("answers", []) if isinstance(a, dict)
               for c in a.get("claims", []) if isinstance(c, dict))
    print(f"RESULT: PASS ({n_ans} answers, {n_claims} claims, {n_ev} evidence items, "
          f"{len(warnings)} warnings)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
