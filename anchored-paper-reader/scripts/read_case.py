#!/usr/bin/env python3
"""read_case.py — open the supplied reading material into an anchored document model.

Usage:
  python3 read_case.py --input /input --work /app/work

Writes:
  $W/case_facts.json            case_id, output_contract keys, source, documents inventory
  $W/docs_index.json            compact locator index (pages, block ids, hashes; no long text)
  $W/reading/state.json         reading workspace with full documents (blocks/text) and empty logs
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import readerlib  # noqa: E402

META = {"task.md", "case.json", "example-input.json", "output-contract.md", "public-manifest.json",
        "challenge.json", "config.json", "case_facts.json", "docs_index.json", "env_report.json"}
DOC_EXT = {".pdf", ".md", ".markdown", ".txt", ".docx", ".html", ".htm", ".tex", ".json"}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--input", default="/input")
    ap.add_argument("--work", default="/app/work")
    ap.add_argument("--files", default="", help="comma-separated document paths (override discovery)")
    a = ap.parse_args()
    input_dir, work = Path(a.input), Path(a.work)
    work.mkdir(parents=True, exist_ok=True)

    case = readerlib.read_json(input_dir / "case.json", {}) or {}
    case_id = str(case.get("case_id") or "UNKNOWN")
    task_text = (input_dir / "task.md").read_text(encoding="utf-8", errors="replace") if (input_dir / "task.md").exists() else ""

    if a.files:
        paths = [Path(p) if Path(p).is_absolute() else input_dir / p for p in a.files.split(",") if p.strip()]
    else:
        paths = []
        for p in sorted(input_dir.rglob("*")):
            if not p.is_file() or p.name in META or p.suffix.lower() not in DOC_EXT:
                continue
            if any(part in ("__pycache__", "node_modules", ".git", "reading", "revision") for part in p.parts):
                continue
            paths.append(p)

    docs, files_info = [], []
    for i, p in enumerate(paths, 1):
        doc_id = f"D{i}"
        source = str(p.relative_to(input_dir)) if p.is_relative_to(input_dir) else str(p)
        ex = readerlib.extract_pages(p)
        labels = readerlib.detect_printed_labels(ex["pages"])
        title = (case.get("source") or {}).get("title") if len(paths) == 1 else None
        doc = readerlib.parse_doc_pages(ex["pages"], doc_id, source, labels=labels, title=title)
        doc.update({"format": ex["format"], "engine": ex["engine"], "no_text_layer": ex["no_text_layer"] or not doc["blocks"],
                    "sha256": readerlib.sha256_file(p), "path": str(p.resolve())})
        docs.append(doc)
        files_info.append({
            "doc_id": doc_id, "source": source, "path": str(p), "size": p.stat().st_size, "sha256": doc["sha256"],
            "format": doc["format"], "engine": doc["engine"], "pages": len(doc["pages"]), "blocks": len(doc["blocks"]),
            "chars": doc["stats"]["chars"], "no_text_layer": doc["no_text_layer"],
            "printed_labels": [pm.get("printed_label") for pm in doc["pages"]],
        })

    state = readerlib.init_state(case_id, docs)
    readerlib.save_state(work, state)
    facts = {
        "case_id": case_id,
        "task_md_chars": len(task_text),
        "source": case.get("source") or {},
        "task_instruction": case.get("task_instruction") or "",
        "output_contract": case.get("output_contract") or {},
        "output_contract_keys": list((case.get("output_contract") or {}).keys()),
        "documents": files_info,
        "scanned_documents": [d["doc_id"] for d in docs if d["no_text_layer"]],
        "constraints": {"no_network": True, "only_supplied_material": True, "quote_anchors_required": True,
                        "no_unverified_claims": True, "persist_reading_state": True},
    }
    readerlib.write_json(work / "case_facts.json", facts)
    index = {
        "schema": "paper-reader-index/v1", "case_id": case_id,
        "documents": [
            {"doc_id": d["doc_id"], "title": d["title"], "source": d["source"], "sha256": d["sha256"],
             "format": d["format"], "engine": d["engine"], "no_text_layer": d["no_text_layer"],
             "pages": d["pages"],
             "blocks": [{"block_id": b["block_id"], "page": b["page"], "printed_page": b.get("printed_page"),
                         "section": b.get("section", ""), "kind": b["kind"], "text_sha256": b["text_sha256"],
                         "chars": b["chars"], "head": b["text"][:120]} for b in d["blocks"]]}
            for d in docs
        ],
    }
    readerlib.write_json(work / "docs_index.json", index)
    print("READ_CASE " + json.dumps({
        "case_id": case_id,
        "documents": [{"doc_id": d["doc_id"], "title": d["title"][:70], "pages": len(d["pages"]), "blocks": len(d["blocks"]),
                       "no_text_layer": d["no_text_layer"]} for d in docs],
        "scanned": facts["scanned_documents"], "output_contract_keys": facts["output_contract_keys"],
        "printed_labels": {d["doc_id"]: [pm.get("printed_label") for pm in d["pages"]] for d in docs},
    }, ensure_ascii=False))
    if not docs:
        print("WARN: no reading material discovered; pass --files or check input directory.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
