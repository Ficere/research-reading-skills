---
name: search-coverage-gap-analysis
description: 对给定研究问题的已知相关文献集做检索覆盖率与遗漏分析：冻结独立参考集（分母不由检索结果反推）、按导入状态计算覆盖率与逐条命中矩阵、依据实际查询式/字段/时间窗/来源/标识符给出每条漏检的具体归因、评估补检迭代的边际收益与停止规则、输出可独立复算的覆盖率报告与证据/状态记录。适用于「检索覆盖率/漏检分析/为什么这篇没找到/补检有没有用/参考集对齐/检索策略审计/系统综述检索复盘」等请求；输出 coverage_report.md、reference_set.json、hit_matrix.json、misses.json、attribution.json、supplement_log.json、candidates.json、evidence.json、status.json 及符合 output_contract 的 result.json。
---

# 检索覆盖率与遗漏分析：找到文献，也保留筛选依据

给定研究问题、已知相关文献集（参考集）、查询日志与组织方本地检索导入状态，做一次
**可复算、可归因、可停止**的遗漏分析：哪些已知相关文献被漏掉、漏在哪个查询/字段/
时间窗/来源、补检是否真的减少遗漏、残余遗漏为什么还在。

本 Skill 直接针对四种典型失效：
1. **以结果定义分母** → 参考集冻结自独立已知集（综述/指南/专家清单/参考图），
   `refset.py` 拒绝 `derived_from_results` 的分母，`validate.py` 复核来源与 sha。
2. **把没找到当作不相关** → 分母固定为合格参考数；未命中就被逐条列为漏检并归因，
   不会从清单里消失；不可用记录（撤稿/无法获取）单独列出且不计入分母。
3. **归因泛泛** → 每条漏检给出具体证据：实际查询式 ID、检索字段、时间窗、来源、
   缺失/重叠术语、标识符异常；`validate.py` 拒绝少于两类具体证据或 <25 字符的理由。
4. **补检空转** → 只有新增导入记录带来新增命中，覆盖率才上升；补检迭代逐轮计算
   `added_records / added_hits / marginal_hit_rate / coverage_before→after`；未执行的
   后续查询只列为计划，不停留在“覆盖率已提升”的空话。

平台用官方 DeepSeek Harness 在 3 个固定案例上对比基础 Agent 与加载本 Skill 的 Agent；
**本 Skill 不含预置答案或正式案例结果**；`examples/` 只是自造的 2 状态合成示例。
**不执行联网检索**：只使用 `/input` 中组织方提供的本地导入状态（Crossref/EuropePMC/
publisher 响应与参考图由输入给出），不声称全局覆盖率、全球新颖性或最新发表状态。

## 何时使用

- 「这批已知相关文献里我们漏了哪些？漏在哪次查询/哪个库/哪个字段/哪个时间窗？」
- 「补检之后覆盖率真的提高了吗？还要继续补吗？」
- 「审查一次检索策略的覆盖率，给出可复算的覆盖率报告与遗漏说明」
- 「reference set / hit matrix / miss attribution / supplementary search audit」

**不适用**：替代数据库接入（不发真实远程检索）、全文阅读与正式系统综述纳排、替作者
判定论文的科学质量；不对未知全集宣称覆盖率。

## 不可违反的规则

1. **分母独立且冻结**：参考集来自已知相关集（综述/指南/专家清单/参考图 + 纳入理由），
   按标识符/标题+年份去重后冻结（`set_id` + `sha256`）；**不得**用检索结果反推分母。
2. **覆盖口径可复算**：`coverage(state) = 在该状态可用记录中至少有一条命中记录的合格参考数 / 合格参考总数`；
   导入状态按顺序累计；分母是合格参考（排除撤稿/不可用/明确排除项，单独报告）。
3. **命中必须有记录**：每个 hit 必须指向真实存在的记录（标识符匹配 / 标题精确 / 标题模糊 /
   人工裁决）；人工裁决必须写理由（`work/adjudications.json`）。
