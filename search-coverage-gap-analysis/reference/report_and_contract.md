# 交付物、result.json 契约与门禁（reference）

## 1. `/app/output` 文件

见 `attribution_schema.md` §4。所有文件均为 UTF-8 文本（无二进制）。

## 2. `result.json` 契约映射

`output_contract` 字段名不固定；`export.py` 按关键词映射，并保证每个字段都有存在的文件：

| 字段关键词（小写/中文） | 映射文件 |
|---|---|
| `candidate` / `retriev` / `result` / `候选` / `检索结果` | `candidates.json` |
| `evidence` / `record` / `query` / `trace` / `证据` / `记录` | `evidence.json` |
| `status` / `state` / `状态` / `说明` | `status.json` |
| `coverage` / `report` / `覆盖` | `coverage_report.md` |
| `miss` / `gap` / `遗漏` | `misses.json` |
| `supplement` / `补检` | `supplement_log.json` |
| `reference` / `refset` / `参考` | `reference_set.json` |
| 其他 | `contract_extra/<key>.json`（索引：deliverables/status/case_id） |
| `case_id` | 原样字符串 |

`result.json` 还包含：`status`（`ok`=流程完成且归因/补检自洽；`partial`=有未完成项；
`failed` 通常不导出）、`summary`（分母/状态数/最终覆盖/残遗漏检/补检轮次/建议查询数/
停止码/候选数）、`deliverables`、`sources`、`uncertainty`（残遗漏检的 why/是否需复核）、
`limitations`、`remote_search_performed:false`、`run`。

## 3. 门禁（`validate.py`）检查项

**工作状态**：
1. `reference_set` 非空、sha 与内容一致、来源不是检索结果；`coverage.reference_set.eligible`
   等于冻结的合格参考数；`ref_id` 唯一；
2. 从 `inputs.json` + 冻结参考集 + 裁决**重算**每个状态的命中数/覆盖率/漏检，与
   `coverage.json` 一致；状态顺序与 `inputs.states` 一致；覆盖率随累计状态不回退；
   `new_hits` 数与命中增量一致；有新增命中必有新增记录；
3. `hit_matrix.json` 每个参考×状态的 hit/miss 与重算一致；命中的记录存在且在该状态可用；
   `first_state` 等于最早命中状态；
4. `attribution.json`：残遗漏检数 = 最终漏检数；每条有合法类别、≥2 类具体证据、`why` ≥25
   字符、`next_action`；证据中的查询 ID 真实存在；`not_retrieved_unknown` 必须
   `requires_review=true`；`synonym_or_term_gap` 必须有 `missing_terms`；
   `time_window_cutoff` 必须有带年份的 `date_windows`；`field_restriction` 必须有 `fields`；
   override 保留 `override_note`；每个状态的 per_state 恰覆盖该状态漏检；残遗漏检不能是命中；
5. `supplement_log.json`：迭代数 = 状态数-1；每轮的 `added_hits`/`added_records`/
   `coverage_before/after` 与 `coverage.json` 一致；新增命中 >0 时必有新增记录；新增记录=0
   时覆盖率不得变化；`remote_search_performed` 必须为 `false`；`stop_decision` 有
   `code/reason`；建议查询的 target 必须是残遗漏检；标 `executed` 的查询必须在输入日志中；
6. `validate.py` 的统计输出：`final_hits/final_coverage/residual_misses/residual_categories/
   supplement_iterations/proposed_next_queries/stop_code`。

**输出产物**：
7. 12 个必需文件存在；`coverage.json`/`hit_matrix.json`/`attribution.json`/
   `supplement_log.json`/`candidates.json`/`misses.json`/`reference_set.json` 与已校验的
   work 版本**字节一致**（导出后篡改会被发现）；
8. `coverage_report.md` 含最终覆盖率 `xx.x%`、最终分数 `hits/eligible`、每个残遗漏检的
   ref_id 与类别、每轮补检的 `x.x% → y.y%`；
9. `misses.json` 与 `attribution.residual_misses` 一致；`candidates.json` count 等于列表长度；
10. `evidence.json` 含 `queries` 与 `remote_search_performed:false`；`status.json` 的
    `residual_misses` 等于实际残遗漏检数；
11. `result.json`：`case_id` 一致、`status` 合法、`output_contract` 每个字段非空且文件
    存在、`remote_search_performed:false`。

## 4. 典型失败与修复

| 错误/门禁失败 | 原因 | 修复 |
|---|---|---|
| `E_REF_DENOMINATOR_FROM_RESULTS` | 参考集来自检索结果 | 换成组织方已知集/从综述指南整理 `reference_candidates.json`（`derived_from_results:false`） |
| `recomputed` 不一致 | 手改/伪造 coverage | 重跑 `coverage.py`（只改输入/裁决/override，不直接改数字） |
| `evidence is not concrete enough` | 漏检归因缺证据 | 重跑 `gaps.py`；或写含具体证据的 override |
| `added_hits != coverage new_hits` | 补检收益被夸大 | 不直接改 `supplement_log.json`；重跑 `supplement.py` |
| `output X differs from the validated work/X` | 导出后改了 JSON | 重跑 `export.py`（或先改 work 再重导出） |
| `does not state the final coverage` | 报告与计算不一致 | 重跑 `export.py` 重新生成报告 |
| `marked executed but query_id is not in the supplied query log` | 把未执行计划写成已执行 | 改为 `proposed_not_executed`；只有输入日志里有的查询才能标 executed |
| `missing output_contract field` | 契约字段映射缺失 | 检查 `export.py` 的 `contract_map`；未知字段会自动生成索引文件，重新导出 |

## 5. 运行边界

- 仅标准库、离线；不依赖第三方包；不调用任何网络/API。
- 处理超大输入时：`candidates.json` 只保留元数据（不含摘要），`inputs.json` 保留原始
  记录（含 `raw`）；若输入记录极多，可先用 `work/mapping.json` 只导入必要字段/来源。
- 输出中的 `evidence.json` 含输入文件 sha256，可核对同一批次；重复运行结果确定
  （集合排序后输出、无随机数）。
