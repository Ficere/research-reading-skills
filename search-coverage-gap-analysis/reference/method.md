# 方法口径：参考集、覆盖测量、漏检归因、补检（reference）

> 入口 `SKILL.md`。本文件固定方法与不变量，便于复核与复算。

## 1. 参考集（分母）构建与冻结

1. **来源**：组织方已知相关集（综述/指南/专家清单/已有系统综述/保留参考图），或由 Agent
   从这些材料整理的 `work/reference_candidates.json`。**绝不从检索结果反推分母**
   （`refset.py` 拒绝 `derived_from_results=true`；`validate.py` 复核来源与哈希）。
2. **字段**：`title`、`authors`、`year`、`identifiers{doi,pmid,pmcid,arxiv,openalex,s2,url}`、
   `inclusion_basis`、可选 `abstract`、`indexed_in`、`status`、`unavailable_reason`。
3. **去重**：先按标识符（doi > pmid > arxiv > pmcid > openalex > s2），否则按归一化标题+年份；
   合并重复时保留首个 `ref_id`，记录 `merged_from`；标题相似度 <0.75 时标
   `identifier_conflict` 并进入冲突列表。
4. **不可用**：`status` 为 withdrawn/retracted/unavailable/no_fulltext 或 `withdrawn`/`retracted`/
   `unavailable`/`available:false` → 进入 `unavailable`：不计入分母、不算漏检、在报告中单列。
5. **排除**：`reference_selection.json` 的 `exclude`（必须给理由）或候选的
   `include:false`+`exclusion_reason` → `excluded`，不计入分母。
6. **冻结**：`set_id` 与 `sha256` 覆盖 `included`/`unavailable`/`excluded`；之后任何改动都会
   被 `validate.py` 的 sha 检查拒绝（除非重跑 `refset.py` 重新冻结并在报告中说明）。

## 2. 命中判定（按顺序，`coverage.py`）

| 规则 | 条件 | confidence |
|---|---|---|
| `identifier` | 两侧共享同一归一化 DOI/PMID/PMCID/arXiv/OpenAlex/S2 | high |
| `title_exact` | 归一化标题相同（去重音、标点、前导 a/an/the），年份兼容 ±1 | high |
| `title_fuzzy` | 同年、第一作者姓兼容，且 (SequenceMatcher ≥0.92 或 (token Jaccard ≥0.8 且 ratio ≥0.65))；未命中作者/年份则不做模糊 | medium/low |
| `adjudicated` | `work/adjudications.json` 的人工 `match` 决定（理由 ≥10 字符） | manual |

人工 `no_match` 可覆盖任何自动匹配（例如同名不同文）；每条裁决在 `evidence.json` 中列出。
归一化细节：DOI 去 `https://doi.org/`、`doi:`、末尾句号；PMID 取数字；标题小写、去重音、
去 HTML 标签、标点转空格；术语切分去停用词与数字并做简单单数化（ies→y、去尾 s）。

## 3. 导入状态与覆盖测量

- 状态来自输入的 `states`/`import_states`/`snapshots`/`iterations`（可跨文件），按 `order`
  （或 id 中的数字、出现顺序）排序。
- **累计语义**：状态 k 可用记录 = 状态顺序 ≤ k 的所有记录；状态 k 的查询 = 顺序 ≤ k 的
  所有查询。新记录/新查询 = 相对上一状态新增的部分。
- `coverage(state) = |{ref ∈ eligible : ∃ 可用记录 r, match(ref,r)}| / |eligible|`；
  同时报告 `hits/eligible`、`misses`、小数与百分数（四舍五入到 2 位）。
- 首次命中归因：每个参考只在**第一次命中的状态**计数；按来源/查询统计唯一参考数；
  一个参考若被多个来源/查询命中会在各自计数中各计一次，`unattributed_refs` 列出无来源/
  查询信息的命中。
- 候选列表：全状态记录按标识符或标题+年份去重，`in_reference_set` 列出其命中的合格参考。

## 4. 漏检归因规则（`gaps.py`，每个状态各算一次）

对状态 k 的每条未命中参考，使用状态 k 之前（累计）的查询：

