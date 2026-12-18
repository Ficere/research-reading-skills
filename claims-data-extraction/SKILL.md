---
name: claims-data-extraction
description: 从科研论文（PDF/段落/表格/图注/补充材料）按给定字段表抽取结论、数值、单位、统计量、实验条件、比较对象与证据定位：每个 field_id 输出 reported / not_reported / source_conflict / extraction_failed 四态之一，带 verbatim quote 和段落/表格/图注定位，并自动校验引文真实性与完整性。适用于「抽取论文结论与数据」「按 target-fields 抽字段」「文献结论/数值+条件+证据」「extract claims and data from papers with evidence」等请求；输出 field_results.json、result.json、claims.json、uncertainties.json 与 extraction_report.md。
---

# 文献结论与数据抽取：给字段表，也给出原文依据

把一篇真实论文变成**可核对、可复用、每个字段都能回到原文位置**的结构化结果：先按
`target-fields.json` 建字段表 → 通读材料 → 对每个字段定位证据、抄字面值/单位/条件/
比较对象/引文 → 按四态判定 → 校验引文与覆盖率 → 交付 `result.json`。

## 何时使用

- 「按这个字段表从论文里抽结论/数值」「把这篇论文的实验条件和关键指标结构化」
  「每个字段给出原文引用和段落/表格位置」「把摘要/结果/表格/补充材料里的数据抽出来」。
- 输入：`/input/case.json`、`/input/task.md`、`/input/target-fields.json`，以及论文材料
  （PDF 或已抽取的段落/表格 JSON/TXT/CSV 等，放在 `/input` 下）。
- 不适用：只要一段总结/改写（用写作类 Skill）；做新的科学推断（这里只抽取已报告内容）；
  不给定字段表的自由笔记（先用 `field_sheet_template.json` 建字段表）。

## 不变量（任何一步都不能破）

1. **字段表是唯一请求清单**：`target-fields.json` 的每个 `field_id` 恰好一条结果；不改名、
   不增加题面没要求的字段来凑数；字段的 `type`/`unit`/约束照抄。
2. **值必须来自原文**：`reported` 的值与原文**字面一致**；单位、误差、统计量、条件不
   改写、不合并、不"默认换算"；要换算就标 `derived: true` + `calculation`，并保留原单位与引文。
3. **引文必须逐字**：`evidence.quote` 是原文的 verbatim 子串，且能在所引位置
   （`paragraph_id` / `table_id`+`row` / `page` / 图注）解析；不能改标点、不能改写、不能编造。
4. **四态分离，不猜**：`reported` / `not_reported` / `source_conflict` / `extraction_failed`：
   没报告 ≠ 0；读不出来 ≠ 没报告；两处冲突 → 列候选，不擅自选值。
5. **条件与值同源**：数值必须带着它成立的 `experimental_condition`、`comparator`、
   `statistic`（以及时间点/剂量/组别）；字段要求条件时不得缺。
6. **推测不是结论**：含 may/might/could/suggest/可能/提示/推测 的表述 → `claim_kind:
   speculation`（或 limitation），不改写成确定事实。
7. **诚实交付**：材料缺失、字段含糊、时间不够时，为每个 `field_id` 写一条诚实状态与
   原因，先产出 `result.json`，再逐步改进；绝不伪造数据或软件状态。

## 运行契约（以 `/input/case.json` 为准）

- 输入：`/input/case.json`（`case_id`、`output_contract`、`source`、
  `task_specific_interface`）、`/input/task.md`、`/input/target-fields.json`、论文材料。
- 输出（`/app/output/`）：
  - `result.json`：**必须含 `case_id` 与 `output_contract` 的全部键**；默认键为
    `case_id`、`status`（`answered|partial|insufficient_evidence|input_error`）、
    `result`（`{summary, fields}`）、`claims`、`uncertainties`。
  - `field_results.json`（每个 requested `field_id` 一条）、`results.jsonl`（逐行）、
    `claims.json`、`uncertainties.json`、`evidence_map.json`、`extraction_report.md`。
- 工作目录：`/app/work`（中间产物都放这里，别放 `/app/output`）。
- Skill 目录：`/skills/weekly-skill`。脚本只依赖 Python 3 标准库（PDF 文本可选
  `pdftotext` / `pypdf` / `PyMuPDF`；没有时按 Step 1 用运行时 pdf-text 工具）。
- 执行预算：64 次模型请求 / 900 秒 / 每次响应 16384 tokens。**先读小文件、一次建索引，
  不要反复把全文塞进上下文**；每得到一个字段就先落盘，别等全部抽完再写。

## 工作流（按顺序执行，不要跳步）

