# 输出契约（`/app/output/result.json`）

> 实际字段以输入 `/input/case.json` 的 `output_contract` 为准。本文件给默认
> 规范结构；`scripts/inspect_case.py` 会从 `output_contract` 中提取**必须出现的
> 顶层字段名**，`validate_result.py` 会逐一检查它们是否存在于 result.json 顶层
> 且非空。两者冲突时：**以 case.json 的 output_contract 为准**，把本规范的字段
> 映射/合并进契约字段（见文末"契约适配"）。

## 默认结构

```json
{
  "case_id": "<原样来自输入>",
  "paper_id": "<原样来自输入，若有>",
  "material_version": "<原样来自输入，若有>",
  "schema_version": 1,
  "skill": "methods-stats-review/1.0",
  "status": "completed | partial | input_error",
  "findings": [
    {
      "finding_id": "F1",
      "facet": "research_design | variable_definition | statistical_methods | sample_size_power | results_reporting | fact_check | citation_support | argument_chain | academic_norm",
      "type": "fact_error | statistical_error | methodology_error | argument_gap | evidence_gap | reporting_gap | norm_issue | suggestion | to_verify",
      "severity": "critical | major | minor | info",
      "status": "confirmed | to_verify",
      "confidence": "high | medium | low",
      "location": {"section": "3.1", "paragraph_id": "P7", "table": "Table 2", "figure": ""},
      "quote": "<该段逐字连续引文；evidence_gap 可为空>",
      "issue": "<问题是什么：段落/表号/具体句子>",
      "basis": "<为什么是问题：方法学/统计/报告规则>",
      "revision": "<作者可执行的修改建议>",
      "needed_evidence": "<evidence_gap / to_verify：需要作者补充什么>",
      "absent_evidence": {"searched": "<检索/阅读范围>", "note": "<为何判断未报告>"}
    }
  ],
  "summary": {
    "overall": "pass | issues | needs_review",
    "checked_facets": ["research_design", "..."],
    "not_checked": ["citation_support", "..."],
    "counts": {"critical": 0, "major": 7, "minor": 2, "info": 0},
    "notes": "<未发现问题的检查面说明等>"
  },
  "coverage": {
    "read_sections": ["P1–P9", "Table 2"],
    "unread_sections": ["..."],
    "notes": "..."
  }
}
```

## 校验规则（`validate_result.py`）

ERROR：

1. `case_id` 与输入不一致；`output_contract` 列出的顶层字段缺失或为空；
2. `status` 不在 `completed/partial/input_error`；
3. finding 的 `facet`/`type`/`severity`/`status` 非法，`finding_id` 缺失或重复；
4. `issue`（≥10 字符）/`basis`（≥8）/`revision`（≥6；`to_verify` 可省）缺失；
5. `confirmed` 的 `fact_error`/`statistical_error`/`methodology_error`/`norm_issue`/
   `argument_gap` 没有 `paragraph_id` 或 `quote`；
6. 任何给了 `quote` 的 finding：`quote` 不是所指段落的逐字连续子串（空白归一化，
   8–600 字符，无 `...`/`…`），或段落 id 不存在；
7. `evidence_gap`/`reporting_gap`（confirmed）既无 quote 也无 `absent_evidence`
   （需 `searched` 与 `note` 非空），或 `evidence_gap` 缺 `needed_evidence`；
8. `to_verify` 缺 `needed_evidence`；
9. `summary.overall` 非法 / `checked_facets` 为空或含未知 facet；
10. `coverage` 缺失或 `read_sections` 为空。

WARN：

- `suggestion` 的 severity 为 major/critical；`to_verify` 为 critical；
  `evidence_gap`/`norm_issue` 为 critical；
- `summary.overall=pass` 但存在 finding 或 major/critical；
- finding 无任何定位（paragraph_id/section/table/figure）；quote 过长；
  confirmed 未给 `confidence`；
- `read_sections` 未覆盖正文但 `unread_sections` 无说明。

## `status` 顶层与 finding 的 `status`

- 顶层 `status`：`completed`（审查完成，含 findings 为空=通过）、`partial`（预算/材料
  受限只审了一部分——在 `summary.not_checked`/`coverage` 说明）、`input_error`
  （输入读不出；需 `error` 字段，findings 应为空）。
- finding `status`：`confirmed`（已有原文/数据支持）或 `to_verify`（需作者澄清，
  不当作已成立缺陷）。

## 契约适配（`output_contract` 字段名不同时）

1. `inspect_case.py` 打印 `output_contract fields (must all appear in result.json)`；
   `build_result.py` 会保留 draft 里任何额外顶层键。
2. 若契约要求 `issues`/`comments`/`review_points` 等而非 `findings`：在 draft 里
   同时给出 `findings`（供本 Skill 校验）与契约命名字段（同一列表或其映射副本），
   或把契约字段放 draft 顶层即可——**两个都有最稳**。
3. 若契约要求每条 finding 的字段名不同（如 `severity` → `level`，`revision` →
   `suggestion`，`location` → `where`）：在本 Skill 的 finding 对象里同时带两套键
   （保留 `severity`/`revision`/`location` 以便校验，另加契约键），或整体按契约
   命名但确保校验器的 7 个必需键仍在（校验器只检查本规范键）。
4. 若契约要求额外产物（如 `revision_list`、`audit_report.md`、`checklist.json`）：
   - 缺字段会直接 ERROR；`revision_list` 这类由 findings 派生，可用一条命令生成
     （见 SKILL.md Step 6）；
   - 额外文件写到 `/app/output/<契约文件名>`，并在 `build_result.py` 之后照常保留。
5. 契约要求 `output_contract` 原样回显（如 `output_contract` 字段）：draft 里加
   `"output_contract": <case 中的原值>` 即可（从 `/app/work/case_meta.json` 取）。
