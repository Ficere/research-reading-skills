---
name: systematic-literature-screening
description: Evidence-preserving systematic literature search and screening for a finite record snapshot — documents the search protocol and versioned eligibility criteria, consolidates duplicates only on identifier/title+author+year evidence (preprints vs published versions with merge basis), screens every record twice independently with criterion reason codes and verbatim title/abstract evidence, classifies and adjudicates disagreements (never by majority), reconciles every stage count in an audit ledger, and emits a structured result.json plus protocol, criteria, dedup, screening, conflict and human-review files. Use when asked to search/screen records for a systematic/scoping review, run title-abstract screening, deduplicate exported records, arbitrate two annotators, or audit how N records became M included.
---

# 系统性文献检索与纳排筛选（可复核的题录筛选闭环）

把一个有限题录快照变成**每一步都能对上数、每条判断都有理由码和原文依据**的筛选结果：
检索协议与版本化标准 → 去重（保留合并依据）→ 全量双人独立纳排 → 分歧分类与仲裁
→ 计数闭合与审计日志 → 待人工确认清单。**不补造文献，不声称全库召回，不把模型判断当最终科学结论。**

## 何时使用

- 「按纳入/排除标准筛这批文献」「做标题摘要筛选」「去重并说明合并了哪些」「两位标注者
  有分歧怎么定」「从 1832 条到 47 条怎么来的」「更新标准后重新判定所有记录」「把题录
  导入后导出带理由码的标签」。
- 输入：`/input/case.json`（研究问题、纳入/排除标准、检索式、导出的题录记录——可能在一个
  或多个库/文件中）与 `/input/task.md`，以及 `/input` 下其他题录/说明文件
  （JSON / JSONL / CSV / TSV / TXT / MD / PDF/DOCX 可先抽取为文本）。
- 输出：`/app/output` 下 `search_protocol.md`、`search_log.json`、`criteria.json`、
  `dedup_report.json`、`screening.json`、`screening.csv`、`conflicts_report.json`、
  `conflicts_report.md`、`adjudication_report.json`、`audit_log.json`、`human_review.json`、
  `omissions.json`、`evidence.json`、`result.json`。

**不适用**：全文精读质量评价、数据提取、Meta 分析、论文写作、替代研究者作最终科学判断；
不实时联网检索（只处理给定快照）。

## 不可违反的规则

1. **只认输入里的题录与标准**：标题、摘要、作者、年份、DOI/PMID、语言等逐字来自输入；缺失
   就记缺失，不补全、不编造引用，不把领域常识当成记录内容。
2. **有限快照，不虚构检索**：输入没有的检索式/库/日期不编造；协议里写「not specified in
   input」；不声称全球召回或检索过未提供的数据库。
3. **每条记录都要有判断**：去重后的每条题录恰好一条最终判定（`include`/`exclude`/`refer`），
   不允许漏筛；判定必须有 `reason_code` 与 `evidence`（原文片段，逐字可查）。
4. **理由码对齐当前标准版本**：排除必须引用一条排除标准 id 作为 `reason_code`；纳入用
   `reason_code=INC` 并在 `criteria_met` 列出满足的纳入标准 id；无法判断/分歧未决用
   `REFER` 并写 `note`。**不得发明标准外的理由码**。
5. **去重必须有依据**：只有标识符相同（DOI/PMID/arXiv）或「标题高度相似 + 至少一位共同
   作者 + 年份相容」才合并；预印本与正式版合并要标 `D4_preprint_published_version`；
   证据不足的相似记录**不合并**，列 `possible_duplicates` 交人工。禁止只凭标题相似合并。
6. **双人独立 + 不按多数**：两轮判断必须独立；分歧逐条仲裁，引用标准 id + 原文片段 +
   理由。**禁止用平均分、多数票或「取其中一人」直接定稿**；未决则 `refer` 并标
   `escalated` 交人工。
