# Extraction protocol（结论与数据抽取口径）

本文件是 `SKILL.md` 工作流的展开说明。目标不是"把论文压短"，而是把散落在摘要、正文、
表格、图注、补充材料里的结论与数据，按统一的字段表还原成**可核对、可复用、每个字段都能
回到原文位置**的结构。

## 0. 先读题面与输入（不要先搜关键词）

1. `/input/target-fields.json`：这是唯一权威的请求字段表。记下每个 `field_id` 的
   description、type、unit、requires_condition/comparator、category、allowed_values。
   - 没有该文件时，通读 `/input/task.md` 与 `/input/case.json`，把题面要的字段写到
     `/app/work/target_fields.json`（`{"fields":[{"field_id":...,"description":...}]}`），
     再 `read_case.py --target-fields /app/work/target_fields.json`。
   - 字段名、单位、type 不能改；不要增加题面没要求的字段去"凑分"。
2. `/input/case.json`：`case_id`、`output_contract`（最终 `result.json` 必须包含的键）、
   `source`（标题/DOI）、`task_specific_interface`（本题的接口修订说明）。
3. `/input/task.md` 与 `/input` 下的材料清单：先弄清论文类型、有几份来源（正文 / 表格 /
   图注 / 补充材料）、是否为扫描件。`read_case.py` 会把材料与索引汇总到
   `/app/work/case_model.json` 与 `/app/work/evidence_index.json`。

## 1. 通读材料，建立"论文事实表"

- 读**完整**原文（或全部可用段落/表格块），不要只搜字段关键词。对每个字段先回答：
  它对应哪个变量、哪个实验组/时间点/剂量、是不是某个比较的差值、误差/统计量是什么。
- 记下论文自报的特殊口径：单位、样本量、统计量（mean±SD / median [IQR]）、是否
  pre-registered、是否仅摘要报告、是否补充材料才有。
- 对每份来源记 `source_id`，对结构化输入保留其原始 `paragraph_id`/`table_id`。
- 若 PDF 没有文本层：`evidence_index.json` 的 `sources[].text_status` 会写
  `pdf_text_unavailable`。用运行时 `pdf-text-tool`（或 `pdftotext`/OCR）把文本存到
  `/app/work/sources/<source_id>.txt`（页之间用 `\f` 或 `[[page=N]]` 分隔），然后重跑
  `index_sources.py`。仍读不出 → 相关字段判 `extraction_failed`，不要猜。

## 2. 逐字段定位 → 取字面值 → 记条件

对每个 `field_id`：

1. **先写"这一字段在找什么"的一句话**：量 + 单位 + 条件 + 比较对象。例如
   "12 周时干预组相对基线的体重变化均值（kg）"。
2. 用 `index_sources.py --search "<关键词/同义词>"` 找候选，再用 `--exact "<引文>"` 确认
   原句在索引里能定位。候选通常来自：摘要一句、结果段一句、表格一行、图注一句。
3. **读候选的上下文**（整段/整行/表头）。确认它说的是同一条件、同一时间点、同一统计量。
   最常见的错误：把另一剂量/另一时间点/另一组的数当成本字段；把"范围"当"均值"；把
   "变化值"当"终点值"。
4. **逐字抄 quote**：不要改标点、不要替换符号、不要跨段拼接（表格行可用 `a | b | c`
   或单元格原文）。quote 要足够长以消除歧义（通常一整句或一整行，含数值与单位）。
5. **value**：按原文写（数字保留原精度/原单位；字符串保留原文措辞）。没有写 `units`
   的字段，若原文带单位，也填 `units`；字段 spec 指定单位而原文用别的单位时：
   `units` 写原文单位，`value` 写原文数值；要换算就在 `derived: true` +
   `calculation` 写公式，并在 notes 说明。**不要**把换算值伪装成原文数值。
6. 填 `statistic` / `experimental_condition` / `comparator` / `error`（有就填，没有就
   `null`，不要编造）。
7. 判定 `status`（见 `field_schema.md`）：
   - 原文明确报告且条件匹配 → `reported`。
   - 全文（含表格、图注、补充材料）都没有报 → `not_reported` + reason；**绝不写 0**。
   - 两处/两份来源给出不同数值且都针对同一量 → `source_conflict` + `candidates`
     （每条候选带自己的 value 与 quote/位置）。不要擅自选一个，也不要用换算"消掉"冲突。
   - 材料存在但读不出来（扫描件无文本层、表格损坏、缺页）→ `extraction_failed` + reason
     （写清需要 OCR/人工/哪一页）。"读不到"和"没报告"要分开。
8. 结论类字段：按原文的确定性标注 `claim_kind`：
   - 作者明确结论 → `explicit_conclusion`；
   - 限制/边界（样本量、未设盲、未 power）→ `limitation`；
   - 含 may/might/could/suggest/可能/提示/推测 等 → `speculation`（不要把推测改写成确定事实）。
   若原文用推测语气，`value` 可保留原文措辞，但 `claim_kind` 必须是 `speculation`。

## 3. 冲突、缺失与边界的判定顺序

按此顺序检查，别跳：

1. **条件是否匹配**（组别/时间点/剂量/物种）→ 不匹配就不是本字段的证据；
2. **是否同一统计量**（mean vs median、change vs endpoint、SD vs SE）→ 不同就另找；
3. **是否同一单位**（必要时记原单位并给换算公式）；
4. **是否多处冲突** → `source_conflict`；
5. **是否原文未报** → `not_reported`（reason 写清查过哪些来源）；
6. **是否材料不可读** → `extraction_failed`（reason 写清缺什么）。

## 4. 校验与交付（门禁）

```bash
python3 /skills/weekly-skill/scripts/validate_fields.py --work /app/work
python3 /skills/weekly-skill/scripts/assemble.py --input /input --work /app/work --output /app/output
```

`validate_fields.py` 会拦截：漏字段/重复字段、status 非法、reported 缺值/缺 quote/缺位置、
quote 不在所引段落（或根本不在材料里）、数值字段 quote 里没有数字且未标 derived、
单位不符、缺必需条件、not_reported 却填了值等。`assemble.py` 产出 `result.json`（含
`case_id` 与 `output_contract` 的全部键）、`field_results.json`、`results.jsonl`、
`claims.json`、`uncertainties.json`、`evidence_map.json`、`extraction_report.md`；
只有 `RESULT: PASS` 才算交付完成。

## 5. 异常处理速查

| 情况 | 处理 |
|---|---|
| `/input/target-fields.json` 不存在 | 通读 task.md 写 `/app/work/target_fields.json`，用 `--target-fields` 重跑 read_case |
| PDF 无文本层 | `pdf-text-tool`/OCR → `/app/work/sources/<source_id>.txt` → 重跑 `index_sources.py`；仍失败 → `extraction_failed` |
| 结构不认识的 JSON 材料 | `index_sources.py` 会递归把字符串叶子建成 `text` 记录（`json_path` 作为位置）；用 `--search` 找到后用 `record_id` 作 paragraph_id |
| 表格跨页/合并单元格 | 表格行记录按 `table_id`+`row` 引用；quote 可用行文本或单元格原文；合并单元格表头写进 quote 或 notes |
| 多来源数值冲突 | `source_conflict` + `candidates`，不擅自选值 |
| 时间/预算不够 | 先为每个 field_id 写一条诚实结果（哪怕 `extraction_failed`），`assemble.py` 产生部分交付，再逐步改进 |
| 字段描述含糊 | 按最保守的解释抽取，在 notes 写清解释；`uncertainties` 里留人工复核项 |
