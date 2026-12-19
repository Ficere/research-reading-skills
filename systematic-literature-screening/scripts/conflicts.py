#!/usr/bin/env python3
"""Step 5: compare two independent screening passes, classify disagreement, apply adjudication.

Usage:
  python3 conflicts.py --work /app/work --a screen_A.json --b screen_B.json
  python3 conflicts.py --work /app/work --a screen_A.json --b screen_B.json --adjudications adjudications.json

Rules:
  * never average or "majority" two annotators; every substantive disagreement needs a
    reasoned adjudication citing a criterion id and a verbatim evidence quote;
  * unresolved disagreements are escalated to a human (decision=refer, status=escalated);
  * conflicts whose outcome is the same (both exclude, different reason code) still need
    the reason resolved when arbitration is required.
Writes work/conflicts.json and work/decisions_final.json.
"""
from __future__ import annotations

import argparse
import re
from pathlib import Path

from sclib import load_json, now_iso, quote_in_source, save_json, _s

from validate_decisions import EVIDENCE_FIELDS, record_text

ARBITRATION_TYPES = {"decision_conflict", "include_vs_refer", "exclude_vs_refer", "reason_code_conflict", "missing_judgment"}


def index_decisions(obj):
    out = {}
    for d in obj.get("decisions", []):
        if d.get("record_id"):
            out[d["record_id"]] = d
    return out


def compare(rec_ids, A, B):
    conflicts = []
    agree = 0
    for rid in rec_ids:
        a, b = A.get(rid), B.get(rid)
        if a is None or b is None:
            ctype = "missing_judgment"
        elif a["decision"] == b["decision"]:
            if a["decision"] == "exclude" and a["reason_code"] != b["reason_code"]:
                ctype = "reason_code_conflict"
            else:
                agree += 1
                continue
        else:
            pair = {a["decision"], b["decision"]}
            if pair == {"include", "exclude"}:
                ctype = "decision_conflict"
            elif pair == {"include", "refer"}:
                ctype = "include_vs_refer"
            else:
                ctype = "exclude_vs_refer"
        conflicts.append({
            "conflict_id": f"X{len(conflicts) + 1:03d}",
            "record_id": rid,
            "type": ctype,
            "arbitration_required": ctype in ARBITRATION_TYPES,
            "effect": "outcome" if ctype in ("decision_conflict", "include_vs_refer", "exclude_vs_refer", "missing_judgment") else "reason_only",
            "a": a,
            "b": b,
        })
    return conflicts, agree