7. **标准漂移零容忍**：所有判定必须用当前 `criteria_version`。标准一旦修改，**重判全部
   记录**（不是只判新增），版本与变更写入 `change_records`；`audit_log.json` 的
   `version_audit.all_current` 必须为 true。
8. **计数闭合**：`识别数 = 唯一数 + 去重移除数`，`唯一数 = 已筛数`，`已筛数 = 纳入 + 排除
   + 转人工`。每一步的输入/输出条目数、操作人、时间、依据文件写入审计日志。
9. **人工最终确认**：所有 `include` 都是**待研究者确认**的暂定纳入；`refer`/升级分歧/
   未合并的疑似重复/仅凭标题的判断必须进 `human_review.json`。
10. **诚实状态与局限**：材料缺失、摘要为空、元数据矛盾、标准缺省、解析失败、超时，都要在
    `missing_info`、`uncertainties`、`omissions.json`、`result.json.status` 中如实写明。
11. **不提交预制答案**：3 个固定案例各自从真实输入运行；Skill 只给流程、规则与脚本。

## 运行契约

| 项 | 约定 |
|---|---|
| Skill 目录 | `/skills/weekly-skill`（`SKILL.md`、`scripts/`、`reference/`、`templates/`、`examples/`） |
| 输入 | `/input/case.json`、`/input/task.md`、`/input` 下题录/标准/检索说明等 |
| 工作目录 | `/app/work`（中间件）；输出目录 `/app/output` |
| 预算 | 64 次模型请求、900 秒、单次响应 ≤16384 token；先落盘可交付结果再迭代 |
| 依赖 | 仅 Python 3 标准库；不联网；文本资源 ≤50 文件、≤500KB/文件、≤2MB、无符号链接 |
| result.json | 必含 `case_id` + `output_contract` 每个字段（若输入给出）+ `status`/`counts`/`included_records`/`sources`/`evidence`/`uncertainties`/`missing_info`/`change_records` |
| 状态 | `ok`（闭合且无质量错误）｜`partial`（有产出但计数不闭合/标准版本不一致/有质量错误）｜`failed`（无题录或无判定） |

## 工作流（按顺序，命令可直接复制）

```bash
SKILL=/skills/weekly-skill; W=/app/work; O=/app/output; I=/input
mkdir -p "$W" "$O"
```

### Step 0 — 侦察与规范化（1–2 步）

```bash
python3 "$SKILL/scripts/discover_input.py" --input "$I" --work "$W"
```

自动做：扫描 `case.json` 与所有 JSON/JSONL/CSV/TSV，找出题录列表（支持 `records`、
`exports[].records`、多库导出、独立题录文件等形状），抽出研究问题、纳入/排除标准
（含版本）与检索式，写出 `input_map.json`、`records_norm.json`、`criteria.json`、
`queries.json`、`output_contract.json`。

**必须核对输出**（1 次 read）：

- `CASE_ID`、`RECORD_SOURCES` 与 `RECORDS_TOTAL` 是否覆盖全部导出；
- `CRITERIA` 的纳入/排除条数、版本与来源；若 `fallback_defaults=True`（输入没有结构化
  标准），去 `task.md`/材料里找真实标准，改 `criteria.json`（保留版本与 hash 更新）后**重跑
  Step 1/2**；找不到就把缺省标准作为显式假设写进 `run_notes.json` 与报告；
- `QUERIES` 是否为输入真实检索式；没有就保持为空，不补造；
- `OUTPUT_CONTRACT` 有哪些字段（未给出时用默认交付物）。

若自动识别漏了题录（例如记录嵌在特殊结构/文档里），按 `templates/records.template.json`
手工写 `$W/records_norm.json`（每条含 `id/title/abstract/authors/year/venue/doi/pmid/arxiv/
language/type/source_exports/source_refs/raw`），标准/检索式同理可手写；然后执行 Step 2。