4. **漏检逐条归因**：每条残遗漏检一个类别（`synonym_or_term_gap` / `field_restriction` /
   `time_window_cutoff` / `source_not_indexed` / `record_identifier_anomaly` /
   `record_unavailable` / `not_retrieved_unknown`），附具体证据（查询 ID、字段、时间窗、
   来源、缺失术语、标识符）与下一步动作；证据不足时标 `not_retrieved_unknown` 且
   `requires_review=true`，不得编造原因。
5. **补检才算数**：只有**新增记录**带来**新增命中**才可报告覆盖率上升；无新增记录/无
   新增命中时必须写 `zero_marginal_gain` 并停止；“建议查询”默认未执行，除非其
   `query_id` 出现在输入查询日志中。
6. **不补造**：不新增文献、不虚构查询结果、不声称未读过的全文/引用状态；空结果、冲突、
   缺失元数据、不可用记录、权限/接口问题写入 `status.json`，与“已完成/未完成”分开。
7. **可独立复算**：`coverage.json` / `hit_matrix.json` / `attribution.json` /
   `supplement_log.json` / `coverage_report.md` 的数字必须与从 `inputs.json` + 冻结
   `reference_set.json` 重算的结果一致；`validate.py` 强制。
8. **诚实状态**：`status: ok|partial|failed` 与 `not_completed` / `limitations` 如实写；
   不把计划写成已完成，不写不存在的分数。

## 运行契约

| 项 | 约定 |
|---|---|
| Skill 目录 | `/skills/weekly-skill`（含 `SKILL.md`、`scripts/`、`reference/`、`templates/`、`examples/`） |
| 输入 | `/input/case.json`（`case_id`、`research_question`、`scope`、`output_contract` 等）、`/input/task.md`、参考集（已知相关集/综述/指南/参考图）、查询日志、检索结果导出、增量导入状态、质量/裁决记录（JSON/JSONL/CSV/MD） |
| 工作目录 | `/app/work` |
| 输出目录 | `/app/output` |
| 预算 | 64 次模型请求、900 秒、每次 16384 token；先出可交付结果再迭代 |
| 资源限制 | 文本资源 ≤50 文件、单文件 ≤500KB、总计 ≤2MB、无符号链接；**仅用 Python 3 标准库** |
| 输出 | `coverage_report.md`、`coverage.json`、`reference_set.json`、`hit_matrix.json`、`misses.json`、`attribution.json`、`supplement_log.json`、`candidates.json`、`query_log.json`、`evidence.json`、`status.json`、`result.json` |
| result.json | **必含 `case_id` + `output_contract` 每个字段**（除 `case_id` 外为相对路径，文件必须存在），另含 `status`、`summary`、`deliverables`、`sources`、`uncertainty`、`limitations`、`remote_search_performed:false` |

## 工作流（Step 0–8，命令可直接复制）

`PY=python3`，`W=/app/work`，`O=/app/output`。

### Step 0 — 探测并盘点输入

```bash
python3 scripts/probe_env.py /input
python3 -c "import json;d=json.load(open('/input/case.json'));print(json.dumps({k:d.get(k) for k in ('case_id','research_question','scope','output_contract')},ensure_ascii=False,indent=2))"
```

读 `/input/task.md` 与 `case.json`：研究问题、范围/纳入条件、`output_contract` 字段。

### Step 1 — 归一化输入（参考集/查询/记录/导入状态）

```bash
python3 scripts/ingest.py --input /input --work /app/work
cat /app/work/ingest_report.json
```

`ingest.py` 自动识别：参考集（`known_relevant`/`reference_set`/`references`/gold/guide 等）、
查询日志（`queries`/`query_log`…）、记录（`records`/`results`/`hits`/`works`…）、
增量导入状态（`states`/`import_states`/`snapshots`/`iterations`，可跨多个文件），并输出
`work/inputs.json`（规范化字段、状态、来源定位）与 `work/ingest_report.json`。
**必须核对**：参考集文件是否来自组织方已知集（不是检索结果）、状态顺序是否正确、
`research_question` 是否抓到。

