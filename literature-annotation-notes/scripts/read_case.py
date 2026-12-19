#!/usr/bin/env python3
"""Discover runtime inputs: case_id, output_contract, questions, library files, aliases/version notes.

Writes <work>/input_manifest.json, <work>/questions.json, <work>/case_notes.json and prints a compact summary.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from skilllib import (contract_target, find_key, normalise_contract, read_json, read_text, write_json)  # noqa: E402

META_NAMES = {"case.json", "task.md", "readme.md", "config.json"}
FILTER_KEYS = ("project", "project_id", "year", "batch", "batch_id", "doc_type", "type", "file_type", "ext",
               "version", "edition", "revision", "permission", "access", "visibility", "tags", "author",
               "language", "status", "protocol", "experiment", "session", "study", "cohort", "site")
NOTE_FILE_HINTS = ("version", "changelog", "notes", "admin", "alias", "readme", "manifest", "metadata", "index",
                   "revision", "catalog", "inventory", "log", "说明", "版本", "备注", "元数据", "目录", "索引")
QUESTION_KEYS = ("questions", "queries", "search_questions", "asks", "information_needs", "retrieval_questions",
                 "user_questions", "question_list")
ALLOWED_DATA_EXT = {".pdf", ".docx", ".doc", ".xlsx", ".xls", ".pptx", ".ppt", ".txt", ".md", ".markdown",
                    ".rst", ".csv", ".tsv", ".json", ".jsonl", ".html", ".htm", ".xml", ".tex", ".yaml", ".yml"}


def find_questions(case_obj):
    if not isinstance(case_obj, dict):
        return None, None
    for k in QUESTION_KEYS:
        if isinstance(case_obj.get(k), list):
            return case_obj[k], "top-level:" + k
    # nested under common containers (avoid output_contract)
    for container in ("task", "request", "requests", "input", "spec", "query", "search", "case"):
        sub = case_obj.get(container)
        if isinstance(sub, dict):
            for k in QUESTION_KEYS:
                if isinstance(sub.get(k), list):
                    return sub[k], container + "." + k
    return None, None


def normalise_question(item, idx):
    qid = "Q%d" % idx
    if isinstance(item, str):
        return {"id": qid, "question": item.strip(), "filters": {}, "raw": item}
    if not isinstance(item, dict):
        return {"id": qid, "question": str(item), "filters": {}, "raw": item}
    qid = str(item.get("id") or item.get("qid") or item.get("question_id") or item.get("questionId")
              or item.get("name") or item.get("index") or qid)
    text = ""
    for k in ("question", "text", "query", "prompt", "ask", "question_text", "description"):
        v = item.get(k)
        if isinstance(v, str) and v.strip():
            text = v.strip()
            break
    filters = {}
    for k in ("filters", "filter", "constraints", "constraint"):
        v = item.get(k)
        if isinstance(v, dict):
            filters.update({str(a): b for a, b in v.items()})
    for k in FILTER_KEYS:
        if k in item and item.get(k) not in (None, "", [], {}):
            filters.setdefault(k, item[k])
    aspects = []
    for k in ("required_aspects", "aspects", "must_cover", "requirements", "points", "subquestions"):
        v = item.get(k)
        if isinstance(v, list):
            aspects = [str(x) if not isinstance(x, dict) else str(x.get("text") or x.get("question") or x) for x in v]
            break
        if isinstance(v, str) and v.strip():
            aspects = [v.strip()]
            break
    out = {"id": qid, "question": text, "filters": filters, "required_aspects": aspects}
    for k in ("notes", "expected_output", "hint"):
        if isinstance(item.get(k), str):
            out[k] = item[k]
    out["raw"] = item
    return out


def gather_notes(case_obj, corpus_files, input_dir):
    """Collect alias maps, version notes, per-document metadata and note-like text files."""
    notes = {"aliases": {}, "version_notes": [], "docs_meta": {}, "notes_files": {}, "raw_notes": []}
    if isinstance(case_obj, dict):
        for k in ("aliases", "alias_map", "renames", "previous_names", "name_map"):
            v = case_obj.get(k)
            if isinstance(v, dict):
                notes["aliases"].update({str(a): b for a, b in v.items()})
            elif isinstance(v, list):
                for it in v:
                    if isinstance(it, dict):
                        a = it.get("alias") or it.get("old") or it.get("from") or it.get("name")
                        b = it.get("target") or it.get("new") or it.get("to") or it.get("canonical") or it.get("path")
                        if a and b:
                            notes["aliases"][str(a)] = b
        for k in ("version_notes", "revision_notes", "administrative_notes", "file_notes", "notes", "changelog",
                  "version_history", "revisions"):
            v = case_obj.get(k)
            if isinstance(v, list):
                for it in v:
                    notes["version_notes"].append(it if isinstance(it, (dict, str)) else str(it))
            elif isinstance(v, dict):
                for a, b in v.items():
                    notes["version_notes"].append({"target": str(a), "note": b})
            elif isinstance(v, str):
                notes["version_notes"].append(v)
        # per-document metadata: dict keyed by path OR list of dicts
        for k in ("documents", "files", "library", "corpus", "materials", "file_metadata", "metadata", "catalog"):
            v = case_obj.get(k)
            items = []
            if isinstance(v, list):
                items = [it for it in v if isinstance(it, dict)]
            elif isinstance(v, dict):
                if any(isinstance(x, dict) for x in v.values()):
                    for path, meta in v.items():
                        if isinstance(meta, dict):
                            item = dict(meta)
                            item.setdefault("path", path)
                            items.append(item)
                else:
                    items = [{"path": k2, "value": v2} for k2, v2 in v.items() if isinstance(v2, (str, int, float))]
            for it in items:
                p = it.get("path") or it.get("file") or it.get("filename") or it.get("name") or it.get("id")
                if p:
                    notes["docs_meta"][str(p)] = it
    # note-like text files inside the input directory
    for rel in corpus_files:
        p = Path(input_dir) / rel
        low = p.name.lower()
        if p.suffix.lower() in (".md", ".txt", ".json", ".csv", ".tsv", ".yaml", ".yml") and any(h in low for h in NOTE_FILE_HINTS):
            if low in META_NAMES or low == "task.md":
                # task.md can still carry explicit alias/version lines; keep separately marked
                pass
            try:
                txt = read_text(p)
            except Exception:
                continue
            if len(txt) > 400_000:
                txt = txt[:400_000]
            notes["notes_files"][rel] = txt[:20000]
            notes["raw_notes"].append({"path": rel, "text": txt[:20000]})
    return notes



LEGEND_COLORS = {
    "yellow": "yellow", "黄": "yellow", "黄色": "yellow",
    "green": "green", "绿": "green", "绿色": "green",
    "blue": "blue", "蓝": "blue", "蓝色": "blue",
    "red": "red", "红": "red", "红色": "red",
    "pink": "pink", "粉": "pink", "粉色": "pink",
    "orange": "orange", "橙": "orange", "橙色": "orange",
    "purple": "purple", "紫": "purple", "紫色": "purple",
    "cyan": "cyan", "青": "cyan", "青色": "cyan",
    "magenta": "magenta", "洋红": "magenta",
    "gray": "gray", "grey": "gray", "灰": "gray", "灰色": "gray",
    "black": "black", "黑": "black", "黑色": "black",
}


def _legend_add(mapping, raw, color, meaning):
    c = LEGEND_COLORS.get(str(color).strip().lower(), str(color).strip().lower())
    m = str(meaning or "").strip()
    if c and m:
        mapping[c] = m
        raw.append({"color": c, "meaning": m})


def collect_legend(case_obj, corpus_files, input_dir):
    mapping, raw = {}, []
    items = []
    if isinstance(case_obj, dict):
        for k in ("color_legend", "annotation_legend", "color_meaning", "color_meanings", "legend", "colors",
                  "annotation_colors", "colour_legend"):
            v = case_obj.get(k)
            if v:
                items.append(v)
    for v in items:
        if isinstance(v, dict):
            for c, m in v.items():
                if isinstance(m, dict):
                    _legend_add(mapping, raw, c, m.get("meaning") or m.get("label") or m.get("description") or m.get("use"))
                else:
                    _legend_add(mapping, raw, c, m)
        elif isinstance(v, list):
            for it in v:
                if isinstance(it, dict):
                    c = it.get("color") or it.get("colour") or it.get("name") or it.get("色")
                    m = it.get("meaning") or it.get("label") or it.get("description") or it.get("use") or it.get("说明")
                    _legend_add(mapping, raw, c, m)
                elif isinstance(it, str):
                    for sep in (":", "：", "=", "—", "-"):
                        if sep in it:
                            a, b = it.split(sep, 1)
                            if a.strip().lower() in LEGEND_COLORS or a.strip().lower() in ("yellow", "green", "blue", "red", "pink", "orange", "purple", "gray", "black"):
                                _legend_add(mapping, raw, a, b)
                            break
        elif isinstance(v, str):
            for line in v.splitlines():
                m = re.match(r"^\s*[-*•]?\s*([A-Za-z\u4e00-\u9fff]+)\s*[:：=—\-]\s*(.+)$", line)
                if m and m.group(1).strip().lower() in LEGEND_COLORS:
                    _legend_add(mapping, raw, m.group(1), m.group(2))
    # legend files in the input
    for rel in corpus_files:
        p = Path(input_dir) / rel
        low = p.name.lower()
        if not any(h in low for h in ("legend", "color", "colour", "图例", "颜色", "色标")):
            continue
        try:
            txt = read_text(p)
        except Exception:
            continue
        if low.endswith(".json"):
            obj = read_json(p, None)
            if obj is not None:
                if isinstance(obj, dict):
                    for c, m in obj.items():
                        if isinstance(m, str):
                            _legend_add(mapping, raw, c, m)
                elif isinstance(obj, list):
                    for it in obj:
                        if isinstance(it, dict):
                            _legend_add(mapping, raw, it.get("color") or it.get("colour"), it.get("meaning") or it.get("description") or it.get("label"))
        else:
            for line in txt.splitlines():
                m = re.match(r"^\s*[-*•]?\s*([A-Za-z\u4e00-\u9fff]+)\s*[:：=—\-]\s*(.+)$", line)
                if m and m.group(1).strip().lower() in LEGEND_COLORS:
                    _legend_add(mapping, raw, m.group(1), m.group(2))
                m = re.match(r"^\s*\|\s*([A-Za-z\u4e00-\u9fff]+)\s*\|\s*([^|]+?)\s*\|", line)
                if m and m.group(1).strip().lower() in LEGEND_COLORS:
                    _legend_add(mapping, raw, m.group(1), m.group(2))
    return {"map": mapping, "raw": raw}


def collect_links(case_obj):
    out = []
    if not isinstance(case_obj, dict):
        return out
    for k in ("links", "relations", "associations", "note_links", "explicit_links", "related_notes"):
        v = case_obj.get(k)
        if not isinstance(v, list):
            continue
        for it in v:
            if isinstance(it, (list, tuple)) and len(it) >= 2:
                out.append({"from": str(it[0]), "to": str(it[1]), "basis": [str(x) for x in it[2:]] or ["case.links"],
                            "type": "explicit_case_link"})
            elif isinstance(it, dict):
                a = it.get("from") or it.get("source") or it.get("a") or it.get("note") or it.get("note_id")
                b = it.get("to") or it.get("target") or it.get("b") or it.get("related") or it.get("related_note")
                if a and b:
                    basis = it.get("basis") or it.get("basis_signals") or it.get("reason") or it.get("reasons") or ["case.links"]
                    if isinstance(basis, str):
                        basis = [basis]
                    out.append({"from": str(a), "to": str(b), "basis": [str(x) for x in basis],
                                "type": str(it.get("type") or "explicit_case_link")})
    return out


def collect_vocab(case_obj):
    vocab = {}
    if not isinstance(case_obj, dict):
        return vocab
    for k in ("tags", "entities", "vocabulary", "controlled_vocabulary", "projects", "authors", "methods",
              "topics", "subjects"):
        v = case_obj.get(k)
        if isinstance(v, list):
            vals = [str(x.get("name") if isinstance(x, dict) else x) for x in v if x not in (None, "")]
            if vals:
                vocab[k] = vals
        elif isinstance(v, dict):
            vocab[k] = [str(x) for x in v.keys()]
    return vocab


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--input", default="/input")
    ap.add_argument("--work", default="/app/work")
    args = ap.parse_args()
    inp = Path(args.input)
    work = Path(args.work)
    work.mkdir(parents=True, exist_ok=True)

    case_path = inp / "case.json" if inp.is_dir() else inp
    case_obj = read_json(case_path, {}) or {}
    task_path = inp / "task.md" if inp.is_dir() else inp.with_name("task.md")
    task_text = read_text(task_path) if task_path.exists() else ""

    case_id = find_key(case_obj, ["case_id", "caseId", "case_name", "case"])
    if not case_id and inp.is_dir():
        case_id = inp.name
    if not isinstance(case_id, (str, int)):
        case_id = str(case_id or "unknown-case")
    case_id = str(case_id)

    contract_raw = None
    if isinstance(case_obj, dict):
        for k in ("output_contract", "outputs", "output_files", "required_outputs", "deliverables"):
            if case_obj.get(k) is not None:
                contract_raw = case_obj.get(k)
                break
    if contract_raw is None:
        contract_raw = find_key(case_obj, ["output_contract", "output_files", "required_outputs"])
    contract = normalise_contract(contract_raw)
    mapped = {}
    for field, spec in contract.items():
        kind, fname = contract_target(field, spec)
        mapped[field] = {"kind": kind, "filename": fname, "spec": spec}

    # corpus files
    corpus_files, other_files = [], []
    if inp.is_dir():
        for p in sorted(inp.rglob("*")):
            if not p.is_file() and not p.is_symlink():
                continue
            rel = str(p.relative_to(inp))
            if rel.startswith(".") or "/." in rel:
                continue
            if p.name.lower() in META_NAMES:
                other_files.append(rel)
                continue
            if p.suffix.lower() in ALLOWED_DATA_EXT or p.suffix == "":
                corpus_files.append(rel)
            else:
                other_files.append(rel)
    elif inp.is_file():
        corpus_files = [inp.name]

    raw_qs, qsrc = find_questions(case_obj)
    questions = []
    if isinstance(raw_qs, list):
        for i, item in enumerate(raw_qs, start=1):
            q = normalise_question(item, i)
            if q.get("question") or q.get("filters"):
                questions.append(q)

    notes = gather_notes(case_obj, corpus_files, inp)
    legend = collect_legend(case_obj, corpus_files, inp)
    notes["color_legend"] = legend["map"]
    notes["legend_raw"] = legend["raw"]
    notes["explicit_links"] = collect_links(case_obj)
    notes["vocab"] = collect_vocab(case_obj)

    manifest = {
        "input_dir": str(inp),
        "case_json": str(case_path) if case_path.exists() else None,
        "case_id": case_id,
        "task_md": str(task_path) if task_path.exists() else None,
        "task_chars": len(task_text),
        "output_contract_raw": contract_raw if isinstance(contract_raw, (dict, list, str)) else None,
        "output_contract": mapped,
        "corpus_files": corpus_files,
        "other_files": other_files[:100],
        "questions": questions,
        "questions_source": qsrc,
        "case_keys": sorted(case_obj.keys()) if isinstance(case_obj, dict) else [],
        "has_questions": bool(questions),
        "aliases": notes["aliases"],
        "version_notes_count": len(notes["version_notes"]),
        "docs_meta_count": len(notes["docs_meta"]),
        "notes_files": sorted(notes["notes_files"].keys()),
        "color_legend": legend["map"],
        "explicit_links_count": len(notes["explicit_links"]),
        "vocab_keys": sorted(notes["vocab"].keys()),
    }
    write_json(work / "input_manifest.json", manifest)
    write_json(work / "questions.json", {"case_id": case_id, "questions": questions})
    write_json(work / "case_notes.json", notes)

    print("CASE_ID:", case_id)
    print("CORPUS_FILES (%d):" % len(corpus_files))
    for f in corpus_files[:80]:
        print("  -", f)
    if other_files:
        print("OTHER_FILES:", other_files[:30])
    if mapped:
        print("OUTPUT_CONTRACT:")
        for field, info in mapped.items():
            spec_txt = info["spec"] if isinstance(info["spec"], str) else json.dumps(info["spec"], ensure_ascii=False)
            print("  - %s -> %s [%s] spec=%s" % (field, info["filename"], info["kind"], str(spec_txt)[:160]))
    else:
        print("OUTPUT_CONTRACT: (none found; defaults answers.json/search_report.md/library_index.json/result.json)")
    print("QUESTIONS:", len(questions), "source=%s" % qsrc)
    for q in questions[:12]:
        print("  - %s: %s | filters=%s" % (q["id"], (q.get("question") or "")[:160], json.dumps(q.get("filters"), ensure_ascii=False)))
    if not questions:
        print("  (none found in case.json — read /input/task.md and write <work>/query_plan.json with questions[])")
    print("ALIASES:", notes["aliases"])
    print("VERSION_NOTES:", len(notes["version_notes"]), "| DOCS_META:", len(notes["docs_meta"]), "| NOTE_FILES:", sorted(notes["notes_files"]))
    print("COLOR_LEGEND:", json.dumps(legend["map"], ensure_ascii=False)[:300])
    print("EXPLICIT_LINKS:", len(notes["explicit_links"]), "| VOCAB:", {k: len(v) for k, v in notes["vocab"].items()})
    print("TASK_MD_CHARS:", len(task_text))
    print("WROTE:", work / "input_manifest.json", work / "questions.json", work / "case_notes.json")
    return 0


if __name__ == "__main__":
    sys.exit(main())
