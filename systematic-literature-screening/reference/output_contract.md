# 输出文件与字段契约

## 1. `/app/output` 交付物

| 文件 | 内容 | 何时必须 |
|---|---|---|
| `search_protocol.md` | 研究问题、检索范围/检索式表、版本化纳入/排除标准、流程、计数台账、文件与局限 | 总是 |
| `search_log.json` | 检索式（带来源定位）、题录来源、`live_search_performed=false`、覆盖限制 | 总是 |
| `criteria.json` | 当前标准（version、hash、inclusion、exclusion、all、reason_codes） | 总是 |
| `dedup_report.json` | 去重聚类（D1–D4）、成员、依据、代表选择、`possible_duplicates`、`metadata_conflicts`、计数 | 总是 |
| `screening.json` | 每条唯一记录的最终判定、理由码、理由码文本、criteria_met、证据、来源、provenance | 总是 |
| `screening.csv` | 同上表格版（便于研究者逐条核对/导入） | 总是 |
| `conflicts_report.json` / `.md` | A/B 一致率、分歧类型、逐条 A/B 判断、仲裁或升级结果 | 总是 |
| `adjudication_report.json` | 仲裁条目（resolved/escalated）与未决分歧 | 总是 |
| `audit_log.json` | 计数闭合、版本审计、各阶段输入/输出计数、操作人、时间、依据文件 | 总是 |
| `human_review.json` | 待研究者确认/仲裁/复核清单与确认政策 | 总是 |
| `omissions.json` | 覆盖限制、未合并疑似重复、元数据缺失、未决项、局限 | 总是 |
| `evidence.json` | 标准/检索式/题录来源定位与逐条证据、阶段文件索引 | 总是 |
| `result.json` | 结构化总结果（见下） | 总是 |

若输入 `output_contract` 另有字段名/文件名，按 `audit_finalize.py` 的映射复制并写入
`result.json`，原有默认文件仍保留。

## 2. `result.json` 字段

| 字段 | 说明 |
|---|---|
| `case_id` | 来自输入（必填） |
| `status` | `ok` / `partial` / `failed` |
| `task` | 本 Skill 任务说明 |
| `research_question` | 来自输入/run_notes |
| `criteria_version` | 当前标准版本 |
| `counts` | `identified/duplicates_removed/unique/screened/included/excluded/referred` 与闭合布尔值（`closes`） |
| `included_records` | 暂定纳入：record_id/title/doi/year/venue/reason_code/criteria_met/evidence |
| `excluded_by_reason` | 各排除理由码计数 |
| `conflicts` | 分歧总数、类型分布、一致率、升级/未决数 |
| `human_confirmation_required` | 需人工确认的纳入、转人工、其他项 |
| `closure_ok` | 审计闭合（计数 + 版本 + 质量） |
| `sources` | 题录来源、检索式（含 source_ref）、标准（version/hash/source_ref）、关键文件 |
| `evidence`（可为指向 `evidence.json` 的字段） | 证据/来源文件索引 |
| `uncertainties` | 未决、疑似重复、元数据缺失、标准缺省等 |
| `missing_info` | 输入缺失（无检索式、缺摘要等） |
| `limitations` | 快照/标题摘要层面/模型判断/非全文等限制 |
| `change_records` | 标准版本与哈希、provenance 分布、去重决定、run_notes 追加变更 |
| `outputs` | 契约字段 → 文件名映射（无契约时为默认文件清单） |
| `stage_status` | discover/dedup/screen_A/screen_B/conflicts/audit 状态 |
| `run` | work/output 目录与生成时间、工具标识 |
| `<contract_field>` | 输入 `output_contract` 的每个字段 → 对应文件名（若给出） |

`status` 由脚本按实情填写，不手改：计数不闭合、版本不一致、质量错误（纳入/排除缺证据、
理由码非法）→ `partial`；无题录/无判定 → `failed`。

## 3. `audit_log.json` 字段

- `counts`：与 `result.json.counts` 相同（含 `closes`）。
- `version_audit`：`current_criteria_version`、`criteria_hash`、A/B/最终版本、`all_current`。
- `stages[]`：每阶段 `{stage, timestamp, operator, input_count, output_count, removed, basis_file, notes}`：
  `input_discovery` → `dedup` → `screening_A` → `screening_B` → `conflict_adjudication` → `screening_final`。
- `quality_errors`：纳入/排除缺证据、理由码不在标准内、纳入无 criteria_met 等。
- `unresolved_human_items`、`closure_ok`。

## 4. `screening.json` 记录字段

`record_id`、`decision`、`reason_code`、`reason_text`、`criteria_met`、`title`、`year`、
`venue`、`doi`、`pmid`、`arxiv`、`language`、`source_exports`、`source_refs`、
`merged_from`、`evidence[]`、`evidence_text`、`note`、`provenance`
（`agreement`/`adjudicated`/`escalated`/`single_annotator`/`unresolved_reason`）、
`conflict_id`、`record_source_ref`。

## 5. 与研究/输出要求的对应

| 任务要求 | 落点 |
|---|---|
| 检索结果：候选文献、元数据与来源定位 | `screening.json`/`.csv` 每题录含 title/doi/year/venue/来源导出/来源定位；`search_protocol.md` |
| 证据记录：每条结果可复核 | `evidence[]` 逐字片段（脚本校验）+ `criteria.json` 理由码文本 + `evidence.json` |
| 状态说明：空结果/冲突/缺失/权限异常 | `result.json`（`status`、`uncertainties`、`missing_info`）+ `omissions.json` + `human_review.json` |
| 计数闭合与流程日志 | `audit_log.json` + `search_protocol.md` 台账 |
| 不补造文献 / 不虚构人工 | `search_log.json`（无实时检索）+ `human_review.json` + `limitations` |