- 若角色识别不对：写 `work/mapping.json` 后重跑，例如：
  ```json
  {"reference_lists": [{"file": "refs.json", "path": ["known_relevant"]}],
   "queries": [{"file": "search/log.json", "path": ["queries"]}],
   "records": [{"file": "search/log.json", "path": ["records"]}],
   "states":  [{"file": "search/states.json", "path": ["states"]}]}
  ```
- 若输入只有综述/指南/参考图而没有显式参考集：由 Agent 读材料整理
  `work/reference_candidates.json`（每项 `title/identifiers/year/authors/inclusion_basis/source_locator`，
  可含 `include:false + exclusion_reason`、`unavailable:true + unavailable_reason`），
  `refset.py` 会优先使用它。**只能来自已知相关集/综述/指南/参考图，绝不能从检索记录里挑。**

### Step 2 — 冻结参考集（分母）

```bash
python3 scripts/refset.py --work /app/work
cat /app/work/reference_set.json | head -60
```

输出 `eligible`（合计入分母）、`unavailable`（撤稿/不可用，单独报告）、`excluded`
（明确排除+理由）、`duplicate_groups`、`sha256`、`set_id`。核对：`eligible` 数量、
去重、标识符冲突、不可用理由。需要排除/修正时用 `work/reference_selection.json`
（`{"exclude":[{"ref_id":"R004","reason":"…"}]}`）或修改 `reference_candidates.json` 后重跑。

### Step 3 — 命中判定与各状态覆盖率

```bash
python3 scripts/coverage.py --work /app/work
cat /app/work/coverage.json
```

命中规则：① 标识符共享（DOI/PMID/PMCID/arXiv/OpenAlex/S2）② 归一化标题相同（±1 年）
③ 标题模糊（SequenceMatcher≥0.92 或 token Jaccard≥0.8 且 ratio≥0.65；同年；第一作者姓兼容）
④ 人工裁决。**阅读 `hit_matrix.json` 中的低置信命中**；对标题变体（如 protocols vs
procedures）写 `work/adjudications.json`：

```json
{"adjudications": [{"ref_id": "R007", "record_title": "…", "decision": "match",
  "reason": "Same first author/year; title variant; confirmed against reference DOI …"}]}
```

`decision` 可为 `match` 或 `no_match`，`reason` ≥10 字符；改后重跑 `coverage.py`。
输出 `work/coverage.json`（各状态 hits/misses/coverage、首次命中按来源/查询归因）、
`work/hit_matrix.json`、`work/candidates.json`（全状态去重候选，带 `in_reference_set`）。

### Step 4 — 漏检归因（每条漏检落到具体查询/字段/时间窗/来源/标识符）

```bash
python3 scripts/gaps.py --work /app/work
python3 -c "import json;[print(m['ref_id'],m['category'],'|',m['why'][:100]) for m in json.load(open('/app/work/attribution.json'))['residual_misses']]"
```

`gaps.py` 对每个状态的每条漏检自动分类并给出证据：`queries_checked`（该状态前实际执行的
查询）、`fields`、`date_windows`、`sources`、`missing_terms`/`overlapping_terms`、
`ref_identifiers`/`invalid_identifiers`、`overlap_ratio`，以及 `why`、`next_action`、
`confidence`、`requires_review`。它对以下规则打分并取最高：
- 标识符异常（无效 DOI/冲突/无有效标识符）→ `record_identifier_anomaly`；
- 参考年份被所有查询时间窗排除 → `time_window_cutoff`；
- 所有查询字段受限且缺失术语/摘要有依据 → `field_restriction`；
- 查询与参考术语重叠 <0.5 → `synonym_or_term_gap`；
- 参考只索引在未查询来源 → `source_not_indexed`；
- 都不成立 → `not_retrieved_unknown`（`requires_review=true`）。

