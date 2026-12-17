---
name: methods-statistics-review
description: 研究方法与统计审查：对论文/科研稿件做研究设计、变量定义、统计方法、样本量与检验效能、结果报告五面审查，逐条给出原文位置（段落号/表号）+ 逐字引文、缺陷类型（事实错误/统计错误/方法缺陷/论证跳跃/证据不足/报告缺口/规范/建议/待复核）、与性质相称的严重度和可执行修改建议，输出结构化审查单 result.json。适用于 methods and statistics review、statistical review、paper quality audit、审稿式方法学审查、统计报告核查、样本量与效能审查。
---

# 研究方法与统计审查：发现问题，也给出证据

把「稿件全文 + 审查要求/输出契约」变成一份**可交给作者逐条回复的审查单**：
每条问题有位置（段落/表/图）、有逐字依据、有类型、有与缺陷性质相称的严重度、有
可执行的修改建议；**"作者没报告"与"作者做错了"分开**；无法确认的写"待复核"；
没有问题的检查面写"未发现"，不硬凑。

核心做法：**按五个检查面逐面扫描 → 建数值/统计账本 → 交叉核对（摘要/正文/表）
→ 逐条写 finding 并绑定原文 → 用脚本门禁校验引文、定位、类型-证据一致性**。

## 何时使用

触发条件（满足任一）：

- 输入是一篇论文/稿件（全文或段落），要求做方法学、统计、样本量/效能、结果报告
  审查，或"审稿式"质量审查、找方法/统计缺陷、核对报告规范性；
- 任务带 `output_contract`（要 `findings`/`issues`/审查单等结构化输出）；
- 要判断某条结论是否被设计/统计支持、数值是否一致、样本量是否足够。

反例（不要用）：写审稿意见/录用决定（不替用户做投稿决策）；文献检索与综述；
翻译/润色；数据重新分析（没有原始数据）；纯格式排版检查。

## 不变量（任何一步都不能破）

1. **只审稿件有的内容**：不假想未报告的实验/方法/统计，不替作者补数据；材料缺失
   → `evidence_gap` 或 `to_verify`，不是"作者做错了"。
2. **位置 + 依据**：每条 `confirmed` 的 `fact_error`/`statistical_error`/
   `methodology_error`/`norm_issue`/`argument_gap` 必须给 `paragraph_id` + **逐字
   连续** `quote`（能在该段原文子串匹配；无省略号/拼接/改写）。
3. **类型与证据一致**：`evidence_gap`/`reporting_gap`（没报告）要有 `absent_evidence`
   （检索范围+理由）或引用作者自述没做的原句，并写 `needed_evidence`；`to_verify`
   要有 `needed_evidence`；`suggestion` 只能是建议（severity info/minor）。
4. **严重度与性质相称**：critical=主结论失效；major=实质削弱/外推过度；minor=局部；
   info=建议。不一律"重大缺陷"，不把硬伤写成建议。校准表见 `reference/severity_and_types.md`。
5. **不硬凑/不误报**：可接受做法（单次预设检验不校正、非参数检验、基线 p 值、
   未套 CONSORT 清单但条目齐全…）不报；同一根因不拆多条；没发现的检查面写"未发现"。
6. **可执行**：每条 finding 有 `basis`（方法学/统计规则）与 `revision`（作者照着能改）。
7. **契约优先**：`case.json` 的 `output_contract` 列出的顶层字段必须都出现在
   `result.json` 顶层且非空；契约字段名不同时按 `reference/output_contract.md`
   "契约适配"处理。
8. **交付真实文件**：`/app/output/result.json` 实际写出并通过 `validate_result.py`；
   `input_error` 要有 `error` 字段且不硬答。

## 输入契约（`/input/case.json` + `/input/task.md`）

- 标识：`case_id`、`paper_id`、`material_version`（原样回填）；
- 材料：`paragraphs[]`（`paragraph_id` + `text`，可能带 `section`/`kind`），或
  `sections`/嵌套 `manuscript`；也可能只给 PDF/文本文件；
- 任务：`task`/`instructions` 文本，及 **`output_contract`**（必读！决定输出字段与
  额外产物）；
- 可能的问题清单 `questions[]`/`review_facets`（照做，不增不减）。

`scripts/caseio.py` 自动发现段落/标识/契约字段；若只有一份长文本，会按空行切块；
若段落来自 PDF 抽取，先按"仅 PDF 时"处理（见下）。

### 仅 PDF / 纯文本材料时

1. 用运行时提供的 PDF 文本工具（或 `pdftotext`，若存在）抽取文字到
   `/app/work/extracted.txt`，保留页码/章节标题行（如 `=== page 3 ===`、`2. Methods`）。
