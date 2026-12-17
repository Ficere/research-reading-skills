---
name: literature-evidence-qa
description: 文献智能问答（证据链版）：根据带段落编号的论文文本回答中文科研问题，逐题给出段落号+原文短引文、保留实验条件与数值单位、区分原文报告/推断、对材料未报告或冲突明确说明缺口。适用于 literature QA、paper question answering、带引文的论文问答、按段落定位证据、根据论文回答子问题。
---

# 文献智能问答：逐题回答，并给出可核对的证据链

把「带段落编号的论文材料 + 问题清单」变成一份**每题都有结论、有原文依据、
有条件边界、有不确定性说明**的结构化结果（`/app/output/result.json`）。
核心做法：**先拆题 → 再检索候选段 → 逐条论断绑定原文短引文 → 用脚本门禁校验
引文确实逐字出现在所指段落里**，最后才落盘；不靠"记住的印象"作答。

## 何时使用

触发条件（满足任一即用）：

- 输入包含论文段落清单（带 `paragraph_id`）+ 一个或多个问题（中文或英文），要求作答并标明依据；
- 需要"这结论来自哪一段 / 哪个表"、"适用什么条件"、"论文没有报告什么"；
- 文献问答 benchmark、paper QA、摘要/结果/方法/表格的跨段整合问答。

反例（不要用本 Skill）：要联网检索新文献或补充外部知识；要 PDF 解析/图像像素识别
（本题材料已是文本）；要润色/翻译/写综述；要审稿打分（那是 methods-review 类任务）；
输入不是论文而是自由聊天。

## 不变量（任何一步都不能破）

1. **只用给定材料**：答案的全部事实来自输入 `case.json` 的段落/表格文字/图注/参考文献
   著录；不得用模型记忆或外部知识补充论文没写的内容，也不得联网。
2. **论断级证据**：每个 `reported`（原文报告）论断必须带 ≥1 条证据；每条证据 =
   `paragraph_id` + **逐字连续**的 `quote`（能在该段原文中做子串匹配，允许空白差异，
   不允许省略号/拼接/改写）。
3. **数值、单位、条件照原文**：不得四舍五入改写、不得换单位、不得漏比较对象、不得
   把"在某条件下"写成无条件结论。
4. **区分原文与推断**：`kind=reported` 只用于原文直接陈述的事实（含表格数值）；
   由多段整合、相减、换算、判断得到的用 `kind=inferred`，并在 `rationale` 写明依据。
   不把推断伪装成论文结论，也不把论文结论降格成自己的推断。
5. **不省略问题**：输入里的每个问题在 `answers[]` 中恰好出现一次，无法回答也要有
   一项（`status` 说明原因），不能跳过。
6. **材料没报告就说不确定**：不得编造段落号、数字、引文或"论文还说了…"。
7. **冲突不私了**：两段数值/结论冲突时都列出（各自段落+引文），说明冲突，标
   `partial`，不擅自选边。
8. **交付真实文件**：`/app/output/result.json` 必须实际写出并通过 `validate_result.py`；
   不以"建议"或空模板替代。

## 输入契约（`/input/case.json`）

材料由平台提供，常见包含（字段名可能有变体，`scripts/caseio.py` 会自动识别）：

- 案例标识：`case_id`、`paper_id`、`material_version`（**原样回填**到输出，不得改写/编造）；
- `paragraphs[]`：论文段落，每条有 `paragraph_id`（或 `id`）与 `text`，常带
  `section`/`kind`（abstract/body/table_text/caption/reference）；
- `questions[]`：`question_id` + `text`（可能含 `(1)(2)` 子问或 `sub_questions` 列表）；
- `task`：任务说明。另可能有 `/input/task.md`、表格或图注文本。

先看摘要再动手（Step 0）。若 `case.json` 读不出来或没有段落/问题清单 → 按
"异常处理"输出 `input_error`，不要凭题目标签猜论文内容。

## 输出契约（`/app/output/result.json`）

> 同时写一份 `/app/answers.json`（旧路径兼容，`build_result.py --also-legacy`）。
> `/app/output` 不可写时才写 `/app/work/result.json` 并在报告里说明。

