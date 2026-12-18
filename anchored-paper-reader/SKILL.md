---
name: anchored-paper-reader
description: 证据锚定的科研论文阅读客户端与工作流：打开 PDF/Markdown/TXT/DOCX/HTML 论文，建立按物理页/印刷页码/章节/段落块索引的文档模型，支持按页码/印刷页/章节/关键词定位、选区捕获、以选中文本为上下文的问答（每条结论挂精确原文引文、页码、段落和来源）、批注沉淀、阅读位置持久化、可交接的阅读记录导出，并附带本地 Web 阅读界面。适用于：科研论文阅读客户端、选区问答、页码/段落定位、批注与阅读记录、evidence-anchored paper reading / page-anchored QA / reading log export。
---

# 科研论文阅读：对得上原文、留得下记录、可复核

把「打开文献 → 定位到相关段落 → 选中文本提问 → 保存批注/结论 → 回看复核 → 导出
交接」串成一个**在本地同一工作区完成、每个结论都能回到原文位置**的闭环。核心做法：

1. 把论文转成带 `block_id`、物理页、印刷页码、章节路径和文本哈希的文档模型；
2. 定位：按物理页 / 印刷页 / 章节 / 关键词 / 段落 ID 找块；
3. 选区：保存精确原文片段（`SEL-xxx`），并生成包含选区 + 上下文的阅读上下文；
4. 问答：阅读 Agent 只基于选区与上下文回答，每条 claim 必须挂**精确引文锚点**
   （`selection`/`block_id`+`quote`）；校验不过的 claim 不允许保存；
5. 沉淀：批注 `ANN-xxx`、待答问题 `Q-xxx`、阅读位置都持久化到同一个
   `reading/state.json`，可用 CLI 或本地 Web 客户端继续；
6. 导出：`reading_record.md/json`、`evidence_map.json`、`qa.json`、`annotations.json`、
   `doc_index.json`、`preserved_facts.json`、`result.json`（`case_id` + 契约字段）。

## 何时使用

触发示例：
- 「打开这篇论文，定位 Results 里的关键段落，选中后提问并保存结论」
- 「答案要能回到具体页码、段落和原文片段」「把批注和问答结论导出成可交接记录」
- 「PDF 物理页和印刷页码不一致，按印刷页定位」「跨栏/扫描件没有文本层怎么处理」
- English: "read this paper in an evidence-anchored client", "select a passage and answer with
  page/paragraph-anchored citations", "save annotations and export a reproducible reading record".

不触发的场景：只需要一段摘要；需要联网检索或补造文献；需要生成图片/PPT；只做 PDF
格式转换或翻译整篇（可配合翻译工具，但本 Skill 聚焦可复核阅读闭环）。

## 不变量（任何一步都不能破）

1. **答案只基于给定材料**：不联网、不引用材料外事实；材料没写的用
   `insufficient_evidence`/`uncertainties` 说明，不编造。
2. **每个 claim 都有锚点**：`evidence` 中的 `quote` 必须是文档某块原文的连续子串
   （Unicode NFC + 空白规范化后比较）；引用选区时锚点继承选区的 quote 与页码。
   无证据的 claim 会被 `E_CLAIM_WITHOUT_EVIDENCE` 拒绝。
3. **位置精确**：锚点同时记录 `block_ids`、物理页 `page`、印刷页 `printed_page`、
   `section`、`source_id`；印刷页标签由页面页眉/页脚启发式识别，无法识别时为 null
   （不猜）。
4. **答案状态诚实**：`status` ∈ `answered` / `partial` / `insufficient_evidence` /
   `input_error`；`answered` 至少一条有证据的 claim；`partial` 写明限制；
   `insufficient_evidence` 不编 claim，说明缺什么。
5. **状态持久化**：选区、问题、问答、批注、阅读位置写 `reading/state.json`，重开/换
   CLI/Web 都能回看；错误操作不修改状态（校验后落盘，原子替换）。
6. **区分来源**：记录中区分选区原文、Agent 的答案/claim、编辑批注与未决问题；
   不把 Agent 推断写成原文事实。
