# 输入与输出契约（科研论文阅读客户端）

## 输入（运行时）

- `/input/case.json`：`case_id`、`task_instruction`、`source`（title/doi/url）、
  `output_contract`（键可能变化；阅读类常见 `case_id/status/result/claims/uncertainties`）。
- `/input/task.md`：完整题面与交付要求。
- 论文/材料：PDF、Markdown、TXT、DOCX、HTML、JSON；固定案例由平台提供。
  可能扫描件（无文本层）、多文档、或包含补充材料。

## 文档模型（`reading/state.json` → `documents`）

```json
{
  "doc_id": "D1", "title": "…", "source": "paper.pdf", "sha256": "…",
  "format": "pdf", "engine": "pdftotext", "no_text_layer": false,
  "pages": [{"page": 1, "printed_label": null, "block_ids": ["D1-B0001"], "chars": 852, "page_text_sha256": "…"}],
  "blocks": [{
    "block_id": "D1-B0009", "doc_id": "D1", "page": 2, "printed_page": "1",
    "page_block_index": 2, "kind": "paragraph", "order": 9, "level": 0,
    "section": "3. Results", "section_path": ["3. Results"],
    "text": "…", "text_sha256": "…", "chars": 289, "words": 41, "source": "paper.pdf"
  }]
}
```

- `page`：PDF 物理页（1-based）；`printed_page`：页眉/页脚中识别出的印刷页码标签
  （识别不到为 `null`，不猜）。
- `block_id`：`D<doc>-B<order>`，稳定且可引用。
- 引文匹配：Unicode NFC + 不换行空格/空白规范化后的**单块连续子串**；选区可跨连续块
  （最多 8 块，按顺序拼接后匹配）。

## 阅读状态（`reading/state.json`）

```json
{
  "schema": "paper-reader/v1", "case_id": "…",
  "documents": {...},
  "selections": [{"selection_id":"SEL-001","doc_id":"D1","page":2,"printed_page":"1","section":"3. Results",
                  "block_ids":["D1-B0009"],"quote":"…","quote_sha256":"…","label":null,"created_at":"…"}],
  "questions": [{"question_id":"Q-001","selection_id":"SEL-001","doc_id":"D1","question":"…","status":"open|answered","qa_id":null}],
  "qas": [{"qa_id":"QA-001","question_id":"Q-001","selection_id":"SEL-001","doc_id":"D1","question":"…",
           "answer":"…","status":"answered|partial|insufficient_evidence|input_error",
           "claims":[{"claim_id":"C-001","kind":"qa_answer","text":"…","source_id":"D1",
                      "evidence":[{"quote":"…","block_ids":["D1-B0009"],"page":2,"printed_page":"1","section":"3. Results","quote_sha256":"…","verified":true,"anchor_type":"selection"}],
                      "location":{"block_ids":["…"],"page":2,"printed_page":"1","section":"3. Results","source_id":"D1"},
                      "locations":[…]}],
           "uncertainties":["…"],"created_at":"…"}],
  "annotations": [{"annotation_id":"ANN-001","selection_id":"SEL-001","doc_id":"D1","page":2,"printed_page":"1","section":"3. Results",
                   "block_ids":["…"],"quote":"…","quote_sha256":"…","note":"…","tags":["…"],"created_at":"…"}],
  "positions": {"D1": {"doc_id":"D1","page":2,"printed_page":"1","block_ids":["…"],"updated_at":"…"}},
  "events": [{"at":"…","op":"open|select|question|qa|annotate|position","detail":{}}],
  "counters": {"selection":1,"qa":1,"annotation":1,"question":1,"claim":2}
}
```

## 输出（`/app/output`）

| 文件 | 说明 |
|---|---|
| `result.json` | `case_id` + `output_contract` 每个键；`status`、`run_status`、`summary`、`files`、`deliverables` |
| `reading_record.md` | 人类可读记录：阅读闭环、文档表、阅读位置、选区原文、问答、claim 证据、批注、未决/不确定性、复现说明 |
| `reading_record.json` | 结构化完整记录：documents/positions/selections/questions/qas/annotations/claims/uncertainties/actions/integrity/limits |
| `evidence_map.json` | 所有 claim 的证据锚点（扁平）与选区清单；`all_claims_verified` |
| `qa.json` | 全部 Q&A 与未决问题 |
| `annotations.json` | 全部批注 |
| `doc_index.json` | 紧凑文档索引：页、块（head + hash）、印刷页标签、文档哈希（不 dump 全文） |
| `preserved_facts.json` | 源文档 sha256/页数/块数、引文数、验证状态、源文本未修改 |
| `change_log.json` | 全部 events、计数、打开文档、完整性检查 |
| `uncertainties.json` | QA 不确定性、未决问题、扫描件、锚点问题、人工确认 |
| `deliverable_manifest.json` | 每个输出文件的字节数与 sha256 |

## `result.json` 字段映射

- `case_id` → 原样保留；
- `status` → `answered / partial / insufficient_evidence / input_error`；
- `run_status` → `ok`（answered 且无未决问题、无锚点问题、文档可读）或 `partial`；
- `result` / `answer(s)` / `qas` / `reading_record` / `deliverable` / `artifact` → 结构化结果对象
  （主答案、全部 Q&A、选区、批注、位置、动作、文件）；
- `claims` / `citations` → 扁平 claim 列表：`claim_id/kind/text/evidence/source_id/location/verified`；
- `evidence` / `evidence_map` / `source` → 证据映射对象；
- `uncertainties` / `*limit*` / `*gap*` / `*manual*` → 不确定性列表（对象或字符串）；
- `annotations` → 批注列表；`selections` / `anchors` → 选区列表；
- `change_log` / `*version*` / `*history*` → 修改/事件记录；
- `preserved_facts` → 源保真摘要；
- 未知键：先取 `$W/contract_extra.json` 同名值，再按关键词映射，否则指向
  `deliverable_manifest.json`。不删键不改名。

## 状态语义（整体）

- `answered`：至少一条 `answered` Q&A，无未决问题，锚点验证通过；
- `partial`：尚未回答/部分回答/仍有未决问题/仅有批注/锚点验证有问题；
- `insufficient_evidence`：已有问答但全部为 `insufficient_evidence` 且无 answered；
- `input_error`：无文档或所有文档无文本层（扫描件）/无法读取。
`uncertainties.json`、`result.json.summary` 与 `reading_record.md` 必须如实反映原因。
