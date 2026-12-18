#!/usr/bin/env python3
"""selfcheck.py — end-to-end synthetic self-check for the research mind-map Skill.

Uses examples/synthetic_case (self-authored, NOT a platform case):
  probe_env → read_case → build map → validate → render → finalize → determinism,
  plus negative validation cases (bad quote, orphan, cycle, missing evidence, bad relation,
  uncovered required topic, inference without basis, gap without note, duplicate label).

Usage: python3 selfcheck.py [--work DIR]   Prints `RESULT: PASS (n/n checks)`.
"""
from __future__ import annotations

import argparse
import copy
import hashlib
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
SKILL = HERE.parent
sys.path.insert(0, str(HERE))
import mapcore  # noqa: E402

CHECKS = []
FAILS = []


def check(name, cond, detail=""):
    CHECKS.append(name)
    if cond:
        print(f"  ok  {name}")
    else:
        FAILS.append(name)
        print(f"FAIL  {name} {detail}")


def run(args, expect=0):
    env = dict(os.environ)
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    r = subprocess.run([sys.executable, *args], capture_output=True, text=True, env=env)
    if r.returncode != expect:
        print("CMD:", " ".join(args))
        print("STDOUT:", r.stdout[-2500:])
        print("STDERR:", r.stderr[-2500:])
        raise AssertionError(f"exit {r.returncode} != {expect}")
    return r.stdout.strip()


def parse(out):
    for line in reversed(out.splitlines()):
        line = line.strip()
        if line.startswith("{"):
            return json.loads(line)
        if " " in line and line.split(" ", 1)[1].startswith("{"):
            return json.loads(line.split(" ", 1)[1])
    return {}


def sha(p):
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()


def ev(bid, quote, kind="fact"):
    return {"block_id": bid, "quote": quote, "kind": kind}