```bash
SKILL=/skills/weekly-skill; W=/app/work; O=/app/output; mkdir -p "$W" "$O"
```

### Step 0 — 侦察环境（10 秒）

```bash
python3 "$SKILL/scripts/probe_env.py" --work "$W"
```

记下 `modules`（pypdf/fitz/pandas…）、`tools`（pdftotext/tesseract…）与 `input_files`。
`work_writable` 必须为 `true`。

### Step 1 — 读题、读字段表、建证据索引

```bash
python3 "$SKILL/scripts/read_case.py" --input /input --work "$W"
```

输出 `case_model.json`（字段表、`output_contract`、材料清单）和 `evidence_index.json`
（可引用的记录：段落 / 表格行 / 单元格 / 图注，各有稳定 `record_id` 与 `locator`）。

- **完整读 `/input/task.md`、`/input/case.json`、`/input/target-fields.json`**。
  不要只看摘要，也不要等看到 `target-fields` 之前就开始搜关键词。
- 若 `read_case.py` 报 "no target fields found"：通读 task.md，把要抽的字段写到
  `$W/target_fields.json`（格式见 `reference/field_sheet_template.json` 的 `fields`），
  再 `python3 "$SKILL/scripts/read_case.py" --input /input --work "$W" --target-fields "$W/target_fields.json"`。
- 看 `evidence_index.json` 顶层的 `sources[].text_status`：若为 `pdf_text_unavailable`，
  用运行时 **pdf-text-tool**（或 `pdftotext`/OCR）把文本存到
  `$W/sources/<source_id>.txt`（页间 `\f` 或 `[[page=N]]` 分隔），再重跑
  `python3 "$SKILL/scripts/index_sources.py" --input /input --work "$W"`。
  仍无法读出 → 涉及字段写 `extraction_failed`。
- 检索与定位（按需）：

```bash
python3 "$SKILL/scripts/index_sources.py" --work "$W" --search "body weight change 12 weeks" -k 5
python3 "$SKILL/scripts/index_sources.py" --work "$W" --exact "the exact quoted sentence"
```

### Step 2 — 通读材料 + 逐字段定位（本 Skill 的核心，别跳）

按 `reference/extraction_protocol.md` 执行。要点：

1. 先通读全部可用材料，弄清论文类型、各来源（正文/表格/图注/补充材料）与自报口径
   （组别、时间点、剂量、统计量、误差类型）。
2. 对每个 `field_id` 先写"这一字段在找什么"（量 + 单位 + 条件 + 比较对象）。
3. 用 `--search` 找候选 → `--exact` 确认引文 → **读候选的整段/整行上下文** → 确认条件、
   时间点、统计量一致 → 逐字抄 quote。
4. 写 `/app/work/field_results.json`（结构见 `reference/field_schema.md`）：
   `field_id`、`status`、`value`（非 reported 必须 `null`）、`units`、`statistic`、
   `experimental_condition`、`comparator`、`claim_kind`、`evidence{source_id, paragraph_id/
   table_id+row/page, quote}`、`reason`（非 reported）、`candidates`（conflict）。
   - 表格式材料：`paragraph_id` 用 `evidence_index.json` 里表格行/单元格的 `record_id`
     （如 `T1#r2`），或 `table_id`+`row`(+`column`)；quote 用行文本 `a | b | c` 或单元格原文。
   - 结论字段：`claim_kind` 用 `explicit_conclusion` / `limitation` / `speculation` /
     `reported_value` 等，quote 含推测语气时必须标 `speculation`/`limitation`。

### Step 3 — 校验（门禁）

```bash
python3 "$SKILL/scripts/validate_fields.py" --work "$W"
```

必须 `RESULT: PASS`。常见错误与修法：

| 错误码 | 修法 |
|---|---|
| `missing_field` / `duplicate_field_id` | 补齐/去重，每个 requested `field_id` 恰好一条 |
| `reported_without_quote` / `reported_without_location` | 补 verbatim quote 和定位 |
| `quote_not_in_cited_location` / `quote_not_in_sources` | 重新从索引抄原文，或改引正确的 `paragraph_id`/行；不要改引文迁就位置 |
| `numeric_value_without_numeric_evidence` | quote 里必须有该数字的原文；派生值则标 `derived: true` + `calculation` |
| `missing_unit` / `unit_mismatch` | `units` 写原文单位；字段 spec 指定单位时不要静默换算 |
| `missing_condition` / `missing_comparator` | 从原文补实验条件/比较对象；原文没写就在 notes 说明并考虑降级 |
| `nonnull_value_for_not_reported` | 缺失保持 `null`，不许写 0 |
| `bad_status` | 只用四个状态枚举 |