2. `python3 "$SKILL/scripts/augment_case.py" --case /input/case.json --text /app/work/extracted.txt --out /app/work/case.json`
   得到带 P1..Pn 段的 case 视图；之后所有脚本用 `--case /app/work/case.json`。
3. 抽取失败/扫描件无文字层 → `status: "partial"` 或 `input_error`，在 `coverage`/
   `summary.not_checked` 写明未审部分，**不凭题目标签猜内容**。

## 输出契约（`/app/output/result.json`）

默认结构（完整字段规则见 `reference/output_contract.md`）：

```json
{
  "case_id": "...", "paper_id": "...", "material_version": "...",
  "status": "completed | partial | input_error",
  "findings": [
    {
      "finding_id": "F1",
      "facet": "research_design | variable_definition | statistical_methods | sample_size_power | results_reporting | fact_check | citation_support | argument_chain | academic_norm",
      "type": "fact_error | statistical_error | methodology_error | argument_gap | evidence_gap | reporting_gap | norm_issue | suggestion | to_verify",
      "severity": "critical | major | minor | info",
      "status": "confirmed | to_verify",
      "confidence": "high | medium | low",
      "location": {"section": "3.1", "paragraph_id": "P7", "table": "Table 2"},
      "quote": "<逐字连续引文，8–600 字符；evidence_gap 可为空>",
      "issue": "<哪一段/哪张表/哪一句，错在/缺什么>",
      "basis": "<方法学/统计/报告规则依据>",
      "revision": "<可执行的修改建议>",
      "needed_evidence": "<evidence_gap/to_verify：要作者补什么>",
      "absent_evidence": {"searched": "<读了哪些段/检索了什么>", "note": "<为何判断未报告>"}
    }
  ],
  "summary": {"overall": "pass | issues | needs_review",
              "checked_facets": ["..."], "not_checked": ["..."],
              "counts": {"critical": 0, "major": 0, "minor": 0, "info": 0}, "notes": "..."},
  "coverage": {"read_sections": ["P1–P9"], "unread_sections": ["..."], "notes": "..."}
}
```

外加 `output_contract` 要求的任何顶层字段（如 `revision_list`、`audit_report`、
`overall_status`…）与额外文件（写 `/app/output/<契约文件名>`）。

## 工作流（按顺序执行，不要跳步）

```bash
SKILL=/skills/weekly-skill; W=/app/work; mkdir -p "$W" /app/output
```

### Step 0 — 侦察与读题（约 5% 预算）

```bash
python3 "$SKILL/scripts/inspect_case.py" --case /input/case.json --work "$W"
```

读完整 `case_digest.md`：标识、**output_contract 字段清单与原始契约**、task、
问题/facets、段落索引。把 `output_contract` 要求抄成清单（放 `$W/contract.md`）：
要哪些顶层字段、哪些额外文件、每条 finding 要哪些字段、有无排序/ID 要求。

### Step 1 — 通读稿件（关键章节全文，不是只 grep）

