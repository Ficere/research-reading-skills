#!/usr/bin/env python3
"""Read the case inputs into one work model: extraction records + rule/schema files + contract.

Usage:
  python3 scripts/read_inputs.py --input /input --work /app/work

Writes <work>/input_model.json:
  case_id, output_contract, source, task snippets,
  records: [ {row_id, source_id, __row_id_col, __source_id_col, ...original fields} ],
  columns, record_files, rule_files (with sha256 + short excerpt), suggested column roles.
Record discovery is tolerant: JSON list / JSON with rows|records|extractions|data|items /
JSONL / CSV / TSV / embedded in case.json. Rule files (unit/number/region/field/schema rules)
are listed (not interpreted) so the Skill agent can read them and write cleaning_config.json.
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

ROW_CONTAINERS = ("records", "rows", "extractions", "extraction_records", "data", "items",
                  "entries", "measurements", "table", "values")
ID_KEYS = ("row_id", "rowId", "record_id", "extraction_id", "id", "key", "row", "index")
SRC_KEYS = ("source_id", "paper_id", "paperId", "doi", "source", "citation", "document_id",
            "study_id", "article_id")
METRIC_KEYS = ("metric", "field", "field_name", "variable", "measure", "measure_name",
               "quantity", "indicator", "parameter", "name", "column", "extracted_field")
VALUE_KEYS = ("raw_value", "value", "raw", "extracted_value", "val", "reading", "text_value")
UNIT_KEYS = ("unit", "units", "raw_unit", "uom")
COND_HINTS = ("condition", "timepoint", "time_point", "time", "dose", "dosage", "arm", "group",
              "species", "treatment", "context", "setting", "temperature", "ph", "cell",
              "cell_line", "assay", "method", "replicate", "sex", "strain", "concentration",
              "duration", "day", "visit", "cohort", "sample", "tissue", "matrix")
LOC_HINTS = ("locator", "citation", "source_ref", "source_locator", "page", "pages",
             "paragraph", "paragraph_id", "table", "table_id", "row', 'col", "column",
             "quote", "evidence", "span", "char", "doi", "url", "filename")


def sha256(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def _read_json(p: Path):
    return json.loads(p.read_text(encoding="utf-8-sig"))


def rows_from_obj(obj):
    """Return (rows, kind) if obj looks like a record table, else ([], None)."""
    if isinstance(obj, list):
        if obj and all(isinstance(x, dict) for x in obj):
            return obj, "list_of_objects"
        return [], None
    if isinstance(obj, dict):
        for k in ROW_CONTAINERS:
            v = obj.get(k)
            if isinstance(v, list) and v and all(isinstance(x, dict) for x in v):
                return v, f"key:{k}"
        # dict of id -> dict values
        vals = [v for v in obj.values() if isinstance(v, dict)]
        if len(vals) >= 3 and len(vals) == len(obj):
            rows = []
            for k, v in obj.items():
                d = dict(v)
                d.setdefault("row_id", k)
                rows.append(d)
            return rows, "dict_of_objects"
    return [], None


def rows_from_json_file(p: Path):
    if p.suffix.lower() == ".jsonl":
        rows = []
        for line in p.read_text(encoding="utf-8-sig").splitlines():
            if line.strip():
                try:
                    o = json.loads(line)
                except json.JSONDecodeError:
                    continue
                if isinstance(o, dict):
                    rows.append(o)
        return rows, "jsonl"
    try:
        obj = _read_json(p)
    except Exception:  # noqa: BLE001
        return [], None
    return rows_from_obj(obj)


def rows_from_csv_file(p: Path):
    text = p.read_text(encoding="utf-8-sig", errors="replace")
    delim = "\t" if p.suffix.lower() == ".tsv" else ","
    try:
        reader = csv.DictReader(text.splitlines(), delimiter=delim)
        rows = [dict(r) for r in reader if any(v not in (None, "") for v in r.values())]
        return rows, "csv"
    except Exception:  # noqa: BLE001
        return [], None


def find_records(input_dir: Path, case: dict):
    cands = []  # (score, path, kind, rows)
    for p in sorted(input_dir.rglob("*")):
        if not p.is_file():
            continue
        if any(part.startswith(".") for part in p.relative_to(input_dir).parts):
            continue
        rel = str(p.relative_to(input_dir))
        if p.parent == input_dir and p.name in ("case.json", "task.md", "target-fields.json"):
            continue
        ext = p.suffix.lower()
        if ext in (".json", ".jsonl"):
            rows, kind = rows_from_json_file(p)
        elif ext in (".csv", ".tsv"):
            rows, kind = rows_from_csv_file(p)
        else:
            continue
        if len(rows) >= 1:
            score = len(rows) * 10 + (5 if any(k in rel.lower() for k in ("record", "extract", "row", "table", "data")) else 0)
            cands.append((score, p, kind, rows))
    # embedded in case.json
    emb_rows, emb_kind = rows_from_obj(case)
    if not cands and emb_rows:
        return [("<case.json>", emb_kind, emb_rows)], emb_rows
    cands.sort(key=lambda t: -t[0])
    if not cands:
        return [], emb_rows
    # use the best file; if several tables with different columns, include all with fewer rows? keep best + peers of similar score
    best = cands[0]
    chosen = [c for c in cands if c[0] >= best[0] * 0.5 or c is best]
    files = [(str(p.relative_to(input_dir)), kind, rows) for _, p, kind, rows in chosen]
    all_rows = []
    for _, _, rows in files:
        all_rows += rows
    return files, all_rows


def find_rule_files(input_dir: Path):
    out = []
    for p in sorted(input_dir.rglob("*")):
        if not p.is_file():
            continue
        if any(part.startswith(".") for part in p.relative_to(input_dir).parts):
            continue
        rel = str(p.relative_to(input_dir))
        low = p.name.lower()
        if p.parent == input_dir and p.name in ("case.json", "task.md"):
            continue
        if any(k in low for k in ("rule", "unit", "number", "region", "schema", "field", "definition",
                                  "dictionary", "spec", "config", "policy", "guide", "manifest")):
            ext = p.suffix.lower()
            if ext in (".json", ".jsonl"):
                try:
                    obj = json.loads(p.read_text(encoding="utf-8-sig").splitlines()[0]) if ext == ".jsonl" \
                        else _read_json(p)
                    keys = sorted(obj.keys())[:30] if isinstance(obj, dict) else [f"list[{len(obj)}]"]
                    excerpt = json.dumps(obj, ensure_ascii=False)[:1500]
                except Exception:  # noqa: BLE001
                    keys, excerpt = [], p.read_text(encoding="utf-8", errors="replace")[:1500]
            else:
                keys = []
                excerpt = p.read_text(encoding="utf-8", errors="replace")[:1500]
            out.append({"file": rel, "sha256": sha256(p), "bytes": p.stat().st_size,
                        "kind": ext.lstrip("."), "keys": keys, "excerpt": excerpt})
    return out


def find_col(columns, candidates, lower_exact=True):
    low = {c.lower(): c for c in columns}
    for k in candidates:
        if k in columns:
            return k
        if lower_exact and k.lower() in low:
            return low[k.lower()]
    return None


def suggest_roles(columns):
    rid = find_col(columns, ID_KEYS)
    src = find_col(columns, SRC_KEYS)
    metric = find_col(columns, METRIC_KEYS)
    value = find_col(columns, VALUE_KEYS)
    unit = find_col(columns, UNIT_KEYS)
    cond = [c for c in columns if c not in (rid, src, metric, value, unit)
            and any(h in c.lower() for h in COND_HINTS)]
    loc = [c for c in columns if any(h.strip("'") in c.lower() for h in LOC_HINTS)
           and c not in (rid,)]
    fmt = "long" if (metric and value) else ("wide" if value or len(columns) > 1 else "unknown")
    # remove metric/value-like columns that were caught by condition hints (e.g. "time")
    cond = [c for c in cond if c not in (metric, value, unit)]
    return {"format": fmt, "row_id_column": rid, "source_id_column": src,
            "metric_column": metric, "value_column": value, "unit_column": unit,
            "condition_columns": cond, "locator_columns": loc}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--input", default="/input")
    ap.add_argument("--work", default="/app/work")
    a = ap.parse_args(argv)
    input_dir, work_dir = Path(a.input), Path(a.work)
    work_dir.mkdir(parents=True, exist_ok=True)

    case_path = input_dir / "case.json"
    case = _read_json(case_path) if case_path.is_file() else {}
    task_md = input_dir / "task.md"
    task_text = task_md.read_text(encoding="utf-8", errors="replace") if task_md.is_file() else ""

    files, raw_rows = find_records(input_dir, case)
    columns, seen = [], set()
    for r in raw_rows:
        for k in r.keys():
            if k not in seen:
                seen.add(k)
                columns.append(k)
    sug = suggest_roles(columns)
    rid_col = sug.get("row_id_column")
    src_col = sug.get("source_id_column")

    records = []
    for i, r in enumerate(raw_rows):
        rec = dict(r)
        rid = rec.get(rid_col) if rid_col else None
        if rid in (None, ""):
            rid = f"R{i + 1:04d}"
        rec["row_id"] = str(rid)
        if src_col and rec.get(src_col) not in (None, ""):
            rec["source_id"] = str(rec[src_col])
        elif rec.get("source_id") in (None, ""):
            # fall back to case source title/doi or file name
            src = case.get("source") or {}
            rec["source_id"] = str(src.get("doi") or src.get("title") or "S1")
        records.append(rec)

    input_model = {
        "schema_version": "input-model/v1",
        "case_id": case.get("case_id") or case.get("id") or "UNKNOWN-CASE",
        "task_instruction": case.get("task_instruction") or "",
        "task_specific_interface": case.get("task_specific_interface") or "",
        "task_md_excerpt": task_text[:1500],
        "output_contract": case.get("output_contract") or {},
        "source": case.get("source") or {},
        "record_files": [{"file": f, "kind": k, "rows": len(rows)} for f, k, rows in files],
        "rule_files": find_rule_files(input_dir),
        "columns": columns,
        "suggested": sug,
        "row_id_column": rid_col,
        "source_id_column": src_col,
        "records": records,
        "n_records": len(records),
    }
    (work_dir / "input_model.json").write_text(
        json.dumps(input_model, ensure_ascii=False, indent=1), encoding="utf-8")
    summary = {"case_id": input_model["case_id"], "n_records": len(records),
               "record_files": input_model["record_files"], "columns": columns,
               "suggested": sug,
               "rule_files": [r["file"] for r in input_model["rule_files"]],
               "contract_keys": sorted(input_model["output_contract"].keys()) if isinstance(input_model["output_contract"], dict) else []}
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    if not records:
        print("ERROR: no extraction records found under /input; inspect /input and adapt read_inputs.py "
              "or write /app/work/input_model.json manually.", file=sys.stderr)
        return 2
    if not sug.get("format") or sug["format"] == "unknown":
        print("WARNING: record layout unclear; write /app/work/cleaning_config.json explicitly.",
              file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
