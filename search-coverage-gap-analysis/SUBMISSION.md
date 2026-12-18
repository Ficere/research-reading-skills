# SUBMISSION — 检索覆盖率与遗漏分析（Search Coverage and Gap Analysis）

## 好任务

**真实问题**：检索结果看起来很多，不代表已知关键文献都被找到。研究者真正需要知道三件
事：覆盖率的分子分母是否来自可核对的参考集；每一条漏检是哪一次查询、哪一个字段、哪
一个来源、哪一个时间窗造成的；补检之后遗漏是否真的下降、残余遗漏是否有解释。现有
Agent 常见四种失效——**用检索结果反推分母**（覆盖率自然接近满分）、**把没找到当不相关**
（未命中被从清单里删掉）、**归因泛泛**（只写“数据库覆盖不足/关键词不好”）、**补检空转**
（换同义词重跑、命中集合没有新增却报告遗漏下降）。

**为什么值得做**：系统综述/指南修订/检索策略审计都要能回答“我们漏了什么、为什么漏、
补检值不值得继续”。如果覆盖率分母可以随便定义、漏检归因落不到具体查询、补检没有边际
收益核算，那么覆盖率报告只是看起来专业，不能进入真实研究流程。本课题正好聚焦已知集
构建、覆盖率计算、漏检分类和补充检索，评测明确考察“参考集对齐、归因成立、补检真实
减少遗漏、可独立复算”。

**边界**：不做实时数据库接入、不读全文、不做系统综述正式纳排、不宣称全局覆盖率或全球
新颖性；只使用组织方本地导入状态（真实 Crossref/EuropePMC/publisher 响应与保留参考图
由输入提供）。

## 好作品

**入口**：`SKILL.md`（合法 `name`/`description` frontmatter；四种失效的对应机制、不可
违反规则、运行契约、Step 0–8 命令、输入映射与容错、限制）。

**文件清单**（`outputs/` 只含文本；运行时在 `/app/work` 与 `/app/output` 写产物）：

| 目录 | 内容 |
|---|---|
| `SKILL.md` | 主流程、口径、规则、命令与异常处置 |
| `scripts/probe_env.py` | 输入盘点与环境探测 |
| `scripts/qslib.py` | 标识符/标题/作者/年份归一化、术语切分、匹配函数、状态累计 |
| `scripts/ingest.py` | 自动识别（可跨文件聚合 states）参考集/查询/记录/状态；字段别名；`mapping.json` 覆盖；`ingest_report.json` |
| `scripts/refset.py` | 去重（标识符→标题+年份）、不可用/排除处理、标识符冲突标记、`set_id`+`sha256` 冻结；**拒绝由检索结果反推分母** |
| `scripts/coverage.py` | 逐状态匹配（identifier/title_exact/title_fuzzy/adjudicated）、覆盖率、命中矩阵、首命中来源/查询归因、去重候选列表 |
| `scripts/gaps.py` | 逐状态漏检分类（7 类）、具体证据（查询/字段/时间窗/来源/术语/标识符）、`why`/`next_action`、override 校验、暂态/残遗漏检 |
| `scripts/supplement.py` | 补检迭代边际收益（added_records/added_hits/marginal_hit_rate/coverage before→after）、停止判据、后续查询计划校验（未执行 vs 已执行） |
| `scripts/export.py` | 生成 `coverage_report.md`、全部 JSON 与 `result.json`，自动跑输出门禁 |
| `scripts/validate.py` | 从输入+冻结参考集重算覆盖/命中/归因/补检；核对报告数字、输出一致性与契约字段 |
| `scripts/selfcheck.py` | 自造 2 状态合成案例端到端自检（76 项断言，8 组负例） |
| `reference/` | 方法口径、归因 schema、输入映射与字段别名、交付物/门禁、质量清单 |
| `templates/` | 参考候选、人工裁决、归因 override、补检计划模板 |
| `examples/` | 合成输入（11 参考/2 状态/4 查询/26 记录 + 裁决/override/计划）与完整示例输出（明确标注示例） |

**关键设计（对照四种失效与评分点）**：

- **分母独立且冻结**：参考集只能来自已知相关集/综述/指南/参考图，`refset.py` 以
  `E_REF_DENOMINATOR_FROM_RESULTS` 拒绝由结果反推；去重合并、不可用（撤稿/无法获取）
  与排除项单列，不进入分母；`sha256` 冻结防止事后修改。
- **命中可核验**：每条 hit 必须指向真实存在的记录并给出方法（identifier/title_exact/
  title_fuzzy/adjudicated）；标题变体用 `adjudications.json` 人工裁决并写理由；
  `coverage.json` 记录公式与分子分母，`hit_matrix.json` 给出参考×状态×记录矩阵。
