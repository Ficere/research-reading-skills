# 锚点、选区与问答政策

## 锚点（Anchor）

一个锚点 = 精确原文 `quote` + 位置：
- `block_ids`：一个或多个连续块（`D1-B0009`）；
- `page`：物理页（PDF 页码，1-based）；
- `printed_page`：页眉/页脚识别出的印刷页码（可为 null）；
- `section`：最近章节标题；`source_id`：文档 ID（`D1`）；
- `quote_sha256`：规范化引文的 sha256；`verified`：保存/导出时重新验证。

发现方式：
1. `select --quote "…"`：先单块查找，再连续块（≤8）拼接查找；
2. `select --block D1-B0009 [--start 0 --end 80]`：整块或块内字符范围（0-based，end 不含）；
3. 问答证据：`{"selection":"SEL-xxx"}` 继承选区；或 `{"block_id":"…","quote":"…"}`；
   或 `{"quote":"…"}` 全文查找。

失败即拒绝：
- `E_SELECTION_QUOTE_NOT_FOUND` / `E_EVIDENCE_QUOTE_NOT_FOUND`（引文非原文子串）；
- `E_SELECTION_RANGE`（越界）；`E_SELECTION_EMPTY`（规范化后为空）；
- `E_BLOCK_NOT_FOUND`、`E_SELECTION_NOT_FOUND`、`E_QUESTION_NOT_FOUND`。
错误路径不写状态（可用操作前后 `state.json` sha256 验证）。

## 印刷页 vs 物理页

- 识别：每页首/尾 2 个非空行中匹配 `Page N` / `N` / `N of M`（≤24 字符）的行视为页码，
  从该页文本中剔除后作为 `printed_label`；首页无页码时为 null。
- 记录时两者都要写：`physical page 2 / printed 1` 是正常情况（题页无 folio、附录等）。
- 不用印刷页去替代物理页索引；`--page` 与 `--printed-page` 分别查询。
- 识别不到印刷页时 `printed_page=null`，记录里说明「printed page not detected」，
  不猜测、不编页码。

## 选区 → 上下文（context）

`context --selection SEL-xxx --window 1` 返回：
- 选区 quote + 物理/印刷页 + 章节；
- 选区所在块 + 前后 `window` 个块（带 block_id/page/section，`is_selected` 标记）；
- 回答规则：只依据选区与上下文（及文档中其他已验证锚点）；每条 claim 挂证据；
  无依据用 `insufficient_evidence`；不添加材料外事实。

选区是问题的作用域；回答可以引用选区外的文档块，但必须用 `block_id + quote` 明确锚定，
不能只引用「前面提到」之类的模糊说法。

## 答案 JSON（record-qa）

```json
{
  "status": "answered | partial | insufficient_evidence | input_error",
  "answer": "2–6 句直接回答；不含材料外事实",
  "claims": [
    {"text": "可独立核对的一条结论/数字/条件", "evidence": [{"selection": "SEL-001"}]},
    {"text": "另一条结论", "evidence": [{"block_id": "D1-B0009", "quote": "逐字原文"}]}
  ],
  "uncertainties": ["材料未报告/限制/需要人工确认"]
}
```

规则：
- `answered`：`claims` 至少 1 条，每条至少 1 条 evidence 且全部验证通过；
- `partial`：可含 claims，但必须在 `uncertainties` 写清限制（自动补默认说明亦可）；
- `insufficient_evidence`：`claims` 可为空；`answer`/`uncertainties` 必须说明缺什么
  （例如「原文只报告硫酸盐还原速率，未报告总碳矿化比例」），不能写成「无法回答」了事；
- `input_error`：材料不可读/扫描件/问题超出文档范围；
- 每个数字/条件/对比单独成 claim，不要把整段答案塞进一条 claim；
- 证据引文逐字复制（±、°C、µ/μ、上标、连字符保持原样；只允许空白/NFC 规范化）；
- 翻译/解释写进 `answer` 或批注，不当作引文证据；
- `--question-id Q-xxx` 会使用已保存问题的文本并把该问题标为 answered；
  也可 `--question "…"` 现场提问（不保存 pending 问题）。

## 批注（annotate）

- 基于选区：`annotate --selection SEL-001 --note "…" --tag finding`，锚点继承选区；
- 基于块/原文：`annotate --block D1-B0009 --quote "…" --note "…"`（默认第一份文档）；
- 批注是读者/Agent 的编辑意见，不是原文；`annotations.json` 与 `reading_record.md`
  中与选区原文分开列出；
- 空批注 `E_EMPTY_ANNOTATION`；引文不匹配 `E_EVIDENCE_QUOTE_NOT_FOUND`。

## 完整性（verify）

`verify` 重查：
- 每个 selection 的 quote 仍在文档中；
- 每个 QA claim 的每条 evidence quote 仍在文档中；
- 每个 annotation 的 quote 仍在文档中；
- 返回 `documents/selections/qas/annotations/open_questions` 计数。
任何不匹配都不能声称 `ok`；`finalize` 会把问题写入 `uncertainties.json` 并把
`run_status` 置 `partial`。