7. **交付真实产物**：真实阅读记录与结果，不交「建议」或预置答案；扫描件无文本层
   如实标 `input_error` 并要求 OCR，不猜内容。

## 运行契约（以 `/input/case.json`、`/input/task.md` 为准）

- 输入：`/input/case.json`（`case_id`、`task_instruction`、`source`、`output_contract`）、
  `/input/task.md`、论文文件（PDF/Markdown/TXT/DOCX/HTML/JSON）或题目指定材料。
- 输出：`/app/output/`：`reading_record.md`、`reading_record.json`、`evidence_map.json`、
  `qa.json`、`annotations.json`、`doc_index.json`、`preserved_facts.json`、
  `change_log.json`、`uncertainties.json`、`deliverable_manifest.json`、
  `result.json`（含 `case_id` 与 `output_contract` 每个键）。
- 工作目录：`/app/work`；状态 `$W/reading/state.json`；指令脚本在 `$SKILL/scripts/`。
- 预算：64 次模型请求 / 900 秒 / 每次 16384 tokens。**先保存选区与问题，再回答，
  尽早 finalize（partial）**，然后补全。
- Skill 目录 `/skills/weekly-skill`；纯 Python 3 标准库，无需 Node/浏览器构建；
  本地阅读界面由 `reader_server.py` 提供（仅 127.0.0.1）。

## 工作流（按顺序执行）

```bash
SKILL=/skills/weekly-skill; W=/app/work; O=/app/output; IN=/input
mkdir -p "$W" "$O"
```

### Step 0 — 侦察环境

```bash
python3 "$SKILL/scripts/probe_env.py" --work "$W"
```

记下 PDF 文本引擎（pdftotext/PyMuPDF/pypdf/pdfplumber 任一可用即可）；扫描件需要运行时
`ocr-tool`/`pdf-render-tool`。

### Step 1 — 打开材料，建文档模型与阅读工作区

```bash
python3 "$SKILL/scripts/read_case.py" --input "$IN" --work "$W"
```

输出 `case_facts.json`（case_id、契约键、文档清单、`scanned_documents`）和
`reading/state.json`（含文档块/页/印刷页码/哈希）与 `docs_index.json`。
- 若文档未被发现（题面材料在子目录/文件名特殊）：`read_case.py --files "path1,path2"`。
- 若 `scanned_documents` 非空：先用运行时 OCR 工具转出文本再重新索引；无 OCR 时
  如实按「输入无法读取」交付（见异常表），不要凭空生成原文。

### Step 2 — 定位到相关段落

```bash
python3 "$SKILL/scripts/reader_cli.py" locate --work "$W" --doc D1 --keyword "oxygen penetration"
python3 "$SKILL/scripts/reader_cli.py" locate --work "$W" --doc D1 --section "Results"
python3 "$SKILL/scripts/reader_cli.py" locate --work "$W" --doc D1 --page 2
python3 "$SKILL/scripts/reader_cli.py" locate --work "$W" --doc D1 --printed-page 1
python3 "$SKILL/scripts/reader_cli.py" locate --work "$W" --doc D1 --block D1-B0009
```

- 文档 ID 是 `D1`、`D2`…（`case_facts.json.documents` 可查）。
- `--printed-page` 用印刷页码标签（如 "1"），`--page` 是 PDF 物理页（1-based）。
  两者不一致时在记录里同时保留，回答引用位置时明确写 physical/printed。
- 结果带 `block_id/page/printed_page/section/snippet`；用 `--pretty` 可读性更好。

### Step 3 — 捕获选区并查看上下文

```bash
# 按精确原文选区（跨块连续文本也支持）
python3 "$SKILL/scripts/reader_cli.py" select --work "$W" --doc D1 \
  --quote "Oxygen penetrated 3.2 ± 0.4 mm in low-organic-carbon cores and 1.1 ± 0.2 mm in high-organic-carbon cores (p = 0.003)." \
  --label "main result"
# 按整块或字符范围选区
python3 "$SKILL/scripts/reader_cli.py" select --work "$W" --doc D1 --block D1-B0009 --start 0 --end 80
# 选区 + 上下文（JSON 给 Agent；--text 给人看）
python3 "$SKILL/scripts/reader_cli.py" context --work "$W" --selection SEL-001 --window 1
```

