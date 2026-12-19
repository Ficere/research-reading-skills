#!/usr/bin/env python3
"""End-to-end self-check for the web-paper reading & translation skill (synthetic inputs).

Covers: snapshot acquisition, clean body extraction (nav/related/refs removal, headings, captions,
tables, sub/sup, math, citations), metadata, terminology, mechanical translation deck + validation
(positive + 9 negative cases), composition/gate, abstract-only paywall page, live HTTP fetch via
stdlib server, and JATS XML extraction.

Usage: python3 scripts/selfcheck.py [--work /tmp/selfcheck-aac59bef]
"""
from __future__ import annotations

import argparse
import hashlib
import http.server
import json
import os
import re
import shutil
import socketserver
import subprocess
import sys
import threading
from pathlib import Path

HERE = Path(__file__).resolve().parent
WORK_DEFAULT = "/tmp/selfcheck-aac59bef"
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


ARTICLE_HTML = """<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<title>Metformin boosts recovery in a pilot trial | Journal of Tests</title>
<meta name="citation_title" content="Metformin boosts recovery in a pilot trial">
<meta name="citation_author" content="Alice Smith">
<meta name="citation_author" content="Bob Lee">
<meta name="citation_journal_title" content="Journal of Tests">
<meta name="citation_publication_date" content="2024/05/01">
<meta name="citation_doi" content="10.1234/jot.2024.001">
<link rel="canonical" href="https://example.org/articles/1234">
<script type="application/ld+json">{"@type":"ScholarlyArticle","headline":"Metformin boosts recovery in a pilot trial","author":[{"name":"Alice Smith"},{"name":"Bob Lee"}],"datePublished":"2024-05-01","doi":"10.1234/jot.2024.001","isPartOf":{"name":"Journal of Tests"}}</script>
<script>window.ads = 1;</script>
</head>
<body>
<header class="site-header"><nav class="main-nav"><a href="/">Home</a><a href="/about">About</a></nav></header>
<div class="ad-slot">Buy now</div>
<main>
<article class="article-body" itemtype="http://schema.org/ScholarlyArticle">
<h1>Metformin boosts recovery in a pilot trial</h1>
<section class="abstract"><h2>Abstract</h2><p>Metformin (MF) improved recovery by 25% after treatment for 24 h at 37 C<sup>1</sup>. We observed a significant increase in the recovery rate (p &lt; 0.05) [1].</p></section>
<section><h2>Introduction</h2><p>Prior work showed that H<sub>2</sub>O<sub>2</sub> stress reduces cell survival [2]. The concentration ranged from 5 mM to 10 mM and the half-life was 2.5 h.</p></section>
<section><h2>Methods</h2><p>Cells were treated with <math alttext="C_6H_{12}O_6"><mi>C</mi></math> at 37 C in 5% CO<sub>2</sub>. The rate constant <math><semantics><annotation encoding="application/x-tex">k = \\frac{1}{t}</annotation></semantics></math> was fitted for n = 3 replicates (Fig. 1).</p>
<figure><img src="fig1.png" alt="Recovery curve"><figcaption>Figure 1. Recovery rate over time after metformin (MF) treatment.</figcaption></figure>
<table><caption>Table 1. Baseline characteristics of participants.</caption><thead><tr><th>Group</th><th>n</th><th>Age</th></tr></thead><tbody><tr><td>Control</td><td>30</td><td>45.2</td></tr><tr><td>Treatment</td><td>30</td><td>46.1</td></tr></tbody></table>
</section>
<section><h2>Results</h2><p>Recovery was 25% higher in the metformin (MF) group than in controls [1,2]. No adverse events were reported.</p></section>
<section class="references"><h2>References</h2><ol><li>[1] Smith A. et al. Metformin study. J Test. 2020.</li><li>[2] Lee B. et al. Oxidative stress. J Test. 2019.</li></ol></section>
</article>
</main>
<footer class="site-footer">Copyright 2024</footer>
<div class="related-articles"><h3>Related articles</h3><p>Another article you may like.</p></div>
</body>
</html>
"""