```json
{
  "case_id": "<原样来自输入>",
  "paper_id": "<原样来自输入>",
  "material_version": "<原样来自输入>",
  "schema_version": 1,
  "skill": "literature-evidence-qa/1.0",
  "answers": [
    {
      "question_id": "Q1",
      "question": "<题干原文，可选>",
      "answer": "<中文答案：先结论，再条件/数值/比较对象/边界>",
      "conditions": ["<该结论成立的条件：样品、剂量、温度、时长、数据集、指标、比较对象…>"],
      "status": "answered | partial | insufficient_evidence | input_error",
      "claims": [
        {
          "claim_id": "Q1-C1",
          "text": "<可独立核对的一句论断>",
          "kind": "reported | inferred",
          "evidence": [
            {"paragraph_id": "P12", "quote": "<该段中逐字连续的一段短引文>"}
          ],
          "rationale": "<仅 inferred：如何从原文推出>"
        }
      ],
      "unanswered_parts": [
        {"part": "<未回答的子问/部分>", "reason": "<为什么：材料未报告 / 只报告了部分 / 冲突>"}
      ]
    }
  ],
  "coverage": {
    "read_sections": ["P1–P20", "Table 1"],
    "unread_sections": ["References P41–P58：仅著录信息，与问题无关"],
    "notes": "<读取范围说明>"
  }
}
```

- `conditions[]`、`unanswered_parts[]` 必须是列表（没有就写空列表 `[]`）；
  `unanswered_parts` 项写 `{"part","reason"}`（也接受字符串）。
- `status` 取四个值之一；没有 `answered` 以外的模糊状态。
- 每个 `question_id` 恰好一项；`claim_id` 全文件唯一。
- `coverage.read_sections` 非空，`unread_sections` 必须写原因（写进 `notes` 或条目里）。

### 状态决策表

| 情形 | status | unanswered_parts |
|---|---|---|
| 问题所有子问都能由原文回答，证据齐全 | `answered` | `[]` |
| 有部分子问能答、部分材料没报告或冲突 | `partial` | 未答部分 + 原因 |
| 关键信息整段缺失（如问循环稳定性但论文只说"后续研究"） | `insufficient_evidence` | 缺失部分 + 原因；有支撑"未报告"的引文更好 |
| 输入读不出（文件缺失/JSON 非法/无段落） | `input_error` | 视情况；不得含 `reported` 论断 |

`answered` 不能带非空 `unanswered_parts`；`partial`/`insufficient_evidence` 必须有
非空 `unanswered_parts`（校验器会拦）。答案里有信息缺口 ≠ 一定要降级：若缺口只影响
"作者身份/年份"等无关细节可不提；影响问题结论的缺口必须体现为 status 与 gaps。

## 工作流（按顺序执行，不要跳步）

```bash
SKILL=/skills/literature-qa          # 本地测试时换成 skill 包路径
W=/app/work
mkdir -p "$W" /app/output
```

### Step 0 — 读题 + 读输入（约 5% 预算）

```bash
python3 "$SKILL/scripts/inspect_case.py" --case /input/case.json --work "$W"
```

读完整 `case_digest.md`（问题原文、段落索引、section 分布、warnings），必要时也读
`/input/task.md`。记下：
- 三个标识 `case_id`/`paper_id`/`material_version`；
- 每个问题的**子问清单**（显式子问 + 中文句子里的并列/追问：是多少、为什么、哪些条件、
  是否报告、如何比较、有何局限）；
- 材料里有哪些表格（`kind=table_text`）与图注；
- 哪些段落看似与问题无关（参考文献、致谢）——之后写进 `coverage.unread_sections`。

### Step 1 — 拆题（写入 `/app/work/plan.json`）

为每个问题列出 `sub_asks`：每个子问要回答的**事实槽位**（如"数值+单位"、
"比较对象"、"实验条件"、"作者解释"、"是否报告"、"局限"）。计划只是草稿，可随读
更新。目的：防止只答前半句、漏子问。

### Step 2 — 检索候选段（定位，不是作答）

```bash
python3 "$SKILL/scripts/search_paragraphs.py" --case /input/case.json \
  --query "降解率 温度" --query "efficiency" --context 1 --limit 8
python3 "$SKILL/scripts/search_paragraphs.py" --case /input/case.json --regex "\\bTable\\s+\\d"
python3 "$SKILL/scripts/search_paragraphs.py" --case /input/case.json --list-sections
```

- 脚本内置中文→英文学术词表（方法/样品/条件/剂量/浓度/效率/强度/准确率/数据集/
  基线/消融/显著性/置信区间/局限…），会同时用原文词与英文同义词匹配。也可直接给
  英文关键词、数字、单位、表号（`Table 2`、`Fig. 3`）、样本名。
- **必须读命中段落全文**（不要只看 snippet）；涉及数值/表格时连同相邻段与
  `table_text`/`caption` 一起读，确认数值属于哪个样品/条件/单位。
- 若首轮无命中：换英文同义词（`efficiency`→`removal`/`yield`）、换数字、按 section
  列读方法/结果段。仍无 → 该子问可能是"材料未报告"，转 Step 4。