### Step 4 — 组装交付 + 再校验

```bash
python3 "$SKILL/scripts/assemble.py" --input /input --work "$W" --output "$O"
```

只有输出 `RESULT: PASS` 才算完成。它写出 `result.json`（`case_id` + `output_contract`
全部键；`status` 按真实覆盖给 `answered|partial|insufficient_evidence|input_error`）、
`field_results.json`、`results.jsonl`、`claims.json`、`uncertainties.json`、
`evidence_map.json`、`extraction_report.md`。若 FAIL：按 errors 修 `field_results.json`
后重跑 Step 3/4；文件仍会写出（部分交付），但不要声称已通过。

### Step 5 — 收尾

- `ls -l "$O"` 对照 `output_contract` 逐键确认；不往 `/app/output` 放题目没要求的文件。
- 可选：`python3 "$SKILL/scripts/selfcheck.py" --work "$W"` 用合成样例跑通全链路
  （不依赖隐藏案例，确认环境与脚本完好）。
- 不提交/上传任何东西；只交 `/app/output`。

## 关键规则速查

- **reported**：值 + 单位 + 统计量 + 条件 + 比较对象 + verbatim quote + 定位，缺一不可。
- **not_reported**：`value: null` + reason（查过哪些来源）；**不是 0**。
- **source_conflict**：`value: null` + reason + `candidates`（每条带自己的 quote/位置）；
  不要用换算"裁决"科学冲突。
- **extraction_failed**：`value: null` + reason（扫描件无文本层/缺页/损坏/需要 OCR 或人工）；
  "读不出来" ≠ "没报告"。
- **结论分层**：明确结论 `explicit_conclusion`；边界/样本量/未设盲 `limitation`；
  may/suggest/可能/提示 → `speculation`。
- **数值有据**：数值字段的 quote 里必须有那个数字；换算/派生必须标 `derived` + 公式，
  并保留原值与原文单位。
- **引文长度**：通常一整句或一整行（建议 ≥ 12 字符），足以让第二个人独立抽查。

## 环境与降级

- **正常路径**：Python 3 标准库；结构化段落/表格或文本 PDF 直接建索引。
- **PDF 无文本层/无 PDF 库**：`pdftotext` → `pypdf` → `PyMuPDF` 依次尝试；都没有时用运行时
  `pdf-text-tool` / OCR，把文本放 `$W/sources/<source_id>.txt` 后重跑 `index_sources.py`。
- **结构未知的 JSON**：索引器递归把字符串叶子建成记录（`json_path` 作为位置），
  用 `--search` 找到后用其 `record_id` 引用。
- **材料缺失/损坏**：相应字段 `extraction_failed` 并在 `uncertainties.json` 列人工接管点。
- **预算不足**：先为全部 `field_id` 写诚实结果（含 `extraction_failed`），跑
  `validate_fields.py` + `assemble.py` 产出部分交付，再逐个补全。

## 文件分工

| 文件 | 作用 |
|---|---|
| `scripts/probe_env.py` | 探测 Python/PDF 库/CLI 工具/输入文件，写 `env_report.json` |
| `scripts/read_case.py` | 读 `case.json`/`target-fields.json`/task.md，归一字段表、契约与材料清单，建索引 |
| `scripts/index_sources.py` | 从 JSON/文本/CSV/PDF 建证据索引；`--search` 检索、`--exact` 验证引文 |
| `scripts/validate_fields.py` | 校验字段结果：覆盖、状态、引文真实性、单位/条件/数值有据、claim_kind |
| `scripts/assemble.py` | 生成 `result.json` 等全部交付文件并做最终门禁 |
| `scripts/selfcheck.py` | 合成案例端到端自检 + 9 类负例（不依赖隐藏案例） |
| `reference/field_schema.md` | 字段结果 schema、四态定义、证据定位形式 |
| `reference/extraction_protocol.md` | 抽取口径与判定顺序、异常处理速查 |
| `reference/quality_checklist.md` | 评分维度 → 逐条自检项 |
| `reference/field_sheet_template.json` | 字段表模板（合成示例） |

## 限制

- 只抽取**已报告**的内容，不做新推断、不做统计重算（重算只能作为 `derived` 附注）。
- 引文校验基于证据索引的文本（结构化材料或 PDF 文本层）；若材料只有扫描像素且无 OCR，
  相关字段只能是 `extraction_failed`。
- 索引按段落/表格行/单元格/图注切分；极长无标点的文本块仍按空行切分，可能不如结构化输入精细。
- 没有视觉/OCR 时无法核对图片里的装饰性文字；表格合并单元格的跨行含义需在 notes 说明。
