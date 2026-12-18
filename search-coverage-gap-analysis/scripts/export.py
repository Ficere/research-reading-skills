#!/usr/bin/env python3
"""Assemble the coverage / gap-analysis deliverables under /app/output.

  python3 export.py --work /app/work --outputs /app/output

Files: coverage_report.md, coverage.json, reference_set.json, hit_matrix.json,
misses.json, attribution.json, supplement_log.json, candidates.json, query_log.json,
evidence.json, status.json, result.json.  result.json includes case_id + every
output_contract field (relative paths) and states remote_search_performed=false.
"""
from __future__ import annotations

import argparse
import shutil
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import qslib as Q
import validate as V


def contract_map(inputs, report_name):
    contract = inputs.get("output_contract") or {}
    mapping = {}
    for key in contract:
        k = key.lower()
        if key == "case_id":
            mapping[key] = inputs.get("case_id")
        elif any(w in k for w in ("candidate", "retriev", "result", "search_result", "候选", "检索结果")):
            mapping[key] = "candidates.json"
        elif any(w in k for w in ("evidence", "record", "query", "trace", "证据", "记录")):
            mapping[key] = "evidence.json"
        elif any(w in k for w in ("status", "state", "state_note", "状态", "说明")):
            mapping[key] = "status.json"
        elif any(w in k for w in ("coverage", "report", "覆盖")):
            mapping[key] = report_name
        elif any(w in k for w in ("miss", "gap", "遗漏")):
            mapping[key] = "misses.json"
        elif any(w in k for w in ("supplement", "补检")):
            mapping[key] = "supplement_log.json"
        elif any(w in k for w in ("reference", "refset", "参考")):
            mapping[key] = "reference_set.json"
        else:
            mapping[key] = f"contract_extra/{key}.json"
    return mapping


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--work", default="/app/work")
    ap.add_argument("--outputs", default="/app/output")
    args = ap.parse_args()
    work, out = Path(args.work), Path(args.outputs)
    out.mkdir(parents=True, exist_ok=True)
    errs, warns, stats = V.validate_work(work)
    if errs:
        print("EXPORT FAILED (work validation):")
        for e in errs:
            print("  -", e)
        sys.exit(2)

    inputs = Q.read_json(work / "inputs.json")
    refset = Q.read_json(work / "reference_set.json")
    cov = Q.read_json(work / "coverage.json")
    hm = Q.read_json(work / "hit_matrix.json")
    att = Q.read_json(work / "attribution.json")
    sup = Q.read_json(work / "supplement_log.json")
    cands = Q.read_json(work / "candidates.json")
    report = Q.read_json(work / "ingest_report.json", {}) or {}
    ts = Q.now()

    # copy computed artifacts
    for f in ("coverage.json", "reference_set.json", "hit_matrix.json", "misses.json",
              "attribution.json", "supplement_log.json", "candidates.json"):
        src = work / f
        shutil.copy2(src, out / f)

    # query log with retrieval counts
    rec_by_q = {}
    for r in inputs.get("records", []):
        rec_by_q.setdefault(r.get("query_id", ""), []).append(r)
    qlog = []
    for q in inputs.get("queries", []):
        recs = rec_by_q.get(q["query_id"], [])
        qlog.append({
            "query_id": q["query_id"], "state_id": q.get("state_id"), "expression": q.get("expression"),
            "source": q.get("source"), "fields": q.get("fields"),
            "date_from": q.get("date_from"), "date_to": q.get("date_to"), "top_k": q.get("top_k"),
            "executed_at": q.get("executed_at"), "retrieved_records": len(recs),
            "retrieved_ref_ids": sorted({rid for r in recs for rid in _refs_for_record(r, hm)}),
            "origin_file": q.get("origin_file"), "origin_path": q.get("origin_path"),
        })
    Q.write_json(out / "query_log.json", {
        "case_id": inputs.get("case_id"), "generated_at": ts,
        "note": "Queries as supplied in the organizer's import states (no live remote queries were executed).",
        "count": len(qlog), "queries": qlog})

    # evidence.json
    file_hashes = []
    for p in Q.list_input_files(Path(inputs["input_dir"])) if Path(inputs["input_dir"]).exists() else []:
        file_hashes.append({"path": Q.rel(p, inputs["input_dir"]), "size": p.stat().st_size,
                            "sha256": Q.sha256_bytes(p.read_bytes())})
    evidence = {
        "case_id": inputs.get("case_id"), "generated_at": ts,
        "research_question": inputs.get("research_question", ""),
        "scope": inputs.get("scope", {}),
        "remote_search_performed": False,
        "note": "All numbers come from the organizer-local import states supplied in /input. No live Crossref/"
                "EuropePMC/publisher search, no global novelty or latest-publication claim.",
        "input_files": file_hashes,
        "reference_set": {
            "set_id": refset.get("set_id"), "sha256": refset.get("sha256"),
            "origin": refset.get("origin"), "counts": refset.get("counts"),
            "denominator_note": refset.get("denominator_note"),
            "duplicate_groups": refset.get("duplicate_groups"),
        },
        "matching_rules": cov.get("matching_rules"),
        "queries": qlog,
        "adjudications": _adjudications(work),
        "attribution_overrides": _overrides(work),
        "coverage_computation": {
            "formula": "coverage(state) = |{ref in eligible : exists record available at state with match(ref, record)}| / |eligible|",
            "states": [{"state_id": s["state_id"], "numerator": s["hits"], "denominator": s["eligible"],
                        "coverage": s["coverage"], "coverage_percent": s["coverage_percent"],
                        "records_available": s["records_available"], "records_added": s["records_added"],
                        "queries_new": s["queries_new"], "new_hits": [n["ref_id"] for n in s["new_hits"]]}
                       for s in cov["states"]],
            "first_hit_attribution": cov.get("first_hit_attribution"),
        },
        "supplement_computation": {
            "iterations": [{k: it[k] for k in ("from_state", "to_state", "new_queries", "added_records",
                                               "added_hits", "coverage_before", "coverage_after",
                                               "marginal_hit_rate", "zero_marginal_gain", "zero_new_records")}
                           for it in sup.get("iterations", [])],
            "stop_decision": sup.get("stop_decision"),
            "remote_search_performed": False,
        },
        "quality_workflow_from_input": inputs.get("quality_workflow", {}),
        "ingest_report": report.get("detected", {}),
        "limitations": [
            "Coverage is measured only against the frozen organizer-supplied known-relevant set and the "
            "organizer-local import states; it is not a global coverage or novelty claim.",
            "Matching uses identifiers, normalised/fuzzy titles with year/author compatibility and explicit "
            "manual adjudications; un-adjudicated metadata variants may remain unmatched.",
            "Proposed follow-up queries are plans; they were not executed and no coverage gain is claimed for them.",
        ],
    }
    Q.write_json(out / "evidence.json", evidence)

    # status.json
    missing_meta = []
    for r in inputs.get("records", []):
        if not r.get("identifiers") and not r.get("title"):
            missing_meta.append(r["record_id"])
    empty_queries = [q["query_id"] for q in qlog if q["retrieved_records"] == 0]
    conflicts = []
    for d in refset.get("duplicate_groups", []):
        if d.get("identifier_conflict"):
            conflicts.append({"type": "reference_identifier_conflict", "detail": d})
    for ref in refset.get("included", []) + refset.get("unavailable", []):
        if ref.get("identifier_conflict"):
            conflicts.append({"type": "reference_identifier_conflict", "ref_id": ref["ref_id"],
                              "detail": ref.get("conflict_detail", "")})
    adj_w = cov.get("warnings", [])
    residual = att.get("residual_misses", [])
    status = {
        "case_id": inputs.get("case_id"), "generated_at": ts,
        "status": "ok" if not adjacent_errors(work) else "partial",
        "research_question": inputs.get("research_question", ""),
        "scope": inputs.get("scope", {}),
        "completed": [
            "frozen known-relevant reference set (denominator independent of results)",
            "coverage per organizer-local import state with hit matrix",
            "first-hit attribution by source and query",
            "residual miss classification with concrete evidence and next actions",
            "supplementary iteration marginal gains and stop decision",
            "candidate list (deduplicated supplied records) and query/evidence log",
        ],
        "not_completed": [
            "no live remote searches were executed; proposed follow-up queries are not executed",
            "global coverage/novelty cannot be claimed from organizer-local import states",
        ],
        "residual_misses": len(residual),
        "residual_categories": {c: sum(1 for m in residual if m["category"] == c)
                                for c in sorted({m["category"] for m in residual})},
        "unavailable_records": [{"ref_id": r["ref_id"], "reason": r.get("unavailable_reason", "")}
                                for r in refset.get("unavailable", [])],
        "conflicts": conflicts,
        "missing_metadata_records": missing_meta,
        "empty_queries": empty_queries,
        "warnings": adj_w + refset.get("warnings", []),
        "limitations": evidence["limitations"],
        "honesty": "Failures/limits are separated: no fabricated records, no claimed hits without a matched "
                   "record, no coverage improvement without newly imported records.",
    }
    Q.write_json(out / "status.json", status)

    # coverage_report.md
    L = []
    L.append(f"# 检索覆盖率与遗漏分析报告 — {inputs.get('case_id')}")
    L.append("")
    L.append(f"- 生成时间：{ts}")
    L.append("- 范围声明：仅使用 `/input` 中组织方提供的本地检索导入状态与参考集；**未执行任何联网检索**，"
             "不声称全局覆盖率、全球新颖性或最新发表状态。")
    L.append("")
    L.append("## 1. 研究问题与范围")
    L.append("")
    L.append(str(inputs.get("research_question") or "(未在输入中给出)").strip())
    L.append("")
    scope = inputs.get("scope")
    if scope:
        L.append("范围/纳入条件（来自输入）：" + (Q.json.dumps(scope, ensure_ascii=False) if not isinstance(scope, str) else scope))
        L.append("")
    L.append("## 2. 冻结参考集（覆盖率分母）")
    L.append("")
    c = refset.get("counts", {})
    L.append(f"- 参考集 ID：`{refset.get('set_id')}`；sha256：`{refset.get('sha256')}`；版本：{refset.get('version')}")
    L.append(f"- 来源：{', '.join(refset.get('origin', {}).get('files', [])) or '(curated candidates)'}"
             f"（role={refset.get('origin', {}).get('role')}；derived_from_results={refset.get('origin', {}).get('from_results')}）")
    L.append(f"- 候选 {c.get('candidates')}，纳入合计 {c.get('included_total')}，**可计入分母 {c.get('eligible')}**，"
             f"不可用 {c.get('unavailable')}，排除 {c.get('excluded')}，去重合并 {c.get('duplicates_merged')}")
    L.append(f"- 分母规则：{refset.get('denominator_note')}")
    L.append("- 分母不由检索结果反推：参考集来自已知相关集/综述/指南/参考图，独立于检索记录（校验器强制）。")
    L.append("")
    unav = refset.get("unavailable", [])
    if unav:
        L.append("不可用记录（不计入分母、不算漏检）：")
        L.append("")
        L.append("| ref | 标题 | 年份 | 原因 |")
        L.append("|---|---|---|---|")
        for r in unav:
            L.append(f"| {r['ref_id']} | {r.get('title', '')[:80]} | {r.get('year', '')} | {r.get('unavailable_reason', '')[:80]} |")
        L.append("")
    dg = refset.get("duplicate_groups", [])
    if dg:
        L.append("去重记录：")
        for d in dg:
            L.append(f"- `{d['key']}`：保留 {d['kept']}，合并 {d['merged']}（标题相似度 {d['title_similarity']}，冲突={d['identifier_conflict']}）")
        L.append("")

    L.append("## 3. 方法")
    L.append("")
    L.append("- 命中判定规则（按顺序）：")
    for r in cov.get("matching_rules", []):
        L.append(f"  - {r}")
    L.append(f"- 人工裁决：{len(_adjudications(work))} 条（见 `evidence.json`）；归因覆盖：{len(_overrides(work))} 条。")
    L.append("- 覆盖率定义：`coverage(state) = 在该导入状态可用记录中至少有一条命中记录的合格参考数 / 合格参考总数`；"
             "导入状态按顺序累计，后续状态包含先前状态的记录。")
    L.append("- 漏检归因规则：检查该状态之前实际执行的查询式、检索字段、时间窗、来源与参考标识符；"
             "每条漏检给出具体证据与下一步动作；证据不足时标为 `not_retrieved_unknown` 并要求人工复核。")
    L.append("- 补检边际收益：仅当**新增导入记录**带来**新增命中**时覆盖才上升；补检查询按实际日志记录，"
             "未执行的后续查询只作为计划列出。")
    L.append("")
    L.append("## 4. 各导入状态覆盖率")
    L.append("")
    L.append("| 状态 | 顺序 | 可用记录（新增） | 新查询 | 命中 | 漏检 | 覆盖率 |")
    L.append("|---|---:|---|---|---:|---:|---:|")
    for s in cov["states"]:
        L.append(f"| {s['state_id']} | {s['order']} | {s['records_available']} (+{s['records_added']}) | "
                 f"{', '.join(s['queries_new']) or '—'} | {s['hits']} | {s['misses']} | "
                 f"{s['coverage_percent']:.1f}% ({s['hits']}/{s['eligible']}) |")
    L.append("")
    L.append(f"**最终覆盖率：{cov['final']['coverage_percent']:.1f}% ({cov['final']['hits']}/{cov['final']['eligible']})**；"
             f"最终状态 `{cov['final_state']}`；残遗漏检 {att.get('residual_count')} 条。")
    L.append("")
    attr = cov.get("first_hit_attribution", {})
    L.append("首次命中归因（唯一参考；多来源命中会分别计数）：")
    L.append("")
    if attr.get("by_source"):
        L.append("| 来源 | 首次命中参考数 |")
        L.append("|---|---:|")
        for k, v in sorted(attr["by_source"].items(), key=lambda kv: (-kv[1], kv[0])):
            L.append(f"| {k} | {v} |")
        L.append("")
    if attr.get("by_query"):
        L.append("| 查询 | 首次命中参考数 |")
        L.append("|---|---:|")
        for k, v in sorted(attr["by_query"].items(), key=lambda kv: (-kv[1], kv[0])):
            L.append(f"| {k} | {v} |")
        L.append("")
    if attr.get("unattributed_refs"):
        L.append(f"未归属来源/查询的命中：{', '.join(attr['unattributed_refs'])}")
        L.append("")

    L.append("## 5. 漏检分析与遗漏说明（最终状态残遗漏检 + 各状态暂态漏检）")
    L.append("")
    L.append("### 5.1 最终状态残遗漏检")
    L.append("")
    if residual:
        L.append("| ref | 标题 | 年份 | 类别 | 依据（查询/字段/时间窗/来源/术语/标识符） | 下一步 |")
        L.append("|---|---|---|---|---|---|")
        for m in residual:
            ev = m["evidence"]
            bits = []
            if ev.get("queries_checked"):
                bits.append("queries=" + ",".join(ev["queries_checked"]))
            if ev.get("fields"):
                bits.append("fields=" + ",".join(ev["fields"]))
            if ev.get("date_windows"):
                bits.append("dates=" + ";".join(f"{w['query_id']}:{w.get('from')}-{w.get('to')}" for w in ev["date_windows"]))
            if ev.get("sources"):
                bits.append("sources=" + ",".join(ev["sources"]))
            if ev.get("missing_terms"):
                bits.append("missing_terms=" + ",".join(ev["missing_terms"][:5]))
            if ev.get("ref_identifiers"):
                bits.append("ids=" + ",".join(f"{k}:{v}" for k, v in ev["ref_identifiers"].items()))
            if ev.get("invalid_identifiers"):
                bits.append("invalid_ids=" + str(ev["invalid_identifiers"]))
            L.append(f"| {m['ref_id']} | {m['title'][:70]} | {m.get('year', '')} | `{m['category']}` | "
                     f"{'; '.join(bits)[:260]} | {m['next_action'][:140]} |")
        L.append("")
        L.append("类别汇总：")
        for k, v in sorted(att.get("categories_summary", {}).get("final", {}).items()):
            L.append(f"- `{k}`（{Q.CATEGORY_LABELS.get(k, '')}）：{v}")
        L.append("")
        for m in residual:
            L.append(f"- **{m['ref_id']}**（`{m['category']}`，置信度 {m['confidence']}，override={m['override']}）：{m['why']}")
        L.append("")
    else:
        L.append("最终状态无残遗漏检（所有合格参考均已命中）。")
        L.append("")
    L.append("### 5.2 暂态漏检（后续补检已解决）")
    L.append("")
    rl = att.get("resolved_later", [])
    if rl:
        L.append("| ref | 首次漏检状态 | 类别 | 解决状态 | 证据 |")
        L.append("|---|---|---|---|---|")
        for x in rl:
            L.append(f"| {x['ref_id']} | {x['first_miss_state']} | `{x['category_at_miss']}` | {x['resolved_in_state']} | "
                     f"missing_terms={','.join(x['evidence'].get('missing_terms', [])[:5])} |")
        L.append("")
        L.append("这些漏检在后续导入状态被补检命中，说明其类别对应的补检方向有效；未解决的残遗漏检见 5.1。")
        L.append("")
    else:
        L.append("无暂态漏检记录。")
        L.append("")

    L.append("## 6. 补充检索与边际收益")
    L.append("")
    if sup.get("iterations"):
        L.append("| 迁移 | 新查询 | 新增记录 | 新增命中 | 边际命中率 | 覆盖率变化 |")
        L.append("|---|---|---:|---:|---:|---|")
        for it in sup["iterations"]:
            L.append(f"| {it['from_state']} → {it['to_state']} | {', '.join(it['new_queries']) or '—'} | "
                     f"{it['added_records']} | {it['added_hits']} | {it['marginal_hit_rate']:.3f} | "
                     f"{it['coverage_before_percent']:.1f}% → {it['coverage_after_percent']:.1f}% |")
        L.append("")
        for it in sup["iterations"]:
            if it["new_hits_detail"]:
                hs = "; ".join(f"{h['ref_id']}←{','.join(h['query_ids']) or '?'}/{','.join(h['sources']) or '?'}"
                               for h in it["new_hits_detail"])
                L.append(f"- {it['from_state']}→{it['to_state']} 新命中：{hs}（{it['note']}）")
        L.append("")
    else:
        L.append("输入只有一个导入状态，无补检迭代可评估。")
        L.append("")
    stop = sup.get("stop_decision", {})
    L.append(f"**停止补检判定**（`{stop.get('code')}`）：{stop.get('reason')}")
    L.append("")
    L.append("停止规则（预先列出）：")
    for x in sup.get("stop_criteria", []):
        L.append(f"- {x}")
    L.append("")
    pq = sup.get("proposed_next_queries", [])
    L.append(f"### 6.1 建议的后续查询（{len(pq)} 条；默认**未执行**，仅计划）")
    L.append("")
    if pq:
        L.append("| query_id | 目标漏检 | 针对类别 | 来源 | 字段 | 查询式 | 状态 |")
        L.append("|---|---|---|---|---|---|---|")
        for p in pq:
            fields = p.get("fields") if isinstance(p.get("fields"), str) else ",".join(p.get("fields") or [])
            L.append(f"| {p['query_id']} | {', '.join(p['targets_misses'])} | `{p.get('category_targeted')}` | "
                     f"{p.get('source', '')} | {fields} | `{str(p.get('expression', ''))[:80]}` | {p.get('status', '')} |")
        L.append("")
        for p in pq:
            L.append(f"- {p['query_id']}：{p.get('rationale', '')}")
        L.append("")
    else:
        L.append("无后续查询建议。")
        L.append("")

    L.append("## 7. 状态、冲突与限制")
    L.append("")
    L.append(f"- 运行状态：`{status['status']}`；残遗漏检 {status['residual_misses']} 条；不可用记录 {len(status['unavailable_records'])} 条。")
    L.append(f"- 冲突：{len(status['conflicts'])} 条；缺失元数据记录：{len(status['missing_metadata_records'])} 条；空结果查询：{', '.join(status['empty_queries']) or '无'}。")
    L.append("- 未完成/边界：未联网检索；建议查询未执行；覆盖率只对给定参考集与本地导入状态成立；不作为全球覆盖或最新发表声明。")
    for lim in status.get("limitations", []):
        L.append(f"- {lim}")
    L.append("")
    L.append("## 8. 交付物")
    L.append("")
    L.append("`coverage_report.md`（本文）、`coverage.json`、`reference_set.json`、`hit_matrix.json`、`misses.json`、"
             "`attribution.json`、`supplement_log.json`、`candidates.json`、`query_log.json`、`evidence.json`、"
             "`status.json`、`result.json`。")
    L.append("")
    Q.write_text(out / "coverage_report.md", "\n".join(L) + "\n")

    # result.json
    cmap = contract_map(inputs, "coverage_report.md")
    status_val = "ok"
    result = {
        "case_id": inputs.get("case_id"), "status": status_val, "generated_at": ts,
        "remote_search_performed": False,
        "research_question": inputs.get("research_question", ""),
        "summary": {
            "reference_eligible": cov["reference_set"]["eligible"],
            "reference_unavailable": cov["reference_set"]["unavailable"],
            "states": len(cov["states"]), "final_state": cov["final_state"],
            "final_hits": cov["final"]["hits"], "final_coverage": cov["final"]["coverage"],
            "final_coverage_percent": cov["final"]["coverage_percent"],
            "residual_misses": att["residual_count"],
            "residual_categories": att.get("categories_summary", {}).get("final", {}),
            "supplement_iterations": len(sup.get("iterations", [])),
            "proposed_next_queries": len(sup.get("proposed_next_queries", [])),
            "stop_code": sup.get("stop_decision", {}).get("code"),
            "candidates": cands.get("count"),
        },
        "output_contract_fields": cmap,
        **{k: v for k, v in cmap.items() if k != "case_id"},
        "deliverables": {
            "coverage_report": "coverage_report.md", "coverage": "coverage.json",
            "reference_set": "reference_set.json", "hit_matrix": "hit_matrix.json",
            "misses": "misses.json", "attribution": "attribution.json",
            "supplement_log": "supplement_log.json", "candidates": "candidates.json",
            "query_log": "query_log.json", "evidence": "evidence.json", "status": "status.json",
        },
        "sources": refset.get("origin", {}),
        "uncertainty": [{"ref_id": m["ref_id"], "category": m["category"], "why": m["why"],
                         "requires_review": m["requires_review"]}
                        for m in att.get("residual_misses", [])],
        "limitations": evidence["limitations"],
        "run": {"skill": "search-coverage-gap-analysis", "python": sys.version.split()[0],
                "work_dir": str(work), "outputs_dir": str(out), "template_used": "none"},
    }
    for key, val in cmap.items():
        if isinstance(val, str) and val.startswith("contract_extra/"):
            p = out / val
            p.parent.mkdir(parents=True, exist_ok=True)
            Q.write_json(p, {"field": key, "case_id": inputs.get("case_id"),
                             "note": "No dedicated artifact for this output_contract field; see deliverables index.",
                             "deliverables": result["deliverables"], "status": status_val})
    Q.write_json(out / "result.json", result)

    oerrs, owarns = V.validate_outputs(work, out)
    for w in warns + owarns:
        print("WARN:", w)
    if oerrs:
        print("EXPORT FAILED (output validation):")
        for e in oerrs:
            print("  -", e)
        sys.exit(2)
    print(f"EXPORT PASS: case={inputs.get('case_id')} states={len(cov['states'])} "
          f"final_coverage={cov['final']['coverage_percent']}% ({cov['final']['hits']}/{cov['final']['eligible']}) "
          f"residual_misses={att['residual_count']} outputs={out}")
    print("  contract fields: " + ", ".join(f"{k}={v}" for k, v in cmap.items()))


def _refs_for_record(rec, hm):
    out = set()
    for row in hm.get("rows", []):
        for cell in row.get("per_state", {}).values():
            if rec["record_id"] in cell.get("matched_record_ids", []):
                out.add(row["ref_id"])
    return out


def _adjudications(work):
    raw = Q.read_json(work / "adjudications.json", {}) or {}
    items = raw.get("adjudications") if isinstance(raw, dict) else raw
    return items or []


def _overrides(work):
    raw = Q.read_json(work / "attribution_overrides.json", {}) or {}
    items = raw.get("overrides") if isinstance(raw, dict) else raw
    return items or []


def adjacent_errors(work):
    # status helper: export only runs after validate_work passes, so work is consistent
    return []


if __name__ == "__main__":
    main()