### Step 3 — 证据卡（在脑子里/在草稿里逐条写）

对每个子问写出 1–3 条 `claims`：
- 先写 `text`（一句可核对的话，含数值/单位/条件），再贴 `quote`；
- `quote` 从段落原文**直接复制**连续片段（8–300 字符），优先包含数字、单位、条件、
  比较对象的短句；不要用省略号，不要把两处拼起来，不要加引号/翻译；
- 确认 `paragraph_id` 是命中的那一段（不是相邻段/索引错位）；
- 读到作者的解释时，把"作者声称/归因"与"实测数据"分开写；作者自述机制但未验证，
  在 `answer` 明确"作者解释，未提供验证数据"并引用原句；
- 数值换算/差值/比例 → `inferred`，`rationale` 写算式与来源段。

### Step 4 — 判定状态与缺口

逐题对照 Step 1 的 `sub_asks`：
- 全部有证据 → `answered`；
- 部分无依据，或原文只提"future work / not measured / data not shown" →
  `partial`/`insufficient_evidence`，在 `unanswered_parts` 写清哪部分、为什么
  （"材料未报告…"，"仅提到后续研究，未给出数据"），并在 `answer` 里直说
  "无法从给定材料确定"；
- 只回答"未报告"也是有效回答：引用"论文自述未做/后续研究"的原句作为
  `reported` 论断（若有），再在 `unanswered_parts` 说明缺口；
- 冲突：两段都引用，写 `partial`；
- 后续阅读方向：可指出"需查看补充材料/某节/后续研究"，但必须写"尚未确认存在"，
  不得编造其内容。

### Step 5 — 写草稿 `/app/work/answers_draft.json`

按输出契约写（可以先用裸 list 的 `answers`，`build_result.py` 会补 id/默认值）。
先保证 **每题都有一项**，再逐题加 content；预算/时间紧张时优先补齐 `answered`
题的 `claims+evidence`，其余标 `partial` 并写缺口。

### Step 6 — 生成并校验（门禁）

```bash
python3 "$SKILL/scripts/build_result.py" --case /input/case.json \
  --draft "$W/answers_draft.json" --out /app/output/result.json --also-legacy
python3 "$SKILL/scripts/validate_result.py" --result /app/output/result.json --case /input/case.json
```

- `build_result.py` 会合并输入标识、补 `claim_id`/默认列表、推断缺省 `status`，并
  运行同一套校验；有错时返回非 0 并把草稿存到 `result.json.partial`——**修草稿重跑**。
- 常见报错与修法：
  - `quote is not a verbatim substring of paragraph Pn` → 回到该段逐字复制；若引文其实
    在别的段，改 `paragraph_id`；
  - `reported claim requires >=1 evidence` → 补证据，或把它改成 `inferred` 并写 `rationale`；
  - `partial requires non-empty unanswered_parts` → 补 `{part,reason}` 或改成 `answered`；
  - `missing answers for questions` → 补上遗漏题（哪怕 `insufficient_evidence`）。
- 校验包含 WARN（不阻断）：如 `answered` 的 `conditions` 为空、推断无证据、子问可能
  未覆盖。逐条看 WARN，能消就消。

### Step 7 — 交前复核（对照 `reference/quality_checklist.md`）

逐题问自己：结论有没有原文依据？数字/单位/条件是否与原文一致？比较对象是否写清？
是否把作者解释当成已验证机制？没报告的部分有没有明确说"无法确定"+ 原因？
`coverage` 是否如实说明读了哪些段/没读哪些段？最后确认 `validate_result.py` 打印
`RESULT: PASS`，文件在 `/app/output/result.json` 且非空。

## 证据与作答细则

- **短引文**：8–300 字符（校验下限 8）；一句或一个表格行片段最好。避免整段照抄
  （浪费审阅预算、易超 8 KiB 索引上限）。
- **一问多证**：一个 claim 可带 1–3 条证据（跨方法+结果时）；`claim_id` 用
  `Q<题号>-C<序号>`。
- **跨段整合**：结论来自 A 段和方法来自 B 段时，写两条 claims 或一条 claim 带两条
  证据，并在 `conditions` 汇总；不要只引一段。
- **表格数值**：`table_text` 段落里通常有整表文字；引用含"列名/条件+数值"的连续片段，
  不要漏掉表头条件（如"after 60 min"）。
- **措辞**：`answer` 用中文，先给直接结论，再给关键数值/条件/比较，再给边界或
  不确定性；不要写"根据我的知识/通常认为"。