PAYWALL_HTML = """<!DOCTYPE html><html lang="en"><head><meta charset="utf-8">
<title>Hidden full text article | Journal of Tests</title>
<meta name="citation_title" content="Hidden full text article">
<meta name="citation_author" content="Carol King">
<meta name="citation_journal_title" content="Journal of Tests">
<meta name="citation_publication_date" content="2023/01/01">
</head><body><article><h1>Hidden full text article</h1>
<section class="abstract"><h2>Abstract</h2><p>Only the abstract is accessible: the treatment reduced edema by 12% in mice.</p></section>
<div class="paywall">Subscribe to continue reading</div></article></body></html>"""

JATS_XML = """<?xml version="1.0" encoding="UTF-8"?>
<article xmlns="http://jats.nlm.nih.gov/ns/archiving/1.3/" article-type="research-article">
<front><article-meta><title-group><article-title>JATS Test Article</article-title></title-group>
<contrib-group><contrib contrib-type="author"><name><surname>Doe</surname><given-names>Jane</given-names></name></contrib></contrib-group>
<pub-date pub-type="epub"><year>2023</year></pub-date>
<article-id pub-id-type="doi">10.1234/jats.2023</article-id></article-meta></front>
<body><sec><title>Introduction</title><p>JATS body paragraph with <italic>italic</italic> text and H<sub>2</sub>O and a citation <xref ref-type="bibr">[1]</xref>.</p></sec>
<sec><title>Results</title><p>Effect was 12% (<inline-formula><tex-math>p &lt; 0.05</tex-math></inline-formula>).</p></sec></body>
<back><ref-list><ref><mixed-citation>[1] Doe J. 2020.</mixed-citation></ref></ref-list></back></article>"""


def write_case(inp, html, case_id="SELF-aac59bef", extra_sources=None):
    inp.mkdir(parents=True, exist_ok=True)
    (inp / "article.html").write_text(html, encoding="utf-8")
    case = {
        "case_id": case_id, "target_language": "zh-CN",
        "glossary": [{"source": "Metformin", "target": "二甲双胍", "required": True},
                     {"source": "MF", "target": "MF", "required": True, "aliases": ["metformin"]}],
        "sources": [{"id": "S1", "url": "https://example.org/articles/1234", "path": "article.html"}],
        "output_contract": {"clean_article": "clean_article.md", "translation": "translation.md",
                            "bilingual": "bilingual.md", "terminology": "terminology.json",
                            "blocks": "article_structure.json", "trace": "trace.jsonl",
                            "report": "reading_report.md"},
    }
    if extra_sources:
        case["sources"] = extra_sources
    (inp / "case.json").write_text(json.dumps(case, ensure_ascii=False, indent=1), encoding="utf-8")
    (inp / "task.md").write_text("Read the web article, extract the clean body, translate paragraph by paragraph into Chinese with "
                                 "consistent terminology, preserve formulas/subscripts/numbers/citations and source anchors. "
                                 "Write outputs to /app/output per output_contract.\n", encoding="utf-8")
    return case


def make_translations(work, doc, cand, target_lang="zh-CN"):
    terms = cand.get("entries") or []
    for e in terms:
        if e.get("target"):
            continue
        src = e["source"]
        if src.lower() == "metformin":
            e["target"] = "二甲双胍"
        elif src == "MF":
            e["target"] = "MF"
        elif e.get("required"):
            e["target"] = "术语" + src[:8]
    (work / "terminology.json").write_text(json.dumps({"case_id": doc.get("case_id"), "target_language": target_lang,
                                                       "entries": terms}, ensure_ascii=False, indent=1), encoding="utf-8")
    lines = []
    for b in doc.get("blocks") or []:
        if not b.get("translatable"):
            continue
        src = b["text"]
        tr = "中文示例译文，仅用于校验流程：" + src + "（译文完）"
        for t in terms:
            if not t.get("target"):
                continue
            if any((s.lower() in src.lower()) for s in [t["source"]] + list(t.get("aliases") or [])):
                if t["target"] not in tr:
                    tr += " " + t["target"]
        lines.append({"block_id": b["block_id"], "translation": tr, "source_sha256": b["text_sha256"]})
    (work / "translations.jsonl").write_text("\n".join(json.dumps(x, ensure_ascii=False) for x in lines) + "\n", encoding="utf-8")
    return lines


