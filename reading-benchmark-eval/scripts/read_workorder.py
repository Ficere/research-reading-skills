#!/usr/bin/env python3
"""Read the benchmark-draft workorder + sources into one work model.

Usage:
  python3 scripts/read_workorder.py --input /input --work /app/work

Writes:
  <work>/workorder_model.json   case_id, output_contract, items (4 draft items), sources, candidates,
                                checker_logs (technical, NOT scores), notes, counts
  <work>/source_index.json      flat citable records: record_id, source_id, kind, text, locator
  <work>/candidates/<run_id>/<item_id>.json   candidate answers found in the input (raw output kept)
  <work>/runs.json              run metadata: run_id, agent, model, source, outputs, raw_ref

Tolerant to file shapes: workorder JSON may hold items under items|questions|cards|tasks|
benchmark_items|workorder; sources may be separate paragraph/table text files or embedded
(source_text/context/sources); candidate outputs may be per-item fields or files under
/input/runs|outputs|responses; technical checker logs are kept apart from scores.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import re
import sys
from pathlib import Path

sys.dont_write_bytecode = True

ITEM_CONTAINERS = ("items", "questions", "cards", "tasks", "benchmark_items", "workorder",
                   "benchmark", "entries", "problems")
ITEM_ID_KEYS = ("item_id", "question_id", "qid", "id", "key", "name", "code")
TASK_KEYS = ("task", "question", "prompt", "instruction", "question_text", "query", "text",
             "statement", "request")
ANSWER_KEYS = ("draft_answer", "reference_answer", "gold_answer", "expected_answer", "answer",
               "expected", "gold", "draft")
RUBRIC_KEYS = ("rubric", "scoring", "scoring_rule", "scoring_rules", "criteria", "score_rules",
               "grading")
CAND_KEYS = ("candidate_output", "candidate_answer", "output", "response", "agent_output",
             "model_output", "prediction", "answer_text", "submission")
CHECKER_KEYS = ("checker_log", "technical_checker_log", "verify_log", "check", "checker",
                "technical_check", "verification")
SRC_ID_KEYS = ("source_ids", "sources", "source_id", "source", "context_ids", "material_ids",
               "evidence_ids", "doc_ids")
SOURCE_TEXT_KEYS = ("source_text", "context", "context_text", "passage", "paragraph", "excerpt",
                    "material")


def sha256_bytes(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


def sha256_file(p: Path) -> str:
    return sha256_bytes(p.read_bytes())


def norm_ws(s: str) -> str:
    return re.sub(r"\s+", " ", s or "").strip()


def _loose(s: str) -> str:
    return re.sub(r"[\s|]+", "", s or "").lower()


def record_match(record: dict, quote: str) -> bool:
    q = (quote or "").strip()
    t = record.get("text") or ""
    if not q or not t:
        return False
    if q in t:
        return True
    if norm_ws(q).lower() in norm_ws(t).lower():
        return True
    if record.get("kind", "").startswith("table") or record.get("kind") == "caption":
        return _loose(q) in _loose(t)
    return False


# --------------------------------------------------------------------------- sources
def _mk(records, source_id, kind, text, locator):
    locator = {k: v for k, v in (locator or {}).items() if v not in (None, "")}
    rid = locator.get("paragraph_id") or locator.get("record_id") or (
        f"{locator.get('table_id')}#r{locator.get('row')}" if locator.get("table_id") and locator.get("row") else None)
    if not rid:
        rid = f"{source_id}#r{len(records) + 1:04d}"
    seen = {r["record_id"] for r in records}
    base, n = rid, 2
    while rid in seen:
        rid = f"{base}#{n}"
        n += 1
    records.append({"record_id": rid, "source_id": source_id, "kind": kind, "text": text,
                    "locator": {**locator, "paragraph_id": rid}})


def _para_text(d):
    for k in ("text", "content", "paragraph", "body", "sentence", "value"):
        if isinstance(d.get(k), str):
            return d[k]
    return None


def records_from_json(source_id, obj, path="$"):
    out = []
    def walk(node, p):
        if isinstance(node, dict):
            if isinstance(node.get("rows") or node.get("data"), list) and (
                    "table_id" in node or "caption" in node or "table" in p.lower()):
                tid = node.get("table_id") or node.get("id") or f"{source_id}#table"
                cap = node.get("caption") or node.get("title")
                if cap:
                    _mk(out, source_id, "caption", str(cap), {"table_id": tid, "paragraph_id": f"{tid}#caption"})
                rows = node.get("rows") or node.get("data")
                header = None
                for ri, row in enumerate(rows):
                    if isinstance(row, dict):
                        cells = [(str(k), "" if v is None else str(v)) for k, v in row.items()]
                    elif isinstance(row, list):
                        cells = [(f"col{j+1}", "" if c is None else str(c)) for j, c in enumerate(row)]
                        if header is None and ri == 0 and cells and not any(re.match(r"^\s*[-+<>≤≥~]?\s*\d", c[1]) for c in cells):
                            header = [c[1] for c in cells]
                            continue
                    else:
                        cells = [("col1", str(row))]
                    if header and len(header) == len(cells):
                        cells = [(header[j], cells[j][1]) for j in range(len(cells))]
                    tid = node.get("table_id") or node.get("id") or tid
                    rtxt = " | ".join(v for _, v in cells)
                    _mk(out, source_id, "table_row", rtxt,
                        {"table_id": tid, "row": ri + 1, "json_path": f"{p}.rows[{ri}]"})
                    for col, val in cells:
                        if val.strip():
                            _mk(out, source_id, "table_cell", val.strip(),
                                {"table_id": tid, "row": ri + 1, "column": col,
                                 "paragraph_id": f"{tid}#r{ri+1}#c{col}"})
                return
            t = _para_text(node)
            if t is not None and (node.get("paragraph_id") or node.get("id") or node.get("pid")
                                  or len(node.keys()) <= 5):
                if t.strip():
                    loc = {"paragraph_id": str(node.get("paragraph_id") or node.get("pid") or node.get("id"))
                           if (node.get("paragraph_id") or node.get("pid") or node.get("id")) else None,
                           "page": node.get("page") or node.get("page_number"),
                           "section": node.get("section") or node.get("heading"),
                           "json_path": p}
                    _mk(out, source_id, "paragraph", t.strip(), loc)
                return
            for k, v in node.items():
                walk(v, f"{p}.{k}")
        elif isinstance(node, list):
            for i, v in enumerate(node):
                walk(v, f"{p}[{i}]")
        elif isinstance(node, str):
            if len(node.strip()) >= 2:
                low = p.lower()
                kind = "caption" if ("caption" in low or "figure" in low) else "text"
                _mk(out, source_id, kind, node.strip(), {"json_path": p})
    walk(obj, path)
    return out


def records_from_text(source_id, text):
    out = []
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    pages = text.split("\f")
    multi = len(pages) > 1
    for pi, page in enumerate(pages, start=1):
        for bi, block in enumerate(b for b in re.split(r"\n\s*\n+", page) if b.strip()):
            _mk(out, source_id, "paragraph", block.strip(),
                {"paragraph_id": f"{source_id}#p{pi}-{bi+1}", "page": pi if multi else None})
    return out


def records_from_csv(source_id, text, is_tsv=False):
    out = []
    rows = list(csv.reader(text.splitlines(), delimiter="\t" if is_tsv else ","))
    if not rows:
        return out
    header = rows[0]
    for ri, row in enumerate(rows[1:], start=2):
        _mk(out, source_id, "table_row", " | ".join(row), {"table_id": source_id, "row": ri})
        for ci, val in enumerate(row):
            if val.strip():
                col = header[ci] if ci < len(header) else f"col{ci+1}"
                _mk(out, source_id, "table_cell", val.strip(),
                    {"table_id": source_id, "row": ri, "column": col,
                     "paragraph_id": f"{source_id}#r{ri}#c{col}"})
    return out


def add_source(sources, source_id, records, file=None, sha=None, embedded=False):
    merged = [r for s in sources if s["source_id"] == source_id for r in s["records"]]
    if merged:
        # extend existing embedded source with new records
        for s in sources:
            if s["source_id"] == source_id:
                s["records"].extend(records)
                return
    sources.append({"source_id": source_id, "file": file, "sha256": sha,
                    "embedded": embedded, "records": records})


# --------------------------------------------------------------------------- workorder items
def _pick(d: dict, keys):
    for k in keys:
        if d.get(k) not in (None, "", []):
            return k, d[k]
    return None, None


def _as_list(v):
    if v is None:
        return []
    if isinstance(v, list):
        return v
    if isinstance(v, dict):
        return list(v.values()) if all(not isinstance(x, str) for x in v.values()) else [v]
    return [v]


def find_items(obj):
    """Return (items, container_key) for known workorder shapes."""
    if isinstance(obj, list) and obj and all(isinstance(x, dict) for x in obj):
        return obj, "list"
    if isinstance(obj, dict):
        for k in ITEM_CONTAINERS:
            v = obj.get(k)
            if isinstance(v, list) and v and all(isinstance(x, dict) for x in v):
                return v, k
            if isinstance(v, dict) and v and all(isinstance(x, dict) for x in v.values()):
                out = []
                for kk, vv in v.items():
                    d = dict(vv)
                    d.setdefault("item_id", kk)
                    out.append(d)
                return out, k
        # dict of id -> item dict
        vals = [v for v in obj.values() if isinstance(v, dict)]
        if len(vals) >= 2 and len(vals) == len(obj):
            out = []
            for kk, vv in obj.items():
                d = dict(vv)
                d.setdefault("item_id", kk)
                out.append(d)
            return out, "dict"
    return [], None


def normalize_item(raw: dict, i: int, source_id_default=None):
    _, iid = _pick(raw, ITEM_ID_KEYS)
    if iid in (None, ""):
        iid = f"Q{i + 1}"
    _, task = _pick(raw, TASK_KEYS)
    _, ans = _pick(raw, ANSWER_KEYS)
    _, rubric = _pick(raw, RUBRIC_KEYS)
    _, cand = _pick(raw, CAND_KEYS)
    _, checker = _pick(raw, CHECKER_KEYS)
    _, srcs = _pick(raw, SRC_ID_KEYS)
    _, stext = _pick(raw, SOURCE_TEXT_KEYS)
    src_ids = []
    if isinstance(srcs, list):
        for s in srcs:
            if isinstance(s, dict):
                v = s.get("source_id") or s.get("id") or s.get("name")
                if v:
                    src_ids.append(str(v))
            elif s:
                src_ids.append(str(s))
    elif srcs:
        src_ids = [str(srcs)]
    item = {
        "item_id": str(iid),
        "task": task if isinstance(task, str) else (json.dumps(task, ensure_ascii=False) if task is not None else ""),
        "source_ids": src_ids,
        "draft_answer": ans if isinstance(ans, str) else (json.dumps(ans, ensure_ascii=False) if ans is not None else None),
        "draft_rubric": rubric,
        "difficulty": raw.get("difficulty") or raw.get("level"),
        "question_type": raw.get("question_type") or raw.get("type") or raw.get("category")
                         or raw.get("skill") or raw.get("dimension") or "general",
        "candidate_output": cand if isinstance(cand, str) else (json.dumps(cand, ensure_ascii=False) if cand is not None else None),
        "checker_log": checker,
        "source_text": stext if isinstance(stext, str) else (json.dumps(stext, ensure_ascii=False) if stext is not None else None),
        "agent": raw.get("agent") or raw.get("model") or raw.get("agent_name"),
        "notes": raw.get("notes") or raw.get("note"),
        "raw": raw,
    }
    return item


def find_candidate_files(input_dir: Path):
    out = []
    for p in sorted(input_dir.rglob("*")):
        if not p.is_file():
            continue
        rel = p.relative_to(input_dir)
        if any(part.startswith(".") for part in rel.parts):
            continue
        low = str(rel).lower()
        if p.suffix.lower() not in (".json", ".jsonl"):
            continue
        if p.parent == input_dir and p.name in ("case.json", "task.md"):
            continue
        parts = [x.lower() for x in rel.parts[:-1]]
        in_run_dir = any(x in ("runs", "outputs", "responses", "candidates", "submissions", "predictions")
                         for x in parts)
        file_hint = any(k in p.name.lower() for k in ("candidate", "response", "prediction",
                                                      "agent_output", "run_output", "submission"))
        if in_run_dir or file_hint:
            if any(k in low for k in ("checker", "verify", "technical")):
                continue
            out.append(p)
    return out


def candidates_from_obj(obj):
    """Return {question_id: answer} from dict (qid -> value) or list of {question_id, answer}."""
    out = {}
    if isinstance(obj, list):
        for x in obj:
            if isinstance(x, dict):
                _, qid = _pick(x, ITEM_ID_KEYS)
                if qid is None:
                    continue
                if any(k in x for k in ("answer", "output", "response", "text", "prediction", "content")):
                    out[str(qid)] = x
        return out
    if isinstance(obj, dict):
        for c in ("answers", "outputs", "responses", "results", "items", "predictions"):
            if isinstance(obj.get(c), (list, dict)):
                sub = candidates_from_obj(obj[c])
                if sub:
                    return sub
        for k, v in obj.items():
            if isinstance(v, (str, int, float)):
                out[str(k)] = str(v)
            elif isinstance(v, dict) and any(x in v for x in ("answer", "output", "response", "text", "prediction", "content")):
                out[str(k)] = v
    return out


# --------------------------------------------------------------------------- main
def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--input", default="/input")
    ap.add_argument("--work", default="/app/work")
    a = ap.parse_args(argv)
    input_dir, work_dir = Path(a.input), Path(a.work)
    work_dir.mkdir(parents=True, exist_ok=True)
    case_path = input_dir / "case.json"
    case = json.loads(case_path.read_text(encoding="utf-8-sig")) if case_path.is_file() else {}
    task_md = input_dir / "task.md"
    task_text = task_md.read_text(encoding="utf-8", errors="replace") if task_md.is_file() else ""

    # ---- workorder discovery
    workorder_files = []
    for p in sorted(input_dir.rglob("*")):
        if not p.is_file():
            continue
        rel = str(p.relative_to(input_dir))
        low = rel.lower()
        if p.parent == input_dir and p.name in ("case.json", "task.md"):
            continue
        if p.suffix.lower() not in (".json", ".jsonl"):
            continue
        if any(k in low for k in ("workorder", "work_order", "benchmark", "question", "cards", "draft", "items", "tasks")):
            if any(k in low for k in ("checker", "verify", "technical")):
                continue
            workorder_files.append(p)
    # case.json itself may embed items
    wo_obj = None
    wo_file = None
    items, container = find_items(case)
    if items:
        wo_obj, wo_file = case, "<case.json>"
    for p in workorder_files:
        if wo_obj is not None:
            break
        try:
            obj = json.loads(p.read_text(encoding="utf-8-sig"))
        except Exception:  # noqa: BLE001
            continue
        its, cont = find_items(obj)
        if its:
            items, container, wo_obj, wo_file = its, cont, obj, str(p.relative_to(input_dir))
            break

    # ---- sources
    sources: list = []
    # embedded sources in workorder/case
    for obj in (case, wo_obj if isinstance(wo_obj, dict) else {}):
        if not isinstance(obj, dict):
            continue
        for key in ("sources", "paragraphs", "tables", "blocks", "documents", "materials"):
            v = obj.get(key)
            if isinstance(v, list):
                for i, s in enumerate(v):
                    if isinstance(s, dict):
                        sid = str(s.get("source_id") or s.get("id") or s.get("name") or f"{key}{i+1}")
                        recs = records_from_json(sid, s)
                        if not recs:
                            txt = _para_text(s)
                            if txt:
                                recs = [{"record_id": f"{sid}#r1", "source_id": sid, "kind": "paragraph",
                                         "text": txt, "locator": {"paragraph_id": f"{sid}#r1"}}]
                        if recs:
                            add_source(sources, sid, recs, embedded=True)
                    elif isinstance(s, str):
                        sid = f"{key}{i+1}"
                        add_source(sources, sid, records_from_text(sid, s), embedded=True)
    # source files
    for p in sorted(input_dir.rglob("*")):
        if not p.is_file():
            continue
        rel = p.relative_to(input_dir)
        if any(part.startswith(".") for part in rel.parts):
            continue
        low = p.name.lower()
        if p.parent == input_dir and p.name in ("case.json", "task.md"):
            continue
        if p.suffix.lower() not in (".json", ".jsonl", ".txt", ".md", ".csv", ".tsv"):
            continue
        parts_l = [x.lower() for x in rel.parts[:-1]]
        if any(x in ("runs", "outputs", "responses", "candidates", "submissions", "predictions") for x in parts_l):
            continue
        if any(k in low for k in ("workorder", "work_order", "candidate", "response", "prediction",
                                  "agent_output", "run_output")):
            continue
        if wo_file and str(rel) == wo_file:
            continue
        if any(k in low for k in ("checker", "verify", "technical")):
            continue
        if p.suffix.lower() == ".jsonl":
            recs = []
            sid = p.stem
            for li, line in enumerate(p.read_text(encoding="utf-8-sig").splitlines()):
                if line.strip():
                    try:
                        recs += records_from_json(sid, json.loads(line), f"$[{li}]")
                    except json.JSONDecodeError:
                        pass
        elif p.suffix.lower() == ".json":
            try:
                obj = json.loads(p.read_text(encoding="utf-8-sig"))
            except Exception:  # noqa: BLE001
                continue
            sid = p.stem
            if isinstance(obj, dict) and any(k in obj for k in ("paragraphs", "tables", "blocks", "records")):
                sid = str(obj.get("source_id") or obj.get("id") or p.stem) if (obj.get("source_id") or obj.get("id")) else p.stem
                recs = []
                for k in ("paragraphs", "tables", "blocks", "records"):
                    if isinstance(obj.get(k), list):
                        recs += records_from_json(sid, obj[k], f"$.{k}")
                if recs:
                    add_source(sources, sid, recs, file=str(rel), sha=sha256_file(p))
                continue
            if isinstance(obj, dict) and (obj.get("source_id") or obj.get("id")) and obj.get("text"):
                sid = str(obj.get("source_id") or obj.get("id"))
            recs = records_from_json(sid, obj)
        elif p.suffix.lower() in (".csv", ".tsv"):
            recs = records_from_csv(p.stem, p.read_text(encoding="utf-8-sig", errors="replace"),
                                    is_tsv=p.suffix.lower() == ".tsv")
        else:
            recs = records_from_text(p.stem, p.read_text(encoding="utf-8", errors="replace"))
        if recs:
            # skip files already embedded by source id
            if any(s["source_id"] == p.stem for s in sources):
                continue
            add_source(sources, p.stem, recs, file=str(rel), sha=sha256_file(p))

    # ---- items (+ embedded source texts per item)
    norm_items = []
    for i, raw in enumerate(items):
        it = normalize_item(raw, i)
        if it["source_text"]:
            sid = (it["source_ids"][0] if it["source_ids"] else f"{it['item_id']}-source")
            if not any(s["source_id"] == sid for s in sources):
                add_source(sources, sid, records_from_text(sid, it["source_text"]), embedded=True)
            if sid not in it["source_ids"]:
                it["source_ids"].append(sid)
        norm_items.append(it)

    # ---- candidates (input) + checker logs
    candidates = {}
    runs = []
    checker_logs = []
    cand_run = None
    for it in norm_items:
        if it["checker_log"] is not None:
            checker_logs.append({"item_id": it["item_id"], "source": "item_field", "log": it["checker_log"],
                                 "note": "technical/synthetic checker log — NOT a DSH score or semantic gold"})
        if it["candidate_output"] is not None:
            if cand_run is None:
                cand_run = {"run_id": "input-candidate", "agent": "input-candidate", "model": None,
                            "source": "item_field", "outputs": {}}
            candidates.setdefault("input-candidate", {})[it["item_id"]] = it["candidate_output"]
    if cand_run:
        runs.append(cand_run)
    for p in find_candidate_files(input_dir):
        try:
            obj = json.loads(p.read_text(encoding="utf-8-sig"))
        except Exception:  # noqa: BLE001
            continue
        low = str(p.relative_to(input_dir)).lower()
        if any(k in low for k in ("checker", "verify", "technical")):
            checker_logs.append({"source": str(p.relative_to(input_dir)), "log": obj,
                                 "note": "technical/synthetic checker log — NOT a DSH score"})
            continue
        out = candidates_from_obj(obj)
        if not out:
            continue
        rid = re.sub(r"[^0-9a-zA-Z_\-]+", "-", p.stem)[:40] or "input-run"
        agent = (obj.get("agent") or obj.get("model") or rid) if isinstance(obj, dict) else rid
        model = obj.get("model") if isinstance(obj, dict) else None
        if rid in candidates and len(out) <= len(candidates[rid]):
            continue
        candidates[rid] = out
        runs.append({"run_id": rid, "agent": str(agent), "model": model,
                     "source": str(p.relative_to(input_dir)), "outputs": {}})

    # write candidates + runs
    croot = work_dir / "candidates"
    for r in runs:
        rid = r["run_id"]
        d = croot / rid
        d.mkdir(parents=True, exist_ok=True)
        for qid, ans in candidates.get(rid, {}).items():
            if isinstance(ans, dict):
                rec = {"question_id": qid, "run_id": rid, "agent": r["agent"],
                       "raw_source": r.get("source"), "status": "provided"}
                for k in ("answer", "output", "response", "text", "citations", "status", "notes"):
                    if k in ans:
                        rec[k] = ans[k]
                if "answer" not in rec:
                    rec["answer"] = rec.get("output") or rec.get("response") or rec.get("text") or ""
            else:
                rec = {"question_id": qid, "run_id": rid, "agent": r["agent"],
                       "answer": str(ans), "raw_source": r.get("source"), "status": "provided"}
            (d / f"{qid}.json").write_text(json.dumps(rec, ensure_ascii=False, indent=2), encoding="utf-8")
            r["outputs"][qid] = str(d / f"{qid}.json")

    model = {
        "schema_version": "workorder-model/v1",
        "case_id": case.get("case_id") or case.get("id") or "UNKNOWN-CASE",
        "task_instruction": case.get("task_instruction") or "",
        "task_specific_interface": case.get("task_specific_interface") or "",
        "task_md_excerpt": task_text[:1500],
        "output_contract": case.get("output_contract") or {},
        "source": case.get("source") or {},
        "workorder_file": wo_file,
        "workorder_container": container,
        "items": norm_items,
        "sources": [{"source_id": s["source_id"], "file": s["file"], "sha256": s["sha256"],
                     "embedded": s.get("embedded", False), "record_count": len(s["records"]),
                     "records": s["records"]} for s in sources],
        "candidates": candidates,
        "runs": runs,
        "checker_logs": checker_logs,
        "notes": [],
    }
    (work_dir / "workorder_model.json").write_text(json.dumps(model, ensure_ascii=False, indent=1), encoding="utf-8")
    flat = []
    for s in sources:
        for r in s["records"]:
            flat.append({"record_id": r["record_id"], "source_id": r["source_id"], "kind": r["kind"],
                         "text": r["text"], "locator": r.get("locator", {})})
    (work_dir / "source_index.json").write_text(json.dumps({"records": flat}, ensure_ascii=False, indent=1), encoding="utf-8")
    (work_dir / "runs.json").write_text(json.dumps({"runs": runs}, ensure_ascii=False, indent=2), encoding="utf-8")

    summary = {"case_id": model["case_id"], "workorder_file": wo_file, "items": len(norm_items),
               "item_ids": [i["item_id"] for i in norm_items],
               "sources": [{"source_id": s["source_id"], "records": len(s["records"]),
                            "embedded": s.get("embedded", False)} for s in sources],
               "candidate_runs": [{"run_id": r["run_id"], "agent": r["agent"],
                                   "outputs": len(r.get("outputs", {}))} for r in runs],
               "checker_logs": len(checker_logs),
               "contract_keys": sorted(model["output_contract"].keys()) if isinstance(model["output_contract"], dict) else []}
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    if not norm_items:
        print("ERROR: no benchmark items found. Inspect /input and write /app/work/workorder_model.json "
              "(items + sources) manually.", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