### Step 1 — 写协议与标准（可选但推荐）

如果输入的标准/检索式需要补充说明（研究问题、字段、日期、语种、限制、与标准的对应），
把补充信息写进 `$W/run_notes.json`（见 `templates/run_notes.template.json`）：
`research_question`、`limitations`、`uncertainties`、`missing_info`、`change_records`。
**标准内容的任何修改**都要更新 `criteria.json` 的 `version`/`hash` 并记录到
`change_records`；修改后所有记录必须按新版本重判。

### Step 2 — 去重（保留合并依据）

```bash
python3 "$SKILL/scripts/dedup.py" --work "$W"
```

读 `dedup.json`：`D1` 同 DOI、`D2` 同 PMID/arXiv、`D3` 标题+作者+年份、`D4` 预印本/
正式版；`possible_duplicates`（不合并，交人工）与 `metadata_conflicts`（如同 DOI 标题
无关、标题几乎相同但作者完全不重叠）。**检查合并是否符合常识**；如发现误并/漏并，改
`records_norm.json` 的标识符/作者等输入字段或加备注后重跑（不要直接改计数）。

### Step 3 — 第一轮独立筛选（标注者 A）

读 `$W/records_unique.json`（去重后的**全部**题录）与 `$W/criteria.json`，对每条记录写一份
`$W/decisions_A.json`（模板 `templates/decisions.template.json`）：

```json
{
  "annotator": "A",
  "criteria_version": "v1",
  "decisions": [
    {"record_id": "R001", "decision": "include", "reason_code": "INC",
     "criteria_met": ["I1", "I2", "I3"],
     "evidence": [{"field": "abstract", "quote": "逐字复制摘要中的相关片段"}],
     "note": "为什么满足"}
  ]
}
```

- `evidence.field`：`title`/`abstract`/`authors`/`venue`/`year`/`language`/`doi`/`pmid`/
  `arxiv`/`url`/`type`/`tags`/`raw.<原字段名>`；**quote 必须是该记录该字段的逐字子串**
  （空白差异可归一化）。摘要为空且只能凭标题判断时，用 `{"field":"meta","quote":"abstract_missing"}`。
- 排除：`reason_code` = 一条排除标准 id（如 `E3`），`evidence` 引用触发该标准的最小片段。
- 纳入：`reason_code=INC`，`criteria_met` 至少列出一个当前纳入标准 id。
- 无法判断/信息不足/多种标准冲突：`decision=refer`、`reason_code=REFER`、`note` 写清缺
  什么；不要把 refer 强行写成 include/exclude。

校验并落 `screen_A.json`：

```bash
python3 "$SKILL/scripts/validate_decisions.py" --work "$W" --decisions decisions_A.json
```

必须 `RESULT: PASS`；按报错修 `decisions_A.json`（漏记录、错理由码、引文不逐字、标准版本
不一致都会被拒）。

### Step 4 — 第二轮独立筛选（标注者 B）

**独立**完成第二轮：不照抄 A 的结论与理由；可换顺序/只看题录与标准重新判断。写
`$W/decisions_B.json`（`"annotator": "B"`），同样：

```bash
python3 "$SKILL/scripts/validate_decisions.py" --work "$W" --decisions decisions_B.json
```

> **输入自带两位标注者意见时**：把输入中的两份意见原样映射为 `decisions_A.json` /
> `decisions_B.json`（保留原标注者 id 与理由；缺 evidence/`criteria_met` 时用
> `--lenient` 校验并在 `run_notes.json` 记录来源）。它们是**待仲裁输入，不是标准答案**；
> 若只提供一份，则把它作为 A，自己按本标准独立做 B。输入标注为「fixture」的分歧意见同样
> 按此处理，绝不照抄为最终结论。

### Step 5 — 分歧分类与逐条仲裁

```bash
python3 "$SKILL/scripts/conflicts.py" --work "$W" --a screen_A.json --b screen_B.json
```