def build_map():
    nodes = [
        {"id": "N0", "label": "Depth and urban lake bacterial communities", "kind": "root", "status": "fact", "parent": "",
         "summary": "Synthetic teaching study on sampling depth and community composition in six urban lakes.",
         "evidence": [ev("B0002", "the effect of sampling depth on observed bacterial communities is rarely reported")]},
        {"id": "N1", "label": "Does sampling depth change community composition?", "kind": "question", "status": "fact", "parent": "N0",
         "evidence": [ev("B0004", "whether sampling depth (0.5 m versus 2.0 m) changes the observed bacterial community composition in urban lakes")]},
        {"id": "N2", "label": "Triplicate sampling at 0.5 m and 2.0 m in six lakes", "kind": "method", "status": "fact", "parent": "N0",
         "summary": "36 samples; 16S rRNA V4; DADA2 ASVs; PERMANOVA on Bray-Curtis distances.",
         "evidence": [ev("B0006", "Water was collected in triplicate from 0.5 m and 2.0 m depth at each of six urban lakes, giving 36 samples in total."),
                      ev("B0006", "the 16S rRNA V4 region was amplified and sequenced, and amplicon sequence variants were inferred with DADA2")]},
        {"id": "N3", "label": "Lower Shannon diversity at 2.0 m", "kind": "result", "status": "fact", "parent": "N0",
         "evidence": [ev("B0008", "At 0.5 m, Shannon diversity was 6.1 ± 0.4 (mean ± SD, n = 18), compared with 4.9 ± 0.5 at 2.0 m.")]},
        {"id": "N4", "label": "Depth explains 18% of community variance", "kind": "evidence", "status": "fact", "parent": "N3",
         "evidence": [ev("B0008", "PERMANOVA showed that depth explained 18% of the variance in community composition (R² = 0.18, p = 0.002).")]},
        {"id": "N5", "label": "Single season and six lakes limit separation", "kind": "limitation", "status": "fact", "parent": "N0",
         "evidence": [ev("B0010", "The study sampled only one season (summer 2024) and six lakes, so seasonal and lake-specific effects cannot be separated."),
                      ev("B0010", "No absolute quantification was performed")]},
        {"id": "N6", "label": "Causal attribution to depth remains tentative", "kind": "conclusion", "status": "inference", "parent": "N5",
         "basis": "The limitation states that seasonal and lake-specific effects cannot be separated, and no absolute quantification was performed; therefore an association is reported, not a causal depth effect.",
         "evidence": [ev("B0010", "seasonal and lake-specific effects cannot be separated"),
                      ev("B0010", "No absolute quantification was performed")]},
        {"id": "N7", "label": "Winter and other seasons not sampled", "kind": "gap", "status": "gap", "parent": "N5",
         "note": "The material reports only summer 2024; no cold-season or inter-annual samples are described.",
         "evidence": [ev("B0010", "The study sampled only one season (summer 2024)")]},
        {"id": "N8", "label": "Depth is associated with composition, not proven across seasons", "kind": "conclusion", "status": "fact", "parent": "N0",
         "evidence": [ev("B0012", "Sampling depth was associated with bacterial community composition in the six lakes studied, but the single-season design does not establish that the association persists across seasons.")]},
        {"id": "N9", "label": "Follow-up: replicate across seasons and measure absolute abundance", "kind": "task", "status": "fact", "parent": "N0",
         "evidence": [ev("B0012", "Future work should replicate the sampling across seasons and include absolute abundance measurements.")]},
    ]
    relations = [
        {"id": "R1", "source": "N1", "target": "N2", "type": "addresses", "label": "sampling design", "confidence": "high",
         "evidence": [ev("B0006", "Water was collected in triplicate from 0.5 m and 2.0 m depth at each of six urban lakes")]},
        {"id": "R2", "source": "N3", "target": "N4", "type": "derived_from", "label": "PERMANOVA support", "confidence": "high",
         "evidence": [ev("B0008", "PERMANOVA showed that depth explained 18% of the variance in community composition")]},
        {"id": "R3", "source": "N5", "target": "N8", "type": "limits", "label": "single-season design", "confidence": "high",
         "evidence": [ev("B0012", "the single-season design does not establish that the association persists across seasons")]},
        {"id": "R4", "source": "N8", "target": "N1", "type": "answers", "label": "answer to research question", "confidence": "high",
         "evidence": [ev("B0012", "Sampling depth was associated with bacterial community composition in the six lakes studied")]},
        {"id": "R5", "source": "N3", "target": "N1", "type": "supports", "label": "diversity evidence", "confidence": "medium",
         "evidence": [ev("B0008", "At 0.5 m, Shannon diversity was 6.1 ± 0.4 (mean ± SD, n = 18), compared with 4.9 ± 0.5 at 2.0 m.")]},
        {"id": "R6", "source": "N9", "target": "N5", "type": "addresses", "label": "follow-up addresses limits", "confidence": "high",
         "evidence": [ev("B0012", "Future work should replicate the sampling across seasons and include absolute abundance measurements.")]},
    ]
    return {
        "schema": "research-mindmap/v1",
        "case_id": "SYN-MAP-01",
        "title": "Sampling depth and urban lake bacterial communities",
        "purpose": "paper_structure",
        "audience": "self-check reviewer",
        "source_scope": "synthetic material.md (summer 2024 urban lake teaching study)",
        "version": "v1",
        "root": "N0",
        "nodes": nodes,
        "relations": relations,
        "coverage": [
            {"topic": "research question", "status": "covered", "node_ids": ["N1"]},
            {"topic": "methods", "status": "covered", "node_ids": ["N2"]},
            {"topic": "evidence", "status": "covered", "node_ids": ["N3", "N4"]},
            {"topic": "limitations", "status": "covered", "node_ids": ["N5", "N7"]},
            {"topic": "conclusion", "status": "covered", "node_ids": ["N8", "N6"]},
        ],
        "open_questions": ["Does the depth effect persist across seasons and in other lake types?"],
        "uncertainties": ["Synthetic teaching material; not a real publication. Only summer 2024, six lakes."],
        "revision_history": [
            {"at": "2026-12-19T00:00:00Z", "op": "initial_generation", "by": "selfcheck",
             "detail": "Synthetic map built from the supplied material blocks; every node/relation carries exact quotes."}
        ],
    }