def negative(work, name, mutate, expect_code):
    neg = Path(str(work) + "_neg_" + name)
    if neg.exists():
        shutil.rmtree(neg)
    shutil.copytree(work, neg)
    mutate(neg)
    p = run([str(HERE / "validate_translation.py"), "--work", str(neg)], expect_fail=True)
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
    write_case(inp, ARTICLE_HTML)
    scripts = HERE
    run([str(scripts / "probe_env.py"), "--work", str(work)])
    run([str(scripts / "read_case.py"), "--input", str(inp), "--work", str(work)])
    run([str(scripts / "acquire.py"), "--work", str(work)])
    p = run([str(scripts / "extract_article.py"), "--work", str(work)])
    doc = json.loads((work / "document.json").read_text(encoding="utf-8"))
    blocks = doc["blocks"]
    texts = " ".join(b["text"] for b in blocks)
    by_kind = {}
    for b in blocks:
        by_kind.setdefault(b["kind"], []).append(b)
    cap = json.loads((work / "capture_meta.json").read_text(encoding="utf-8"))["sources"][0]
    check("acquire: snapshot unchanged + sha matches input file", cap["route"] == "snapshot-file" and cap["snapshot_unchanged"] is True
          and cap["html_sha256"] == hashlib.sha256((inp / "article.html").read_bytes()).hexdigest())
    check("extract: nav/footer/related/ads removed", all(x not in texts for x in ("Buy now", "Related articles", "Another article you may like", "Home", "About")) and "window.ads" not in texts)
    check("extract: headings + section path", by_kind.get("heading") and any("Introduction" in b["text"] and "Introduction" in (b["section"] or "") for b in by_kind["heading"]))
    check("extract: paragraphs with sub/sup/math markers", any("H~{2}~O~{2}~" in b["text"] for b in by_kind.get("paragraph", []))
          and any("$C_6H_{12}O_6$" in b["text"] for b in by_kind.get("paragraph", []))
          and any("$k = \\frac{1}{t}$" in b["text"] for b in by_kind.get("paragraph", []))
          and any("CO~{2}~" in b["text"] for b in by_kind.get("paragraph", [])))
    check("extract: figure + table captions kept", any("Figure 1" in b["text"] for b in by_kind.get("figure_caption", []))
          and any("Table 1" in b["text"] for b in by_kind.get("table_caption", [])))
    check("extract: table rows with newlines and non-translatable", by_kind.get("table") and "\n" in by_kind["table"][0]["text"]
          and by_kind["table"][0]["translatable"] is False and "Control | 30 | 45.2" in by_kind["table"][0]["text"])
    check("extract: references kept but not translatable", sum(1 for b in by_kind.get("reference", []) if not b["translatable"]) >= 3
          and not any(b["translatable"] for b in by_kind.get("reference", [])))
    check("extract: citations preserved", "[1]" in texts and "[2]" in texts and "[1,2]" in texts)
    check("extract: metadata title/authors/journal/year/doi", doc["metadata"]["title"] == "Metformin boosts recovery in a pilot trial"
          and doc["metadata"]["authors"] == ["Alice Smith", "Bob Lee"] and doc["metadata"]["journal"] == "Journal of Tests"
          and str(doc["metadata"]["year"]) == "2024" and doc["metadata"]["doi"] == "10.1234/jot.2024.001")
    check("extract: page_state complete", doc["page_state"] == "complete")
    check("extract: blocks have locator + text sha", all(b.get("locator", {}).get("dom_path") and b.get("text_sha256") for b in blocks))
    cand = json.loads((work / "terminology_candidates.json").read_text(encoding="utf-8"))
    check("terminology: glossary entries present", any(e["source"] == "Metformin" and e["target"] == "二甲双胍" for e in cand["entries"])
          and any(e["source"] == "MF" and e["target"] == "MF" for e in cand["entries"]))
    make_translations(work, doc, cand)
    p = run([str(scripts / "validate_translation.py"), "--work", str(work)])
    check("validate: positive PASS", "TRANSLATION: PASS" in p.stdout, p.stdout.strip().splitlines()[-1])
    out = work / "output"
    p = run([str(scripts / "compose_outputs.py"), "--work", str(work), "--output", str(out)])
    check("compose: RESULT PASS", "RESULT: PASS" in p.stdout, p.stdout.strip().splitlines()[-1])
    for req in ("result.json", "clean_article.md", "translation.md", "bilingual.md", "terminology.json",
                "article_structure.json", "trace.jsonl", "reading_report.md", "capture_meta.json", "issues.json"):
        check("compose: %s exists non-empty" % req, (out / req).exists() and (out / req).stat().st_size > 0)
    rj = json.loads((out / "result.json").read_text(encoding="utf-8"))
    check("compose: result.json case_id + contract fields", rj.get("case_id") == "SELF-aac59bef"
          and all(k in rj for k in ("clean_article", "translation", "bilingual", "terminology", "blocks", "trace", "report")))
    allowed = {".md", ".json", ".txt", ".csv", ".jsonl", ".yaml", ".yml", ".py", ".html", ".svg"}
    bad = [f for f in os.listdir(out) if Path(f).suffix.lower() not in allowed]
    check("compose: only text extensions", not bad, bad)
    check("compose: bilingual has block anchors", "[S1-p001" in (out / "bilingual.md").read_text(encoding="utf-8"))
    trace_events = [json.loads(l) for l in (out / "trace.jsonl").read_text(encoding="utf-8").splitlines() if l.strip()]
    check("trace: acquire+extract+translate_block+validate events", any(e["event"] == "acquire" for e in trace_events)
          and any(e["event"] == "extract" for e in trace_events)
          and sum(1 for e in trace_events if e["event"] == "translate_block") == len([b for b in blocks if b.get("translatable")])
          and any(e["event"] == "validate" for e in trace_events))

    # ---------------- negative validator cases ----------------
    def load_w():
        return json.loads((work / "translations.jsonl").read_text(encoding="utf-8").splitlines()[0]) if False else None

    def mut_missing(w):
        lines = [json.loads(l) for l in (w / "translations.jsonl").read_text(encoding="utf-8").splitlines() if l.strip()]
        (w / "translations.jsonl").write_text("\n".join(json.dumps(x, ensure_ascii=False) for x in lines[1:]) + "\n", encoding="utf-8")
    negative(work, "missing_translation", mut_missing, "T1_missing_translation")

    def pick_block(doc, needle):
        return next(b for b in doc["blocks"] if b.get("translatable") and needle in b["text"])

    def rewrite_translation(w, block_id, fn):
        lines = [json.loads(l) for l in (w / "translations.jsonl").read_text(encoding="utf-8").splitlines() if l.strip()]
        for x in lines:
            if x["block_id"] == block_id:
                x["translation"] = fn(x["translation"])
        (w / "translations.jsonl").write_text("\n".join(json.dumps(x, ensure_ascii=False) for x in lines) + "\n", encoding="utf-8")

    b_num = pick_block(doc, "25%")
    negative(work, "number_changed", lambda w: rewrite_translation(w, b_num["block_id"], lambda t: t.replace("25%", "26%", 1)), "T4_numbers_preserved")
    b_math = pick_block(doc, "$k = \\frac{1}{t}$")
    negative(work, "math_dropped", lambda w: rewrite_translation(w, b_math["block_id"], lambda t: t.replace("$k = \\frac{1}{t}$", "")), "T4_math_preserved")
    b_cite = pick_block(doc, "[1]")
    negative(work, "citation_dropped", lambda w: rewrite_translation(w, b_cite["block_id"], lambda t: t.replace("[1]", "", 1)), "T4_citations_preserved")
    b_term = pick_block(doc, "Metformin")
    negative(work, "term_inconsistent",
             lambda w: rewrite_translation(w, b_term["block_id"], lambda t: t.replace("二甲双胍", "二甲双瓜")), "T5_term_missing")

    def mut_untranslated(w):
        b = doc["blocks"][0]
        rewrite_translation(w, b["block_id"], lambda t: b["text"])
    negative(work, "untranslated_block", mut_untranslated, "T2_untranslated")

    def mut_unknown(w):
        with open(w / "translations.jsonl", "a", encoding="utf-8") as fh:
            fh.write(json.dumps({"block_id": "S1-p999", "translation": "未知块"}) + "\n")
    negative(work, "unknown_block", mut_unknown, "T1_unknown_block")

    def mut_sha(w):
        lines = [json.loads(l) for l in (w / "translations.jsonl").read_text(encoding="utf-8").splitlines() if l.strip()]
        lines[0]["source_sha256"] = "0" * 64
        (w / "translations.jsonl").write_text("\n".join(json.dumps(x, ensure_ascii=False) for x in lines) + "\n", encoding="utf-8")
    negative(work, "source_sha_mismatch", mut_sha, "T3_source_sha_mismatch")

    def mut_no_cjk(w):
        b = doc["blocks"][-4]
        while b["kind"] != "paragraph":
            b = doc["blocks"][doc["blocks"].index(b) - 1]
        rewrite_translation(w, b["block_id"], lambda t: b["text"])
    negative(work, "no_target_language", mut_no_cjk, "T2_no_target_language")

    # ---------------- abstract-only / paywall page ----------------
    pay_inp = work / "paywall_input"
    write_case(pay_inp, PAYWALL_HTML, case_id="SELF-paywall")
    pay_work = work / "paywall_work"
    run([str(scripts / "read_case.py"), "--input", str(pay_inp), "--work", str(pay_work)])
    run([str(scripts / "acquire.py"), "--work", str(pay_work)])
    run([str(scripts / "extract_article.py"), "--work", str(pay_work)])
    pdoc = json.loads((pay_work / "document.json").read_text(encoding="utf-8"))
    check("paywall: page_state abstract_only/paywall", pdoc["page_state"] in ("abstract_only", "paywall"), pdoc["page_state"])
    check("paywall: paywall text not extracted as body", all("Subscribe to continue" not in b["text"] for b in pdoc["blocks"]))
    pcand = json.loads((pay_work / "terminology_candidates.json").read_text(encoding="utf-8"))
    make_translations(pay_work, pdoc, pcand)
    run([str(scripts / "validate_translation.py"), "--work", str(pay_work)])
    p = run([str(scripts / "compose_outputs.py"), "--work", str(pay_work), "--output", str(pay_work / "output")])
    prj = json.loads((pay_work / "output" / "result.json").read_text(encoding="utf-8"))
    check("paywall: result partial + honest issues", prj["status"] == "partial" and any("page_state" in (i["type"] or "") for i in prj["issue_items"])
          and any(i["type"].startswith("access_hint") for i in prj["issue_items"]), (prj["status"], [i["type"] for i in prj["issue_items"]][:6]))
    check("paywall: RESULT PASS (available abstract delivered)", "RESULT: PASS" in p.stdout, p.stdout.strip().splitlines()[-1])

    # ---------------- live HTTP fetch (stdlib) ----------------
    class Handler(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            body = ARTICLE_HTML.encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *a):
            pass
    srv = socketserver.TCPServer(("127.0.0.1", 0), Handler)
    port = srv.server_address[1]
    th = threading.Thread(target=srv.serve_forever, daemon=True)
    th.start()
    live_inp = work / "live_input"
    live_inp.mkdir(parents=True, exist_ok=True)
    (live_inp / "task.md").write_text("Read and translate.\n", encoding="utf-8")
    (live_inp / "case.json").write_text(json.dumps({
        "case_id": "SELF-live", "target_language": "zh-CN", "snapshot_only": False,
        "sources": [{"id": "S1", "url": "http://127.0.0.1:%d/article" % port}],
        "output_contract": {"clean_article": "clean_article.md", "translation": "translation.md"}}, ensure_ascii=False), encoding="utf-8")
    live_work = work / "live_work"
    run([str(scripts / "probe_env.py"), "--work", str(live_work)])
    run([str(scripts / "read_case.py"), "--input", str(live_inp), "--work", str(live_work)])
    run([str(scripts / "acquire.py"), "--work", str(live_work)])
    lcap = json.loads((live_work / "capture_meta.json").read_text(encoding="utf-8"))["sources"][0]
    srv.shutdown()
    check("live: http fetch via urllib/playwright with sha", lcap.get("http_status") == 200 and lcap.get("html_sha256")
          and lcap.get("route", "").endswith(("-http", "chromium")), (lcap.get("route"), lcap.get("http_status")))
    run([str(scripts / "extract_article.py"), "--work", str(live_work)])
    ldoc = json.loads((live_work / "document.json").read_text(encoding="utf-8"))
    check("live: extraction complete from fetched page", ldoc["page_state"] == "complete" and ldoc["counts"]["paragraphs"] >= 4)

    # ---------------- JATS XML ----------------
    jats_inp = work / "jats_input"
    jats_inp.mkdir(parents=True, exist_ok=True)
    (jats_inp / "article.xml").write_text(JATS_XML, encoding="utf-8")
    (jats_inp / "task.md").write_text("Read and translate.\n", encoding="utf-8")
    (jats_inp / "case.json").write_text(json.dumps({
        "case_id": "SELF-jats", "target_language": "zh-CN",
        "sources": [{"id": "S1", "path": "article.xml"}],
        "output_contract": {"clean_article": "clean_article.md"}}, ensure_ascii=False), encoding="utf-8")
    jats_work = work / "jats_work"
    run([str(scripts / "read_case.py"), "--input", str(jats_inp), "--work", str(jats_work)])
    run([str(scripts / "acquire.py"), "--work", str(jats_work)])
    run([str(scripts / "extract_article.py"), "--work", str(jats_work)])
    jdoc = json.loads((jats_work / "document.json").read_text(encoding="utf-8"))
    jtexts = " ".join(b["text"] for b in jdoc["blocks"])
    check("jats: body paragraphs + sub/sup/math + refs", jdoc["counts"]["paragraphs"] >= 2 and "H~{2}~O" in jtexts
          and "$p < 0.05$" in jtexts and jdoc["counts"]["references"] >= 1 and "[1]" in jtexts, jdoc["counts"])
    check("jats: metadata title/authors/year/doi", jdoc["metadata"].get("title") == "JATS Test Article"
          and "Jane Doe" in (jdoc["metadata"].get("authors") or []) and str(jdoc["metadata"].get("year")) == "2023"
          and jdoc["metadata"].get("doi") == "10.1234/jats.2023", jdoc["metadata"])

    ok = sum(1 for _, c, _ in CHECKS if c)
    total = len(CHECKS)
    print("RESULT:", "PASS" if ok == total else "FAIL", "(%d/%d checks)" % (ok, total))
    print("WORK:", work)
    return 0 if ok == total else 1


if __name__ == "__main__":
    sys.exit(main())