`context` 给出选区 quote、物理/印刷页、章节、选区所在块与前后窗口块，以及回答规则
（只依据这些上下文与文档中其他已验证锚点；无依据用 insufficient_evidence）。
**选区失败（引文不在文档中）返回 `E_SELECTION_QUOTE_NOT_FOUND`，不会落盘。**

### Step 4 — 提问、作答、保存证据锚定的 Q&A

先保存问题（可来自 CLI 或 Web 界面）：

```bash
python3 "$SKILL/scripts/reader_cli.py" question --work "$W" --selection SEL-001 \
  --question "What is the relationship between organic carbon and oxygen penetration?"
python3 "$SKILL/scripts/reader_cli.py" pending --work "$W"   # 列出未答问题 Q-xxx
```

准备答案 JSON（`$W/ans.json`）：

```json
{
  "status": "answered",
  "answer": "High organic carbon is associated with reduced oxygen penetration (1.1 ± 0.2 mm vs 3.2 ± 0.4 mm; p = 0.003).",
  "claims": [
    {"text": "Oxygen penetration was shorter in high-organic-carbon cores (1.1 ± 0.2 mm) than in low-organic-carbon cores (3.2 ± 0.4 mm).",
     "evidence": [{"selection": "SEL-001"}]},
    {"text": "Sulfate reduction was 2.4-fold higher in high-organic-carbon cores.",
     "evidence": [{"block_id": "D1-B0009", "quote": "Sulfate reduction was 2.4-fold higher in high-organic-carbon cores (0.48 versus 0.20 µmol cm⁻³ d⁻¹)."}]}
  ],
  "uncertainties": ["The Discussion notes the experiment cannot separate respiration from chemical oxygen demand."]
}
```

```bash
python3 "$SKILL/scripts/reader_cli.py" record-qa --work "$W" --selection SEL-001 \
  --question-id Q-001 --answer-file "$W/ans.json"
```

规则（违反会被拒绝且不改状态）：
- `status=answered` 至少一条 `claims`；`partial` 必须写 `uncertainties`；
  `insufficient_evidence` 不编 claim，`answer`/`uncertainties` 说明缺少什么；
  `input_error` 用于材料不可读/问题超出材料范围。
- 每条 claim 至少一条 `evidence`；支持三种写法：
  `{"selection": "SEL-xxx"}`（继承选区 quote/位置）、
  `{"block_id": "...", "quote": "精确原文"}`、
  `{"quote": "精确原文"}`（全文档查找）。
- 引文必须与文档原文逐字一致（±、°C、上标、连字符、空白除外需规范化）；
  找不到返回 `E_EVIDENCE_QUOTE_NOT_FOUND`。
- 不要只写一条笼统 answer 而没有 claims；每个数字/条件/结论单独成 claim 并挂证据。
- 也可以 `--question "..."` 直接传问题（若没有先保存 pending question）。

### Step 5 — 批注与阅读位置

```bash
python3 "$SKILL/scripts/reader_cli.py" annotate --work "$W" --selection SEL-001 \
  --note "Main quantitative result; printed page 1 corresponds to physical page 2." --tag finding
python3 "$SKILL/scripts/reader_cli.py" position --work "$W" --doc D1 --page 2
python3 "$SKILL/scripts/reader_cli.py" list --work "$W" --what all
python3 "$SKILL/scripts/reader_cli.py" verify --work "$W"
```

`annotate` 也可用 `--block`/`--quote`（默认第一份文档）在无选区时创建锚点批注；
空批注或引文不匹配会被拒绝。

### Step 6 — 本地阅读客户端（可选但推荐；同一工作区闭环）

```bash
python3 "$SKILL/scripts/reader_server.py" --work "$W" --host 127.0.0.1 --port 8765 &
# 打开 http://127.0.0.1:8765/  （或运行时 browser-automation 工具）
```

