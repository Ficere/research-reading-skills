# 检索覆盖率与遗漏分析报告 — SYNTH-SEARCH-01

- 生成时间：2026-12-18T23:28:48Z
- 范围声明：仅使用 `/input` 中组织方提供的本地检索导入状态与参考集；**未执行任何联网检索**，不声称全局覆盖率、全球新颖性或最新发表状态。

## 1. 研究问题与范围

Which known-relevant studies on thermostable enzyme assays are retrieved by the supplied queries, which are missed, and why?

范围/纳入条件（来自输入）：{"population": "thermostable enzymes / hydrolases", "outcome": "residual activity and stability", "note": "synthetic self-check fixture, NOT a hidden/organizer case"}

## 2. 冻结参考集（覆盖率分母）

- 参考集 ID：`REF-12ce18a6fd94`；sha256：`a996b4406dcc8d9b6cf7f2481bfb3e18203dad8de74f85595b16a4b13b66cbe9`；版本：frozen-1
- 来源：reference_set.json（role=reference_set_or_known_relevant；derived_from_results=False）
- 候选 11，纳入合计 11，**可计入分母 10**，不可用 1，排除 0，去重合并 0
- 分母规则：coverage denominator = eligible known-relevant references (included, not withdrawn/unavailable/excluded). Unavailable records are reported separately and never counted as misses.
- 分母不由检索结果反推：参考集来自已知相关集/综述/指南/参考图，独立于检索记录（校验器强制）。

不可用记录（不计入分母、不算漏检）：

| ref | 标题 | 年份 | 原因 |
|---|---|---|---|
| R010 | Enzyme immobilization for reuse | 2013 | retracted in 2022 |

## 3. 方法

- 命中判定规则（按顺序）：
  - identifier: exact match on normalised DOI / PMID / PMCID / arXiv / OpenAlex / S2
  - title_exact: identical normalised title with compatible year (+/-1)
  - title_fuzzy: SequenceMatcher >= 0.92 or (token Jaccard >= 0.8 and ratio >= 0.65), same year, compatible first-author surname
  - adjudicated: manual decision in work/adjudications.json with a reason
- 人工裁决：1 条（见 `evidence.json`）；归因覆盖：1 条。
- 覆盖率定义：`coverage(state) = 在该导入状态可用记录中至少有一条命中记录的合格参考数 / 合格参考总数`；导入状态按顺序累计，后续状态包含先前状态的记录。
- 漏检归因规则：检查该状态之前实际执行的查询式、检索字段、时间窗、来源与参考标识符；每条漏检给出具体证据与下一步动作；证据不足时标为 `not_retrieved_unknown` 并要求人工复核。
- 补检边际收益：仅当**新增导入记录**带来**新增命中**时覆盖才上升；补检查询按实际日志记录，未执行的后续查询只作为计划列出。

## 4. 各导入状态覆盖率

| 状态 | 顺序 | 可用记录（新增） | 新查询 | 命中 | 漏检 | 覆盖率 |
|---|---:|---|---|---:|---:|---:|
| state-1 | 1 | 18 (+18) | Q1, Q2 | 6 | 4 | 60.0% (6/10) |
| state-2 | 2 | 26 (+8) | Q3, Q4 | 8 | 2 | 80.0% (8/10) |

**最终覆盖率：80.0% (8/10)**；最终状态 `state-2`；残遗漏检 2 条。

首次命中归因（唯一参考；多来源命中会分别计数）：

| 来源 | 首次命中参考数 |
|---|---:|
| Crossref | 4 |
| EuropePMC | 4 |

| 查询 | 首次命中参考数 |
|---|---:|
| Q1 | 3 |
| Q2 | 3 |
| Q3 | 1 |
| Q4 | 1 |

## 5. 漏检分析与遗漏说明（最终状态残遗漏检 + 各状态暂态漏检）

### 5.1 最终状态残遗漏检