**Agent 的科学判断**：当自动归因不符合输入事实（例如参考元数据明确只索引在某个未查询
的库；某个字段没建索引；记录被撤稿或标识符冲突），写 `work/attribution_overrides.json`：

```json
{"overrides": [{"ref_id": "R011", "category": "source_not_indexed",
  "why": "Reference metadata states it is indexed only in Scopus, while Q1–Q4 only queried EuropePMC/Crossref.",
  "evidence": {"queries_checked": ["Q1","Q2","Q3","Q4"], "sources": ["EuropePMC","Crossref"],
               "reference_sources": ["Scopus"], "note": "indexed_in=[Scopus] in reference metadata"},
  "next_action": "Run the distinctive title terms on Scopus and record added hits.",
  "confidence": "medium"}]}
```

校验器要求：override 必须指向**残遗漏检**、类别合法、`why`≥20 字符且具体、`evidence`
至少含一个具体键；override 不会删除自动计算的证据（保留 `computed_category` 与
`override_note`）。改后重跑 `gaps.py`。

**每个残遗漏检必须有**：类别、至少两类具体证据、`why`（为什么漏）、`next_action`
（具体到“把哪个词/字段/时间窗/来源加到哪条查询”）。禁止只写“数据库覆盖不足/关键词不好”。

### Step 5 — 补检迭代与停止规则

```bash
python3 scripts/supplement.py --work /app/work
cat /app/work/supplement_log.json
```

- 若输入有多个导入状态，逐轮计算：`new_queries`、`added_records`、`added_hits`、
  `marginal_hit_rate`、`coverage_before → coverage_after`、新命中明细（ref ← query/source）；
  无新增记录或无新增命中的轮次标 `zero_new_records`/`zero_marginal_gain`。
- 停止规则：全部覆盖 / 某轮零边际增益 / 无更多本地导入状态 / 残余仅标识符异常或不可用 /
  查询预算耗尽（若输入给出）。输出 `stop_decision.code/reason` 与 `stop_criteria`。
- 基于残遗漏检的归因，设计**后续查询计划** `work/supplement_plan.json`（补检方向体现
  创新与增益；默认未执行）：

```json
{"proposed_queries": [{"query_id": "Q5", "expression": "chromatographic purification thermostable enzymes",
  "source": "Scopus", "fields": ["title","abstract"], "date_from": 2000, "date_to": 2026,
  "targets_misses": ["R011"], "category_targeted": "source_not_indexed",
  "rationale": "R011 is indexed only in Scopus; query the missing source with its distinctive title terms.",
  "status": "proposed_not_executed"}]}
```

  校验：target 必须是残遗漏检；`rationale`≥20 字符；类别合法；若写
  `status:"executed"`，该 `query_id` 必须真实出现在输入查询日志中（否则报错）。
  改后重跑 `supplement.py`。输出 `work/supplement_log.json`（含
  `remote_search_performed:false`、`proposed_next_queries`）。
- 对没有计划覆盖的残遗漏检，脚本会从归因证据自动生成 `AUTO-xx` 建议查询（标注
  `auto_suggested_from_attribution`）。

### Step 6 — 导出报告与交付物（自动过门禁）

```bash
python3 scripts/export.py --work /app/work --outputs /app/output
python3 scripts/validate.py --work /app/work --outputs /app/output
```

`export.py` 先校验工作状态（不一致直接失败），再生成：`coverage_report.md`、`coverage.json`、
`reference_set.json`、`hit_matrix.json`、`misses.json`、`attribution.json`、
`supplement_log.json`、`candidates.json`、`query_log.json`、`evidence.json`、`status.json`、
`result.json`（`case_id` + 全部 `output_contract` 字段，未知字段写到
`contract_extra/<key>.json`），最后自动复核输出。