def validate_adjudication(adj, conflicts, conflict_by_id, records_by_id, criteria):
    errors = []
    inc_ids = {c["id"] for c in criteria.get("inclusion", [])}
    exc_ids = {c["id"] for c in criteria.get("exclusion", [])}
    entries = adj.get("adjudications") or adj.get("entries") or adj.get("decisions") or [] if isinstance(adj, dict) else adj
    if not isinstance(entries, list):
        entries = []
    seen = {}
    need = [c for c in conflicts if c.get("arbitration_required")]
    for e in entries:
        if not isinstance(e, dict):
            continue
        xid = _s(e.get("conflict_id") or e.get("id")).strip()
        if xid not in conflict_by_id:
            errors.append(f"adjudication references unknown conflict_id {xid!r}")
            continue
        if xid in seen:
            errors.append(f"duplicate adjudication for {xid}")
            continue
        c = conflict_by_id[xid]
        rid = c["record_id"]
        status = _s(e.get("status") or "resolved").strip().lower()
        if status not in ("resolved", "escalated"):
            errors.append(f"{xid}: status must be resolved|escalated; got {status!r}")
            continue
        rationale = _s(e.get("rationale") or e.get("reason") or e.get("reasoning")).strip()
        if not rationale:
            errors.append(f"{xid}: adjudication needs a rationale")
        entry = {"conflict_id": xid, "record_id": rid, "status": status, "rationale": rationale,
                 "adjudicator": _s(e.get("adjudicator") or "skill").strip(), "raw": e}
        if status == "escalated":
            entry["escalation_reason"] = _s(e.get("escalation_reason") or e.get("unresolved_reason") or rationale).strip()
            seen[xid] = entry
            continue
        dec = _s(e.get("resolved_decision") or e.get("decision")).strip().lower()
        rc = _s(e.get("resolved_reason_code") or e.get("reason_code")).strip().upper()
        cm = e.get("criteria_met") or []
        if isinstance(cm, str):
            cm = [x.strip().upper() for x in re.split(r"[,;/\s]+", cm) if x.strip()]
        ev = e.get("evidence") or []
        if isinstance(ev, dict):
            ev = [ev]
        if isinstance(ev, str):
            ev = [{"field": "title", "quote": ev}]
        if dec not in ("include", "exclude", "refer"):
            errors.append(f"{xid}: resolved_decision must be include|exclude|refer")
            continue
        if dec == "exclude" and exc_ids and rc not in exc_ids:
            errors.append(f"{xid}: resolved exclude must cite an exclusion criterion id; got {rc!r}")
        if dec == "include":
            if rc not in ("INC", "INCLUDE") and rc not in inc_ids:
                errors.append(f"{xid}: resolved include must use reason_code INC; got {rc!r}")
            if rc in inc_ids and rc not in cm:
                cm.append(rc)
            if inc_ids and not (set(cm) & inc_ids):
                errors.append(f"{xid}: resolved include must list the inclusion criteria met")
        if dec == "refer" and rc not in ("REFER", "REF"):
            errors.append(f"{xid}: resolved refer must use reason_code REFER")
        rule_basis = _s(e.get("rule_basis") or rc).strip().upper()
        if dec == "exclude" and exc_ids and rule_basis not in exc_ids:
            errors.append(f"{xid}: rule_basis {rule_basis!r} is not an exclusion criterion id")
        if dec == "include" and inc_ids and not (set(cm) & inc_ids) and rule_basis not in inc_ids:
            errors.append(f"{xid}: rule_basis must reference the inclusion criterion relied on")
        rec = records_by_id.get(rid)
        if not ev:
            errors.append(f"{xid}: resolved adjudication must cite evidence (verbatim quote)")
        else:
            for item in ev:
                field = _s(item.get("field") or "title").lower()
                quote = _s(item.get("quote"))
                if field == "meta":
                    if quote in ("abstract_missing", "abstract_empty", "no_abstract") and (rec.get("abstract") or "").strip():
                        errors.append(f"{xid}: meta token used but record has an abstract")
                    continue
                if field not in EVIDENCE_FIELDS and not field.startswith("raw."):
                    if field in (rec.get("raw") or {}):
                        field = "raw." + field
                    else:
                        errors.append(f"{xid}: evidence field {field!r} unavailable")
                        continue
                ok, _mode = quote_in_source(quote, record_text(rec, field))
                if not ok:
                    errors.append(f"{xid}: adjudication evidence quote not verbatim in {field}: {quote[:80]!r}")
        entry.update({"resolved_decision": dec, "resolved_reason_code": rc, "criteria_met": cm, "evidence": ev, "rule_basis": rule_basis})
        seen[xid] = entry
    for c in need:
        if c["conflict_id"] not in seen:
            errors.append(f"{c['conflict_id']} ({c['type']}, record {c['record_id']}) has no adjudication entry")
    return seen, errors


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--work", default="/app/work")
    ap.add_argument("--a", default="screen_A.json")
    ap.add_argument("--b", default="screen_B.json")
    ap.add_argument("--adjudications", default=None)
    ap.add_argument("--out", default="conflicts.json")
    args = ap.parse_args()
    work = Path(args.work)

    def load_work(name):
        p = Path(name)
        return load_json(p if p.is_absolute() else work / p)

    sa, sb = load_work(args.a), load_work(args.b)
    if not sa or not sb:
        raise SystemExit(f"ERROR: screening files not found: {args.a} / {args.b}")
    records_obj = load_work("records_unique.json")
    criteria = load_work("criteria.json")
    records_by_id = {r["id"]: r for r in records_obj["records"]}
    rec_ids = [r["id"] for r in records_obj["records"]]
    A, B = index_decisions(sa), index_decisions(sb)
    conflicts, agree = compare(rec_ids, A, B)
    conflict_by_id = {c["conflict_id"]: c for c in conflicts}

    adjudications = {}
    adj_errors = []
    adj_raw = None
    if args.adjudications:
        adj_raw = load_work(args.adjudications)
        if adj_raw is None:
            raise SystemExit(f"ERROR: adjudications file not found: {args.adjudications}")
        adjudications, adj_errors = validate_adjudication(adj_raw, conflicts, conflict_by_id, records_by_id, criteria)
    else:
        for c in conflicts:
            if c.get("arbitration_required"):
                adj_errors.append(f"{c['conflict_id']} ({c['type']}, record {c['record_id']}) has no adjudication entry (pass --adjudications)")

    inc_ids = {c["id"] for c in criteria.get("inclusion", [])}
    exc_ids = {c["id"] for c in criteria.get("exclusion", [])}
    cur_version = _s(criteria.get("version") or "v1")
    adjudicated_by_record = {e["record_id"]: e for e in adjudications.values() if e["status"] == "resolved"}
    escalated_by_record = {e["record_id"]: e for e in adjudications.values() if e["status"] == "escalated"}

    final_decisions = []
    human_items = []
    for rid in rec_ids:
        a, b = A.get(rid), B.get(rid)
        conflict = next((c for c in conflicts if c["record_id"] == rid), None)
        if conflict is None:
            base = dict(a)
            base.update({"provenance": "agreement", "annotator_ids": [sa.get("annotator"), sb.get("annotator")]})
            final_decisions.append(base)
            continue
        xid = conflict["conflict_id"]
        entry = adjudicated_by_record.get(rid)
        esc = escalated_by_record.get(rid)
        if entry:
            fd = {"record_id": rid, "decision": entry["resolved_decision"], "reason_code": entry["resolved_reason_code"],
                  "criteria_met": entry.get("criteria_met", []), "evidence": entry.get("evidence", []),
                  "note": entry.get("rationale", ""), "provenance": "adjudicated", "conflict_id": xid,
                  "adjudicator": entry.get("adjudicator"), "annotator_ids": [sa.get("annotator"), sb.get("annotator")]}
            final_decisions.append(fd)
        elif esc:
            ev = (a or {}).get("evidence") or (b or {}).get("evidence") or []
            fd = {"record_id": rid, "decision": "refer", "reason_code": "REFER", "criteria_met": [], "evidence": ev,
                  "note": f"escalated to human adjudication: {esc.get('escalation_reason', '')}", "provenance": "escalated",
                  "conflict_id": xid, "annotator_ids": [sa.get("annotator"), sb.get("annotator")]}
            final_decisions.append(fd)
            human_items.append({"record_id": rid, "reason": "unresolved annotator disagreement", "conflict_id": xid,
                                "type": conflict["type"], "a": a, "b": b, "status": "escalated"})
        elif conflict["type"] == "reason_code_conflict":
            # both annotators excluded: keep exclusion, carry unresolved reason for human review
            fd = dict(a)
            fd.update({"note": f"both annotators excluded; reason code unresolved ({a['reason_code']} vs {b['reason_code']}) - human check",
                       "provenance": "unresolved_reason", "conflict_id": xid, "reason_unresolved": True,
                       "annotator_ids": [sa.get("annotator"), sb.get("annotator")]})
            final_decisions.append(fd)
            human_items.append({"record_id": rid, "reason": "excluded by both but reason code unresolved", "conflict_id": xid,
                                "type": conflict["type"], "a": a, "b": b, "status": "needs_human_check"})
        elif conflict["type"] == "missing_judgment":
            present = a or b
            if present:
                fd = dict(present)
                fd.update({"provenance": "single_annotator", "conflict_id": xid,
                           "annotator_ids": [k for k, v in (("A", a), ("B", b)) if v]})
                final_decisions.append(fd)
                human_items.append({"record_id": rid, "reason": "only one annotator judged this record; second review required",
                                    "conflict_id": xid, "type": conflict["type"], "status": "needs_second_review"})
            else:
                human_items.append({"record_id": rid, "reason": "no annotator judged this record", "conflict_id": xid,
                                    "status": "needs_screening"})
        else:
            # unresolved outcome conflict: never guess -> refer
            fd = {"record_id": rid, "decision": "refer", "reason_code": "REFER", "criteria_met": [],
                  "evidence": (a or {}).get("evidence", []) + (b or {}).get("evidence", []),
                  "note": f"unresolved {conflict['type']} ({a['decision'] if a else 'missing'} vs {b['decision'] if b else 'missing'}); human adjudication required",
                  "provenance": "unresolved_default_refer", "conflict_id": xid,
                  "annotator_ids": [sa.get("annotator"), sb.get("annotator")]}
            final_decisions.append(fd)
            human_items.append({"record_id": rid, "reason": "unresolved annotator disagreement", "conflict_id": xid,
                                "type": conflict["type"], "a": a, "b": b, "status": "escalated"})

    out = {
        "generated_at": now_iso(),
        "annotators": [sa.get("annotator"), sb.get("annotator")],
        "criteria_version": cur_version,
        "records_compared": len(rec_ids),
        "agreement_count": agree,
        "disagreement_count": len(conflicts),
        "agreement_rate": round(agree / max(1, len(rec_ids)), 4),
        "by_type": {t: sum(1 for c in conflicts if c["type"] == t) for t in sorted({c["type"] for c in conflicts})},
        "conflicts": conflicts,
        "adjudications": list(adjudications.values()),
        "adjudication_errors": adj_errors,
        "human_items": human_items,
        "final_counts": {
            "include": sum(1 for d in final_decisions if d["decision"] == "include"),
            "exclude": sum(1 for d in final_decisions if d["decision"] == "exclude"),
            "refer": sum(1 for d in final_decisions if d["decision"] == "refer"),
        },
    }
    save_json(work / args.out, out)
    save_json(work / "decisions_final.json", {
        "criteria_version": cur_version,
        "generated_at": now_iso(),
        "counts": out["final_counts"],
        "decisions": [{k: v for k, v in d.items() if k in ("record_id", "decision", "reason_code", "criteria_met", "evidence", "note", "provenance", "conflict_id", "annotator_ids", "adjudicator", "reason_unresolved")} for d in final_decisions],
    })
    print(f"CONFLICTS: records={len(rec_ids)} agree={agree} disagree={len(conflicts)} rate={out['agreement_rate']}")
    for t, n in out["by_type"].items():
        print(f"  - {t}: {n}")
    if adj_errors:
        for e in adj_errors:
            print(f"ERROR: {e}")
        print(f"RESULT: FAIL -> {work / args.out}")
        raise SystemExit(1)
    print(f"RESULT: PASS -> {work / args.out} ; decisions_final.json")
    if human_items:
        print(f"HUMAN_ITEMS: {len(human_items)} (escalated / unresolved / needs second review)")


if __name__ == "__main__":
    main()