界面：选择文档 → 按物理页/印刷页码浏览段落块 → 点击段落（或在段内选中文字）创建选区 →
右侧显示选区原文、位置和上下文 → 输入问题「Save question」→ 记录问题；
「Save annotation」保存批注；刷新后显示已保存的问题、答案（由 Agent 通过 CLI
`record-qa` 写入同一状态）与批注。
API（与 CLI 共用状态，错误返回 JSON）：`GET /api/health`、`GET /api/state`、
`GET /api/doc?doc=D1`、`POST /api/select`、`POST /api/question`、`POST /api/annotate`、
`POST /api/position`。
**UI 不调用模型、不伪造答案**：Agent 读取 `pending` 后作答并 `record-qa`，答案与证据
随即出现在界面的阅读日志中。用 `browser-automation` 可操作/截图验收；测试完记得结束
后台进程（或使用非阻塞方式）。

### Step 7 — 交付门禁与导出

```bash
python3 "$SKILL/scripts/reader_cli.py" verify --work "$W"
python3 "$SKILL/scripts/finalize.py" --work "$W" --input "$IN" --out "$O" --strict
```

- `verify` 必须 `ok: true`（所有选区/claim/批注引文仍能在文档中找到）。
- `finalize` 打印 `FINALIZE {status, run_status}`；`status` 使用阅读契约词汇
  `answered / partial / insufficient_evidence / input_error`；`run_status` 为 `ok/partial`。
  `--strict` 在 `run_status != ok` 时 exit 2（已写出的 partial 产物仍保留）。
- 检查 `reading_record.md`：阅读闭环勾选项、文档表、阅读位置、选区原文 + 问答 +
  claim 证据（含物理/印刷页、章节、block id）、批注、未决问题与不确定性。
- `result.json` 含 `case_id` 与 `output_contract` 每个键；`claims` 为扁平列表，每条带
  `kind`（`qa_answer`/`annotation`）、`evidence`、`source_id`、`location`、`verified`；
  `result` 给出结构化阅读结果（主答案、Q&A、选区、批注、位置、动作）。
- 重复 finalize 应字节一致（确定性）。

## 输出契约速查

| 字段 | 内容 | 文件 |
|---|---|---|
| `status` | `answered`（≥1 已答且无未决）/`partial`/`insufficient_evidence`/`input_error` | `result.json` |
| `result` | 主答案、全部 Q&A、选区、批注、阅读位置、动作清单 | `reading_record.json` |
| `claims` | 每条关键结论：`claim_id/kind/text/evidence/source_id/location/verified` | `evidence_map.json` |
| `uncertainties` | QA 限制、未决问题、扫描件、锚点校验问题、人工确认项 | `uncertainties.json` |
| `run_status` | `ok`/`partial`（锚点全部通过、无未决、有 answered 才 ok） | `result.json` |
| 其他契约键 | 未知键按关键词映射或取 `$W/contract_extra.json`，不删不改名 | `result.json` |

## 异常与降级

