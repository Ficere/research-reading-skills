#!/usr/bin/env python3
"""render_map.py — validate + render a mind map to editable views and a review preview.

Usage:
  python3 render_map.py --work /app/work [--map /app/work/mindmap.json] [--out-dir /app/work/render]

Writes: mindmap.svg, mindmap.html, mindmap.md, mindmap.mmd, mindmap.opml, evidence_map.json,
        issues.json, audit_report.md  (all UTF-8 text).
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import mapcore  # noqa: E402
import validate_map  # noqa: E402


def render_all(work, map_obj, blocks, val, out_dir):
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    svg = mapcore.render_svg(map_obj, blocks, val)
    html = mapcore.render_html(map_obj, svg, blocks, val)
    md = mapcore.render_markdown(map_obj, blocks, val)
    mmd = mapcore.render_mermaid(map_obj)
    opml = mapcore.render_opml(map_obj)
    ev = mapcore.build_evidence_map(map_obj, blocks, val)
    mapcore.write_text(out_dir / "mindmap.svg", svg)
    mapcore.write_text(out_dir / "mindmap.html", html)
    mapcore.write_text(out_dir / "mindmap.md", md)
    mapcore.write_text(out_dir / "mindmap.mmd", mmd)
    mapcore.write_text(out_dir / "mindmap.opml", opml)
    mapcore.write_json(out_dir / "evidence_map.json", ev)
    mapcore.write_json(out_dir / "issues.json", {**val, "case_id": map_obj.get("case_id", "")})
    mapcore.write_text(out_dir / "audit_report.md", mapcore.build_audit_report(map_obj, val, blocks))
    return {"svg": str(out_dir / "mindmap.svg"), "html": str(out_dir / "mindmap.html"), "md": str(out_dir / "mindmap.md"),
            "mmd": str(out_dir / "mindmap.mmd"), "opml": str(out_dir / "mindmap.opml"),
            "evidence_map": str(out_dir / "evidence_map.json"), "issues": str(out_dir / "issues.json"),
            "html_chars": len(html), "svg_chars": len(svg)}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--work", default="/app/work")
    ap.add_argument("--map", default="")
    ap.add_argument("--out-dir", default="")
    a = ap.parse_args()
    work = Path(a.work)
    facts = mapcore.read_json(work / "case_facts.json", {}) or {}
    blocks = (mapcore.read_json(work / "source_blocks.json", {}) or {}).get("blocks") or []
    mpath = Path(a.map) if a.map else work / "mindmap.json"
    map_obj = mapcore.read_json(mpath, None)
    if map_obj is None:
        print(json.dumps({"ok": False, "error": {"code": "E_MAP_NOT_FOUND", "detail": str(mpath)}}))
        return 2
    val = mapcore.validate_map(map_obj, blocks, facts)
    out_dir = Path(a.out_dir) if a.out_dir else work / "render"
    info = render_all(work, map_obj, blocks, val, out_dir)
    print("RENDER " + json.dumps({"ok": val["ok"], "errors": len(val["errors"]), "warnings": len(val["warnings"]),
                                  **{k: v for k, v in info.items() if not k.endswith("_chars")}, "svg_chars": info["svg_chars"],
                                  "html_chars": info["html_chars"]}, ensure_ascii=False))
    return 0 if val["ok"] else 2


if __name__ == "__main__":
    raise SystemExit(main())
