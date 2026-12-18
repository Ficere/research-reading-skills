#!/usr/bin/env python3
"""validate_map.py — validate mindmap.json against source blocks, structure and required coverage.

Usage:
  python3 validate_map.py --work /app/work [--map /app/work/mindmap.json]
                          [--issues-out /app/work/issues.json] [--report-out /app/work/audit_report.md]

Exit 0 if valid; 2 if validation errors were found (issues/report still written).
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import mapcore  # noqa: E402


def load_inputs(work, map_path=None):
    work = Path(work)
    facts = mapcore.read_json(work / "case_facts.json", {}) or {}
    sb = mapcore.read_json(work / "source_blocks.json", {}) or {}
    blocks = sb.get("blocks") or []
    mpath = Path(map_path) if map_path else work / "mindmap.json"
    map_obj = mapcore.read_json(mpath, None)
    return facts, blocks, map_obj, mpath


def validate_to_files(work, map_path=None, issues_out=None, report_out=None):
    work = Path(work)
    facts, blocks, map_obj, mpath = load_inputs(work, map_path)
    if map_obj is None:
        val = {"ok": False, "errors": [{"code": "E_MAP_NOT_FOUND", "severity": "error", "detail": f"missing/invalid JSON: {mpath}"}], "warnings": [], "stats": {}}
    else:
        val = mapcore.validate_map(map_obj, blocks, facts)
    issues = dict(val)
    issues["map_path"] = str(mpath)
    issues["case_id"] = facts.get("case_id", "")
    out_issues = Path(issues_out) if issues_out else work / "issues.json"
    out_report = Path(report_out) if report_out else work / "audit_report.md"
    mapcore.write_json(out_issues, issues)
    report = mapcore.build_audit_report(map_obj or {}, val, blocks)
    mapcore.write_text(out_report, report)
    return val, issues


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--work", default="/app/work")
    ap.add_argument("--map", default="")
    ap.add_argument("--issues-out", default="")
    ap.add_argument("--report-out", default="")
    a = ap.parse_args()
    val, issues = validate_to_files(a.work, a.map or None, a.issues_out or None, a.report_out or None)
    stats = val.get("stats", {})
    print("VALIDATE " + json.dumps({"ok": val["ok"], "errors": len(val["errors"]), "warnings": len(val["warnings"]),
                                    "nodes": stats.get("nodes", 0), "relations": stats.get("relations", 0),
                                    "evidence": f"{stats.get('evidence_verified', 0)}/{stats.get('evidence_total', 0)}",
                                    "coverage": stats.get("coverage", [])}, ensure_ascii=False))
    if not val["ok"]:
        for e in val["errors"][:12]:
            print("  ERROR", e.get("code"), "-", e.get("detail", "")[:180])
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
