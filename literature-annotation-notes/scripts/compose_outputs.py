#!/usr/bin/env python3
"""Assemble final deliverables for the literature-annotation-notes skill.

Usage: compose_outputs.py --input /input --work /app/work --output /app/output
Writes: annotations.json, notes.json, note_annotation_map.json, associations.json, answers.json,
        evidence.json, library_index.json, report.md, issues.json, operations_log.json, run_notes.json,
        result.json (+ contract-mapped filenames). Gate must print RESULT: PASS.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from skilllib import append_op, read_json, read_jsonl, utcnow, write_json  # noqa: E402
from verify_outputs import load_answer_plan, verify  # noqa: E402

SKILL_NAME = "literature-annotation-notes"
SKILL_VERSION = "1.0.0"


def md_table(rows, header):
    def cell(x):
        return str(x if x is not None else "—").replace("|", "/").replace("\n", " ")
    out = ["| " + " | ".join(header) + " |", "|" + "|".join(["---"] * len(header)) + "|"]
    for r in rows:
        out.append("| " + " | ".join(cell(x) for x in r) + " |")
    return out


def short_sha(s):
    return (s or "")[:12]


def build_answers(results, plan, plan_present):
    out = []
    for r in results:
        rid = r["id"]
        pa = plan.get(rid) or {}
        hits = r.get("hits") or []
        status = r.get("status")
        if hits and pa.get("status") in ("answered", "partial"):
            status = pa["status"]
        elif not hits and pa.get("status") in ("not_found", "needs_review"):
            status = pa["status"]
        answer_text = pa.get("answer") or pa.get("summary") or pa.get("answer_text") or ""
        claims = pa.get("claims")
        if isinstance(claims, str):
            claims = [{"text": claims}]
        if not isinstance(claims, list):
            claims = []
        norm_claims = []
        for c in claims:
            if isinstance(c, str):
                c = {"text": c, "hit_ids": []}
            if not isinstance(c, dict):
                continue
            ids = c.get("hit_ids") or c.get("note_ids") or c.get("citations") or c.get("evidence_hit_ids") or []
            if isinstance(ids, str):
                ids = [ids]
            norm_claims.append({"text": str(c.get("text") or c.get("claim") or "").strip(),
                                "hit_ids": [str(x) for x in ids], "auto": False})
        auto = False
        if not answer_text and not norm_claims:
            auto = True
            if hits:
                answer_text = ("No synthesis was supplied; the claims below are verbatim note excerpts ranked by relevance "
                               "（未提供综合结论；下列为按相关性排序的批注/笔记证据摘录，可按引用与锚点复核).")
                for h in hits[:3]:
                    norm_claims.append({"text": (h.get("quote") or h.get("summary") or "")[:300], "hit_ids": [h["hit_id"]],
                                        "auto": True, "excerpt_from_source": True})
            else:
                answer_text = ("No annotation/note satisfies the constraints (未找到满足约束的批注/笔记). "
                               "See filters/blockers/recall gaps below.")
        out.append({
            "id": rid, "question": r.get("question"), "status": status, "reason": r.get("reason"),
            "answer": answer_text, "claims": norm_claims, "auto_generated": auto,
            "filters": r.get("filters"), "filter_audit": r.get("filter_audit"),
            "filter_blockers": r.get("filter_blockers") or {},
            "coverage": r.get("coverage"), "independent_evidence": r.get("independent_evidence"),
            "recall": r.get("recall"), "hits": hits, "relaxation_preview": r.get("relaxation_preview"),
        })
    return out


def build_issues(ann_obj, notes_obj, assoc, docs, results, verification, manifest):
    issues = []
    n = 0

    def add(sev, typ, target, detail, action=""):
        nonlocal n
        n += 1
        issues.append({"id": "IS%03d" % n, "severity": sev, "type": typ, "target": target,
                       "detail": str(detail)[:500], "action": action})
    for d in docs:
        st = d.get("status")
        if st == "indexed":
            continue
        sev = "high" if st in ("inaccessible", "parse_failed", "needs_ocr", "unsupported") else "medium"
        action = {
            "inaccessible": "check permissions/encryption; do not fabricate its annotations",
            "needs_ocr": "OCR (runtime pdf-render-tool + ocr-tool) and save text to work/sidecars/<sha256>.json; re-run extract_documents.py --only <path>; write annotation_sidecars for handwritten marks",
            "parse_failed": "inspect errors; try runtime pdf-text-tool/office-renderer or sidecar text",
            "unsupported": "convert via runtime office-renderer or provide a text/HTML/PDF version; mark as unsupported otherwise",
        }.get(st, "inspect errors")
        add(sev, "document_" + str(st), d.get("path"), "; ".join(d.get("errors") or []) or ("status=" + str(st)), action)
    for a in ann_obj.get("annotations") or []:
        aid = a.get("annotation_id")
        an = a.get("anchor") or {}
        if a.get("doc_id") == "UNRESOLVED" or a.get("unresolved_target"):
            add("high", "annotation_unresolved_target", aid,
                "sidecar annotation could not be tied to a library document: %s" % (a.get("quote") or a.get("comment") or "")[:160],
                "add document/file/title to the export, or write an annotation_sidecar under a known doc_id")
        elif not an.get("block_id") and a.get("quote"):
            add("medium", "annotation_unanchored", aid, "quote present but no block anchor (page=%s)" % a.get("page"),
                "check quote text against the PDF/DOCX text or add a manual sidecar with the exact quote")
        if (a.get("extraction") or {}).get("ocr_derived") or a.get("extraction", {}).get("confidence") == "low":
            add("medium", "annotation_low_confidence", aid,
                "ocr_derived=%s confidence=%s method=%s" % ((a.get("extraction") or {}).get("ocr_derived"),
                                                            (a.get("extraction") or {}).get("confidence"),
                                                            (a.get("extraction") or {}).get("method")),
                "verify against the rendered page; keep ocr_derived flag; do not present as exact coordinates")
        if a.get("color") and not a.get("legend_explained"):
            add("low", "color_not_in_legend", aid, "color %r has no legend meaning (legend=%s)" % (a.get("color"), list((ann_obj.get("color_legend") or {}).keys())),
                "add the color to color_legend or keep color_meaning empty; do not invent a meaning")
    stats = notes_obj.get("stats") or {}
    for e in notes_obj.get("plan_errors") or []:
        add("medium", "note_plan_" + str(e.get("type")), e.get("note"),
            json.dumps(e, ensure_ascii=False)[:300], "fix note_plan.json and re-run structure_notes.py")
    if stats.get("annotations_without_note"):
        add("medium", "annotations_without_note", "notes", "%d annotation(s) have no note" % stats["annotations_without_note"],
            "add them to note_plan.json or let heuristic notes be generated")
    if stats.get("heuristic") and stats.get("from_plan", 0) == 0:
        add("low", "notes_all_heuristic", "notes", "no note_plan.json: all notes are heuristic single-annotation notes",
            "write note_plan.json to structure notes (types/summaries/tags/entities/claims)")
    ast = assoc.get("stats") or {}
    if ast.get("candidate_links"):
        add("low", "association_candidates_only", "associations",
            "%d candidate pair(s) had only one/weak signal and were NOT linked" % ast["candidate_links"],
            "review candidate_links; add explicit basis in note_plan.json if a link is justified")
    for u in assoc.get("unresolved_explicit_links") or []:
        add("medium", "explicit_link_unresolved", str(u.get("from")), "explicit link target not found: %s" % json.dumps(u, ensure_ascii=False)[:240],
            "use existing note/annotation ids in links")
    for w in ann_obj.get("warnings") or []:
        add("medium", "annotation_warning", "extraction", w, "review")
    for r in results:
        st = r.get("status")
        if st in ("partial", "needs_review", "not_found"):
            detail = "status=%s reason=%s" % (st, r.get("reason"))
            if r.get("filter_blockers"):
                detail += " blockers=%s" % json.dumps(r["filter_blockers"], ensure_ascii=False)
            if (r.get("coverage") or {}).get("missing_aspects"):
                detail += " missing_aspects=%s" % json.dumps(r["coverage"]["missing_aspects"], ensure_ascii=False)[:300]
            if (r.get("recall") or {}).get("documents_without_annotations"):
                detail += " docs_without_annotations=%s" % [d["path"] for d in r["recall"]["documents_without_annotations"]][:5]
            add("medium" if st != "not_found" else "low", "question_" + st, r["id"], detail,
                "inspect filters/query plan/notes extraction; never relax hard filters silently")
    for e in verification.get("errors") or []:
        add("high", "verification_error", e.get("code"), e.get("message"), "fix before delivery")
    return issues


def build_report(case_id, status, docs, versions, ann_obj, notes_obj, assoc, results, answers, issues, ops, manifest, verification, limitations, now):
    L = []
    add = L.append
    add("# 阅读批注整理与检索报告 / Literature Annotation Notes Report")
    add("")
    add("- **case_id**: `%s`" % case_id)
    add("- **status**: `%s`" % status)
    add("- **generated_at (UTC)**: %s" % now)
    add("- **输入目录**: `%s`；文件数: %d；问题数: %d" % (manifest.get("input_dir"), len(docs), len(results)))
    add("")
    add("## 1. 范围与方法")
    add("")
    add("- **盘点**：遍历输入全部文件；sha256/大小/权限/状态/元数据/块数/抽取路线；失败/需 OCR/不可读如实记录。")
    add("- **批注抽取**：PDF 内嵌批注（Highlight/Underline/Squiggly/StrikeOut/Text/FreeText/Ink）→ 页码/类型/颜色/Rect/被标注原文/评论/作者/时间；"
        "DOCX 高亮与批注（w:highlight、comments.xml + commentRangeStart/End）；HTML 剪藏（`<mark>`/highlight/comment/note 类、data-color/comment）；"
        "sidecar 导出（JSON/CSV 的 Zotero/Hypothesis 等形状）归一化；Agent/OCR 手工 sidecar（`work/annotation_sidecars/<doc_id>.json`）。")
    add("- **锚点**：批注 quote 映射到文档块（`block_id` + `char_start/char_end` + `section` + `page`）；无 quote 的便签/手写标注标 `unanchored`/低置信；OCR/手写标 `ocr_derived`。")
    add("- **版本/去重**：sha256 副本、别名、版本说明、标题/DOI 分组；旧版本/副本的同一批注合并到 canonical 的 `also_in`，不重复计数；仅旧版有的批注保留并标 `version_specific`/`independent=false`。")
    add("- **笔记结构化**：`note_plan.json` 或启发式 → 每条笔记含 type（question/method/finding/reusable/caveat/context）、summary、claims（引用 annotation_ids）、verbatim excerpt、tags/entities、anchor、来源批注；"
        "每条 claim 的数字必须能回到被引批注/源块。")
    add("- **知识关联**：共享标签/实体/同作品/同作者/同项目/共享批注/词汇相似 → 多信号组合才连边；**仅共享一个术语或仅同项目 → 只进 candidate_links，不连边**；显式链接需带 basis；记录信号、权重、解释。")
    add("- **检索**：概念扩展（同义/缩写/中英）+ 硬过滤（project/year/doc_type/file_type/tag/entity/note_type/annotation_type/color/version/permission/author/…）+ BM25/概念覆盖；返回笔记级命中与批注/页码/引文锚点；"
        "过滤不可满足如实 `not_found` + `filter_blockers`；`relaxation_preview` 仅诊断非答案；记录 recall 缺口。")
    add("")
    add("## 2. 资料库清单与版本")
    add("")
    dsum = {}
    for d in docs:
        dsum[d.get("status")] = dsum.get(d.get("status"), 0) + 1
    add("- 状态计数: `%s`" % json.dumps(dsum, ensure_ascii=False))
    add("- 批注计数: `%s`" % json.dumps(ann_obj.get("counts") or {}, ensure_ascii=False))
    add("- 图例 color_legend: `%s`" % json.dumps(ann_obj.get("color_legend") or {}, ensure_ascii=False))
    add("")
    rows = []
    for d in docs:
        m = d.get("metadata") or {}
        rows.append([d["doc_id"], d["path"], d.get("type"), d.get("status"), d.get("blocks"), d.get("text_chars"),
                     short_sha(d.get("sha256")), "%s / %s / v%s / %s" % (m.get("project", "—"), m.get("year", "—"),
                                                                         m.get("version", "—"), m.get("doc_type", "—"))])
    L.extend(md_table(rows, ["ID", "文件", "类型", "状态", "块", "字符", "sha256", "project/year/version/type"]))
    add("")
    for d in docs:
        if d.get("status") != "indexed":
            add("- **%s** `%s`: %s — %s" % (d["doc_id"], d["path"], d.get("status"), "; ".join(d.get("errors") or []) or "no detail"))
    add("")
    st = versions.get("stats") or {}
    add("作品数 %s；版本链作品 %s；sha256 重复组 %s；别名 %s；元数据冲突 %s。批注合并的版本重复 %s 条。" % (
        st.get("works"), st.get("versioned_works"), st.get("duplicates"), st.get("aliases"), st.get("conflicts"),
        (ann_obj.get("counts") or {}).get("merged_version_duplicates")))
    add("")
    rows = []
    for w in versions.get("works") or []:
        rows.append([w["work_id"], w["title"][:50], w["canonical_doc_id"],
                     ", ".join("%s(%s%s)" % (m["doc_id"], m["role"], "" if m["independent"] else "*") for m in w["members"]),
                     ", ".join(c["field"] for c in w.get("conflicts") or []) or "—"])
    L.extend(md_table(rows, ["作品", "标题", "canonical", "成员(role, * = 非独立)", "冲突字段"]))
    add("")
    add("## 3. 批注清单（带原文/位置/颜色含义）")
    add("")
    by_doc = {}
    for a in ann_obj.get("annotations") or []:
        by_doc.setdefault(a.get("doc_id"), []).append(a)
    rows = []
    for a in ann_obj.get("annotations") or []:
        an = a.get("anchor") or {}
        rows.append([a["annotation_id"], a.get("doc_id"), a.get("page") if a.get("page") is not None else "—",
                     a.get("type"), a.get("color") or "—", (a.get("color_meaning") or "")[:30],
                     (a.get("quote") or "")[:80], (a.get("comment") or "")[:60],
                     (an.get("block_id") or "—"), an.get("match"), "yes" if a.get("independent") else "no",
                     (a.get("extraction") or {}).get("method")])
    L.extend(md_table(rows, ["id", "doc", "page", "type", "color", "meaning", "quote", "comment", "block", "anchor", "indep", "method"]))
    add("")
    for a in ann_obj.get("annotations") or []:
        if a.get("also_in"):
            add("- **%s** also_in: %s" % (a["annotation_id"], ", ".join("%s(%s,%s)" % (x.get("annotation_id"), x.get("doc_id"), x.get("role")) for x in a["also_in"])))
        if a.get("unresolved_target"):
            add("- **%s** 无法归属文档（sidecar 导出目标未找到）: %s" % (a["annotation_id"], (a.get("quote") or a.get("comment") or "")[:120]))
    add("")
    add("## 4. 结构化笔记")
    add("")
    nst = notes_obj.get("stats") or {}
    add("- 笔记 %s 条（plan %s / heuristic %s）；类型 %s；覆盖批注 %s/%s；claim %s 条；有锚点 %s 条；plan_errors %s。" % (
        nst.get("notes"), nst.get("from_plan"), nst.get("heuristic"), json.dumps(nst.get("by_type") or {}, ensure_ascii=False),
        nst.get("annotations_covered"), nst.get("annotations"), nst.get("claims"), nst.get("with_anchor"), nst.get("plan_errors")))
    add("")
    rows = []
    for n in notes_obj.get("notes") or []:
        an = n.get("anchor") or {}
        rows.append([n["note_id"], n.get("type"), (n.get("summary") or "")[:90], ",".join(n.get("annotation_ids") or []),
                     (an.get("block_id") or "—"), "p.%s" % an.get("page") if an.get("page") is not None else "—",
                     ",".join(n.get("tags") or [])[:40], n.get("provenance", {}).get("generated_by")])
    L.extend(md_table(rows, ["note", "type", "summary", "annotations", "block", "page", "tags", "by"]))
    add("")
    for n in notes_obj.get("notes") or []:
        if n.get("claims"):
            add("- **%s** claims:" % n["note_id"])
            for c in n["claims"]:
                add("  - %s `[%s]`" % (c.get("text"), ", ".join(c.get("annotation_ids") or [])))
    add("")
    add("## 5. 知识关联（可解释、控制过连）")
    add("")
    ast = assoc.get("stats") or {}
    add("- 连边 %s（explicit %s / auto %s）；候选（单信号/弱信号，不连）%s；按信号类型: `%s`；未解析显式链接 %s。" % (
        ast.get("links"), ast.get("explicit_links"), ast.get("auto_links"), ast.get("candidate_links"),
        json.dumps(ast.get("by_signal_type") or {}, ensure_ascii=False), ast.get("unresolved_explicit_links")))
    add("")
    rows = []
    for l in assoc.get("links") or []:
        rows.append([l.get("link_id"), l.get("from"), l.get("to"), "%.2f" % l.get("weight", 0),
                     "yes" if l.get("explicit") else "no", ",".join(l.get("signal_types") or []), (l.get("explanation") or "")[:160]])
    L.extend(md_table(rows, ["link", "from", "to", "weight", "explicit", "signals", "explanation"]))
    add("")
    if assoc.get("candidate_links"):
        add("**候选（只记录，不连边；单信号/弱信号）**")
        add("")
        rows = [[c.get("candidate_id"), c.get("from"), c.get("to"), "%0.2f" % c.get("weight", 0), ",".join(c.get("signal_types") or []), c.get("explanation")] for c in assoc["candidate_links"]]
        L.extend(md_table(rows, ["candidate", "from", "to", "weight", "signals", "explanation"]))
        add("")
    idx = assoc.get("indexes") or {}
    for k in ("tags", "entities", "authors", "projects"):
        items = idx.get(k) or {}
        add("- **%s 索引** (%d): %s" % (k, len(items), "; ".join("%s→%s" % (kk, ",".join(v[:5])) for kk, v in list(items.items())[:15])))
    add("")
    add("## 6. 检索结果与答案")
    add("")
    if not results:
        add("（无问题结果）")
    for r in results:
        a = answers.get(r["id"]) or {}
        add("### %s — %s" % (r["id"], (r.get("question") or "(no text)").strip()))
        add("")
        add("- **状态**: `%s`（%s）" % (a.get("status"), a.get("reason") or ""))
        add("- **硬过滤**: `%s`" % (json.dumps(r.get("filters") or {}, ensure_ascii=False) if r.get("filters") else "(none)"))
        fa = r.get("filter_audit") or {}
        add("- **过滤审计**: 通过 %s / 共 %s；排除 %s；原因 %s" % (
            fa.get("passed"), fa.get("total_candidates"), fa.get("excluded_count"),
            json.dumps(fa.get("excluded_by_reason") or {}, ensure_ascii=False)))
        if r.get("filter_blockers"):
            add("- **过滤阻断**: `%s`" % json.dumps(r["filter_blockers"], ensure_ascii=False))
        add("")
        add("**答案**：" + str(a.get("answer") or ""))
        add("")
        if a.get("claims"):
            add("**可核验论断**：")
            for c in a["claims"]:
                add("- %s `[%s]`%s" % (c.get("text"), ", ".join(c.get("hit_ids") or []), " *(auto excerpt)*" if c.get("auto") else ""))
            add("")
        rec = r.get("recall") or {}
        add("- **召回/缺口**: passed_notes=%s; docs_without_annotations=%s; low_conf_hits=%s; ocr_hits=%s" % (
            rec.get("notes_passed_filters"), [d.get("path") for d in (rec.get("documents_without_annotations") or [])][:5],
            rec.get("low_confidence_hits"), rec.get("ocr_derived_hits")))
        hits = a.get("hits") or []
        if hits:
            rows = []
            for h in hits:
                rows.append(["%d" % h["rank"], h["hit_id"], h["note_id"], h.get("note_type"), h["path"],
                             "v%s" % (h.get("version") or "—"), "yes" if h.get("independent") else "no",
                             h.get("page") if h.get("page") is not None else "—", (",".join(h.get("sections") or []))[:40],
                             short_sha(h.get("sha256"))])
            L.extend(md_table(rows, ["#", "hit", "note", "type", "文件", "版本", "独立", "页", "章节", "sha256"]))
            add("")
            for h in hits:
                add("**%s** `%s` (note `%s`, annotations %s, score %.2f, 独立=%s, work `%s`)" % (
                    h["hit_id"], h["path"], h["note_id"], ",".join(h.get("annotation_ids") or []), h["score"],
                    h["independent"], h.get("work_id")))
                add("")
                add("- quote: " + (h.get("quote") or "").replace("\n", " "))
                if h.get("comment"):
                    add("- comment: " + h["comment"])
                add("- summary: " + (h.get("summary") or ""))
                add("- locator: page=%s sections=%s blocks=%s quote_span_anchor=%s" % (
                    h.get("page"), h.get("sections"), h.get("block_ids"),
                    [(a2.get("annotation_id"), a2.get("char_start"), a2.get("char_end")) for a2 in (h.get("annotations") or [])]))
                if h.get("also_in"):
                    add("- also_in: " + ", ".join("%s(%s)" % (x.get("annotation_id"), x.get("doc_id")) for x in h["also_in"]))
                add("")
        else:
            add("（无命中；按硬过滤与已抽取批注范围如实报告，未放宽过滤。）")
            add("")
        rp = r.get("relaxation_preview")
        if rp:
            add("**仅诊断：忽略过滤后的候选（不是答案，不可引用）**")
            add("")
            for c in rp.get("candidates") or []:
                add("- `%s` (%s): %s — 违反: %s" % (c.get("note_id"), c.get("doc_id"), (c.get("summary") or "")[:150],
                                                    json.dumps(c.get("violated_filters") or [], ensure_ascii=False)))
            add("")
    add("## 7. 问题、限制与恢复")
    add("")
    if issues:
        rows = [[i["id"], i["severity"], i["type"], i["target"], i["detail"][:220], i["action"][:140]] for i in issues]
        L.extend(md_table(rows, ["ID", "严重度", "类型", "对象", "详情", "处置"]))
    else:
        add("（无记录到的问题）")
    add("")
    for lim in limitations:
        add("- " + lim)
    add("")
    add("## 8. 操作记录（可复核）")
    add("")
    by_step = {}
    for o in ops:
        k = "%s/%s/%s" % (o.get("step"), o.get("action"), o.get("status"))
        by_step[k] = by_step.get(k, 0) + 1
    add("- 操作条数 %d；汇总 `%s`" % (len(ops), json.dumps(by_step, ensure_ascii=False)))
    add("")
    rows = [[o.get("ts"), o.get("step"), o.get("action"), o.get("target"), o.get("status"), (o.get("detail") or "")[:150]] for o in ops[-40:]]
    L.extend(md_table(rows, ["time", "step", "action", "target", "status", "detail"]))
    add("")
    add("## 9. 复核方法")
    add("")
    add("1. `python3 scripts/verify_outputs.py --work /app/work` — 复核批注锚点/引文逐字、笔记摘录与 claim 引用、关联多信号、过滤、独立性、claim 数字。")
    add("2. `annotations.json` 按 `annotation_id` 查文档、页码、颜色含义、quote、comment、anchor(block_id/section/char span/match)；用 `library_index.json` 的 path+sha256 打开原文核对。")
    add("3. `notes.json` 查每条笔记的 annotation_ids、excerpt、claims、tags、entities；`associations.json` 查每条连边的 signals/weight/explanation 与 candidate_links（未连）。")
    add("4. 扫描件/手写批注在 `issues.json` 标 `annotation_low_confidence`/`ocr_derived`；按处置补 OCR 文本或 `annotation_sidecars/<doc_id>.json` 后重跑 extract_annotations → structure_notes → link_notes → search_notes → compose。")
    add("")
    add("_本报告由 Skill 脚本根据实际输入、抽取与校验结果生成；未预置案例答案，未编造未读到的批注/正文。_")
    add("")
    return "\n".join(L)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--input", default="/input")
    ap.add_argument("--work", default="/app/work")
    ap.add_argument("--output", default="/app/output")
    args = ap.parse_args()
    work = Path(args.work)
    outdir = Path(args.output)
    outdir.mkdir(parents=True, exist_ok=True)
    manifest = read_json(work / "input_manifest.json", {}) or {}
    docs_obj = read_json(work / "library" / "documents.json", {}) or {}
    docs = docs_obj.get("documents") or []
    versions = read_json(work / "library" / "versions.json", {}) or {}
    ann_obj = read_json(work / "annotations.json", {}) or {}
    notes_obj = read_json(work / "notes.json", {}) or {}
    assoc = read_json(work / "associations.json", {}) or {}
    sr = read_json(work / "search_results.json", {}) or {}
    results = sr.get("questions") or []
    plan, plan_present = load_answer_plan(work)
    verification = verify(work, verbose=True)
    case_id = str(manifest.get("case_id") or "unknown-case")
    now = utcnow()
    answers = build_answers(results, plan, plan_present)
    answers_by_id = {a["id"]: a for a in answers}
    ops = read_jsonl(work / "operations.jsonl")
    recovery = read_json(work / "recovery_log.json", None)
    if recovery:
        for r in (recovery if isinstance(recovery, list) else [recovery]):
            if isinstance(r, dict):
                ops.append({"ts": r.get("ts") or now, "step": "recovery", "action": r.get("action") or "manual_recovery",
                            "target": r.get("target") or "", "status": r.get("status") or "ok",
                            "detail": r.get("detail") or json.dumps(r, ensure_ascii=False)[:300]})
    issues = build_issues(ann_obj, notes_obj, assoc, docs, results, verification, manifest)

    limitations = []
    dstat = docs_obj.get("summary") or {}
    if dstat.get("needs_ocr"):
        limitations.append("%d PDF(s) have no text layer; their annotations/anchors need OCR/sidecar (quotes may be empty/low confidence)." % dstat["needs_ocr"])
    if dstat.get("inaccessible"):
        limitations.append("%d file(s) are unreadable (permission/encryption); no annotations were invented for them." % dstat["inaccessible"])
    if dstat.get("unsupported"):
        limitations.append("%d file(s) have an unsupported format; convert with runtime tools or keep them listed as gaps." % dstat["unsupported"])
    ac = ann_obj.get("counts") or {}
    if ac.get("unanchored"):
        limitations.append("%d annotation(s) lack a block anchor (sticky notes / marginal notes / unanchored sidecar records); their page/comment is kept and flagged." % ac["unanchored"])
    if ac.get("low_confidence") or ac.get("ocr_derived"):
        limitations.append("%d low-confidence / %d OCR-derived annotation(s); verify against rendered pages; not presented as exact coordinates." % (
            ac.get("low_confidence", 0), ac.get("ocr_derived", 0)))
    if ac.get("unresolved_exports"):
        limitations.append("%d sidecar-export annotation(s) could not be tied to a library document; kept as unresolved." % ac["unresolved_exports"])
    if not (notes_obj.get("note_plan_used")):
        limitations.append("No note_plan.json was supplied: notes are heuristic single-annotation notes (lower structure quality).")
    if not (ann_obj.get("color_legend") or {}):
        limitations.append("No color legend was provided: color meanings are empty rather than invented.")
    limitations.append("Annotation extraction relies on embedded PDF annotations, DOCX highlights/comments and HTML markup; "
                       "handwritten/ink/scan marks need rendered-page reading and agent sidecars (marked ocr_derived/low confidence).")
    limitations.append("Associations are explainable multi-signal links (shared tag/entity, same work/author/project, lexical similarity); "
                       "single shared terms are candidates only. Semantic links not backed by these signals are left to note_plan/case explicit links.")

    # evidence
    ev = []
    for r in results:
        for h in r.get("hits") or []:
            ev.append(dict(**h, question_id=r["id"], question=r.get("question")))
    evidence_doc = {"case_id": case_id, "generated_at": now, "evidence": ev, "count": len(ev),
                    "independent_sources": sorted({h["work_id"] for h in ev if h.get("independent")})}

    lib_index = {
        "case_id": case_id, "generated_at": now, "input_dir": manifest.get("input_dir"),
        "summary": dstat,
        "documents": [{"doc_id": d["doc_id"], "path": d["path"], "name": d.get("name"), "ext": d.get("ext"), "type": d.get("type"),
                       "size": d.get("size"), "sha256": d.get("sha256"), "readable": d.get("readable"), "mode": d.get("mode"),
                       "status": d.get("status"), "blocks": d.get("blocks"), "pages": d.get("pages"), "text_chars": d.get("text_chars"),
                       "title": d.get("title"), "metadata": d.get("metadata"), "metadata_provenance": d.get("metadata_provenance"),
                       "extraction_route": d.get("extraction_route"), "errors": d.get("errors")} for d in docs],
        "works": versions.get("works") or [], "duplicates": versions.get("duplicates") or [],
        "aliases": versions.get("aliases") or [], "version_note_directives": versions.get("note_directives") or [],
        "unresolved_version_notes": versions.get("unresolved_notes") or [],
        "doc_membership": versions.get("doc_membership") or {},
        "color_legend": ann_obj.get("color_legend") or {},
        "permissions": [{"doc_id": d["doc_id"], "path": d["path"], "mode": d.get("mode"), "readable": d.get("readable"),
                         "permission": (d.get("metadata") or {}).get("permission")} for d in docs],
        "annotation_summary": {"counts": ann_obj.get("counts") or {}, "by_doc": ann_obj.get("documents") or [],
                               "export_files": ann_obj.get("export_files") or []},
        "stats": versions.get("stats") or {},
    }

    operations_doc = {"case_id": case_id, "generated_at": now, "count": len(ops), "operations": ops}
    run_notes = {"skill": SKILL_NAME, "skill_version": SKILL_VERSION, "case_id": case_id, "status": None,
                 "generated_at": now, "python": sys.version.split()[0],
                 "inputs": {"input_dir": manifest.get("input_dir"), "case_json": manifest.get("case_json"),
                            "task_md": manifest.get("task_md"), "documents": [d["path"] for d in docs]},
                 "note_plan_used": notes_obj.get("note_plan_used"), "answer_plan_present": plan_present,
                 "validation": verification, "limitations": limitations, "recovery_log_present": bool(recovery)}

    status = "ok"
    if not docs or dstat.get("indexed", 0) == 0:
        status = "failed"
    else:
        if (not (ann_obj.get("annotations") or []) or not (notes_obj.get("notes") or []) or
                any(a["status"] in ("partial", "needs_review") for a in answers) or
                any(d.get("status") != "indexed" for d in docs) or
                any(i["severity"] == "high" for i in issues) or
                any(i["type"] in ("metadata_conflict", "alias_unresolved") for i in issues) or
                verification.get("errors") or ac.get("low_confidence") or ac.get("unanchored") or
                (assoc.get("stats") or {}).get("unresolved_explicit_links")):
            status = "partial"
        if not results:
            status = "partial"
            limitations.append("No question results were produced (no questions found or search_notes not run).")

    summary = {
        "documents": len(docs), "indexed": dstat.get("indexed"), "needs_ocr": dstat.get("needs_ocr"),
        "inaccessible": dstat.get("inaccessible"), "unsupported": dstat.get("unsupported"),
        "works": (versions.get("stats") or {}).get("works"), "duplicates": (versions.get("stats") or {}).get("duplicates"),
        "aliases": (versions.get("stats") or {}).get("aliases"),
        "annotations": ac.get("annotations"), "annotations_by_type": ac.get("by_type"),
        "annotations_unanchored": ac.get("unanchored"), "annotations_low_confidence": ac.get("low_confidence"),
        "annotations_ocr_derived": ac.get("ocr_derived"), "annotations_merged_version_duplicates": ac.get("merged_version_duplicates"),
        "notes": (notes_obj.get("stats") or {}).get("notes"), "notes_by_type": (notes_obj.get("stats") or {}).get("by_type"),
        "notes_from_plan": (notes_obj.get("stats") or {}).get("from_plan"),
        "links": (assoc.get("stats") or {}).get("links"), "candidate_links": (assoc.get("stats") or {}).get("candidate_links"),
        "questions": len(answers),
        "answered": sum(1 for a in answers if a["status"] == "answered"),
        "partial_answers": sum(1 for a in answers if a["status"] == "partial"),
        "not_found": sum(1 for a in answers if a["status"] == "not_found"),
        "needs_review": sum(1 for a in answers if a["status"] == "needs_review"),
        "hits": len(ev), "issues": len(issues), "verification_errors": len(verification.get("errors") or []),
    }

    report = build_report(case_id, status, docs, versions, ann_obj, notes_obj, assoc, results, answers_by_id, issues, ops, manifest, verification, limitations, now)

    artifacts = {
        "annotations": {"case_id": case_id, "generated_at": now, "color_legend": ann_obj.get("color_legend") or {},
                        "counts": ac, "documents": ann_obj.get("documents") or [], "export_files": ann_obj.get("export_files") or [],
                        "annotations": ann_obj.get("annotations") or []},
        "notes": {"case_id": case_id, "generated_at": now, "note_plan_used": notes_obj.get("note_plan_used"),
                  "stats": notes_obj.get("stats") or {}, "plan_errors": notes_obj.get("plan_errors") or [],
                  "annotation_to_notes": notes_obj.get("annotation_to_notes") or {}, "notes": notes_obj.get("notes") or []},
        "associations": assoc,
        "answers": {"case_id": case_id, "generated_at": now, "status": status, "questions": answers},
        "evidence": evidence_doc,
        "library_index": lib_index,
        "operations": operations_doc,
        "issues": {"case_id": case_id, "generated_at": now, "count": len(issues), "issues": issues},
        "report": report,
        "run_notes": run_notes,
    }
    write_json(outdir / "annotations.json", artifacts["annotations"])
    write_json(outdir / "notes.json", artifacts["notes"])
    write_json(outdir / "note_annotation_map.json", notes_obj.get("annotation_to_notes") or {})
    write_json(outdir / "associations.json", artifacts["associations"])
    write_json(outdir / "answers.json", artifacts["answers"])
    write_json(outdir / "evidence.json", artifacts["evidence"])
    write_json(outdir / "library_index.json", artifacts["library_index"])
    write_json(outdir / "operations_log.json", artifacts["operations"])
    write_json(outdir / "issues.json", artifacts["issues"])
    write_json(outdir / "run_notes.json", artifacts["run_notes"])
    (outdir / "report.md").write_text(report, encoding="utf-8")

    contract = manifest.get("output_contract") or {}
    contract_outputs = {}
    for field, info in contract.items():
        kind = info.get("kind") or "report"
        fname = info.get("filename") or (kind + ".json")
        if kind == "result" or fname == "result.json":
            contract_outputs[field] = "result.json"
            continue
        content = artifacts.get(kind, artifacts.get("report"))
        ext = fname.rsplit(".", 1)[-1].lower() if "." in fname else "json"
        if ext == "json":
            write_json(outdir / fname, content)
        elif ext == "jsonl":
            rows = content if isinstance(content, list) else (content.get("annotations") if isinstance(content, dict) else [content])
            with (outdir / fname).open("w", encoding="utf-8") as fh:
                for r in rows or []:
                    fh.write(json.dumps(r, ensure_ascii=False) + "\n")
        else:
            text = content if isinstance(content, str) else json.dumps(content, ensure_ascii=False, indent=2)
            (outdir / fname).write_text(text if text.endswith("\n") else text + "\n", encoding="utf-8")
        contract_outputs[field] = fname

    result = {
        "case_id": case_id, "status": status, "generated_at": now, "summary": summary,
        "outputs": contract_outputs,
        "answer_status": {a["id"]: a["status"] for a in answers},
        "library_summary": {"documents": len(docs), "works": summary["works"], "duplicates": summary["duplicates"],
                            "aliases": summary["aliases"], "summary": dstat},
        "annotations_summary": {"counts": ac, "color_legend": ann_obj.get("color_legend") or {}},
        "notes_summary": {"stats": notes_obj.get("stats") or {}},
        "associations_summary": {"stats": assoc.get("stats") or {}},
        "evidence_summary": {"hits": len(ev), "independent_sources": evidence_doc["independent_sources"]},
        "issue_items": issues, "limitations": limitations,
        "sources": {"input_dir": manifest.get("input_dir"), "case_json": manifest.get("case_json"), "task_md": manifest.get("task_md"),
                    "documents": [{"doc_id": d["doc_id"], "path": d["path"], "sha256": d.get("sha256")} for d in docs]},
        "run": {"skill": SKILL_NAME, "skill_version": SKILL_VERSION, "work_dir": str(work), "generated_at": now,
                "python": sys.version.split()[0]},
    }
    for field, fname in contract_outputs.items():
        result[field] = fname
    write_json(outdir / "result.json", result)
    append_op(work, "compose", "assemble_outputs", str(outdir), "ok",
              "status=%s answers=%d hits=%d issues=%d contract=%d" % (status, len(answers), len(ev), len(issues), len(contract_outputs)))

    gate_errors = []
    for e in verification.get("errors") or []:
        gate_errors.append("verification: %s %s" % (e.get("code"), e.get("message")))
    for field, fname in contract_outputs.items():
        p = outdir / fname
        if not p.exists() or p.stat().st_size == 0:
            gate_errors.append("contract output missing/empty: %s -> %s" % (field, fname))
    for req in ("result.json", "answers.json", "annotations.json", "notes.json", "associations.json", "library_index.json",
                "evidence.json", "report.md", "issues.json"):
        p = outdir / req
        if not p.exists() or p.stat().st_size == 0:
            gate_errors.append("required deliverable missing/empty: %s" % req)
    rp = outdir / "result.json"
    if rp.exists():
        rj = read_json(rp, {}) or {}
        if not rj.get("case_id"):
            gate_errors.append("result.json missing case_id")
        for field in contract_outputs:
            if field not in rj:
                gate_errors.append("result.json missing contract field %s" % field)
    print("STATUS:", status)
    print("ANNOTATIONS:", summary["annotations"], "| NOTES:", summary["notes"], "| LINKS:", summary["links"],
          "| CANDIDATES:", summary["candidate_links"])
    print("ANSWERS:", summary["answered"], "answered /", summary["partial_answers"], "partial /", summary["not_found"], "not_found /", summary["needs_review"], "needs_review")
    print("CONTRACT:", contract_outputs or "(none)")
    print("FILES:", sorted(p.name for p in outdir.iterdir() if p.is_file()))
    for e in gate_errors:
        print("GATE_ERROR:", e)
    print("RESULT: PASS" if not gate_errors else "RESULT: FAIL")
    return 0 if not gate_errors else 1


if __name__ == "__main__":
    sys.exit(main())