输出 `conflicts.json`：`decision_conflict`（纳入 vs 排除）、`include_vs_refer`、
`exclude_vs_refer`、`reason_code_conflict`（都排除但理由码不同）、`missing_judgment`；
给出 `agreement_rate` 与每条分歧的 A/B 原文。所有需要仲裁的分歧都要在
`$W/adjudications.json` 中逐条处理（模板 `templates/adjudications.template.json`）：

```json
{"adjudicator": "agent-adjudicator", "adjudications": [
  {"conflict_id": "X001", "status": "resolved",
   "resolved_decision": "exclude", "resolved_reason_code": "E4", "rule_basis": "E4",
   "criteria_met": [], "evidence": [{"field": "abstract", "quote": "逐字片段"}],
   "rationale": "引用标准条文解释为什么用 E4 而不是 E3"},
  {"conflict_id": "X002", "status": "escalated",
   "rationale": "两条标准都可能有依据/题录信息不足，需人工取全文判定"}
]}
```

然后重新运行（带仲裁）：

```bash
python3 "$SKILL/scripts/conflicts.py" --work "$W" --a screen_A.json --b screen_B.json --adjudications adjudications.json
```

规则：`resolved` 必须给决定 + 合法理由码 + 规则依据 + 逐字证据 + 理由；**不能仅凭
「多数/语气/更严格」**；`escalated` 的分歧最终记为 `refer`（`provenance=escalated`）并进
人工清单。输出的 `decisions_final.json` 是唯一最终判定表。

### Step 6 — 审计闭合与组装交付

```bash
python3 "$SKILL/scripts/audit_finalize.py" --input "$I" --work "$W" --output "$O"
```

必须 `FINALIZE: PASS`。它会：

- 计算并校验计数闭合（识别=唯一+移除；唯一=已筛；已筛=纳入+排除+转人工）；
- 校验标准版本一致（`version_audit.all_current`）、理由码合法、每条纳入/排除有证据；
- 生成 `search_protocol.md`、`search_log.json`、`criteria.json`、`dedup_report.json`、
  `screening.json`、`screening.csv`、`conflicts_report.json/.md`、
  `adjudication_report.json`、`audit_log.json`、`human_review.json`、`omissions.json`、
  `evidence.json`、`result.json`；
- 按输入 `output_contract` 字段映射/复制文件，并把每个契约字段写进 `result.json`。

检查：`result.json` 含 `case_id`、`status`、`counts`（`closes=true`）、`included_records`、
`excluded_by_reason`、`conflicts`、`human_confirmation_required`、`sources`、
`uncertainties`、`missing_info`、`change_records`；`human_review.json` 列出所有待人工确认项。
若 `output_contract` 字段名没被识别，`result.json` 会映射到最接近的文件（`outputs` 里有对应关系），
必要时手工复制/改写文件名并在 `run_notes.json` 记录。

### Step 7 — 收尾与异常处置

| 情况 | 处置 |
|---|---|
| 没有结构化标准 | 用 `criteria.json` 的默认标准（`fallback_defaults=true`），去 `task.md` 抄真实标准后重跑；在 `missing_info` 说明 |
| 摘要为空 | 可凭标题/元数据判断时 `evidence.field=meta, quote=abstract_missing`；不能判断则 `refer`，不要编造摘要 |
| DOI/作者/年份缺失 | 记录照实保留；去重只用可得证据；可能的同名研究列 `possible_duplicates`，不强行合并 |
| 语言/编码乱码 | 保留原文并按语言标准判断（`evidence.field=language`）；无法读取的记 `missing_info`，不猜内容 |
| 同 DOI 标题不一致 | `dedup.py` 合并并报 `metadata_conflicts`，进 `human_review.json` |
| 标准版本冲突/中途改标准 | 以当前版本为准，重判全部记录；旧版本判定不得混入最终表；`audit_finalize` 会报版本不一致 |
| 两位标注者僵持 | 不投票、不平均：信息足够就写 `resolved` 仲裁；不够则 `escalated` → `refer` |
| 输入给的是冲突意见 fixture | 当标注者输入处理（`--lenient` 校验），逐条仲裁；fixture 不是期望答案 |
| 材料里没有检索式/库/日期 | 协议写 `not specified in input`；`search_log.json` 记录 `live_search_performed=false` 与覆盖限制 |
| 没有题录/文件不可读 | `discover_input` 提示后检查 `input_map.json`；仍无题录则写空表并让 `audit_finalize` 输出 `status=failed` 的诚实结果，不编造记录 |
| JSON 解析失败 | 读原始文件/用 Python 标准库容错解析，把失败文件与原因写入 `run_notes.json.missing_info` |

