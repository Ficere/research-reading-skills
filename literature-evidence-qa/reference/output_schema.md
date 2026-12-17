# 输出契约（result.json）逐字段说明

> 版本：`literature-evidence-qa/1.0`。主文件 `/app/output/result.json`；
> `build_result.py --also-legacy` 会同步写 `/app/answers.json`。
> 校验入口：`scripts/validate_result.py --result <file> --case <case.json>`。

## 顶层

| 字段 | 类型 | 必填 | 规则 |
|---|---|---|---|
| `case_id` | string | 是 | 与输入 `case.json` 完全一致（不一致 → 校验失败） |
| `paper_id` | string | 是 | 同上 |
| `material_version` | string | 是 | 同上 |
| `schema_version` | int | 否 | 固定 `1` |
| `skill` | string | 否 | `literature-evidence-qa/1.0` |
| `answers` | array | 是 | 每题一项，输入里的每个 `question_id` 恰好出现一次 |
| `coverage` | object | 是 | `{read_sections:[...], unread_sections:[...], notes:"..."}` |
| `input_notes` | array | 否 | 输入读取/字段适配说明 |

## `answers[]`

| 字段 | 类型 | 必填 | 规则 |
|---|---|---|---|
| `question_id` | string | 是 | 与输入问题编号一致；不得未知/重复/缺失 |
| `question` | string | 否 | 题干回显（便于审阅） |
| `answer` | string | 是 | 中文答案；先结论、再数值/条件/比较、再边界/不确定性 |
| `conditions` | array[string] | 是 | 结论成立的条件；没有就 `[]`；`answered` 为空会产生 WARN |
| `status` | string | 是 | `answered` / `partial` / `insufficient_evidence` / `input_error` |
| `claims` | array | 是 | `answered`/`partial` 至少一条；`input_error` 可为空 |
| `unanswered_parts` | array | 是 | 无则 `[]`；`partial`/`insufficient_evidence` 必须非空 |

### `claims[]`

| 字段 | 类型 | 必填 | 规则 |
|---|---|---|---|
| `claim_id` | string | 是 | 全文件唯一，建议 `Q<题号>-C<序号>` |
| `text` | string | 是 | 可独立核对的一句论断（≥8 字符） |
| `kind` | string | 是 | `reported`（原文直接陈述/表格数值）或 `inferred`（整合、换算、判断） |
| `evidence` | array | 是* | `reported` 必须 ≥1 条；`inferred` 无证据时必须在 `rationale` 写依据 |
| `rationale` | string | 否 | `inferred` 的推导依据/算式 |
| `evidence[].paragraph_id` | string | 是 | 必须存在于输入段落清单 |
| `evidence[].quote` | string | 是 | 该段中**逐字连续**子串（空白可归一化）；8–400 字符；不得含 `...`/`…` |

## 校验规则（`validate_result.py`）

ERROR（必须修）：

1. 三个标识与输入不一致或缺失；
2. `answers` 缺题/重复题/未知题；
3. `status` 非法；
4. `answered` 无非空答案或 `claims` 为空，或带非空 `unanswered_parts`；
5. `partial`/`insufficient_evidence` 缺 `unanswered_parts` 或 `part`/`reason` 为空；
6. `reported` 无证据；
7. 证据 `paragraph_id` 不存在，或 `quote` 不是该段逐字子串（含空白归一化后）；
8. `quote` 过短（<8 字符）或含省略号；`claim_id` 重复；`question_id` 重复；
9. `coverage` 缺失或 `read_sections` 为空。

WARN（不阻断，但要逐条看）：

- `answered` 的 `conditions` 为空；
- `inferred` 无证据也无 `rationale`；
- 答案过短（<30 字符）；
- 问题带 `sub_parts` 且答案/论断未覆盖其关键词；
- `unread_sections` 非空但 `notes` 为空；
- 某题没有 `reported` 论断（可能是把原文事实全写成推断了）。

## 状态与缺口对应

| status | `claims` | `unanswered_parts` | 典型场景 |
|---|---|---|---|
| `answered` | ≥1，且含 `reported` | `[]` | 全部子问原文可答 |
| `partial` | ≥1 | ≥1 | 部分子问未报告/冲突/只有图没有文字 |
| `insufficient_evidence` | 0–n | ≥1 | 关键信息缺失（如稳定性只说"后续研究"） |
| `input_error` | `[]`（不得含 `reported`） | 视情况 | 输入无法读取/格式非法 |

## 最小示例（合成）

`examples/sample_case.json` + `examples/sample_answers_draft.json` →
`examples/sample_result.json`。其中 Q2-C2 是 `inferred`（92.5 − 61.2 = 31.3 个百分点），
Q3 是 `insufficient_evidence`（原文只说稳定性测试在进行、后续报告）。
