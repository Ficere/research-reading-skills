#!/usr/bin/env python3
"""Assemble final deliverables for the web-paper reading & translation skill.

Usage: compose_outputs.py --work /app/work --output /app/output
Writes: clean_article.md, translation.md, bilingual.md, terminology.json, article_structure.json,
        translations.jsonl, capture_meta.json, trace.jsonl, reading_report.md, issues.json,
        operations_log.json, validation.json, run_notes.json, result.json (+ contract-mapped names)
Gate must print RESULT: PASS.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from skilllib import append_op, read_json, read_jsonl, utcnow, write_json, write_jsonl  # noqa: E402
from validate_translation import (load_translations, norm_terminology, term_occurs, target_ok,
                                  validate)  # noqa: E402

SKILL_NAME = "web-paper-reading-translation"
SKILL_VERSION = "1.0.0"


def md_table(rows, header):
    def cell(x):
        return str(x if x is not None else "—").replace("|", "/").replace("\n", " ")
    out = ["| " + " | ".join(header) + " |", "|" + "|".join(["---"] * len(header)) + "|"]
    for r in rows:
        out.append("| " + " | ".join(cell(x) for x in r) + " |")
    return out


def sha_text(s):
    return hashlib.sha256((s or "").encode("utf-8")).hexdigest()


def heading_lvl(b):
    try:
        return max(2, min(6, int(b.get("level") or 2) + 1))
    except Exception:
        return 3


def translation_md(doc, trans):
    L = []
    add = L.append
    title = (doc.get("metadata") or {}).get("title") or doc.get("title") or "Translated article"
    add("# " + title + "（译文）")
    add("")
    t = doc.get("target_language") or "zh-CN"
    add("> 目标语言：%s。段落逐段对照原文翻译；公式/上下标/数字/引用保持原样；参考文献保留原文。" % t)
    add("")
    for b in doc.get("blocks") or []:
        rec = trans.get(b["block_id"]) or {}
        tr = (rec.get("translation") or "").strip()
        text = tr if (b.get("translatable") and tr) else b.get("text", "")
        k = b.get("kind")
        if k == "heading" or (k == "reference" and b.get("text") in ("References", "Bibliography", "参考文献")):
            add("## " + text)
            add("")
        elif k in ("figure_caption", "table_caption"):
            add("**" + text + "**")
            add("")
        elif k == "table":
            add("```text")
            add(text)
            add("```")
            add("")
        elif k == "equation":
            add(text)
            add("")
        elif k in ("list_item", "reference"):
            add("- " + text)
        elif k == "quote":
            add("> " + text)
            add("")
        elif k == "footnote":
            add("> [脚注] " + text)
            add("")
        else:
            add(text)
            add("")
    return "\n".join(L).strip() + "\n"


def bilingual_md(doc, trans):
    L = []
    add = L.append
    meta = doc.get("metadata") or {}
    add("# 原文–译文逐段对照 / Bilingual view")
    add("")
    add("- **Title**: " + str(meta.get("title") or doc.get("title") or ""))
    if meta.get("authors"):
        add("- **Authors**: " + "; ".join(meta["authors"]))
    if meta.get("journal"):
        add("- **Journal**: " + str(meta["journal"]))
    if meta.get("year"):
        add("- **Year**: " + str(meta["year"]))
    if meta.get("doi"):
        add("- **DOI**: " + str(meta["doi"]))
    add("- **目标语言**: %s" % (doc.get("target_language") or "zh-CN"))
    add("- **来源绑定**: 每段下方 `block_id` + `section` + DOM locator 指向 `article_structure.json`"
        " 中同一块的 `text_sha256` 与源码哈希，可逐段回到原始 HTML。")
    add("")
    for b in doc.get("blocks") or []:
        k = b.get("kind")
        loc = b.get("locator") or {}
        anchor = "[%s | %s | %s]" % (b["block_id"], b.get("section") or "", (loc.get("dom_path") or "")[:110])
        rec = trans.get(b["block_id"]) or {}
        tr = (rec.get("translation") or "").strip()
        if k == "heading":
            add("## " + b["text"])
            if tr:
                add("**译**: " + tr)
            add("")
            add("<sub>%s</sub>" % anchor)
            add("")
        elif k in ("figure_caption", "table_caption"):
            add("**原文**: " + b["text"])
            if tr:
                add("**译文**: " + tr)
            add("")
            add("<sub>%s</sub>" % anchor)
            add("")
        elif k == "table":
            add("**表格（保留原文）**:")
            add("")
            add("```text")
            add(b["text"])
            add("```")
            add("")
            add("<sub>%s</sub>" % anchor)
            add("")
        elif k == "equation":
            add("**公式（保留）**: " + b["text"])
            add("")
            add("<sub>%s</sub>" % anchor)
            add("")
        elif k == "reference":
            add("- " + b["text"])
        elif k == "list_item":
            add("- **原文**: " + b["text"])
            if tr:
                add("  - **译文**: " + tr)
            add("")
            add("<sub>%s</sub>" % anchor)
            add("")
        elif k == "quote":
            add("> **原文**: " + b["text"])
            if tr:
                add(">")
                add("> **译文**: " + tr)
            add("")
            add("<sub>%s</sub>" % anchor)
            add("")
        elif k == "footnote":
            add("> [footnote] **原文**: " + b["text"])
            if tr:
                add(">")
                add("> **译文**: " + tr)
            add("")
            add("<sub>%s</sub>" % anchor)
            add("")
        else:
            add("**原文**: " + b["text"])
            add("")
            if tr:
                add("**译文**: " + tr)
                add("")
            else:
                add("_（未提供译文）_")
                add("")
            add("<sub>%s</sub>" % anchor)
            add("")
    return "\n".join(L).strip() + "\n"


def build_terminology_out(doc, terms, trans, target_lang):
    entries = []
    for t in terms:
        occ_sources = [t["source"]]
        blocks = [b["block_id"] for b in doc.get("blocks") or [] if b.get("translatable")
                  and any(term_occurs(s, b.get("text") or "") for s in occ_sources)]
        ok_blocks = []
        bad_blocks = []
        for bid in blocks:
            tr = ((trans.get(bid) or {}).get("translation") or "")
            targets = ([t["target"]] if t["target"] else []) + list(t.get("targets") or [])
            if any(target_ok(tg or "", tr) for tg in targets):
                ok_blocks.append(bid)
            else:
                bad_blocks.append(bid)
        entries.append({
            "source": t["source"], "target": t["target"] or (t.get("targets") or [""])[0],
            "required": t["required"], "aliases": t.get("aliases") or [], "category": t.get("category"),
            "first_block": t.get("first_block") or (blocks[0] if blocks else None),
            "blocks": blocks, "occurrences": len(blocks),
            "consistent": (not bad_blocks) if blocks and (t["target"] or t.get("targets")) else None,
            "missing_in_blocks": bad_blocks, "forbidden": t.get("forbidden") or [],
        })
    return {"case_id": doc.get("case_id"), "target_language": target_lang, "entries": entries,
            "stats": {"entries": len(entries), "required": sum(1 for e in entries if e["required"]),
                      "with_target": sum(1 for e in entries if e["target"]),
                      "inconsistent": sum(1 for e in entries if e["consistent"] is False)}}


def build_trace(doc, capture, trans, validation, ops, now):
    events = []
    seq = 0

    def add(evt, **kw):
        nonlocal seq
        seq += 1
        rec = {"seq": seq, "event": evt, "ts": kw.pop("ts", now)}
        rec.update(kw)
        events.append(rec)
    for cap in capture.get("sources") or []:
        add("acquire", source_id=cap.get("source_id"), route=cap.get("route"), requested_url=cap.get("requested_url"),
            final_url=cap.get("final_url"), http_status=cap.get("http_status"), fetched_at=cap.get("fetched_at"),
            html_sha256=cap.get("html_sha256"), html_bytes=cap.get("html_bytes"), access_hints=cap.get("access_hints"),
            errors=cap.get("errors"), snapshot=cap.get("snapshot"))
    for s in doc.get("sources") or []:
        add("extract", source_id=s.get("source_id"), blocks=s.get("blocks"), page_state=s.get("page_state"),
            page_state_reason=s.get("page_state_reason"), html_sha256=s.get("html_sha256"),
            metadata=(s.get("metadata") or {}))
    for b in doc.get("blocks") or []:
        if b.get("translatable") and b["block_id"] in trans:
            tr = trans[b["block_id"]]
            add("translate_block", block_id=b["block_id"], source_sha256=b.get("text_sha256"),
                translation_sha256=sha_text(tr.get("translation") or ""), chars=len(tr.get("translation") or ""))
    add("validate", errors=len(validation.get("errors") or []), warnings=len(validation.get("warnings") or []),
        checks=validation.get("checks"))
    for o in ops:
        events.append({"seq": len(events) + 1, "event": "operation", "ts": o.get("ts"), "step": o.get("step"),
                       "action": o.get("action"), "target": o.get("target"), "status": o.get("status"),
                       "detail": (o.get("detail") or "")[:400]})
    add("compose", outputs=["clean_article.md", "translation.md", "bilingual.md", "terminology.json",
                            "article_structure.json", "translations.jsonl", "trace.jsonl", "reading_report.md",
                            "issues.json", "result.json"])
    return events


def build_issues(doc, capture, validation, terms, trans, manifest):
    issues = []
    n = 0

    def add(sev, typ, target, detail, action=""):
        nonlocal n
        n += 1
        issues.append({"id": "IS%03d" % n, "severity": sev, "type": typ, "target": target,
                       "detail": detail, "action": action})
    for cap in capture.get("sources") or []:
        if not cap.get("html_sha256"):
            add("high", "source_not_acquired", cap.get("source_id"),
                "; ".join(cap.get("errors") or ["no html captured"]),
                "provide a snapshot or use browser-automation/runtime tools; do not fabricate content")
        hints = cap.get("access_hints") or {}
        for kind, markers in hints.items():
            sev = "high" if kind in ("blocked", "login") else "medium"
            add(sev, "access_hint_" + kind, cap.get("source_id"), "markers: %s" % ", ".join(markers[:5]),
                "respect access boundary; report what is accessible; do not bypass paywall/login")
        for e in cap.get("errors") or []:
            if not cap.get("html_sha256"):
                continue
            add("medium", "capture_error", cap.get("source_id"), e[:300], "check network/browser route; retry or use snapshot")
    ps = doc.get("page_state")
    if ps and ps != "complete":
        sev = "high" if ps in ("paywall", "login_required", "blocked", "empty") else "medium"
        add(sev, "page_state_" + str(ps), ps, doc.get("page_state_reason") or "",
            "page state is not complete; only translate what was actually available and label limits"
            if ps != "empty" else "use browser automation / snapshot / runtime tools; do not fabricate the body")
    for w in doc.get("warnings") or []:
        add("medium", "extraction_warning", "extraction", str(w)[:300], "inspect source; consider browser render / runtime PDF tool")
    for c in doc.get("metadata_conflicts") or []:
        add("medium", "metadata_conflict", c.get("field"), json.dumps(c.get("values"), ensure_ascii=False)[:300],
            "keep both values in metadata_conflicts; prefer citation_* meta/JSON-LD as documented")
    for e in validation.get("errors") or []:
        add("high", "translation_" + str(e.get("code")), e.get("code"), str(e.get("message"))[:400],
            "fix translations/terminology and re-run validate_translation.py")
    for w in validation.get("warnings") or []:
        add("low", "translation_" + str(w.get("code")), w.get("code"), str(w.get("message"))[:300],
            "review; warnings do not block but should be explained in limitations")
    for t in terms:
        if t.get("required") and not (t.get("target") or t.get("targets")):
            add("high", "terminology_missing_target", t.get("source"), "required term has no target",
                "fill target in terminology.json")
    return issues


def build_report(doc, capture, trans, terms, validation, issues, trace_events, manifest, limitations, status, now):
    L = []
    add = L.append
    meta = doc.get("metadata") or {}
    add("# 网页文献阅读与翻译报告 / Web Paper Reading & Translation Report")
    add("")
    add("- **case_id**: `%s`" % doc.get("case_id"))
    add("- **status**: `%s`" % status)
    add("- **generated_at (UTC)**: %s" % now)
    add("- **目标语言**: `%s`" % (doc.get("target_language") or "zh-CN"))
    add("- **页面状态 (page_state)**: `%s`（%s）" % (doc.get("page_state"), doc.get("page_state_reason")))
    add("")
    add("## 1. 元数据")
    add("")
    rows = [
        ["标题", meta.get("title") or doc.get("title") or "—"],
        ["作者", "; ".join(meta.get("authors") or []) or "—"],
        ["期刊/来源", meta.get("journal") or "—"],
        ["年份", meta.get("year") or "—"],
        ["DOI", meta.get("doi") or "—"],
        ["URL", meta.get("url") or "—"],
        ["发表日期", meta.get("published_date") or "—"],
        ["许可", meta.get("license") or "—"],
    ]
    L.extend(md_table(rows, ["字段", "值"]))
    add("")
    if doc.get("metadata_conflicts"):
        add("**元数据冲突（保留双方）**: " + json.dumps(doc["metadata_conflicts"], ensure_ascii=False)[:600])
        add("")
    add("## 2. 获取与来源（快照 vs 实时）")
    add("")
    rows = []
    for cap in capture.get("sources") or []:
        rows.append([cap.get("source_id"), cap.get("route"), cap.get("requested_url") or "—",
                     cap.get("final_url") or "—", cap.get("http_status"), cap.get("fetched_at"),
                     (cap.get("html_sha256") or "")[:16], cap.get("html_bytes"),
                     json.dumps(cap.get("access_hints") or {}, ensure_ascii=False)[:120]])
    L.extend(md_table(rows, ["source", "route", "requested_url", "final_url", "HTTP", "fetched_at", "sha256(16)", "bytes", "access_hints"]))
    add("")
    add("- 快照（本地 HTML）按字节读取、未修改（sha256 见上）；实时页面走 Playwright/Chromium（若可用）否则 urllib；"
        "`snapshot_unchanged`、`route`、`http_status`、`fetched_at` 均写入 `capture_meta.json`。")
    for cap in capture.get("sources") or []:
        for e in cap.get("errors") or []:
            add("- **获取问题** `%s`: %s" % (cap.get("source_id"), e))
    add("")
    add("## 3. 正文抽取")
    add("")
    c = doc.get("counts") or {}
    add("- 块计数: `%s`" % json.dumps(c, ensure_ascii=False))
    add("- 仅提取正文：去掉导航/页脚/相关推荐/广告/脚本/表单；参考文献以 `kind=reference` 保留原文、**不翻译**；"
        "图/表标题、脚注、公式、列表保留；上下标→`~{...}~`/`^{...}^`，公式→`$...$`；每块有 `block_id`、`section`、`locator`、`text_sha256`。")
    add("")
    rows = []
    for b in doc.get("blocks") or []:
        rows.append([b["block_id"], b["kind"], "yes" if b.get("translatable") else "no", b.get("section"),
                     (b.get("text") or "")[:90], (b.get("locator") or {}).get("dom_path", "")[:70]])
    L.extend(md_table(rows, ["block_id", "kind", "translatable", "section", "text", "locator"]))
    add("")
    add("## 4. 术语表与一致性")
    add("")
    rows = []
    for t in terms:
        rows.append([t.get("source"), t.get("target") or "—", "yes" if t.get("required") else "no",
                     t.get("category"), ", ".join(t.get("aliases") or []), t.get("first_block") or "—"])
    L.extend(md_table(rows, ["source", "target", "required", "category", "aliases", "first_block"]))
    add("")
    add("- 必需术语若出现在原文块中，其译文目标词必须出现在该块译文；不一致/缺失由 `validate_translation.py` 报 `T5_*`。")
    add("")
    add("## 5. 逐段翻译与校验")
    add("")
    add("- 覆盖: %s/%s 可译块已译（共 %s 块）" % (validation.get("translated"), validation.get("translatable"), validation.get("blocks_total")))
    add("- 校验: **%s**（%d errors, %d warnings）" % (
        "PASS" if not validation.get("errors") else "FAIL", len(validation.get("errors") or []),
        len(validation.get("warnings") or [])))
    for ck in validation.get("checks") or []:
        add("- " + ck)
    add("")
    add("**逐段对照（block → 原文首句 → 译文首句）**")
    add("")
    rows = []
    for b in doc.get("blocks") or []:
        if not b.get("translatable"):
            continue
        tr = (trans.get(b["block_id"]) or {}).get("translation") or ""
        rows.append([b["block_id"], (b.get("section") or "")[:40], (b.get("text") or "")[:80], tr[:100]])
    L.extend(md_table(rows, ["block_id", "section", "source (head)", "translation (head)"]))
    add("")
    add("## 6. 问题与限制")
    add("")
    if issues:
        rows = [[i["id"], i["severity"], i["type"], i["target"], i["detail"][:200], i["action"][:120]] for i in issues]
        L.extend(md_table(rows, ["ID", "严重度", "类型", "对象", "详情", "处置"]))
    else:
        add("（无记录到的问题）")
    add("")
    for lim in limitations:
        add("- " + lim)
    add("")
    add("## 7. 操作轨迹（可复核）")
    add("")
    add("- `trace.jsonl` 事件数 %d；`capture_meta.json` 记录来源 URL/最终 URL/HTTP/抓取时间/哈希/访问提示；"
        "`article_structure.json` 给出每块 locator 与源 HTML 哈希；`bilingual.md` 逐段给出原文+译文+锚点。" % len(trace_events))
    add("")
    add("复现：`python3 scripts/acquire.py --work /app/work`（有快照则不联网）→ `extract_article.py --work /app/work` → "
        "写 `translations.jsonl` 与 `terminology.json` → `validate_translation.py --work /app/work` → "
        "`compose_outputs.py --work /app/work --output /app/output`。")
    add("")
    add("_本报告由 Skill 脚本根据实际抓取、抽取与翻译校验结果生成；未预置案例答案，未编造未读到的正文。_")
    add("")
    return "\n".join(L)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--work", default="/app/work")
    ap.add_argument("--output", default="/app/output")
    args = ap.parse_args()
    work = Path(args.work)
    outdir = Path(args.output)
    outdir.mkdir(parents=True, exist_ok=True)
    manifest = read_json(work / "input_manifest.json", {}) or {}
    doc = read_json(work / "document.json", {}) or {}
    capture = read_json(work / "capture_meta.json", {}) or {}
    notes = read_json(work / "case_notes.json", {}) or {}
    validation = validate(work, verbose=True)
    trans, raw_count, src_file, load_errors, duplicates = load_translations(work)
    terms_raw, term_warning, _ = norm_terminology(work)
    terms = build_terminology_out(doc, terms_raw, trans, doc.get("target_language") or "zh-CN")["entries"]
    case_id = str(manifest.get("case_id") or doc.get("case_id") or "unknown-case")
    now = utcnow()

    # copy clean md / template
    clean_md = (work / "clean_article.md").read_text(encoding="utf-8") if (work / "clean_article.md").exists() else ""
    trans_md = translation_md(doc, trans)
    bi_md = bilingual_md(doc, trans)
    terminology_out = build_terminology_out(doc, terms_raw, trans, doc.get("target_language") or "zh-CN")
    # article_structure (blocks enriched with translation)
    structure_blocks = []
    for b in doc.get("blocks") or []:
        rec = trans.get(b["block_id"]) or {}
        bb = dict(b)
        bb["translation"] = (rec.get("translation") or "") if b.get("translatable") else None
        bb["translation_sha256"] = sha_text(rec.get("translation") or "") if rec.get("translation") else None
        structure_blocks.append(bb)
    article_structure = {
        "case_id": case_id, "generated_at": now, "target_language": doc.get("target_language"),
        "title": doc.get("title"), "metadata": doc.get("metadata") or {},
        "metadata_conflicts": doc.get("metadata_conflicts") or [],
        "page_state": doc.get("page_state"), "page_state_reason": doc.get("page_state_reason"),
        "sources": doc.get("sources") or [], "counts": doc.get("counts") or {},
        "blocks": structure_blocks, "warnings": doc.get("warnings") or [],
    }
    trans_rows = []
    for b in doc.get("blocks") or []:
        if not b.get("translatable"):
            continue
        rec = trans.get(b["block_id"]) or {}
        trans_rows.append({
            "block_id": b["block_id"], "kind": b["kind"], "section": b.get("section"),
            "source_text": b["text"], "source_sha256": b.get("text_sha256"),
            "translation": rec.get("translation") or "", "translation_sha256": sha_text(rec.get("translation") or ""),
            "locator": b.get("locator"), "source_id": b.get("source_id"),
        })
    # issues
    issues = build_issues(doc, capture, validation, terms_raw, trans, manifest)
    # limitations
    ps = doc.get("page_state")
    limitations = []
    if ps and ps != "complete":
        limitations.append("page_state=%s (%s): only the actually accessible content was extracted and translated; "
                           "the rest is missing and not invented." % (ps, doc.get("page_state_reason")))
    if term_warning:
        limitations.append(term_warning)
    if not src_file:
        limitations.append("No translations file was found; translation coverage is 0.")
    for c in doc.get("metadata_conflicts") or []:
        limitations.append("metadata conflict kept both values: %s" % c.get("field"))
    if any("capture_error" == i["type"] or i["type"].startswith("capture") for i in issues):
        limitations.append("some capture errors occurred; see issues.json and capture_meta.json")
    limitations.append("Translation is produced by the agent (LLM) from the extracted source blocks; automatic checks verify "
                       "coverage, protected tokens (math/numbers/citations/URLs), terminology and length, not semantic nuance.")
    if not (work / "terminology.json").exists():
        limitations.append("terminology.json was not authored; validator used terminology_candidates.json.")
    limitations.append("Source anchors are DOM locators (dom_path/id/class + source HTML sha256) because HTML has no page numbers; "
                       "if a PDF/print version is provided separately, use pdf-text-tool and the same block protocol.")
    if not (manifest.get("output_contract") or {}):
        limitations.append("No output_contract in case.json; default output filenames were used.")

    # status
    status = "ok"
    if not (doc.get("blocks") or []):
        status = "failed"
    else:
        if (ps and ps != "complete") or validation.get("errors") or any(i["severity"] == "high" for i in issues) \
                or validation.get("warnings") or (doc.get("metadata_conflicts")):
            status = "partial"
        if validation.get("translated", 0) < validation.get("translatable", 0):
            status = "partial"
    summary = {
        "page_state": ps, "metadata_title": (doc.get("metadata") or {}).get("title") or doc.get("title"),
        "authors": (doc.get("metadata") or {}).get("authors") or [],
        "journal": (doc.get("metadata") or {}).get("journal"), "year": (doc.get("metadata") or {}).get("year"),
        "doi": (doc.get("metadata") or {}).get("doi"),
        "blocks": (doc.get("counts") or {}).get("blocks"), "translatable": validation.get("translatable"),
        "translated": validation.get("translated"),
        "headings": (doc.get("counts") or {}).get("headings"),
        "paragraphs": (doc.get("counts") or {}).get("paragraphs"),
        "figure_captions": (doc.get("counts") or {}).get("figure_captions"),
        "table_captions": (doc.get("counts") or {}).get("table_captions"),
        "references": (doc.get("counts") or {}).get("references"),
        "terminology_entries": len(terms_raw),
        "validation_errors": len(validation.get("errors") or []),
        "validation_warnings": len(validation.get("warnings") or []),
        "issues": len(issues),
    }
    ops = read_jsonl(work / "operations.jsonl")
    trace_events = build_trace(doc, capture, trans, validation, ops, now)
    report = build_report(doc, capture, trans, terms_raw, validation, issues, trace_events, manifest, limitations, status, now)
    run_notes = {
        "skill": SKILL_NAME, "skill_version": SKILL_VERSION, "case_id": case_id, "status": status,
        "generated_at": now, "python": sys.version.split()[0],
        "target_language": doc.get("target_language"), "page_state": ps,
        "sources": [{"source_id": s.get("source_id"), "route": (s.get("capture") or {}).get("route"),
                     "http_status": (s.get("capture") or {}).get("http_status"),
                     "html_sha256": s.get("html_sha256"), "page_state": s.get("page_state")}
                    for s in doc.get("sources") or []],
        "translation_file": src_file, "terminology_file": str(work / "terminology.json") if (work / "terminology.json").exists() else None,
        "validation": validation, "limitations": limitations, "trace_events": len(trace_events),
    }

    write_json(outdir / "article_structure.json", article_structure)
    (outdir / "clean_article.md").write_text(clean_md, encoding="utf-8")
    (outdir / "translation.md").write_text(trans_md, encoding="utf-8")
    (outdir / "bilingual.md").write_text(bi_md, encoding="utf-8")
    write_json(outdir / "terminology.json", terminology_out)
    write_jsonl(outdir / "translations.jsonl", trans_rows)
    write_json(outdir / "capture_meta.json", capture)
    write_jsonl(outdir / "trace.jsonl", trace_events)
    write_json(outdir / "validation.json", validation)
    write_json(outdir / "run_notes.json", run_notes)
    (outdir / "reading_report.md").write_text(report, encoding="utf-8")

    artifacts = {
        "clean_article": clean_md,
        "translation": trans_md,
        "bilingual": bi_md,
        "terminology": terminology_out,
        "article_structure": article_structure,
        "trace": trace_events,
        "report": report,
        "issues": {"case_id": case_id, "generated_at": now, "count": len(issues), "issues": issues},
        "capture": capture,
        "run_notes": run_notes,
    }
    write_json(outdir / "issues.json", artifacts["issues"])
    write_json(outdir / "operations_log.json", {"case_id": case_id, "generated_at": now, "count": len(ops), "operations": ops})

    # contract mapping
    contract = manifest.get("output_contract") or {}
    contract_outputs = {}
    for field, info in contract.items():
        kind = info.get("kind") or "report"
        fname = info.get("filename") or (kind + ".md")
        if kind == "result" or fname == "result.json":
            contract_outputs[field] = "result.json"
            continue
        content = artifacts.get(kind)
        if content is None:
            content = artifacts["report"]
        ext = fname.rsplit(".", 1)[-1].lower() if "." in fname else "md"
        if ext == "json":
            write_json(outdir / fname, content)
        elif ext == "jsonl":
            if isinstance(content, list):
                write_jsonl(outdir / fname, content)
            else:
                write_jsonl(outdir / fname, [content])
        else:
            text = content if isinstance(content, str) else json.dumps(content, ensure_ascii=False, indent=2)
            (outdir / fname).write_text(text if text.endswith("\n") else text + "\n", encoding="utf-8")
        contract_outputs[field] = fname

    result = {
        "case_id": case_id, "status": status, "generated_at": now,
        "summary": summary,
        "outputs": contract_outputs,
        "source_info": {
            "page_state": ps, "page_state_reason": doc.get("page_state_reason"),
            "sources": [{"source_id": s.get("source_id"),
                         "requested_url": (s.get("capture") or {}).get("requested_url"),
                         "final_url": (s.get("capture") or {}).get("final_url"),
                         "route": (s.get("capture") or {}).get("route"),
                         "http_status": (s.get("capture") or {}).get("http_status"),
                         "fetched_at": (s.get("capture") or {}).get("fetched_at"),
                         "html_sha256": s.get("html_sha256"),
                         "access_hints": (s.get("capture") or {}).get("access_hints")}
                        for s in doc.get("sources") or []],
        },
        "metadata_info": doc.get("metadata") or {},
        "metadata_conflicts": doc.get("metadata_conflicts") or [],
        "counts_info": doc.get("counts") or {},
        "translation_summary": {"target_language": doc.get("target_language"),
                                "translated": validation.get("translated"), "translatable": validation.get("translatable"),
                                "errors": len(validation.get("errors") or []), "warnings": len(validation.get("warnings") or [])},
        "terminology_summary": {"entries": len(terms_raw),
                                "required": sum(1 for t in terms_raw if t.get("required")),
                                "inconsistent": terminology_out["stats"]["inconsistent"]},
        "issue_items": issues, "limitations": limitations,
        "sources": {"input_dir": manifest.get("input_dir"), "case_json": manifest.get("case_json"),
                    "task_md": manifest.get("task_md")},
        "run": {"skill": SKILL_NAME, "skill_version": SKILL_VERSION, "work_dir": str(work),
                "generated_at": now, "python": sys.version.split()[0], "validation": validation.get("checks")},
    }
    for field, fname in contract_outputs.items():
        result[field] = fname
    write_json(outdir / "result.json", result)

    append_op(work, "compose", "assemble_outputs", str(outdir), "ok",
              "status=%s blocks=%d translated=%d/%d issues=%d contract=%d" % (
                  status, summary["blocks"] or 0, summary["translated"] or 0, summary["translatable"] or 0,
                  len(issues), len(contract_outputs)))

    # gate
    gate_errors = []
    for e in validation.get("errors") or []:
        gate_errors.append("translation: %s %s" % (e.get("code"), e.get("message")))
    for field, fname in contract_outputs.items():
        p = outdir / fname
        if not p.exists() or p.stat().st_size == 0:
            gate_errors.append("contract output missing/empty: %s -> %s" % (field, fname))
    for req in ("clean_article.md", "translation.md", "bilingual.md", "article_structure.json", "terminology.json",
                "trace.jsonl", "reading_report.md", "result.json"):
        p = outdir / req
        if not p.exists() or p.stat().st_size == 0:
            gate_errors.append("required deliverable missing/empty: %s" % req)
    if summary.get("translated", 0) < summary.get("translatable", 0):
        gate_errors.append("translation coverage incomplete: %s/%s" % (summary.get("translated"), summary.get("translatable")))
    rp = outdir / "result.json"
    if rp.exists():
        rj = read_json(rp, {}) or {}
        if not rj.get("case_id"):
            gate_errors.append("result.json missing case_id")
        for field in contract_outputs:
            if field not in rj:
                gate_errors.append("result.json missing contract field %s" % field)
    print("STATUS:", status)
    print("PAGE_STATE:", ps, "| translated:", summary["translated"], "/", summary["translatable"])
    print("CONTRACT:", contract_outputs or "(none)")
    print("FILES:", sorted(p.name for p in outdir.iterdir() if p.is_file()))
    for e in gate_errors:
        print("GATE_ERROR:", e)
    print("RESULT: PASS" if not gate_errors else "RESULT: FAIL")
    return 0 if not gate_errors else 1


if __name__ == "__main__":
    sys.exit(main())