| 类别 | 判定（打分取最高） | 关键证据 |
|---|---|---|
| `record_identifier_anomaly` | 无效 DOI / `identifier_conflict` / 无任何有效标识符（弱） | `invalid_identifiers`、`identifier_conflict`、`ref_identifiers` |
| `time_window_cutoff` | 参考年份存在，且所有查询都有时间窗并均排除该年份 | `date_windows`、`ref_year`、`covering_queries_by_date=[]` |
| `field_restriction` | 所有查询字段都受限（非 all）且存在缺失术语/摘要依据 | `fields`、`fields_restricted_to_non_abstract`、`missing_terms` |
| `synonym_or_term_gap` | 缺失术语且重叠率 <0.5（0 重叠加分） | `missing_terms`、`overlapping_terms`、`overlap_ratio`、`queries_checked` |
| `source_not_indexed` | 参考元数据 `indexed_in`/`databases`/`sources` 与已查询来源不相交（或人工 override） | `sources`、`reference_sources` |
| `not_retrieved_unknown` | 以上都不成立 | 全部证据 + `requires_review=true` |

> 规则是保守的：`source_not_indexed` 需要参考元数据明确给出索引来源，否则不自动使用；
> `record_identifier_anomaly` 对仅缺标识符只给弱分，不会压过更强的时间/字段/术语证据；
> 不确定时宁可 `not_retrieved_unknown` + 人工复核，也不编造原因。

**人工 override**（`attribution_overrides.json`）：类别合法、`why`≥20 字符、`evidence`
含具体键（`queries_checked`/`queries`/`fields`/`date_windows`/`sources`/`missing_terms`/
`identifiers`/`reference_sources`），目标必须是残遗漏检。override 保留自动计算的
`computed_category` 与合并后的证据（`override_note`）。

**`why` 与 `next_action` 的要求**：`why` 必须含具体查询 ID/字段/时间窗/术语/标识符；
`next_action` 必须可操作（加哪些词、扩到哪些字段、时间窗延到哪年、查哪个来源、修哪个标识符）。

## 5. 补检评估与停止规则（`supplement.py`）

对每个相邻状态 (prev → cur)：

- `new_queries` = cur 中首次出现的查询；
- `added_records` = cur 相对 prev 新增的记录数；
- `added_hits` = 首次在 cur 命中的参考数（= `coverage.hits_cur - coverage.hits_prev`）；
- `marginal_hit_rate = added_hits / added_records`（无新增记录为 0）；
- `marginal_hits_per_new_query = added_hits / |new_queries|`；
- `zero_new_records` / `zero_marginal_gain` 标记空转；
- 覆盖率只有在 `added_records > 0` 且 `added_hits > 0` 时上升；否则不得声称改进。

**停止判据（预先列出）**：
1. 所有合格参考已覆盖（`complete`）；
2. 查询预算耗尽（若输入提供 `budget.query_budget`/`max_queries`，`budget_exhausted`）；
3. 残遗漏检全部属于标识符异常/不可用/需人工复核（`residual_not_search_addressable`）；
4. 最后一次补检迭代新增命中为 0（`zero_marginal_gain`）；
5. 没有更多组织方本地导入状态（`no_further_local_state`）；此时继续补检只能列为
   **计划**（`proposed_next_queries`），不执行、不声称覆盖提升。

**补检计划**（`supplement_plan.json`）：每项 `query_id/expression/source/fields/date_from/
date_to/targets_misses/category_targeted/rationale/status`。`targets_misses` 必须是残遗漏检；
`rationale`≥20 字符；`status=executed` 只有当 `query_id` 真实出现在输入查询日志中才允许。
没有计划覆盖的残遗漏检由脚本从证据自动生成 `AUTO-xx` 建议（标注来源）。

## 6. 明确不做的声明

- 不执行联网检索，不代表组织方跑新查询；不声称全局覆盖率、全球新颖性或最新发表状态。
- 不判断论文质量/相关性（参考集与纳入由组织方/输入给定，或由 Agent 基于给定综述/指南/
  参考图整理并注明纳入理由）。
- 不把“建议查询”当成“已执行结果”；不把“未命中”从参考集删除。
