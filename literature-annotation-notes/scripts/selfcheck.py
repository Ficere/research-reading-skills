#!/usr/bin/env python3
"""End-to-end self-check for the literature-annotation-notes skill (synthetic library).

Covers: inventory + block extraction, PDF embedded annotations, DOCX highlight+comment, HTML clippings,
JSON annotation export (resolved + orphan), color legend, version/copy consolidation, scanned PDF
annotation recovery via OCR + annotation sidecars, note_plan structuring, explainable associations
(+ candidate-only single-term pair), retrieval with hard filters, answer plan + verification
(positive + 12 negative cases), and final assembly/gate.

Usage: python3 scripts/selfcheck.py [--work /tmp/selfcheck-c050aaed]
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
WORK_DEFAULT = "/tmp/selfcheck-c050aaed"
CHECKS = []


def check(name, ok, detail=""):
    CHECKS.append((name, bool(ok), detail))
    print(("PASS  " if ok else "FAIL  ") + name + ((" :: " + str(detail)) if detail else ""))
    return bool(ok)


def run(args, expect_fail=False):
    p = subprocess.run([sys.executable] + args, capture_output=True, text=True)
    if expect_fail:
        return p
    if p.returncode != 0:
        print("CMD FAILED:", " ".join(args))
        print(p.stdout[-3000:])
        print(p.stderr[-3000:])
        raise SystemExit("command failed")
    return p


def pdf_escape(s):
    return s.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")


def make_pdf(path, pages, annots=None, title="", author=""):
    annots = annots or []
    objects = []

    def add(body):
        objects.append(body)
        return len(objects)

    catalog_id = add(b"")
    pages_id = add(b"")
    font_id = add(b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>")
    info_id = add(("<< /Title (%s) /Author (%s) >>" % (pdf_escape(title), pdf_escape(author))).encode("latin-1"))
    page_ids, annot_ids = [], []
    for i, lines in enumerate(pages):
        ops = ["BT /F1 12 Tf 72 720 Td"]
        if lines:
            for j, ln in enumerate(lines):
                if j > 0:
                    ops.append("0 -18 Td")
                ops.append("(%s) Tj" % pdf_escape(ln))
        ops.append("ET")
        stream = "\n".join(ops).encode("latin-1")
        add(b"<< /Length %d >>\nstream\n" % len(stream) + stream + b"\nendstream")
        pid = add(b"")
        page_ids.append(pid)
        for a in annots:
            if a.get("page", 1) != i + 1:
                continue
            r = a["rect"]
            q = a.get("quad", [r[0], r[3], r[2], r[3], r[0], r[1], r[2], r[1]])
            body = ("<< /Type /Annot /Subtype /%s /Rect [%s] /QuadPoints [%s] /C [%s] /T (%s) /Contents (%s) /M (D:20260101000000Z) >>" % (
                a.get("subtype", "Highlight"), " ".join(map(str, r)), " ".join(map(str, q)),
                " ".join(map(str, a.get("color", [1, 1, 0]))), pdf_escape(a.get("author", "Reader")),
                pdf_escape(a.get("contents", ""))))
            annot_ids.append(add(body.encode("latin-1")))
    objects[catalog_id - 1] = ("<< /Type /Catalog /Pages %d 0 R >>" % pages_id).encode()
    kids = " ".join("%d 0 R" % p for p in page_ids)
    objects[pages_id - 1] = ("<< /Type /Pages /Kids [%s] /Count %d >>" % (kids, len(page_ids))).encode()
    ai = 0
    for i in range(len(pages)):
        pid = page_ids[i]
        page_annots = []
        for a in annots:
            if a.get("page", 1) == i + 1:
                page_annots.append(annot_ids[ai]); ai += 1
        ann = (" /Annots [%s]" % " ".join("%d 0 R" % x for x in page_annots)) if page_annots else ""
        objects[pid - 1] = ("<< /Type /Page /Parent %d 0 R /MediaBox [0 0 612 792] /Resources << /Font << /F1 %d 0 R >> >> /Contents %d 0 R%s >>" % (
            pages_id, font_id, pid - 1, ann)).encode()
    out = bytearray(b"%PDF-1.4\n")
    offsets = [0]
    for n, body in enumerate(objects, start=1):
        offsets.append(len(out))
        out += ("%d 0 obj\n" % n).encode() + body + b"\nendobj\n"
    xref = len(out)
    out += ("xref\n0 %d\n" % (len(objects) + 1)).encode()
    out += b"0000000000 65535 f \n"
    for off in offsets[1:]:
        out += ("%010d 00000 n \n" % off).encode()
    out += ("trailer\n<< /Size %d /Root %d 0 R /Info %d 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (
        len(objects) + 1, catalog_id, info_id, xref)).encode()
    Path(path).write_bytes(out)


def make_docx_ann(path):
    W = 'xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"'
    doc = '''<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<w:document %s><w:body>
<w:p><w:r><w:t>Methods</w:t></w:r></w:p>
<w:p><w:r><w:t>Cultures were grown in DMEM at 37 C. </w:t></w:r><w:commentRangeStart w:id="1"/><w:r><w:t>Cells were treated with 5 mM metformin for 24 h.</w:t></w:r><w:commentRangeEnd w:id="1"/><w:r><w:commentReference w:id="1"/></w:r></w:p>
<w:p><w:r><w:rPr><w:highlight w:val="yellow"/></w:rPr><w:t>Recovery was measured by OD at 450 nm.</w:t></w:r></w:p>
</w:body></w:document>''' % W
    comments = '''<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<w:comments %s><w:comment w:id="1" w:author="B. Writer" w:date="2026-01-02T10:00:00Z"><w:p><w:r><w:t>Check this concentration against the protocol.</w:t></w:r></w:p></w:comment></w:comments>''' % W
    core = '''<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<cp:coreProperties xmlns:cp="http://schemas.openxmlformats.org/package/2006/metadata/core-properties" xmlns:dc="http://purl.org/dc/elements/1.1/"><dc:title>Treatment Protocol</dc:title><dc:creator>B. Writer</dc:creator></cp:coreProperties>'''
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("word/document.xml", doc)
        zf.writestr("word/comments.xml", comments)
        zf.writestr("docProps/core.xml", core)


CLIPPING1 = '''<html><head><title>Web clipping</title></head><body><article><h1>Blog note</h1>
<p>Some intro text. <mark data-color="pink" data-comment="important for our assay">Metformin activates AMPK in liver cells</mark> and this matters.</p>
<p>Another paragraph with a note: <span class="note" data-comment="reuse this method">Protocol: incubate for 30 minutes</span>.</p></article></body></html>'''
CLIPPING2 = '''<html><head><title>Assay clipping</title></head><body><article><h1>Lab blog</h1>
<p>Bench note: <span class="highlight" data-color="green" data-comment="triplicate design">Assay was run in triplicate.</span></p></article></body></html>'''


def write_case(inp):
    lib = inp / "library"
    lib.mkdir(parents=True, exist_ok=True)
    # v1 (old) and v2 (canonical) PDFs: same title/authors, different first line, same second page
    make_pdf(lib / "projectA_2023_paper_v1.pdf", [
        ["The buffer recipe uses HEPES 20 mM and KCl 100 mM at pH 7.0.", "Recovery improved by 25% after treatment [1]."],
        ["We conclude that metformin boosts recovery."]], annots=[
        {"page": 1, "rect": [70, 715, 560, 735], "color": [1, 1, 0], "contents": "Key buffer recipe note", "author": "Reader"},
        {"page": 2, "rect": [70, 715, 400, 735], "subtype": "Underline", "color": [0, 1, 0], "contents": "Conclusion to reuse"}],
        title="Project A Paper", author="A. Author")
    make_pdf(lib / "projectA_2023_paper_v2.pdf", [
        ["The buffer recipe uses Tris 10 mM and NaCl 150 mM at pH 7.5.", "Recovery improved by 25% after treatment [1]."],
        ["We conclude that metformin boosts recovery."]], annots=[
        {"page": 1, "rect": [70, 715, 560, 735], "color": [1, 1, 0], "contents": "Key buffer recipe note", "author": "Reader"},
        {"page": 2, "rect": [70, 715, 400, 735], "subtype": "Underline", "color": [0, 1, 0], "contents": "Conclusion to reuse"}],
        title="Project A Paper", author="A. Author")
    make_docx_ann(lib / "treatment_protocol.docx")
    (lib / "clipping.html").write_text(CLIPPING1, encoding="utf-8")
    (lib / "clipping2.html").write_text(CLIPPING2, encoding="utf-8")
    make_pdf(lib / "scan_appendix.pdf", [[]], annots=[
        {"page": 1, "rect": [70, 715, 400, 735], "color": [0, 1, 1], "contents": "Storage note", "author": "Scanner"}],
        title="Scanned Appendix")
    json.dump({"annotations": [
        {"id": "x1", "document": "projectA_2023_paper_v2.pdf", "page": 1, "type": "highlight", "color": "yellow",
         "quote": "Recovery improved by 25% after treatment [1].", "comment": "25% recovery - verify"},
        {"id": "x2", "document": "nope.pdf", "page": 3, "quote": "This orphan quote is nowhere", "comment": "orphan"}]},
        open(lib / "annotations_export.json", "w"), ensure_ascii=False, indent=1)
    make_pdf(lib / "mode_denied.pdf", [["This file should not be readable."]], title="Denied")
    os.chmod(lib / "mode_denied.pdf", 0)
    case = {
        "case_id": "SELF-c050aaed",
        "output_contract": {"annotations": "annotations.json", "notes": "notes.json", "associations": "associations.json",
                            "answers": "answers.json", "search_results": "search_results.json",
                            "library_index": "library_index.json", "report": "report.md", "issues": "issues.json",
                            "operations_log": "operations_log.json"},
        "questions": [
            {"id": "Q1", "question": "Which annotations discuss metformin treatment or the buffer recipe?", "filters": {"project": "PRJ-A"}},
            {"id": "Q2", "question": "What protocol details are annotated (incubation and treatment)?", "filters": {"tag": "protocol"}},
            {"id": "Q3", "question": "Any annotation from the old version about HEPES?", "filters": {"version": "old"}},
            {"id": "Q4", "question": "Find annotations about recovery or metformin in 2024", "filters": {"year": 2024}},
            {"id": "Q5", "question": "Which yellow annotations mark key results?", "filters": {"color": "yellow"}},
        ],
        "color_legend": {"yellow": "key result or claim", "green": "method / reusable protocol", "pink": "important context",
                         "blue": "questions / verify", "cyan": "storage condition"},
        "documents": [
            {"path": "library/projectA_2023_paper_v1.pdf", "project": "PRJ-A", "year": 2023, "version": "1", "doc_type": "paper", "authors": ["A. Author"]},
            {"path": "library/projectA_2023_paper_v2.pdf", "project": "PRJ-A", "year": 2023, "version": "2", "doc_type": "paper", "authors": ["A. Author"]},
            {"path": "library/treatment_protocol.docx", "project": "PRJ-A", "year": 2023, "doc_type": "protocol", "authors": ["B. Writer"]},
            {"path": "library/clipping.html", "project": "PRJ-A", "year": 2023, "doc_type": "clipping"},
            {"path": "library/clipping2.html", "project": "PRJ-B", "year": 2023, "doc_type": "clipping", "authors": ["C. Editor"]},
            {"path": "library/scan_appendix.pdf", "project": "PRJ-A", "year": 2023, "doc_type": "appendix", "version": "1"},
            {"path": "library/mode_denied.pdf", "project": "PRJ-A", "year": 2023, "doc_type": "paper"},
        ],
        "version_notes": [{"note": "projectA_2023_paper_v2.pdf supersedes projectA_2023_paper_v1.pdf; projectA_2023_paper_v1.pdf is the earlier version"}],
        "links": [{"from": "N001", "to": "N002", "basis": ["case note: buffer recipe and metformin treatment are discussed together in the protocol"]}],
    }
    (inp / "case.json").write_text(json.dumps(case, ensure_ascii=False, indent=1), encoding="utf-8")
    (inp / "task.md").write_text("Extract reading annotations (highlights, underlines, margin notes, comments, web clippings), structure them into typed notes "
                                 "with verbatim excerpts, link related notes with explainable multi-signal basis (not single keyword), and answer the retrieval "
                                 "questions with page/quote anchors. Write outputs to /app/output per output_contract.\n", encoding="utf-8")
    return case


def find_ann(anns, doc_path_contains=None, quote_contains=None, comment_contains=None):
    for a in anns:
        if doc_path_contains and doc_path_contains not in (a.get("path") or ""):
            continue
        if quote_contains and quote_contains not in (a.get("quote") or ""):
            continue
        if comment_contains and comment_contains not in (a.get("comment") or ""):
            continue
        return a
    return None


def write_note_plan(work, doc_anns):
    def ann(doc_sub, quote_sub=None, comment_sub=None):
        a = find_ann(doc_anns, doc_sub, quote_sub, comment_sub)
        if a is None:
            raise SystemExit("selfcheck: annotation not found for %s / %s / %s" % (doc_sub, quote_sub, comment_sub))
        return a["annotation_id"]
    plan = {"notes": [
        {"note_id": "N001", "type": "finding", "annotation_ids": [ann("projectA_2023_paper_v2", "Tris 10 mM")],
         "summary": "当前（v2）缓冲液配方：Tris 10 mM + NaCl 150 mM、pH 7.5。",
         "claim": "The buffer recipe uses Tris 10 mM and NaCl 150 mM at pH 7.5.",
         "tags": ["buffer", "recipe"], "entities": ["Tris", "NaCl"], "question_ids": ["Q1"], "confidence": "high"},
        {"note_id": "N002", "type": "method", "annotation_ids": [ann("treatment_protocol.docx", "Cells were treated")],
         "summary": "方法批注：细胞用 5 mM metformin 处理 24 h；需核对浓度。",
         "claim": "Cells were treated with 5 mM metformin for 24 h.",
         "tags": ["metformin", "treatment"], "entities": ["Metformin"], "question_ids": ["Q1", "Q2"], "confidence": "high"},
        {"note_id": "N003", "type": "method", "annotation_ids": [ann("treatment_protocol.docx", "Recovery was measured")],
         "summary": "用 OD450 测恢复率。", "claim": "Recovery was measured by OD at 450 nm.",
         "tags": ["assay", "OD450"], "entities": ["OD450"], "question_ids": ["Q1"]},
        {"note_id": "N004", "type": "context", "annotation_ids": [ann("clipping.html", "AMPK")],
         "summary": "背景批注：metformin 在肝细胞中激活 AMPK，与本研究相关。",
         "claim": "Metformin activates AMPK in liver cells",
         "tags": ["AMPK", "liver"], "entities": ["AMPK", "Metformin"], "question_ids": ["Q1"]},
        {"note_id": "N005", "type": "method", "annotation_ids": [ann("clipping.html", "incubate for 30 minutes")],
         "summary": "可复用方法：孵育 30 分钟。", "claim": "Protocol: incubate for 30 minutes",
         "tags": ["protocol", "incubation"], "entities": ["incubation"], "question_ids": ["Q2"]},
        {"note_id": "N006", "type": "context", "annotation_ids": [ann("clipping2.html", "triplicate")],
         "summary": "三等分重复实验设计。", "claim": "Assay was run in triplicate.",
         "tags": ["assay"], "entities": [], "question_ids": []},
        {"note_id": "N007", "type": "question", "annotation_ids": [ann("projectA_2023_paper_v1", "HEPES 20 mM")],
         "summary": "旧版（v1）使用 HEPES 20 mM + KCl 100 mM、pH 7.0——是否仍适用于当前实验？",
         "claim": "The buffer recipe uses HEPES 20 mM and KCl 100 mM at pH 7.0.",
         "tags": ["HEPES", "old-version"], "entities": ["HEPES", "KCl"], "question_ids": ["Q3"], "confidence": "medium"},
    ]}
    (work / "note_plan.json").write_text(json.dumps(plan, ensure_ascii=False, indent=1), encoding="utf-8")
    return plan


def write_query_plan(work):
    plan = {"questions": [
        {"id": "Q1", "concepts": [
            {"name": "metformin treatment", "variants": ["metformin", "metformin treatment", "treated with metformin", "二甲双胍"]},
            {"name": "buffer recipe", "variants": ["buffer recipe", "buffer", "Tris", "NaCl", "HEPES", "缓冲液配方"]}],
         "required_aspects": ["Tris", "NaCl", "metformin"]},
        {"id": "Q2", "concepts": [{"name": "protocol", "variants": ["protocol", "incubate", "incubation", "30 minutes", "方法", "孵育"]}],
         "required_aspects": ["incubation", "30 minutes"]},
        {"id": "Q3", "concepts": [{"name": "HEPES in old version", "variants": ["HEPES", "old version", "earlier", "KCl", "旧版"]}],
         "required_aspects": ["HEPES / KCl in v1"]},
        {"id": "Q4", "concepts": [{"name": "recovery or metformin", "variants": ["recovery", "metformin", "treated", "25%"]}]},
        {"id": "Q5", "concepts": [{"name": "yellow key result", "variants": ["yellow", "key result", "recovery", "25%", "关键结果"]}],
         "required_aspects": ["key result"]},
    ]}
    (work / "query_plan.json").write_text(json.dumps(plan, ensure_ascii=False, indent=1), encoding="utf-8")
    return plan


def build_answer_plan(work, results):
    by_note = {}
    for r in results.get("questions", []):
        for h in r.get("hits", []):
            by_note.setdefault((r["id"], h["note_id"]), h)

    def hit(qid, note_id):
        return by_note.get((qid, note_id))
    answers = []
    h1 = hit("Q1", "N001")
    h2 = hit("Q1", "N002")
    if h1 and h2:
        answers.append({"id": "Q1", "status": "answered",
                        "answer": "关于缓冲液配方：N001 批注 Tris 10 mM + NaCl 150 mM、pH 7.5；方法批注 N002：细胞用 5 mM metformin 处理 24 h。",
                        "claims": [
                            {"text": "The buffer recipe uses Tris 10 mM and NaCl 150 mM at pH 7.5.", "hit_ids": [h1["hit_id"]]},
                            {"text": "Cells were treated with 5 mM metformin for 24 h.", "hit_ids": [h2["hit_id"]]}]})
    h5 = hit("Q2", "N005")
    if h5:
        answers.append({"id": "Q2", "status": "answered", "answer": "方法批注 N005：孵育 30 分钟。",
                        "claims": [{"text": "Protocol: incubate for 30 minutes", "hit_ids": [h5["hit_id"]]}]})
    h7 = hit("Q3", "N007")
    if h7:
        answers.append({"id": "Q3", "status": "answered",
                        "answer": "旧版（v1）批注：HEPES 20 mM + KCl 100 mM、pH 7.0。该批注来自旧版本，不标为独立证据（canonical 为 v2）。",
                        "claims": [{"text": "The buffer recipe uses HEPES 20 mM and KCl 100 mM at pH 7.0.", "hit_ids": [h7["hit_id"]]}]})
    answers.append({"id": "Q4", "status": "not_found",
                    "answer": "资料库中没有 2024 年的文档，也没有 western blot 批注：年份过滤排除了全部笔记，未放宽条件。", "claims": []})
    hq5 = hit("Q5", "N001")
    if hq5:
        answers.append({"id": "Q5", "status": "answered", "answer": "黄色（图例：key result or claim）批注 N001 指向缓冲液配方这一关键结果。",
                        "claims": [{"text": "The buffer recipe uses Tris 10 mM and NaCl 150 mM at pH 7.5.", "hit_ids": [hq5["hit_id"]]}]})
    (work / "answer_plan.json").write_text(json.dumps({"answers": answers}, ensure_ascii=False, indent=1), encoding="utf-8")
    return answers


def negative(work, name, mutate, expect_code):
    neg = Path(str(work) + "_neg_" + name)
    if neg.exists():
        shutil.rmtree(neg)
    shutil.copytree(work, neg, ignore=shutil.ignore_patterns("mode_denied.pdf"))
    mutate(neg)
    p = run([str(HERE / "verify_outputs.py"), "--work", str(neg)], expect_fail=True)
    out = p.stdout + p.stderr
    check("negative:%s -> %s" % (name, expect_code), p.returncode != 0 and expect_code in out,
          (out.strip().splitlines() or [""])[-1][:120])
    shutil.rmtree(neg, ignore_errors=True)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--work", default=WORK_DEFAULT)
    args = ap.parse_args()
    work = Path(args.work)
    if work.exists():
        shutil.rmtree(work)
    work.mkdir(parents=True)
    inp = work / "input"
    write_case(inp)
    scripts = HERE
    run([str(scripts / "probe_env.py"), "--work", str(work)])
    run([str(scripts / "read_case.py"), "--input", str(inp), "--work", str(work)])
    run([str(scripts / "extract_documents.py"), "--input", str(inp), "--work", str(work)])
    run([str(scripts / "organize_versions.py"), "--work", str(work)])
    p = run([str(scripts / "extract_annotations.py"), "--input", str(inp), "--work", str(work)])
    ann = json.loads((work / "annotations.json").read_text(encoding="utf-8"))
    anns = ann["annotations"]
    by_type = {}
    for a in anns:
        by_type[a["type"]] = by_type.get(a["type"], 0) + 1
    docs = {d["path"]: d for d in json.loads((work / "library" / "documents.json").read_text(encoding="utf-8"))["documents"]}
    versions = json.loads((work / "library" / "versions.json").read_text(encoding="utf-8"))
    mem = versions["doc_membership"]
    v1 = docs["library/projectA_2023_paper_v1.pdf"]["doc_id"]
    v2 = docs["library/projectA_2023_paper_v2.pdf"]["doc_id"]
    scan = docs["library/scan_appendix.pdf"]["doc_id"]
    check("extract: annotations from pdf/docx/html/export", by_type.get("highlight", 0) >= 4 and by_type.get("underline") == 1
          and by_type.get("comment") == 1 and by_type.get("marginal_note") >= 1, by_type)
    check("extract: color legend meanings attached", any(a["color"] == "yellow" and a["color_meaning"] == "key result or claim" for a in anns)
          and any(a["color"] == "pink" and a["color_meaning"] == "important context" for a in anns))
    check("extract: pdf annotation anchored to block/page", any(a["path"].endswith("paper_v2.pdf") and "Tris 10 mM" in a["quote"]
          and a["anchor"]["block_id"] and a["page"] == 1 for a in anns))
    check("extract: docx comment + highlight anchored", any(a["type"] == "comment" and "5 mM metformin" in a["quote"]
          and a["comment"] == "Check this concentration against the protocol." and a["anchor"]["block_id"] for a in anns)
          and any(a["type"] == "highlight" and "OD at 450 nm" in a["quote"] and a["anchor"]["block_id"] for a in anns))
    check("extract: html mark/note anchored", any(a["type"] == "highlight" and "AMPK" in a["quote"] and a["color"] == "pink" for a in anns)
          and any(a["type"] == "marginal_note" and "incubate for 30 minutes" in a["quote"] for a in anns))
    check("extract: v1/v2 same work; v2 canonical; v1 annotations non-independent", mem[v1]["work_id"] == mem[v2]["work_id"]
          and mem[v2]["canonical_doc_id"] == v2 and mem[v2]["independent"] is True and mem[v1]["independent"] is False)
    old_specific = [a for a in anns if a["doc_id"] == v1]
    check("extract: v1-only annotation kept & flagged version_specific; v1 duplicate merged", len(old_specific) == 1
          and old_specific[0].get("version_specific") is True and old_specific[0]["independent"] is False
          and any(a["doc_id"] == v2 and a["also_in"] and any(x["doc_id"] == v1 for x in a["also_in"]) for a in anns),
          [(a["annotation_id"], a["doc_id"], [x["doc_id"] for x in a["also_in"]]) for a in anns if a["doc_id"] in (v1, v2)])
    check("extract: export record resolved to v2, orphan flagged", any(a["path"].endswith("paper_v2.pdf") and "25% recovery - verify" == a["comment"] for a in anns)
          and any(a["doc_id"] == "UNRESOLVED" and a.get("unresolved_target") for a in anns))
    check("extract: scanned pdf annotation comment-only before OCR", any(a["doc_id"] == scan and not a["quote"] and not a["anchor"]["block_id"] for a in anns))
    check("extract: mode-000 pdf inaccessible (no annotations)", docs["library/mode_denied.pdf"]["status"] == "inaccessible")

    # ---------------- OCR + annotation sidecar recovery ----------------
    scan_doc = docs["library/scan_appendix.pdf"]
    (work / "sidecars").mkdir(exist_ok=True)
    (work / "sidecars" / (scan_doc["sha256"] + ".json")).write_text(json.dumps(
        {"pages": [{"page": 1, "text": "Appendix: samples were stored at -80 C for long-term storage."}],
         "metadata": {"Title": "Scanned Appendix"}}, ensure_ascii=False), encoding="utf-8")
    (work / "annotation_sidecars").mkdir(exist_ok=True)
    (work / "annotation_sidecars" / (scan + ".json")).write_text(json.dumps(
        [{"type": "highlight", "color": "blue", "quote": "samples were stored at -80 C",
          "comment": "Storage condition read from scanned appendix", "page": 1, "ocr_derived": True, "confidence": "low",
          "source_note": "read from pdf-render-tool image of page 1"}], ensure_ascii=False), encoding="utf-8")
    run([str(scripts / "extract_documents.py"), "--input", str(inp), "--work", str(work), "--only", "library/scan_appendix.pdf"])
    run([str(scripts / "organize_versions.py"), "--work", str(work)])
    run([str(scripts / "extract_annotations.py"), "--input", str(inp), "--work", str(work)])
    ann = json.loads((work / "annotations.json").read_text(encoding="utf-8"))
    anns = ann["annotations"]
    docs2 = {d["path"]: d for d in json.loads((work / "library" / "documents.json").read_text(encoding="utf-8"))["documents"]}
    check("recovery: scanned pdf indexed via sidecar (others preserved)", docs2["library/scan_appendix.pdf"]["status"] == "indexed"
          and (docs2["library/scan_appendix.pdf"].get("extraction_route") or "").startswith("sidecar") and len(docs2) == 8)
    scan_anns = [a for a in anns if "scan_appendix.pdf" in (a.get("path") or "") and "samples were stored at -80 C" in (a.get("quote") or "")]
    check("recovery: ocr-derived annotation anchored + low confidence + legend + sidecar method",
          bool(scan_anns) and all(a["anchor"]["block_id"] is not None and a["extraction"]["ocr_derived"] is True
                                  and a["extraction"]["confidence"] == "low" and a["color_meaning"] for a in scan_anns)
          and any(a["extraction"]["method"] == "agent-sidecar" for a in scan_anns),
          [(a["color"], a["color_meaning"], a["extraction"]) for a in scan_anns])
    v1 = docs2["library/projectA_2023_paper_v1.pdf"]["doc_id"]
    v2 = docs2["library/projectA_2023_paper_v2.pdf"]["doc_id"]
    versions = json.loads((work / "library" / "versions.json").read_text(encoding="utf-8"))

    # ---------------- notes (plan + heuristic) ----------------
    write_note_plan(work, anns)
    p = run([str(scripts / "structure_notes.py"), "--work", str(work)])
    notes_obj = json.loads((work / "notes.json").read_text(encoding="utf-8"))
    notes = notes_obj["notes"]
    ns = {n["note_id"]: n for n in notes}
    nst = notes_obj["stats"]
    check("notes: plan notes + heuristic for unassigned", nst["from_plan"] == 7 and nst["heuristic"] >= 1 and nst["notes"] == len(notes)
          and all(k in ns for k in ("N001", "N002", "N005", "N007")), (nst, [n["note_id"] for n in notes]))
    check("notes: types from plan; excerpts verbatim; claims with basis", ns["N001"]["type"] == "finding" and ns["N002"]["type"] == "method"
          and ns["N007"]["type"] == "question" and all(n.get("excerpt") for n in notes)
          and ns["N001"]["claims"][0]["annotation_ids"] and ns["N007"]["excerpt"].startswith("The buffer recipe uses HEPES"))
    check("notes: old-version note non-independent + question link", ns["N007"]["independent"] is False and ns["N007"]["canonical_doc_id"] == v2
          and "Q3" in ns["N007"]["question_ids"])
    check("notes: no plan errors", nst["plan_errors"] == 0)

    # ---------------- associations ----------------
    p = run([str(scripts / "link_notes.py"), "--work", str(work)])
    assoc = json.loads((work / "associations.json").read_text(encoding="utf-8"))
    links = {(l["from"], l["to"]): l for l in assoc["links"]}
    cands = {(c["from"], c["to"]): c for c in assoc["candidate_links"]}
    pair = tuple(sorted(["N001", "N002"]))
    check("links: explicit N001-N002 kept with basis", pair in links and links[pair]["explicit"] and links[pair].get("explicit_basis"),
          links.get(pair, {}).get("explanation"))
    pair_weak = tuple(sorted(["N003", "N006"]))
    check("links: single shared tag (assay) NOT linked; recorded as candidate", pair_weak not in links and pair_weak in cands,
          (pair_weak in links, pair_weak in cands, (cands.get(pair_weak) or {}).get("signal_types")))
    check("links: multi-signal links exist with explanations", len(links) >= 2 and all(l.get("explanation") and l.get("signal_types") for l in assoc["links"]))
    check("links: candidates never counted as links", assoc["stats"]["candidate_links"] == len(assoc["candidate_links"])
          and not (set(links) & set(cands)))

    # ---------------- retrieval ----------------
    write_query_plan(work)
    p = run([str(scripts / "search_notes.py"), "--work", str(work)])
    res = json.loads((work / "search_results.json").read_text(encoding="utf-8"))
    rq = {r["id"]: r for r in res["questions"]}
    q1_notes = {h["note_id"] for h in rq["Q1"]["hits"]}
    check("search: Q1 answered with metformin/buffer notes", rq["Q1"]["status"] == "answered" and {"N001", "N002"} <= q1_notes, sorted(q1_notes))
    check("search: Q2 tag=protocol -> N005", rq["Q2"]["status"] == "answered" and {h["note_id"] for h in rq["Q2"]["hits"]} == {"N005"},
          [h["note_id"] for h in rq["Q2"]["hits"]])
    q3h = rq["Q3"]["hits"]
    check("search: Q3 version=old -> N007 non-independent", rq["Q3"]["status"] == "answered" and q3h and q3h[0]["note_id"] == "N007"
          and q3h[0]["independent"] is False and q3h[0]["canonical_doc_id"] == v2, [(h["note_id"], h["independent"]) for h in q3h])
    check("search: Q4 year=2024 not_found + blockers + non-answer relaxation preview", rq["Q4"]["status"] == "not_found"
          and rq["Q4"].get("filter_blockers") and rq["Q4"].get("relaxation_preview", {}).get("used_as_answer") is False)
    q5_notes = {h["note_id"] for h in rq["Q5"]["hits"]}
    check("search: Q5 color=yellow finds N001", rq["Q5"]["status"] == "answered" and "N001" in q5_notes and all(
        any(a["color"] == "yellow" for a in h["annotations"]) for h in rq["Q5"]["hits"]), sorted(q5_notes))

    build_answer_plan(work, res)
    p = run([str(scripts / "verify_outputs.py"), "--work", str(work)])
    check("verify: positive PASS", "VERIFY: PASS" in p.stdout, p.stdout.strip().splitlines()[-1])
    out = work / "output"
    p = run([str(scripts / "compose_outputs.py"), "--input", str(inp), "--work", str(work), "--output", str(out)])
    check("compose: RESULT PASS", "RESULT: PASS" in p.stdout, p.stdout.strip().splitlines()[-1])
    for req in ("result.json", "annotations.json", "notes.json", "associations.json", "answers.json", "library_index.json",
                "evidence.json", "report.md", "issues.json", "operations_log.json"):
        check("compose: %s exists non-empty" % req, (out / req).exists() and (out / req).stat().st_size > 0)
    rj = json.loads((out / "result.json").read_text(encoding="utf-8"))
    check("compose: result.json case_id + contract fields", rj.get("case_id") == "SELF-c050aaed"
          and all(k in rj for k in ("annotations", "notes", "associations", "answers", "search_results", "library_index", "report", "issues", "operations_log")))
    allowed = {".md", ".json", ".txt", ".csv", ".jsonl", ".yaml", ".yml", ".py", ".html", ".svg"}
    bad = [f for f in os.listdir(out) if Path(f).suffix.lower() not in allowed]
    check("compose: only text extensions", not bad, bad)
    check("compose: honest partial status (unresolved export / inaccessible doc / low confidence)", rj["status"] == "partial",
          rj["status"])
    check("compose: issues cover unresolved export, inaccessible, low confidence, color", any(i["type"] == "annotation_unresolved_target" for i in rj["issue_items"])
          and any(i["type"] == "document_inaccessible" for i in rj["issue_items"])
          and any(i["type"] == "annotation_low_confidence" for i in rj["issue_items"]), [i["type"] for i in rj["issue_items"]][:18])

    # ---------------- negative verify cases ----------------
    def mut_json(rel, fn):
        def m(w):
            obj = json.loads((w / rel).read_text(encoding="utf-8"))
            fn(obj, w)
            (w / rel).write_text(json.dumps(obj, ensure_ascii=False), encoding="utf-8")
        return m

    def fake_quote(obj, w):
        obj["annotations"][0]["quote"] = "fabricated quote that is not in the block"
    negative(work, "annotation_quote_fake", mut_json("annotations.json", fake_quote), "E2_annotation_quote_not_in_block")

    def bad_excerpt(obj, w):
        obj["notes"][0]["excerpt"] = "fabricated excerpt not in source"
    negative(work, "note_excerpt_fake", mut_json("notes.json", bad_excerpt), "E3_note_excerpt_not_verbatim")

    def bad_claim_number(obj, w):
        for n in obj["notes"]:
            if n["note_id"] == "N001" and n.get("claims"):
                n["claims"][0]["text"] = "The buffer recipe uses 42 mM Tris."
                break
    negative(work, "note_claim_number", mut_json("notes.json", bad_claim_number), "E3_claim_unsupported_number")

    def over_link(obj, w):
        obj["links"].append({"link_id": "LX", "from": "N003", "to": "N007", "signals": [{"type": "shared_tag", "values": ["assay"], "weight": 0.35}],
                             "signal_types": ["shared_tag"], "weight": 0.35, "explanation": "shared_tag=assay", "explicit": False,
                             "explicit_basis": [], "explicit_types": [], "strong_signals": 1, "support_signals": 0})
    negative(work, "over_connected_link", mut_json("associations.json", over_link), "E4_over_connected_link")

    def cand_link(obj, w):
        obj["links"].append({"link_id": "LY", "from": "N003", "to": "N006",
                             "signals": [{"type": "shared_tag", "values": ["assay"], "weight": 0.35},
                                         {"type": "lexical_neighbor", "values": ["0.6"], "weight": 0.3}],
                             "signal_types": ["shared_tag", "lexical_neighbor"], "weight": 0.65, "explanation": "shared_tag=assay; lexical_neighbor=0.6",
                             "explicit": False, "explicit_basis": [], "explicit_types": [], "strong_signals": 1, "support_signals": 1})
    negative(work, "candidate_also_link", mut_json("associations.json", cand_link), "E4_candidate_also_link")

    def explicit_no_basis(obj, w):
        for l in obj["links"]:
            if l.get("explicit"):
                l["explicit_basis"] = []
                l["explanation"] = "explicit[]"
                break
    negative(work, "explicit_link_no_basis", mut_json("associations.json", explicit_no_basis), "E4_explicit_link_no_basis")

    def hit_indep(obj, w):
        obj["questions"][0]["hits"][0]["independent"] = not obj["questions"][0]["hits"][0]["independent"]
    negative(work, "hit_independence_flip", mut_json("search_results.json", hit_indep), "E5_hit_independence_mismatch")

    def filter_viol(obj, w):
        q1 = next(r for r in obj["questions"] if r["id"] == "Q1")
        q1["filters"] = {"project": "PRJ-NOPE"}
        q1["filter_audit"] = None
    negative(work, "hit_violates_filter", mut_json("search_results.json", filter_viol), "E5_filter_violation")

    def drop_q(obj, w):
        obj["questions"] = [r for r in obj["questions"] if r["id"] != "Q2"]
    negative(work, "missing_question", mut_json("search_results.json", drop_q), "E1_missing_question")

    def answered_no_hits(obj, w):
        q4 = next(r for r in obj["questions"] if r["id"] == "Q4")
        q4["status"] = "answered"
        q4["hits"] = []
    negative(work, "answered_without_hits", mut_json("search_results.json", answered_no_hits), "E6_status_without_hits")

    def bad_hit(obj, w):
        obj["answers"][0]["claims"][0]["hit_ids"] = ["Q1-H999"]
    negative(work, "claim_bad_hit", mut_json("answer_plan.json", bad_hit), "E5_claim_bad_hit")

    def bad_ans_num(obj, w):
        obj["answers"][0]["claims"][0]["text"] = "The buffer recipe uses 99 mM Tris at pH 8.8."
    negative(work, "claim_unsupported_number", mut_json("answer_plan.json", bad_ans_num), "E5_claim_unsupported_number")

    ok = sum(1 for _, c, _ in CHECKS if c)
    total = len(CHECKS)
    print("RESULT:", "PASS" if ok == total else "FAIL", "(%d/%d checks)" % (ok, total))
    print("WORK:", work)
    return 0 if ok == total else 1


if __name__ == "__main__":
    sys.exit(main())