def codes(val):
    return {e["code"] for e in val["errors"]}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--work", default=str(SKILL.parent / "work"))
    a = ap.parse_args()
    work = Path(a.work) / "_selfcheck"
    if work.exists():
        shutil.rmtree(work)
    work.mkdir(parents=True)
    inp = SKILL / "examples" / "synthetic_case" / "input"
    scripts = HERE

    run([str(scripts / "probe_env.py"), "--work", str(work)])
    out = run([str(scripts / "read_case.py"), "--input", str(inp), "--work", str(work)])
    facts = mapcore.read_json(work / "case_facts.json")
    sb = mapcore.read_json(work / "source_blocks.json")
    blocks = sb["blocks"]
    check("read_case: case_id", facts["case_id"] == "SYN-MAP-01")
    check("read_case: required topics", [r["topic"] for r in facts["required_topics"]] == ["research question", "methods", "evidence", "limitations", "conclusion"])
    check("read_case: material blocks indexed", facts["block_counts"]["material"] >= 10 and facts["block_counts"]["task"] >= 2 and facts["block_counts"]["case"] >= 2)
    check("read_case: material file sha recorded", sb["files"] and len(sb["files"][0]["sha256"]) == 64)

    m = build_map()
    mapcore.write_json(work / "mindmap.json", m)
    val = mapcore.validate_map(copy.deepcopy(m), blocks, facts)
    check("valid map validates", val["ok"] is True, val["errors"])
    check("valid map has no warnings", val["warnings"] == [], val["warnings"])
    check("valid map: 10 nodes / 6 relations / 19 evidence", val["stats"]["nodes"] == 10 and val["stats"]["relations"] == 6 and val["stats"]["evidence_total"] == 19 and val["stats"]["evidence_verified"] == 19, val["stats"])
    check("coverage all covered", all(c["status"] in ("covered", "partial") for c in val["stats"]["coverage"]) and len(val["stats"]["coverage"]) == 5)

    out = run([str(scripts / "validate_map.py"), "--work", str(work)])
    check("validate CLI ok", parse(out).get("ok") is True)
    check("issues + report written", (work / "issues.json").exists() and (work / "audit_report.md").exists())
    out = run([str(scripts / "render_map.py"), "--work", str(work), "--out-dir", str(work / "render")])
    rj = parse(out)
    check("render CLI ok", rj.get("ok") is True and rj.get("svg_chars", 0) > 2000 and rj.get("html_chars", 0) > 4000, rj)
    for fn in ["mindmap.svg", "mindmap.html", "mindmap.md", "mindmap.mmd", "mindmap.opml", "evidence_map.json"]:
        check(f"render file: {fn}", (work / "render" / fn).exists() and (work / "render" / fn).stat().st_size > 100)
    svg = (work / "render" / "mindmap.svg").read_text(encoding="utf-8")
    check("svg contains every node id", all(f'data-node-id="{n["id"]}"' in svg for n in m["nodes"]))
    check("svg contains every relation", all(f'data-relation="{r["id"]}"' in svg for r in m["relations"]))
    check("svg has relation arrow markers", 'id="arrow-supports"' in svg and 'id="arrow-answers"' in svg)
    check("svg marks inference and gap nodes", 'data-status="inference"' in svg and 'data-status="gap"' in svg)
    html = (work / "render" / "mindmap.html").read_text(encoding="utf-8")
    check("html embeds svg and outline", "<svg" in html and "Lower Shannon diversity at 2.0 m" in html and "Bray-Curtis" in html)
    md = (work / "render" / "mindmap.md").read_text(encoding="utf-8")
    check("markdown outline nested and evidence-tagged", md.count("  - E:") >= 17 and "- **Does sampling depth change community composition?**" in md and "  - **Triplicate sampling" in md)
    mmd = (work / "render" / "mindmap.mmd").read_text(encoding="utf-8")
    check("mermaid has hierarchy and dashed relation", "flowchart LR" in mmd and "--> n" in mmd and '-. "supports" .->' in mmd)
    opml = (work / "render" / "mindmap.opml").read_text(encoding="utf-8")
    check("opml parses as XML with node outlines", opml.startswith('<?xml') and 'text="Depth and urban lake bacterial communities"' in opml and '<title>Sampling depth and urban lake bacterial communities</title>' in opml and 'text="Cross-relations' in opml)
    import xml.etree.ElementTree as ET
    try:
        ET.fromstring(opml)
        opml_ok = True
    except ET.ParseError:
        opml_ok = False
    check("opml is well-formed", opml_ok)
    evm = mapcore.read_json(work / "render" / "evidence_map.json")
    check("evidence map all verified", evm["all_evidence_verified"] is True and evm["evidence_total"] == evm["evidence_verified"] == 19)

    # negative validation cases
    bad = copy.deepcopy(m); bad["nodes"][1]["evidence"][0]["quote"] = "a sentence that is not in the source"
    val = mapcore.validate_map(bad, blocks, facts); check("bad quote rejected", "E_EVIDENCE_QUOTE_NOT_FOUND" in codes(val), codes(val))
    bad = copy.deepcopy(m); bad["nodes"].append({"id": "N99", "label": "Orphan", "kind": "note", "status": "fact", "parent": "N0", "evidence": [ev("B0002", "Urban lakes are frequently monitored")]})
    bad["nodes"][-1]["parent"] = ""
    val = mapcore.validate_map(bad, blocks, facts); check("orphan node rejected", "E_ORPHAN_NODE" in codes(val), codes(val))
    bad = copy.deepcopy(m); bad["nodes"][1]["parent"] = "N2"; bad["nodes"][2]["parent"] = "N1"
    val = mapcore.validate_map(bad, blocks, facts); check("parent cycle rejected", "E_PARENT_CYCLE" in codes(val), codes(val))
    bad = copy.deepcopy(m); bad["nodes"][3]["evidence"] = []
    val = mapcore.validate_map(bad, blocks, facts); check("missing node evidence rejected", "E_EVIDENCE_REQUIRED" in codes(val), codes(val))
    bad = copy.deepcopy(m); bad["relations"][0]["target"] = "NOPE"
    val = mapcore.validate_map(bad, blocks, facts); check("unknown relation target rejected", "E_RELATION_TARGET_NOT_FOUND" in codes(val), codes(val))
    bad = copy.deepcopy(m); bad["relations"][1]["evidence"] = []
    val = mapcore.validate_map(bad, blocks, facts); check("relation without evidence rejected", "E_RELATION_EVIDENCE_REQUIRED" in codes(val), codes(val))
    bad = copy.deepcopy(m); bad["relations"][0]["type"] = "maybe"
    val = mapcore.validate_map(bad, blocks, facts); check("bad relation type rejected", "E_BAD_RELATION_TYPE" in codes(val), codes(val))
    bad = copy.deepcopy(m); next(n for n in bad["nodes"] if n["id"] == "N6")["basis"] = ""
    val = mapcore.validate_map(bad, blocks, facts); check("inference without basis rejected", "E_INFERENCE_WITHOUT_BASIS" in codes(val), codes(val))
    bad = copy.deepcopy(m); next(n for n in bad["nodes"] if n["id"] == "N7")["note"] = ""
    val = mapcore.validate_map(bad, blocks, facts); check("gap without note rejected", "E_GAP_WITHOUT_NOTE" in codes(val), codes(val))
    bad = copy.deepcopy(m); bad["coverage"] = [c for c in bad["coverage"] if c["topic"] != "methods"]
    for n in bad["nodes"]:
        n["label"] = n["label"].replace("sampling", "collection").replace("Sampling", "Collection")
        n["summary"] = ""
    val = mapcore.validate_map(bad, blocks, facts); check("required topic uncovered rejected", "E_REQUIRED_TOPIC_UNCOVERED" in codes(val), codes(val))
    bad = copy.deepcopy(m); bad["nodes"].append({"id": "N98", "label": "Does sampling depth change community composition?", "kind": "note", "status": "fact", "parent": "N0",
                                                  "evidence": [ev("B0004", "The research question is whether sampling depth")]})
    val = mapcore.validate_map(bad, blocks, facts); check("duplicate label warned", any(w["code"] == "W_DUPLICATE_LABEL" for w in val["warnings"]), [w["code"] for w in val["warnings"]])
    bad = copy.deepcopy(m); bad["nodes"][0]["kind"] = "weird"
    val = mapcore.validate_map(bad, blocks, facts); check("bad node kind rejected", "E_BAD_KIND" in codes(val), codes(val))
    bad = copy.deepcopy(m); bad["nodes"].append({"id": "N97", "label": "No evidence task-only", "kind": "note", "status": "fact", "parent": "N0",
                                                  "evidence": [ev("T0003", "Task: build an editable, evidence-linked mind map from `material.md`.")]})
    val = mapcore.validate_map(bad, blocks, facts); check("task-only evidence warned", any(w["code"] == "W_TASK_ONLY_EVIDENCE" for w in val["warnings"]), [w["code"] for w in val["warnings"]])

    # refit sandbox after negative tests (CLI rendered work/mindmap.json unchanged)
    out_dir = work / "_out"
    out = run([str(scripts / "finalize.py"), "--work", str(work), "--input", str(inp), "--out", str(out_dir), "--strict"])
    fj = parse(out)
    check("finalize strict ok", fj.get("ok") is True and fj.get("status") == "ok" and fj.get("nodes") == 10, fj)
    expected = ["mindmap.json", "mindmap.svg", "mindmap.html", "mindmap.md", "mindmap.mmd", "mindmap.opml",
                "evidence_map.json", "issues.json", "audit_report.md", "preserved_facts.json",
                "uncertainties.json", "change_log.json", "deliverable_manifest.json", "result.json"]
    for fn in expected:
        check(f"output exists: {fn}", (out_dir / fn).exists() and (out_dir / fn).stat().st_size > 0)
    clean = mapcore.read_json(out_dir / "mindmap.json")
    check("clean editable model has no private keys", all(not any(str(k).startswith("_") for k in n) for n in clean["nodes"]) and len(clean["nodes"]) == 10)
    pres = mapcore.read_json(out_dir / "preserved_facts.json")
    check("preserved facts: all quotes verified", pres["all_quotes_verified"] is True and pres["quotes_total"] == pres["quotes_verified"] == 19)
    check("preserved facts: no source text rewritten", all("text_sha256" in b for b in blocks) and len(pres["source_files"]) == 1)
    result = mapcore.read_json(out_dir / "result.json")
    contract = mapcore.read_json(inp / "case.json")["output_contract"]
    check("result.json case_id preserved", result["case_id"] == "SYN-MAP-01")
    check("result.json covers every output_contract field", all(k in result for k in contract), [k for k in contract if k not in result])
    check("result.json status ok", result["status"] == "ok")
    check("result.json deliverable paths", result["deliverable"]["path"] == "mindmap.html" and result["deliverable"]["editable_model"] == "mindmap.json")
    check("result.json evidence verified", result["evidence_map"]["all_evidence_verified"] is True and result["evidence_map"]["node_entries"] == 10 and result["evidence_map"]["relation_entries"] == 6)
    check("issues.json has no errors", mapcore.read_json(out_dir / "issues.json")["ok"] is True)
    check("audit report mentions evidence and coverage", "evidence: 19/19" in (out_dir / "audit_report.md").read_text(encoding="utf-8") and "research question" in (out_dir / "audit_report.md").read_text(encoding="utf-8"))

    before = {p.name: sha(p) for p in sorted(out_dir.iterdir()) if p.is_file()}
    run([str(scripts / "finalize.py"), "--work", str(work), "--input", str(inp), "--out", str(out_dir), "--strict"])
    after = {p.name: sha(p) for p in sorted(out_dir.iterdir()) if p.is_file()}
    check("finalize deterministic (same bytes)", before == after, [k for k in before if before.get(k) != after.get(k)])

    text_ext = {".md", ".json", ".py", ".txt", ".html", ".svg", ".csv", ".opml", ".mmd", ".yaml", ".yml", ".xml"}
    bad_files = [p.name for p in out_dir.iterdir() if p.is_file() and p.suffix.lower() not in text_ext]
    check("outputs are text-only", not bad_files, bad_files)

    # partial path: a map with an error must finalize as partial under --strict exit 2
    badwork = work / "_badwork"
    badwork.mkdir(exist_ok=True)
    mapcore.write_json(badwork / "case_facts.json", facts)
    mapcore.write_json(badwork / "source_blocks.json", sb)
    badmap = copy.deepcopy(m)
    badmap["nodes"][1]["evidence"][0]["quote"] = "invented quote not in source"
    mapcore.write_json(badwork / "mindmap.json", badmap)
    badout = badwork / "out"
    r = subprocess.run([sys.executable, str(scripts / "finalize.py"), "--work", str(badwork), "--input", str(inp), "--out", str(badout), "--strict"],
                       capture_output=True, text=True, env=dict(os.environ, PYTHONDONTWRITEBYTECODE="1"))
    check("bad map finalize exits 2 (partial)", r.returncode == 2)
    check("partial result is honest", mapcore.read_json(badout / "result.json")["status"] == "partial"
          and any(u.get("code") == "E_EVIDENCE_QUOTE_NOT_FOUND" for u in mapcore.read_json(badout / "result.json")["uncertainties"] if isinstance(u, dict)))

    ex_out = SKILL / "examples" / "example_output"
    ex_out.mkdir(parents=True, exist_ok=True)
    for fn in expected:
        if (out_dir / fn).exists():
            shutil.copy2(out_dir / fn, ex_out / fn)
    print()
    if FAILS:
        print(f"RESULT: FAIL ({len(CHECKS) - len(FAILS)}/{len(CHECKS)} checks) failed={FAILS}")
        return 1
    print(f"RESULT: PASS ({len(CHECKS)}/{len(CHECKS)} checks)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
