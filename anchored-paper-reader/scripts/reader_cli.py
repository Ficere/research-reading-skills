#!/usr/bin/env python3
"""reader_cli.py — evidence-anchored reading workflow (open, locate, select, ask, save, export).

Commands:
  locate      find blocks by page / printed page / section / keyword / block id
  select      create a selection anchor (quote or block slice)
  context     print the selection + surrounding blocks (the only context an answer may rely on)
  question    save a pending question for a selection (from the local reader UI or CLI)
  pending     list open questions to answer
  record-qa   record an answer with claim-level verified evidence (selection/block/quote anchors)
  annotate    save an annotation bound to a selection/quote
  position    persist the reading position (physical page or block)
  list        list selections / questions / QAs / annotations / positions
  status      summary of the reading session
  verify      re-verify every anchor quote against the document model

Validation failures print {"ok": false, "error": {...}} and exit 2; the state file is not modified.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import readerlib  # noqa: E402
from readerlib import OpError, fail  # noqa: E402


def load(work):
    return readerlib.load_state(work)


def done(work, state, payload):
    readerlib.save_state(work, state)
    print(json.dumps({"ok": True, **payload}, ensure_ascii=False))
    return 0


def cmd_locate(a):
    state = load(a.work)
    doc = state["documents"].get(a.doc)
    if doc is None:
        fail("E_DOC_NOT_FOUND", f"Document {a.doc} not found.", {"available": list(state["documents"])})
    res = readerlib.locate(doc, page=a.page, printed_page=a.printed_page, section=a.section,
                           keyword=a.keyword, block=a.block)
    print(json.dumps(res, ensure_ascii=False, indent=2 if a.pretty else None))
    return 0


def cmd_select(a):
    work = Path(a.work)
    state = load(work)
    sel = readerlib.create_selection(state, a.doc, quote=a.quote, block_id=a.block, start=a.start, end=a.end, label=a.label)
    ctx = readerlib.selection_context(state, sel["selection_id"])
    return done(work, state, {"selection": sel, "context_blocks": len(ctx["context_blocks"]), "page_label": ctx["page_label"]})


def cmd_context(a):
    state = load(a.work)
    ctx = readerlib.selection_context(state, a.selection, window=a.window)
    if a.text:
        s = ctx["selection"]
        print(f"# Selection {s['selection_id']} — {ctx['title']} ({ctx['page_label']}, section: {s.get('section') or 'n/a'})")
        print(f"Quote: {s['quote']}\n")
        for b in ctx["context_blocks"]:
            flag = "<<< SELECTED >>> " if b["is_selected"] else ""
            print(f"[{b['block_id']} | p.{b['page']} | printed {b.get('printed_page')} | §{b.get('section')}] {flag}\n{b['text']}\n")
        print("Guidance:")
        for g in ctx["instructions"]:
            print(f"- {g}")
    else:
        print(json.dumps(ctx, ensure_ascii=False, indent=2))
    return 0


def _read_text(val, file):
    if file:
        return Path(file).read_text(encoding="utf-8", errors="replace")
    return val or ""


def cmd_question(a):
    work = Path(a.work)
    state = load(work)
    q = readerlib.add_question(state, a.selection, _read_text(a.question, a.question_file))
    return done(work, state, {"question": q})


def cmd_pending(a):
    state = load(a.work)
    open_qs = []
    for q in state.get("questions", []):
        if q.get("status") == "open":
            sel = next((s for s in state.get("selections", []) if s["selection_id"] == q.get("selection_id")), None)
            open_qs.append({**q, "selection_quote": sel["quote"] if sel else None, "page": sel["page"] if sel else None})
    print(json.dumps({"ok": True, "count": len(open_qs), "questions": open_qs}, ensure_ascii=False, indent=2))
    return 0


def cmd_record_qa(a):
    work = Path(a.work)
    state = load(work)
    answer = readerlib.read_json(a.answer_file, None) if a.answer_file else None
    if answer is None:
        fail("E_BAD_ANSWER", "answers must be a JSON file: {status, answer, claims:[{text, evidence:[...]}], uncertainties}.")
    q = _read_text(a.question, a.question_file)
    qa = readerlib.record_qa(state, a.selection, q, answer, question_id=a.question_id)
    return done(work, state, {"qa": qa})


def cmd_annotate(a):
    work = Path(a.work)
    state = load(work)
    note = _read_text(a.note, a.note_file)
    tags = [t for t in (a.tag or [])]
    ann = readerlib.add_annotation(state, note, selection_id=a.selection, block_id=a.block, quote=a.quote, tags=tags)
    return done(work, state, {"annotation": ann})


def cmd_position(a):
    work = Path(a.work)
    state = load(work)
    pos = readerlib.set_position(state, a.doc, page=a.page, block_id=a.block)
    return done(work, state, {"position": pos})


def cmd_list(a):
    state = load(a.work)
    what = a.what
    out = {"ok": True, "case_id": state.get("case_id")}
    if what in ("all", "selections"):
        out["selections"] = state.get("selections", [])
    if what in ("all", "questions"):
        out["questions"] = state.get("questions", [])
    if what in ("all", "qas"):
        out["qas"] = state.get("qas", [])
    if what in ("all", "annotations"):
        out["annotations"] = state.get("annotations", [])
    if what in ("all", "positions"):
        out["positions"] = state.get("positions", {})
    print(json.dumps(out, ensure_ascii=False, indent=2))
    return 0


def cmd_status(a):
    state = load(a.work)
    qas = state.get("qas", [])
    claims = sum(len(q.get("claims", [])) for q in qas)
    summary = {
        "ok": True,
        "case_id": state.get("case_id"),
        "documents": [{"doc_id": d["doc_id"], "title": d.get("title", ""), "pages": len(d.get("pages", [])),
                       "blocks": len(d.get("blocks", [])), "no_text_layer": d.get("no_text_layer", False)}
                      for d in state.get("documents", {}).values()],
        "selections": len(state.get("selections", [])),
        "questions_open": len([q for q in state.get("questions", []) if q.get("status") == "open"]),
        "questions_total": len(state.get("questions", [])),
        "qas": len(qas),
        "qa_status": {s: len([q for q in qas if q.get("status") == s]) for s in readerlib.ALLOWED_QA_STATUS},
        "claims": claims,
        "annotations": len(state.get("annotations", [])),
        "positions": state.get("positions", {}),
    }
    print(json.dumps(summary, ensure_ascii=False, indent=2 if a.json else None))
    return 0


def cmd_verify(a):
    state = load(a.work)
    res = readerlib.verify_state(state)
    print(json.dumps(res, ensure_ascii=False))
    return 0 if res["ok"] else 2


def build_parser():
    ap = argparse.ArgumentParser(description="Evidence-anchored paper reader CLI")
    sub = ap.add_subparsers(dest="cmd", required=True)

    p = sub.add_parser("locate")
    p.add_argument("--work", default="/app/work"); p.add_argument("--doc", required=True)
    p.add_argument("--page", type=int, default=None); p.add_argument("--printed-page", dest="printed_page", default=None)
    p.add_argument("--section", default=""); p.add_argument("--keyword", default=""); p.add_argument("--block", default="")
    p.add_argument("--pretty", action="store_true")
    p.set_defaults(func=cmd_locate)

    p = sub.add_parser("select")
    p.add_argument("--work", default="/app/work"); p.add_argument("--doc", required=True)
    p.add_argument("--quote", default=""); p.add_argument("--block", default="")
    p.add_argument("--start", type=int, default=None); p.add_argument("--end", type=int, default=None)
    p.add_argument("--label", default="")
    p.set_defaults(func=cmd_select)

    p = sub.add_parser("context")
    p.add_argument("--work", default="/app/work"); p.add_argument("--selection", required=True)
    p.add_argument("--window", type=int, default=1); p.add_argument("--text", action="store_true")
    p.set_defaults(func=cmd_context)

    p = sub.add_parser("question")
    p.add_argument("--work", default="/app/work"); p.add_argument("--selection", required=True)
    p.add_argument("--question", default=""); p.add_argument("--question-file", default="")
    p.set_defaults(func=cmd_question)

    p = sub.add_parser("pending")
    p.add_argument("--work", default="/app/work")
    p.set_defaults(func=cmd_pending)

    p = sub.add_parser("record-qa")
    p.add_argument("--work", default="/app/work"); p.add_argument("--selection", required=True)
    p.add_argument("--question", default=""); p.add_argument("--question-file", default="")
    p.add_argument("--question-id", default=""); p.add_argument("--answer-file", required=True)
    p.set_defaults(func=cmd_record_qa)

    p = sub.add_parser("annotate")
    p.add_argument("--work", default="/app/work"); p.add_argument("--selection", default="")
    p.add_argument("--block", default=""); p.add_argument("--quote", default="")
    p.add_argument("--note", default=""); p.add_argument("--note-file", default=""); p.add_argument("--tag", action="append", default=[])
    p.set_defaults(func=cmd_annotate)

    p = sub.add_parser("position")
    p.add_argument("--work", default="/app/work"); p.add_argument("--doc", required=True)
    p.add_argument("--page", type=int, default=None); p.add_argument("--block", default="")
    p.set_defaults(func=cmd_position)

    p = sub.add_parser("list")
    p.add_argument("--work", default="/app/work")
    p.add_argument("--what", default="all", choices=["all", "selections", "questions", "qas", "annotations", "positions"])
    p.set_defaults(func=cmd_list)

    p = sub.add_parser("status")
    p.add_argument("--work", default="/app/work"); p.add_argument("--json", action="store_true")
    p.set_defaults(func=cmd_status)

    p = sub.add_parser("verify")
    p.add_argument("--work", default="/app/work")
    p.set_defaults(func=cmd_verify)
    return ap


def main(argv=None):
    ap = build_parser()
    a = ap.parse_args(argv)
    try:
        return a.func(a)
    except OpError as e:
        print(json.dumps({"ok": False, "error": {"code": e.code, "message": e.message, "detail": e.detail}}, ensure_ascii=False))
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