### Step 7 — 交付前复核

复核 `coverage_report.md`：分母来源与冻结 sha；各状态表（hits/eligible/percent）；
首次命中归因；每条残遗漏检的类别+证据+下一步；补检迭代表（`x.x% → y.y%`）；停止判定；
`status.json` 的冲突/不可用/空查询/未完成；`result.json` 的 `status` 与
`remote_search_performed:false`。**不得**声称未执行的补检查询已执行，也不写不存在的分数。

## 输入映射与容错

| 情况 | 处理 |
|---|---|
| 参考集在 `reference_set`/`known_relevant`/`references` 等键 | 自动识别；否则写 `work/reference_candidates.json` |
| 只有综述/指南/参考图 | Agent 整理候选（标题/标识符/`inclusion_basis`/`source_locator`），`refset.py` 冻结 |
| 查询日志/记录在嵌套 state 容器中 | 自动按 `states/import_states/snapshots/iterations` 聚合查询与记录 |
| 多个状态分散在多个文件 | ingest 跨文件聚合，按 `state_id` 中的数字或 `order` 排序 |
| 记录缺 state | 按 `query_id → state.query_ids` 归属；单状态归入该状态；否则归最后状态并告警 |
| 标题变体/缺 DOI | 模糊匹配 + `adjudications.json` 人工裁决（带理由） |
| 参考含撤稿/无法获取 | `unavailable` 单列，不计入分母、不算漏检；写 `unavailable_reason` |
| 参考标识符异常/冲突 | `record_identifier_anomaly`；在 `why` 中给出 invalid/conflict 证据 |
| 查询时间窗/字段/来源不足 | 自动归因 + 证据；必要时 override 补充来源未索引等判断 |
| 某状态无新增记录/无新增命中 | 明确标零边际增益；覆盖率不上升；作为停止依据 |
| 无后续本地状态 | 停止，`proposed_next_queries` 标注未执行；不联网补检 |
| `output_contract` 字段名不固定 | 按关键词映射（candidates/evidence/status/coverage/misses/supplement/…）；未知字段生成索引文件 |

## 脚本清单

| 脚本 | 作用 |
|---|---|
| `probe_env.py` | 环境与输入盘点 |
| `qslib.py` | 归一化（DOI/PMID/arXiv/标题/年份/作者）、术语切分、匹配、状态累计工具 |
| `ingest.py` | 发现并归一化参考集/查询/记录/状态，生成 `inputs.json` 与报告（支持 mapping） |
| `refset.py` | 参考集去重/冻结/不可用与排除处理、分母来源校验（拒绝由结果反推） |
| `coverage.py` | 逐状态匹配、覆盖率、命中矩阵、首次命中归因、候选去重 |
| `gaps.py` | 逐条漏检分类 + 具体证据 + 下一步；override 校验；暂态/残遗漏检 |
| `supplement.py` | 补检迭代边际收益、停止规则、后续查询计划校验 |
| `export.py` | 生成报告/全部 JSON/`result.json` 并跑输出门禁 |
| `validate.py` | 重算匹配与覆盖、核对归因/补检/报告/契约/输出一致性 |
| `selfcheck.py` | 自造合成案例端到端自检（含 8 组负例） |

## 最小调用示例（合成，非正式案例）

`examples/synthetic_case/` 是自造的 11 篇已知相关文献 + 2 个导入状态 + 4 条查询 + 26 条
记录（含 1 条人工裁决、1 条归因 override、1 条补检计划）的合成案例；
`examples/example_output/` 是运行后的完整输出（`coverage_report.md` 等）。复现：

```bash
cd /skills/weekly-skill
python3 scripts/selfcheck.py --work /tmp/search-selfcheck
# → RESULT: PASS (76/76 checks)
```

本地环境：Python 3.9+（标准库即可，不需要联网或第三方包）。