| 情况 | 识别 | 处置 |
|---|---|---|
| 材料未发现 | `read_case` 输出 `documents=[]` | 用 `--files` 指定；仍无则 finalize 为 `input_error` + uncertainties，不编原文 |
| 扫描 PDF 无文本层 | `scanned_documents` 非空 / `no_text_layer=true` | 用 `ocr-tool` 或 `pdf-render-tool`（运行时）OCR 后重新 `read_case`；无 OCR 则如实 `input_error`，说明可人工接管步骤 |
| 引文不在文档 | `E_SELECTION_QUOTE_NOT_FOUND` / `E_EVIDENCE_QUOTE_NOT_FOUND` | 重新逐字复制原文（注意 ±、上下标、µ/μ、°C、连字符）；跨段就拆成多条 evidence |
| claim 无证据 | `E_CLAIM_WITHOUT_EVIDENCE` | 补 evidence（selection/block+quote）；无依据时改 `insufficient_evidence` |
| 状态非法 / 空答案 | `E_BAD_STATUS` / `E_EMPTY_ANSWER` / `E_BAD_ANSWER` | 按本文件 Step 4 的 JSON 结构重写 |
| 选区/问题/块不存在 | `E_SELECTION_NOT_FOUND` / `E_QUESTION_NOT_FOUND` / `E_BLOCK_NOT_FOUND` | 用 `list`/`locate`/`pending` 查真实 ID |
| 选区范围越界 | `E_SELECTION_RANGE` | 用 `--quote` 或调整 start/end（按字符偏移，0-based，end 不含） |
| 页码越界 | `E_PAGE_OUT_OF_RANGE` | 用文档实际页数（`locate --page`/`docs_index.json`） |
| 问题未回答就交付 | `pending` 非空/`run_status=partial` | 先回答或把问题移入 `uncertainties.json`；不要隐藏未决问题 |
| 印刷页码识别不到 | `printed_page=null` | 记录时只写 physical page，并在 uncertainties 说明；不要猜印刷页 |
| 运行环境无 PDF 工具 | `probe_env` 无 pdftotext/模块 | 用运行时 `pdf-text-tool`/OCR 或提前提供的文本；仍无则 input_error |
| 端口被占 | 启动报 `Address already in use` | 换 `--port`（如 0 让系统分配，或 8766）；不阻塞交付 |

所有 CLI 错误打印 `{"ok": false, "error": {"code", "message", "detail"}}` 并 exit 2；
状态只在全部校验通过后用临时文件原子替换，错误路径不改 `reading/state.json`。

## 环境与资源

- Python 3 标准库；PDF 文本用 `pdftotext`/PyMuPDF/pypdf/pdfplumber 任一；DOCX 用
  `zipfile`+XML；HTML/JSON/Markdown/TXT 内置。
- 本地 Web 界面单文件嵌入 `reader_server.py`，无 CDN/前端构建；CSS/JS 全内联。
- 运行时提供：`pdf-text-tool`、`pdf-render-tool`、`ocr-tool`、`office-renderer`、
  `browser-automation`、`font-discovery`（见 `environment/resources.yaml`）。
- 提交包 ≤50 个 UTF-8 文本文件、单文件 ≤500KB、总计 ≤2MB；本包纯文本（不含 PDF/PNG）。

## 交付前自查

- [ ] `reader_cli.py verify` 返回 `ok: true`；`finalize --strict` 返回 `run_status: ok`
- [ ] 至少一个真实问答（或 partial 已写明原因）；每个 claim 有已验证 evidence
- [ ] 问答锚点同时含物理页/印刷页（如识别到）、section、block_ids、source_id
- [ ] 选区、问题、答案、批注、阅读位置都在同一 `reading/state.json`，重开可回看
- [ ] `reading_record.md/json` 含阅读闭环动作、文档哈希、选区原文、Q&A/证据、批注、
      未决问题与不确定性
- [ ] `result.json` 含 `case_id` 与全部 `output_contract` 键；`claims` 每条有
      kind/evidence/source_id/location；`uncertainties` 诚实
- [ ] 扫描/无文本层文档没有被编造原文；印刷页未识别不猜
- [ ] 输出目录全文本；本地服务器已停止（若启动过）

## 常见坑

- 直接写「答案」但不挂 claim/证据：`status=answered` 会被拒绝（无 claims）。
- 把选区当整段复制却没有保留引文：选区保存的是实际 quote 与其块/页；回答引用选区
  时锚点继承选区，不要手改页码。
- 用印刷页码当物理页：两者可能差 1（题页无页码）；记录时同时写 physical/printed。
- 引文改写/翻译后当证据：证据必须是原文连续子串；翻译写进 answer/annotation。
- 问题保存在 UI 但 Agent 直接 finalize：`pending` 未清会导致 `partial`；
  用 `pending` 查看后 `record-qa --question-id` 回答。
- 把 `insufficient_evidence` 写成没有信息量的「无法回答」：要说明材料缺什么、
  需要补充哪类数据。
- 扫描 PDF 直接抽空文本却继续编内容：必须走 OCR 或如实 `input_error`。
- 同时启动多个服务器实例或忘记关闭：用固定端口并记录进程；交付前确认已停止。