- **归因落到具体查询/字段/时间窗/来源/标识符**：`gaps.py` 依据实际执行的查询计算
  `missing_terms`、`overlap_ratio`、`queries_checked`、`date_windows`、`fields`、
  `sources`、`ref_identifiers/invalid_identifiers`；`why` 写出具体证据；`next_action`
  给出要加的术语/字段/时间窗/来源/标识符修补；`not_retrieved_unknown` 必须人工复核；
  override 需具体证据且保留自动计算的 `computed_category`。
- **补检不空转**：只有**新增导入记录**带来**新增命中**覆盖率才上升；每轮记录
  `added_records/added_hits/marginal_hit_rate/coverage_before→after` 与新命中明细
  （ref←query/source）；零新增记录/零边际增益被标记；停止规则 5 条；
  未执行的计划只能标 `proposed_not_executed`，标 `executed` 必须有输入查询日志为证。
- **可独立复算**：`validate.py` 从 `inputs.json` + 冻结参考集 + 裁决重算所有命中/覆盖/
  漏检/补检，并与导出文件逐项比对（导出后篡改 JSON 也会被字节比对拦截）；报告中必须
  出现最终覆盖率、分数、每条残遗漏检的 ref/类别、每轮覆盖率变化。
- **诚实的边界**：`remote_search_performed:false`、`status.json` 分列 completed /
  not_completed / 冲突 / 不可用 / 空查询 / 缺失元数据 / 限制；不补造记录，不把未命中
  当不相关，不把计划写成已完成。

**怎么用（最小示例）**：

```bash
python3 scripts/ingest.py   --input /input --work /app/work
python3 scripts/refset.py   --work /app/work
python3 scripts/coverage.py --work /app/work
python3 scripts/gaps.py     --work /app/work        # Agent 可写 attribution_overrides.json
python3 scripts/supplement.py --work /app/work      # Agent 可写 supplement_plan.json
python3 scripts/export.py   --work /app/work --outputs /app/output
```

适用条件：输入包含参考集（或可从综述/指南/参考图整理）与查询/记录及（可选）多个导入
状态；无第三方依赖、不联网。限制：上限依赖输入的完整性与参考集质量；不执行远程检索；
标题模糊匹配阈值是启发式，需配合人工裁决；建议查询未执行前不得声称覆盖提升。

## 好效果

**本地可复现证据（合成案例，非平台分数）**：

```bash
python3 outputs/scripts/selfcheck.py --work work
# RESULT: PASS (76/76 checks)
```

合成案例（自造，**非隐藏/正式案例**）：11 篇已知相关文献（10 篇合格 + 1 篇 retracted），
2 个组织方本地导入状态，4 条查询，26 条记录，1 条人工裁决（R007 标题变体），1 条归因
override（R011 仅在 Scopus 索引），1 条补检计划。

- 覆盖率：state-1 **6/10 = 60.0%** → state-2 **8/10 = 80.0%**（补检新增 8 条记录 → 2 条
  新命中，边际命中率 0.25）；命中路径覆盖 identifier（R001/R002 等）、title_fuzzy
  （R006 “Thermostable biocatalysts: a review”）、adjudicated（R007）。
- 漏检归因：state-1 R004 `synonym_or_term_gap`（缺 `thermophilic/esterase/catalysis`）、
  R008 `time_window_cutoff`（查询 2015–2024 排除 2014）→ state-2 补检解决并记入
  `resolved_later`；最终残遗漏检 R009 `record_identifier_anomaly`（无效 DOI）与 R011
  `source_not_indexed`（override；自动回退类别 `synonym_or_term_gap` 保留）。
- 补检/停止：迭代 1 轮，`coverage 60.0% → 80.0%`；停止码 `no_further_local_state`
  （无更多本地导入状态），Q5（Scopus）作为计划列出但**未执行**。
- 76 项断言覆盖：输入聚合（跨两个 state 文件）、参考集冻结与不可用处理、分状态覆盖、
  命中方法、首命中归因、候选去重、逐条漏检证据与 next_action、暂态/残余区分、补检
  边际收益、停止判定、建议查询未执行标注、报告数字、`result.json` 契约字段、
  `remote_search_performed:false`。
- 8 组负例全部被拦截：由检索结果反推分母、伪造 coverage 数字、泛泛/无证据漏检归因、
  补检假增益、未执行计划标成 executed、报告声称不同覆盖率、导出后篡改 hit matrix、
  空参考集。

**相对基础 Agent 的改进（由平台在固定 3 案例 × 3 次重复上判定，本提交不声称分数）**：
基础 Agent 容易把检索结果当分母、把未命中从清单里略过、把漏检归因写成“数据库没收录/
关键词不够”、补检后直接报“遗漏下降”；本 Skill 用冻结参考集固定分母、用重算校验覆盖
率、用具体证据约束归因、用新增记录/新增命中核算补检收益，并把未执行计划与已完成结果
严格分开。平台按“实际效果 / 使用增益 / 创新增益 / 可靠体验 / 生态贡献”与 GitHub 公开
链接评分；本提交**尚未在平台运行，无任何 benchmark 分数**，不编造对照结果。