- **不得**：引用不存在段落；把问题里的错误前提照单全收（若原文与问题前提矛盾，
  指出并引原文）；给没有证据的"据估计"。

## 异常处理

| 触发 | 预期行为 |
|---|---|
| `/input/case.json` 不存在 / 非法 JSON | 输出 `input_error` 的 `answers`（每个可识别的问题；若问题都读不出就写一项占位说明并写明输入状态），`claims=[]`，`coverage.notes` 记录错误详情；不猜测论文内容；仍写 `/app/output/result.json` |
| 段落列表为空 / 全为乱码 | 同上；在 `coverage` 记录实际读到的文件状态 |
| 段段缺 `paragraph_id` | 用 `caseio` 生成的稳定 id（`P1…`），在 `coverage.notes` 说明 id 来自索引 |
| 问题缺 `question_id` | 按顺序生成 `Q1…`，在 `notes` 说明 |
| 问题需要图/表但材料只有文字 | 依文字部分作答，标 `partial`，`unanswered_parts` 写"需图像/原始数据" |
| 材料含与问题无关章节（参考文献等） | 可不读，但在 `coverage.unread_sections` 写明范围与原因 |
| 预算/时间将尽 | 先保证每题有一项且 `result.json` 可解析；余下子问标 `partial` + 缺口，不留半成品 JSON |
| 原文自相冲突 | 两处都引、`partial`、说明冲突，不擅自选边 |

## 脚本与资源

| 文件 | 作用 |
|---|---|
| `scripts/caseio.py` | 容错读取 `case.json`（发现段落/问题/标识，保留原文，不改写） |
| `scripts/inspect_case.py` | 生成 `case_digest.md`（问题、段落索引、section） |
| `scripts/search_paragraphs.py` | 中英同义词/正则检索定位候选段，支持上下文与 `--json` |
| `scripts/build_result.py` | 草稿 → 最终 `result.json`：合并标识、默认值、调用校验 |
| `scripts/validate_result.py` | 严格门禁：题覆盖、状态一致性、逐字引文、段落存在、claim_id 唯一 |
| `scripts/selfcheck.py` | 合成样例端到端自检（正例 + 3 个必须被拒的反例） |
| `reference/output_schema.md` | 字段逐项说明与判定规则 |
| `reference/answering_playbook.md` | 问题类型→策略（数值/条件/机制/是否报告/局限/对比） |
| `reference/quality_checklist.md` | 交前逐项勾选清单 |
| `examples/sample_case.json` 等 | **合成**最小示例（标明为示例，非正式案例） |

只依赖 Python 3.12 标准库；脚本支持 `python3 "$SKILL/scripts/xxx.py"` 直接调用，
不联网、不读 `/input` 之外的数据、不写评分目录。

## 最小调用示例（合成素材，非正式案例）

```bash
# 输入：examples/sample_case.json（虚构的 Zn-TiO2 光催化示例，3 个问题）
python3 "$SKILL/scripts/inspect_case.py" --case examples/sample_case.json --work /tmp/demo
python3 "$SKILL/scripts/search_paragraphs.py" --case examples/sample_case.json --query "降解率 温度"
python3 "$SKILL/scripts/build_result.py" --case examples/sample_case.json \
  --draft examples/sample_answers_draft.json --out /tmp/demo/result.json
# → examples/sample_result.json 是同一草稿的完整输出：Q1/Q2 answered，Q3 因"稳定性在后续研究"→ insufficient_evidence
```

`examples/sample_result.json` 展示了：段落号+逐字引文（P2/P3/P4/P5）、
`reported` vs `inferred`（差值 31.3 个百分点为 inferred 并写算式）、
`conditions`、`unanswered_parts` 与 `coverage` 的写法。**它是自拟示例，不是平台
隐藏案例的答案。**

## 适用边界与已知限制

- 适用于**文本化**论文（段落/表格文字/图注）；不解析 PDF 版面与图片，不做像素级
  读图或曲线取数；材料若含 PDF，按平台提供的文字层处理。
- 不做联网检索/外部知识补充、不做全文翻译/润色/综述、不做审稿评分。
- 引文校验只能证明"该串确实出现在该段"，不能证明"该段支持这个结论"——后者靠
  Step 3/7 的人工核对与 `reference/quality_checklist.md`。
- 同义词表覆盖常见理工科实验词；冷门领域术语可能需在 `--query` 里直接给英文词。
- 中文问题中的隐含前提若与原文冲突，本 Skill 会指出冲突；不替用户改写问题。

## 版本

`literature-evidence-qa/1.0`（2026-12）。改脚本或输出字段时同步升版本名，并在
`README.md` 记录。
