#!/usr/bin/env python3
"""Read /input/case.json + /input/target-fields.json (+ materials) into one work model.

Usage:
  python3 scripts/read_case.py --input /input --work /app/work [--target-fields PATH]

Writes <work>/case_model.json and builds <work>/evidence_index.json (via index_sources).
Exit codes: 0 ok; 2 no target fields found (the agent must inspect /input/task.md and
provide --target-fields <work>/target_fields.json with one entry per requested field).
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))
import index_sources as IX  # noqa: E402


def _sha(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def load_json(path: Path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def normalize_fields(obj) -> list:
    """Accept list / {fields|target_fields|targets|items:[...]} / {id: spec} shapes."""
    raw = obj
    if isinstance(obj, dict):
        for k in ("fields", "target_fields", "targetFields", "targets", "items", "requests", "field_list"):
            if isinstance(obj.get(k), (list, dict)):
                raw = obj[k]
                break
    items = []
    if isinstance(raw, dict):
        # either {id: {...}} or {id: "description"}
        looks_like_single = any(k in raw for k in ("field_id", "id", "question", "description", "definition"))
        if looks_like_single and not any(isinstance(v, (dict,)) for v in raw.values()):
            items = [raw]
        else:
            for k, v in raw.items():
                if isinstance(v, dict):
                    d = dict(v)
                    d.setdefault("field_id", k)
                    items.append(d)
                else:
                    items.append({"field_id": k, "description": str(v)})
    elif isinstance(raw, list):
        items = raw
    out = []
    for i, it in enumerate(items):
        if isinstance(it, str):
            it = {"field_id": it, "description": it}
        if not isinstance(it, dict):
            continue
        fid = None
        for k in ("field_id", "fieldId", "id", "key", "name", "code"):
            if it.get(k) not in (None, ""):
                fid = str(it[k])
                break
        if fid is None:
            fid = f"F{i + 1:03d}"
        desc = ""
        for k in ("question", "description", "definition", "instruction", "prompt", "text",
                  "field_name", "label", "name", "title"):
            if isinstance(it.get(k), str) and it[k].strip():
                desc = it[k].strip()
                break
        rec = {
            "field_id": fid,
            "description": desc,
            "type": (it.get("type") or it.get("value_type") or it.get("dtype") or it.get("expected_type")),
            "unit": (it.get("unit") or it.get("expected_unit") or it.get("units")),
            "allowed_values": it.get("allowed_values") or it.get("enum") or it.get("options"),
            "statistic": it.get("statistic") or it.get("stat"),
            "comparator": it.get("comparator") or it.get("comparison"),
            "requires_condition": bool(it.get("requires_condition") or it.get("condition_required")
                                       or it.get("requires_experimental_condition")),
            "requires_comparator": bool(it.get("requires_comparator") or it.get("comparator_required")),
            "category": it.get("category") or it.get("kind") or it.get("field_type"),
            "source_hint": it.get("source_hint") or it.get("section") or it.get("location_hint"),
            "raw": it,
        }
        out.append(rec)
    # de-duplicate by field_id, keep order
    seen, uniq = set(), []
    for f in out:
        if f["field_id"] in seen:
            continue
        seen.add(f["field_id"])
        uniq.append(f)
    return uniq


def find_target_fields(input_dir: Path, explicit: str | None) -> tuple:
    if explicit:
        p = Path(explicit)
        return (p, load_json(p)) if p.is_file() else (p, None)
    candidates = []
    for p in sorted(input_dir.glob("*")):
        if p.is_file() and p.suffix.lower() == ".json" and p.name != "case.json":
            low = p.name.lower()
            if "target" in low and "field" in low:
                candidates.append(p)
    if not candidates and (input_dir / "target-fields.json").is_file():
        candidates.append(input_dir / "target-fields.json")
    if not candidates:
        # any *fields*.json that is not the case contract
        for p in sorted(input_dir.glob("*.json")):
            if p.name != "case.json" and "field" in p.name.lower():
                candidates.append(p)
    if candidates:
        return candidates[0], load_json(candidates[0])
    return None, None


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--input", default="/input")
    ap.add_argument("--work", default="/app/work")
    ap.add_argument("--target-fields", default=None)
    ap.add_argument("--no-index", action="store_true")
    a = ap.parse_args(argv)
    input_dir, work_dir = Path(a.input), Path(a.work)
    work_dir.mkdir(parents=True, exist_ok=True)

    case_path = input_dir / "case.json"
    case = load_json(case_path) if case_path.is_file() else {}
    task_md = input_dir / "task.md"
    task_text = task_md.read_text(encoding="utf-8", errors="replace") if task_md.is_file() else ""

    tf_path, tf_obj = find_target_fields(input_dir, a.target_fields)
    fields = normalize_fields(tf_obj) if tf_obj is not None else []

    materials = []
    for p in IX.input_material_files(input_dir):
        materials.append({"file": str(p.relative_to(input_dir)), "bytes": p.stat().st_size,
                          "sha256": _sha(p), "suffix": p.suffix.lower()})

    model = {
        "schema_version": "case-model/v1",
        "case_id": case.get("case_id") or case.get("id") or "UNKNOWN-CASE",
        "task_instruction": case.get("task_instruction") or "",
        "task_md_path": str(task_md) if task_md.is_file() else None,
        "task_md_excerpt": task_text[:1200],
        "output_contract": case.get("output_contract") or {},
        "source": case.get("source") or {},
        "task_specific_interface": case.get("task_specific_interface") or "",
        "organizer_interface_revision": case.get("organizer_interface_revision") or "",
        "fields_path": str(tf_path) if tf_path else None,
        "fields": fields,
        "field_ids": [f["field_id"] for f in fields],
        "materials": materials,
        "extra_case_keys": sorted(set(case) - {"case_id", "task_instruction", "output_contract",
                                               "source", "task_specific_interface",
                                               "organizer_interface_revision"}),
    }
    (work_dir / "case_model.json").write_text(json.dumps(model, ensure_ascii=False, indent=2),
                                              encoding="utf-8")
    summary = {"case_id": model["case_id"], "fields": len(fields), "field_ids": model["field_ids"],
               "materials": [m["file"] for m in materials],
               "contract_keys": sorted(model["output_contract"].keys()) if isinstance(model["output_contract"], dict) else [],
               "fields_path": model["fields_path"]}
    if not a.no_index:
        idx = IX.build_index(input_dir, work_dir)
        summary["index_records"] = idx["record_count"]
        summary["index_sources"] = [{"source_id": s["source_id"], "kind": s["kind"],
                                     "records": s.get("records"), "text_status": s["text_status"]}
                                    for s in idx["sources"]]
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    if not fields:
        print("ERROR: no target fields found. Read /input/task.md and /input, write a field list "
              "to /app/work/target_fields.json ({'fields':[{'field_id':..., 'description':...}]}) "
              "and re-run with --target-fields /app/work/target_fields.json", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