按 section 读：摘要、方法（设计/对象/变量/统计/样本量）、结果（含表格文字）、
讨论/结论；`kind=table_text` 的段要整段读。读的时候建**三张账本**（写
`$W/ledger.md` 或 $W/*.json）：

1. **设计账本**：设计类型、随机/分配、盲法、对照、入排、主要终点、注册；
2. **统计账本**：每个主要比较的检验、n、效应量、CI、p、统计量/df、单双侧、
   多重比较、缺失处理；
3. **数值账本**：n、分子/分母、百分比、均值±SD/SE、单位在摘要/正文/表格/图
   出现的位置——用于交叉核对。

工具（定位用，不替代通读）：

```bash
python3 "$SKILL/scripts/search_evidence.py" --case /input/case.json --query "随机 盲法 对照" --context 1
python3 "$SKILL/scripts/search_evidence.py" --case /input/case.json --query "样本量 效能"
python3 "$SKILL/scripts/stats_scan.py" --case /input/case.json                 # p/CI/n/%/检验/设计/多重比较/效能/缺失...
python3 "$SKILL/scripts/stats_scan.py" --case /input/case.json --tag power --tag multiplicity --tag missing
python3 "$SKILL/scripts/stats_scan.py" --case /input/case.json --numbers     # 所有数值+上下文，用于对表
```

`stats_scan` 的句子带段落 id；**引用前必须回原段核对全文**（句子里可能截断）。

### Step 2 — 逐面检查（用 `reference/review_framework.md` 的清单）

对五个检查面逐个过：**研究设计 / 变量定义 / 统计方法 / 样本量与效能 / 结果报告**，
再按任务要求补充 `fact_check` / `citation_support` / `argument_chain` / `academic_norm`。
每个可疑点用下面的判定流程归类（详见 `reference/severity_and_types.md`）：

```
可疑点
 ├─ 原文有陈述/数值，且内部矛盾或与设计/统计规则冲突 → confirmed *_error/argument_gap（必须 quote）
 ├─ 原文有陈述，但判断依赖未报告的信息           → to_verify（needed_evidence）
 ├─ 原文没有任何相关陈述，而它是评估主结论所需     → evidence_gap/reporting_gap（absent_evidence + needed_evidence）
 └─ 只是可选改进项                               → suggestion（info/minor）
```

**交叉核对清单（高价值，别漏）**：

- 摘要 vs 正文 vs 表格的样本量、分子/分母、百分比、p 值、CI、单位、显著性措辞；
- "significantly/no difference/trend" 与 p 值、CI（是否跨 0/1）是否一致；
- 检验是否与数据结构匹配（独立/配对/重复测量/多组/聚类/生存）；
- 主/次要终点、亚组、多组比较是否校正或说明探索性；
- 样本量/效能计算是否存在，样本量与结论（尤其阴性/边缘显著）是否相称；
- 结论范围是否与设计/人群/偏倚控制相称；
- 缺失/失访/流程图；SD vs SE；单双侧与 CI 构造；
- 引用支持（若材料含参考文献，仅核对给定范围内能核对的）。

### Step 3 — 写 findings（每条一格）

每条 finding 写全：`facet/type/severity/status/confidence/location/quote/issue/basis/
revision`（+ `needed_evidence`/`absent_evidence`）。要求：

- `location`：段落 id + section/表号；表内数值问题写 `table` 并引含表头/条件的那段；
- `quote`：从原文逐字复制连续片段（8–600 字符），含关键词/数字；
- `issue`：具体到"哪一段/表哪行/哪句"，说清是矛盾、方法错误还是未报告；
- `basis`：写方法学/统计依据（如 CONSORT 条目、检验与数据结构匹配、多重比较、
  ITT、随机化/分配隐藏、效应量+CI），不写空话；
- `revision`：作者照着能改的具体动作；
- `severity`：按 `reference/severity_and_types.md` 校准；
- 同一根因合并为一条（`issue` 列多处位置），不拆条刷数量

### Step 4 — 汇总与排序

- `summary.checked_facets`：实际检查过的面；`not_checked`：未查的面及原因；
- `summary.overall`：有 critical/major → `issues`；只有 confirmed minor/info → `issues`；
  全为 to_verify 或无法确认 → `needs_review`；无发现 → `pass`；
- `coverage.read_sections` 覆盖实际读过的章节；`unread_sections` 写原因；
- 若契约要 `revision_list`：按 severity 排序（critical > major > minor > info），
  每项 `{finding_id, priority, revision}`（priority 用 high/medium/low 对应
  critical/major → high、minor → medium、info → low）。

### Step 5 — 写草稿 `/app/work/review_draft.json`

draft 顶层包含：`findings`、`summary`、`coverage`、`status`、契约要求的其他字段
（如 `revision_list`、`output_contract` 回显），外加 `skill` 字段（构建器会补
`case_id` 等标识与默认值）。

### Step 6 — 构建与门禁

```bash
python3 "$SKILL/scripts/build_result.py" --case /input/case.json \
  --draft "$W/review_draft.json" --out /app/output/result.json
python3 "$SKILL/scripts/validate_result.py" --result /app/output/result.json --case /input/case.json
```

- 有 ERROR 时 `build_result.py` 返回非 0 并把草稿写到 `result.json.partial`——**改
  draft 重跑**，不要交 partial 文件。
- 常见报错与修法见 `reference/quality_checklist.md` 末表：引文不是逐字子串 → 回原段
  复制/改段落 id；confirmed error 缺 quote → 补 quote 或改 `evidence_gap`/`to_verify`；
  `output_contract field X missing` → draft 顶层加 X；`to_verify/evidence_gap requires
  needed_evidence` → 补"要作者提供什么"；`suggestion should be info/minor` → 改类型
  或降 severity。
- WARN 逐条看（severity 校准、overall 一致性、缺定位/confidence）。
- 契约还要求额外产物 → 在 `/app/output/` 写出（如 `audit_report.md`），并在
  `coverage.notes` 或 summary 里注明已生成。

### Step 7 — 交前复核

按 `reference/quality_checklist.md` 逐项勾：契约字段齐全、每条 confirmed error 的
quote 校验通过、类型/严重度校准、五面覆盖、数值一致性核对过、无编造、`RESULT: PASS`。

## 异常处理

| 触发 | 预期行为 |
|---|---|
| `/input/case.json` 缺失/非法 JSON | `status="input_error"` + `error` 说明；findings 为空；`coverage.notes` 记录；仍写 result.json |
| 材料只有 PDF/扫描件 | 先按"仅 PDF 时"抽取文字；失败 → `partial`/`input_error`，`not_checked` 写明，不猜 |
| 段落缺 id | 用 `caseio` 生成的 `P1…`，在 `coverage.notes` 说明 |
| `output_contract` 字段名不认识/很怪 | 保留本规范字段 + 按契约名复制/映射（`reference/output_contract.md` §契约适配）；无法满足的字段在 summary 说明 |
| 稿件缺页/表格文字缺失 | 只审可见部分；缺失相关内容标 `to_verify` 或 `partial` + 原因；不假设缺失内容 |
| 任务只要某个检查面 | `summary.checked_facets` 如实只列检查过的面，其余放 `not_checked` |
| 预算/时间将尽 | 先保证 result.json 可解析且关键 findings 完整；未审面放 `not_checked`，`status="partial"` |
| 稿件无可报问题 | `findings=[]`、`summary.overall="pass"`、在 notes 写明检查过的面——不硬凑问题 |
| 数值矛盾无法判断哪处对 | 两处都引用，issue 写"不一致，无法判断哪处正确"，severity 按对主结论的影响，不擅自选边 |

## 脚本与资源

| 文件 | 作用 |
|---|---|
| `scripts/caseio.py` | 容错读取 case：段落/标识/契约字段/任务；长文本自动切块 |
| `scripts/inspect_case.py` | 生成 `case_digest.md`（契约字段、task、段落索引）与 `case_meta.json` |
| `scripts/augment_case.py` | 把 PDF/文本抽取结果切成 P1..Pn 并合并进 case 视图 |
| `scripts/search_evidence.py` | 中英方法学/统计词表 + 正则检索，带上下文 |
| `scripts/stats_scan.py` | 句子级扫描 p/CI/n/%/均值±SD/检验统计量/效应量/显著性/设计/多重比较/效能/缺失/回归/报告规范；`--numbers` 数据账本 |
| `scripts/build_result.py` | draft → result.json：合并标识、补默认值、调用校验、保留契约字段 |
| `scripts/validate_result.py` | 严格门禁：契约字段、finding 类型/严重度/状态、定位、逐字引文、type-证据一致性、summary/coverage |
| `scripts/selfcheck.py` | 合成样例端到端自检（2 正例 + 5 负例） |
| `reference/review_framework.md` | 五检查面 + 附加审查面的看什么/怎么判/常见误判 |
| `reference/severity_and_types.md` | 类型定义、严重度分级与校准、"未报告 vs 做错"判定流程、可接受做法清单 |
| `reference/output_contract.md` | 结果字段逐项规则、ERROR/WARN、契约适配 |
| `reference/quality_checklist.md` | 交前勾选清单 |
| `examples/*.json` | **合成**最小示例（虚构肺炎理疗试验，审查单 9 条）；标明示例 |

只依赖 Python 3.12 标准库；不联网；不写评分目录；不读取 `/input` 之外的稿件内容。

## 最小调用示例（合成素材，非正式案例）

```bash
python3 "$SKILL/scripts/inspect_case.py" --case examples/sample_case.json --work /tmp/rv
python3 "$SKILL/scripts/stats_scan.py" --case examples/sample_case.json --tag p
python3 "$SKILL/scripts/build_result.py" --case examples/sample_case.json \
  --draft examples/sample_draft.json --out /tmp/rv/result.json
# → examples/sample_result.json：P1 p=0.06 却写 significantly（statistical_error）、
#   P3 交替分配非随机（methodology_error）、P4/P5 终点未盲、P6 无效能计算（evidence_gap）、
#   P7 vs P8 分母 21/28 vs 21/30（fact_error）、P1 vs P7 p=0.06 vs 0.006（fact_error）、
#   P9 外推所有患者（argument_gap）、P8 缺检验统计量（suggestion）、缺流程图（to_verify）
```

**它是自拟示例，不是平台隐藏案例的审查结果。**

## 适用边界与已知限制

- 审"稿件文本"层面的方法与统计报告；不重做原始数据分析（无个体数据）；不替用户
  做投稿/录用决定；不做文献检索、翻译润色。
- 引文校验只保证"逐字出现在该段"，不保证"该段足以支持该判断"；语义判断靠
  `review_framework.md` 与人工复核。
- 数值账本/交叉核对由 agent 按清单完成（脚本只做定位与抽取）；复杂表格（合并
  单元格、跨页表）可能需人工读原表。
- `output_contract` 字段名若极端自定义（无标准字段名提示），需按
  `reference/output_contract.md` 适配；无法识别的必填字段会在校验时报 ERROR 提醒。
- 中英文词表覆盖常见方法学/统计术语；冷门领域术语可直接在 `--query` 给英文。

## 版本

`methods-stats-review/1.0`（2026-12）。改字段或脚本时同步升版本并在 README 记录。
