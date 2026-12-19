#!/usr/bin/env python3
"""Helper: turn an agent-written translation map into <work>/translations.jsonl with source binding.

Input  : <work>/translation_input.json (default) — one of
           {"S1-p001": "译文……", "S1-p002": "……"}
           {"translations": {...}}  /  [{"block_id": "...", "translation": "..."}]
         or --input <file>
Template: <work>/translation_template.jsonl (block_id, source_text, source_sha256)
Output : <work>/translations.jsonl — entries in template order; each carries source_sha256 so the
         validator can detect stale/mismatched sources. Unknown block ids are written too (the
         validator will report T1_unknown_block) so mistakes are visible rather than silently dropped.

This script does NOT translate anything and never invents text.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from skilllib import read_json, read_jsonl, write_jsonl  # noqa: E402


def load_map(path):
    obj = read_json(path, None)
    if obj is None:
        return None
    if isinstance(obj, dict):
        for k in ("translations", "entries", "items", "blocks"):
            if isinstance(obj.get(k), (dict, list)):
                obj = obj[k]
                break
    mapping = []
    if isinstance(obj, dict):
        for k, v in obj.items():
            if isinstance(v, str):
                mapping.append({"block_id": str(k), "translation": v})
            elif isinstance(v, dict) and isinstance(v.get("translation"), str):
                mapping.append({"block_id": str(v.get("block_id") or k), "translation": v["translation"]})
    elif isinstance(obj, list):
        for it in obj:
            if isinstance(it, dict):
                bid = it.get("block_id") or it.get("id")
                tr = it.get("translation") or it.get("text") or it.get("translated")
                if bid and isinstance(tr, str):
                    mapping.append({"block_id": str(bid), "translation": tr})
    return mapping


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--work", default="/app/work")
    ap.add_argument("--input", default="")
    args = ap.parse_args()
    work = Path(args.work)
    inp = Path(args.input) if args.input else (work / "translation_input.json")
    template = read_jsonl(work / "translation_template.jsonl")
    if not template:
        print("ERROR: %s not found/empty — run extract_article.py first" % (work / "translation_template.jsonl"))
        return 2
    if not inp.exists():
        print("ERROR: translation input not found: %s" % inp)
        return 2
    mapping = load_map(inp)
    if mapping is None:
        print("ERROR: could not parse translation input: %s" % inp)
        return 2
    by_id = {m["block_id"]: m["translation"] for m in mapping}
    tmap = {t["block_id"]: t for t in template}
    rows = []
    for t in template:
        bid = t["block_id"]
        if bid in by_id:
            rows.append({"block_id": bid, "translation": by_id[bid], "source_sha256": t.get("source_sha256")})
    for bid, tr in by_id.items():
        if bid not in tmap:
            rows.append({"block_id": bid, "translation": tr, "source_sha256": None, "unknown": True})
    write_jsonl(work / "translations.jsonl", rows)
    missing = [t["block_id"] for t in template if t["block_id"] not in by_id]
    print("TRANSLATED:", len([r for r in rows if r["block_id"] in tmap]), "/", len(template))
    print("UNKNOWN_IDS:", [r["block_id"] for r in rows if r.get("unknown")])
    print("MISSING_IDS:", missing[:20], ("... (%d total)" % len(missing)) if len(missing) > 20 else "")
    print("WROTE:", work / "translations.jsonl")
    return 0 if not missing else 1


if __name__ == "__main__":
    sys.exit(main())