### 效率建议（64 请求 / 900 秒内）

- Step 0、2、3 校验、4 校验、5、6 各 1–2 条命令；读 `input_map.json` / `records_unique.json`
  / `criteria.json` 各 1 次（题录多时可只看 `screening` 摘要，不要逐条打印全部）；
- 两份 `decisions_*.json` 各一次 write；仲裁一次 write；不要手写报告——全部由
  `audit_finalize.py` 生成；
- 接近上限时先保证「双人判定 + 分歧全部有 resolved/escalated 处理 + 审计 PASS」，再补细节。

## 本地自检

```bash
python3 "$SKILL/scripts/selfcheck.py" --work /app/work
```

用包内**合成**案例（11 条导出→9 条唯一；含同 DOI 重复、预印本/正式版、相似标题不合并、
两位标注者 2 处分歧含 1 处升级人工、输出契约映射）跑通全流程并测负例（伪造引文、漏记录、
标准漂移、越界理由码、虚假 abstract_missing、缺仲裁、篡改计数）。预期
`RESULT: PASS (35/35 checks)`。

## 文件分工

| 路径 | 作用 |
|---|---|
| `scripts/sclib.py` | 归一化（DOI/PMID/标题/作者）、逐字引文匹配、JSON/CSV 读写 |
| `scripts/discover_input.py` | 扫描输入，抽取题录/标准/检索式/契约 → `records_norm.json` 等 |
| `scripts/dedup.py` | D1–D4 去重聚类、代表选择、可能的重复与元数据冲突 |
| `scripts/validate_decisions.py` | 单标注者门禁：全覆盖、版本、理由码、纳入标准、逐字证据 |
| `scripts/conflicts.py` | A/B 分歧分类、仲裁校验、最终判定（含升级 refer） |
| `scripts/audit_finalize.py` | 计数闭合、版本审计、报告与 `result.json`、契约映射 |
| `scripts/selfcheck.py` | 合成案例端到端 + 负例自检 |
| `reference/decision_rules.md` | 纳排判定、去重、分歧分类与仲裁、版本管理、人工确认规则 |
| `reference/input_shapes.md` | 支持的输入形状与手工兜底写法 |
| `reference/output_contract.md` | 输出文件与 `result.json`/审计字段说明 |
| `reference/quality_checklist.md` | 提交前/运行后质量清单 |
| `templates/*.json` | 判定、仲裁、运行备注模板 |
| `examples/` | 合成案例输入与示例输出（**示例，非正式案例答案**） |

## 限制

- 自动识别按常见字段名/形状；未知 schema 需按 `reference/input_shapes.md` 手工写
  `records_norm.json`，否则会漏记录（脚本会提示，不会编造）。
- 证据校验是「逐字/空白归一化」匹配；引文跨字段拼接或用意译会被拒，需改回原文片段。
- 筛选是标题/摘要层面的模型判断，不是同行评议；所有纳入与升级分歧都需研究者最终确认。
- 计数闭合只保证账面对得上；标准本身的科学合理性由研究者负责。
- 不联网、不执行全文检索、不做 Meta 分析。