| ref | 标题 | 年份 | 类别 | 依据（查询/字段/时间窗/来源/术语/标识符） | 下一步 |
|---|---|---|---|---|---|
| R009 | Upper stability limits of synthetic enzymes | 2021 | `record_identifier_anomaly` | queries=Q1,Q2,Q3,Q4; fields=abstract,title; dates=Q1:2015-2024;Q2:2015-2024;Q3:2010-2024;Q4:2010-2024; sources=Crossref,EuropePMC; missing_terms=limit,synthetic,upper; invalid_ids={'invalid_doi': 'not-a-doi'} | Resolve the identifier (find the canonical DOI/PMID from the supplied review or publisher record), re-import/normalise the record, then re-r |
| R011 | Chromatographic purification of thermostable enzymes | 2019 | `source_not_indexed` | queries=Q1,Q2,Q3,Q4; fields=abstract,title; dates=Q1:2015-2024;Q2:2015-2024;Q3:2010-2024;Q4:2010-2024; sources=EuropePMC,Crossref; missing_terms=chromatographic,chromatography,exclusion,include,protocol; ids=doi:10.1000/a11 | Run a query for the distinctive title terms on Scopus and record any added hits. |

类别汇总：
- `record_identifier_anomaly`（记录本身标识异常）：1
- `source_not_indexed`（来源库未收录/未检索该来源）：1

- **R009**（`record_identifier_anomaly`，置信度 high，override=False）：Reference identifiers are abnormal (invalid: {'invalid_doi': 'not-a-doi'}, conflict flag=False, valid ids=none); the record cannot be aligned by identifier or title against the retrieved records of state state-2.
- **R011**（`source_not_indexed`，置信度 medium，override=True）：The reference metadata states it is indexed only in Scopus, while the executed queries Q1-Q4 only covered EuropePMC and Crossref; it could not be retrieved regardless of terms or fields.

### 5.2 暂态漏检（后续补检已解决）

| ref | 首次漏检状态 | 类别 | 解决状态 | 证据 |
|---|---|---|---|---|
| R004 | state-1 | `synonym_or_term_gap` | state-2 | missing_terms=catalysi,esterase,high,temperature,thermophilic |
| R008 | state-1 | `time_window_cutoff` | state-2 | missing_terms=buffer,composition,stability |

这些漏检在后续导入状态被补检命中，说明其类别对应的补检方向有效；未解决的残遗漏检见 5.1。

## 6. 补充检索与边际收益

| 迁移 | 新查询 | 新增记录 | 新增命中 | 边际命中率 | 覆盖率变化 |
|---|---|---:|---:|---:|---|
| state-1 → state-2 | Q3, Q4 | 8 | 2 | 0.250 | 60.0% → 80.0% |

- state-1→state-2 新命中：R004←Q3/EuropePMC; R008←Q4/Crossref（2 new reference hit(s) from 8 newly imported record(s).）

**停止补检判定**（`no_further_local_state`）：No further organizer-local import state is available after state-2; residual misses (2) are classified (record_identifier_anomaly, source_not_indexed). Targeted follow-up queries are listed as PROPOSED and NOT executed; no live remote search was performed.

停止规则（预先列出）：
- all eligible references in the frozen reference set are covered
- a supplementary import state adds 0 new reference hits (zero marginal gain)
- no further organizer-local import state is available (no live remote search)
- remaining misses are not search-addressable (identifier anomaly / unavailable / manual review only)
- query budget exhausted (if a budget is supplied)

### 6.1 建议的后续查询（1 条；默认**未执行**，仅计划）

| query_id | 目标漏检 | 针对类别 | 来源 | 字段 | 查询式 | 状态 |
|---|---|---|---|---|---|---|
| Q5 | R011 | `source_not_indexed` | Scopus | title,abstract | `chromatographic purification thermostable enzymes` | proposed_not_executed |

- Q5：R011 is indexed only in Scopus; query the missing source with its distinctive title terms.

## 7. 状态、冲突与限制

- 运行状态：`ok`；残遗漏检 2 条；不可用记录 1 条。
- 冲突：0 条；缺失元数据记录：0 条；空结果查询：无。
- 未完成/边界：未联网检索；建议查询未执行；覆盖率只对给定参考集与本地导入状态成立；不作为全球覆盖或最新发表声明。
- Coverage is measured only against the frozen organizer-supplied known-relevant set and the organizer-local import states; it is not a global coverage or novelty claim.
- Matching uses identifiers, normalised/fuzzy titles with year/author compatibility and explicit manual adjudications; un-adjudicated metadata variants may remain unmatched.
- Proposed follow-up queries are plans; they were not executed and no coverage gain is claimed for them.

## 8. 交付物

`coverage_report.md`（本文）、`coverage.json`、`reference_set.json`、`hit_matrix.json`、`misses.json`、`attribution.json`、`supplement_log.json`、`candidates.json`、`query_log.json`、`evidence.json`、`status.json`、`result.json`。

