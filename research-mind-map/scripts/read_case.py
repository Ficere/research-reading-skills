#!/usr/bin/env python3
"""read_case.py — discover the task inputs and index all source material into stable blocks.

Usage:
  python3 read_case.py --input /input --work /app/work [--required-topics "a,b,c"]

Writes:
  $W/case_facts.json    case_id, output_contract keys, required topics, material inventory
  $W/source_blocks.json ordered blocks with block_id/source/page/section/quote-verifiable text
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import mapcore  # noqa: E402

META = {"task.md", "case.json", "example-input.json", "output-contract.md", "public-manifest.json",
        "challenge.json", "config.json", "case_facts.json", "source_blocks.json", "env_report.json",
        "mindmap.json", "issues.json", "audit_report.md"}
DOC_EXT = {".md", ".markdown", ".txt", ".pdf", ".docx", ".html", ".htm", ".tex", ".json", ".csv"}


def iter_files(input_dir: Path):
    for p in sorted(input_dir.rglob("*")):
        if p.is_file() and not any(part.startswith(".") for part in p.relative_to(input_dir).parts):
            yield p


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--input", default="/input")
    ap.add_argument("--work", default="/app/work")
    ap.add_argument("--required-topics", default="", help="comma-separated coverage topics overriding case.json")
    a = ap.parse_args()
    input_dir, work = Path(a.input), Path(a.work)
    work.mkdir(parents=True, exist_ok=True)

    case = mapcore.read_json(input_dir / "case.json", {}) or {}
    case_id = str(case.get("case_id") or "UNKNOWN")
    task_text = (input_dir / "task.md").read_text(encoding="utf-8", errors="replace") if (input_dir / "task.md").exists() else ""

    blocks = []
    blocks.extend(mapcore.build_case_blocks(case, prefix="CASE-"))
    blocks.extend(mapcore.build_task_blocks(task_text, prefix="T"))

    material_files = []
    for p in iter_files(input_dir):
        if p.name in META or p.suffix.lower() not in DOC_EXT:
            continue
        if any(part in ("__pycache__", "node_modules", ".git", "revision") for part in p.parts):
            continue
        rel = str(p.relative_to(input_dir))
        doc = mapcore.extract_document(p)
        info = {"path": rel, "size": p.stat().st_size, "sha256": mapcore.sha256_file(p), "format": doc["format"],
                "engine": doc["engine"], "no_text_layer": doc["no_text_layer"],
                "chars": sum(len(x or "") for x in doc["pages"]), "pages": len(doc["pages"])}
        material_files.append(info)
        if doc["no_text_layer"]:
            continue
        page_numbers = [i + 1 for i in range(len(doc["pages"]))]
        pblocks = mapcore.parse_source_pages(doc["pages"], rel, "material", "B", page_numbers=page_numbers)
        blocks.extend(pblocks)

    # unique block ids across all sources (prefixes already differ; guard anyway)
    seen = set()
    for b in blocks:
        base = b["block_id"]
        k = 2
        while b["block_id"] in seen:
            b["block_id"] = f"{base}-{k}"
            k += 1
        seen.add(b["block_id"])

    required = []
    if a.required_topics:
        required = [{"topic": x.strip(), "keywords": [x.strip()]} for x in a.required_topics.split(",") if x.strip()]
    else:
        raw = (case.get("required_topics") or case.get("coverage_topics") or case.get("must_cover")
               or case.get("coverage_checklist") or case.get("required_coverage") or [])
        if isinstance(raw, dict):
            raw = [{"topic": k, "keywords": v if isinstance(v, list) else [v]} for k, v in raw.items()]
        for item in raw:
            if isinstance(item, str):
                required.append({"topic": item, "keywords": [item]})
            elif isinstance(item, dict):
                topic = str(item.get("topic") or item.get("name") or item.get("id") or "").strip()
                if topic:
                    kws = item.get("keywords") or item.get("terms") or [topic]
                    if isinstance(kws, str):
                        kws = [kws]
                    required.append({"topic": topic, "keywords": [str(x) for x in kws]})

    facts = {
        "case_id": case_id,
        "task_md_chars": len(task_text),
        "source": case.get("source") or {},
        "output_contract": case.get("output_contract") or {},
        "output_contract_keys": list((case.get("output_contract") or {}).keys()),
        "task_instruction": case.get("task_instruction") or "",
        "required_topics": required,
        "material_files": material_files,
        "block_counts": {
            "case": sum(1 for b in blocks if b["role"] == "case"),
            "task": sum(1 for b in blocks if b["role"] == "task"),
            "material": sum(1 for b in blocks if b["role"] == "material"),
        },
        "constraints": {"no_network": True, "only_supplied_material": True, "exact_quotes": True,
                        "editable_outputs": True, "mark_inference_and_gaps": True},
    }
    mapcore.write_json(work / "case_facts.json", facts)
    mapcore.write_json(work / "source_blocks.json", {
        "schema": "research-mindmap-sources/v1",
        "case_id": case_id,
        "blocks": blocks,
        "files": material_files,
        "evidence_rules": {
            "quote": "exact substring of one block after whitespace/Unicode-NFC normalization",
            "locator_fields": ["block_id", "source", "page", "section"],
            "task_or_case_blocks": "may support task/scope nodes; scientific claims should cite material blocks",
        },
    })
    print("READ_CASE " + json.dumps({
        "case_id": case_id, "blocks": len(blocks), "blocks_by_role": facts["block_counts"],
        "material_files": [f["path"] for f in material_files], "required_topics": [r["topic"] for r in required],
        "output_contract_keys": facts["output_contract_keys"],
    }, ensure_ascii=False))
    if not blocks:
        print("WARN: no source text blocks; check material files / OCR needs.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
