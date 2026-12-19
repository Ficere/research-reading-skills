# 批注抽取规则（annotation_extraction）

## 1. 来源与映射

| 来源 | 抽取 | 字段 |
|---|---|---|
| PDF 内嵌注释（`pdflite`） | `/Subtype` Highlight/Underline/Squiggly/StrikeOut/Text/FreeText/Ink → type；`/C` → color（最近色名）；`/Rect`+`/QuadPoints`；按坐标映射页面文本行 → quote（`line`/`partial_line_approx`/空）；`/Contents` → comment；`/T` → author；`/M` → created；`/Rect` 记录 | page/rect/type/color/quote/comment/author/created；`extraction.method=pdflite-annot`；confidence：line→high，partial→medium，无 quote→low |
| PDF 扫描件（无文本层） | 注释字典仍在，但页面无文本可映射 quote；如 OCR sidecar 给页文本，且该页只有 1 个块，则用该块作 quote（`ocr_derived=true`、low）；否则保留 comment-only / unanchored | 同上 + `ocr_derived` |
| DOCX 高亮 | `w:rPr/w:highlight/@w:val`（或 `w:shd/@w:fill`）连续 run → quote；颜色归一（darkYellow→yellow 等） | `docx-xml`；page=null |
| DOCX 批注 | `word/comments.xml`（文本/author/date）+ `document.xml` 的 `commentRangeStart/End` 之间的 run 文本 → quote；`type=comment` | `docx-xml`；anchor 按 quote 定位到段落块 |
| HTML 剪藏 | `<mark>`、class/id 含 highlight/hl/marked/annotation/highlighted → highlight；class/id 含 note/comment/margin-note/clip/excerpt/quote → marginal_note/comment；`data-color`/`style background` → color；`data-comment`/`data-note`/`title`/`aria-label` → comment；`data-quote`/`data-highlight` → quote（否则节点文本）；`data-tags` → tags | `html-markup`；page=null；嵌套高亮只取外层（不重复） |
| 批注导出（JSON/JSONL/CSV） | 文件名/内容形状识别（annotation/highlight/zotero/hypothesis/批注/标注/划线/高亮/笔记；记录含 quote/text/excerpt/highlight + page/comment/color/type/document…）；字段归一（quote=quote/text/excerpt/highlight/selected_text；comment=comment/note/annotation/body/content；type/annotation_type/kind；color/colour/E440…；page/pageNumber；document/doc/file/pdf/title/doi；tags/tags/label） | `sidecar-export`；解析目标文档：字段匹配 path/basename/stem/title/doi → quote 在文档块中 verbatim/词重叠搜索 → 仍无 → `doc_id=UNRESOLVED`、`unresolved_target=true`（不在导出文件自身里找！） |
| Agent/OCR sidecar | `work/annotation_sidecars/<doc_id|sha|basename>.json|.jsonl`：`[{"type","color","quote","comment","page","ocr_derived","confidence","source_note",...}]` 或 `{"annotations":[...]}` | `agent-sidecar`；按文件名/包含匹配到文档；`source_note` 记录读图来源 |

## 2. 归一化

- type：highlight / underline / squiggle / strikeout / sticky_note / marginal_note / comment / ink / handwritten / clip / region / other；PDF `Text`→sticky_note，`FreeText`→marginal_note，`Ink`→ink。
- color：yellow/green/blue/red/pink/orange/purple/cyan/magenta/gray/black/white 或 中文色名；`[r,g,b]`/`#hex`/`rgb()` 近似；其余保留原字符串。
- 颜色含义：**只取** `case_notes.color_legend`（case.json `color_legend/annotation_legend/color_meaning/legend/colors`；值可为 dict `{color: meaning}`、list `[{color,meaning}]`、字符串/文件 `legend`/`color`/`图例`/`颜色`/`色标` 的行/表）。未在图例 → `color_meaning=""`、`legend_explained=false`、issue `color_not_in_legend`。
- quote 去多余空白但**不改写**（保留原标点/数字/大小写）；`quote_sha256 = sha256(norm_text(quote))`。
- comment 保留原文；可含多段，转单空格。
- 批注 tags：记录自带 tags（导出/HTML data-tags）；其余由笔记阶段推断。

## 3. 锚定

`block_anchor(blocks, quote, page)`：优先在**同页**块中 `find_quote_span`（verbatim，记录 `char_start/char_end`）；否则按 query 词在块中的覆盖（≥0.5）选最佳（`match=token_overlap`，char span 可空）；否则无 block 锚（`match=comment_only` 或 `unanchored`）。锚 `{block_id, section, page, char_start, char_end, match, rect}`。

- 有 quote 但无块锚 → `issues` 中 `annotation_unanchored`（medium）；`verify` 对 quote 无锚给 warning。
- 有块锚必须有 quote 逐字包含（`verify E2`）；page 与块 page 不一致报错（PDF 页）；section 与块 section 一致。
- 便签/页边（sticky/marginal/ink）可无 quote；comment 仍在；低置信/OCR 在 issues 记录。

## 4. 去重与版本合并

1. 同文档内 key = (type, color, page, norm(quote)[:200], norm(comment)[:120]) → 合并（`merged_sources` 保留来源文件名）。
2. 版本/副本（来自 `versions.json.doc_membership`）：非 canonical 成员的批注与 canonical 同 key → 合并，canonical 批注 `also_in` 记录被合并的 annotation_id/doc_id/version/role/sha；合并项从列表移除。
3. 非 canonical 且 canonical 无同 key → 保留（`version_specific=true`、`independent=false`、`canonical_doc_id` 指向 canonical），用于「旧版当时怎么批注的」检索；不冒充独立证据。
4. 导出记录的 unresolved：保留 `doc_id=UNRESOLVED`（不生成笔记、不进命中、不计数为独立证据）；issue `annotation_unresolved_target`。

## 5. 输出

`work/annotations.json`：`case_id, generated_at, color_legend, legend_explained, counts{annotations, by_type, by_color, unanchored, ocr_derived, low_confidence, merged_version_duplicates, unresolved_exports}, documents[{doc_id,path,type,status,annotations,by_type,by_color}], export_files, annotations[]`；同时写 `annotations.jsonl`。每个 annotation 的字段见 SKILL `关键 schema 速查`。操作记录写入 `operations.jsonl`（`annotate/document/…`、`annotate/finish`）。

## 6. 手工 sidecar 示例

```json
[{"type":"highlight","color":"blue","quote":"samples were stored at -80 C",
  "comment":"Storage condition read from scanned appendix","page":1,
  "ocr_derived":true,"confidence":"low","source_note":"read from pdf-render-tool image of page 1"}]
```

- `quote` 必须是你**真正看到**的文字；看不清就不要写 quote（保留 comment 或 type=ink + 低置信），并在 `source_note` 说明。
- `ocr_derived=true` 会被当作低置信证据（issues、recall.ocr_derived_hits）；不要用它冒充精确坐标。
- 写完后 `extract_annotations.py` 会重新编号（A001…），后续 note_plan/answer_plan 需按新 id 更新。

## 7. 已知限制

- `pdflite` 对无 ToUnicode 的字体、复杂版式/跨行高亮的 quote 可能不完整或为 partial；有 PyMuPDF/pypdf 时可优先用其文本/批注（实现保留接口）。扫描件/手写/墨迹需渲染后人工读图/sidecar。
- 文档没有 PDF 注释字典（被拍平/打印成图片的高亮）→ 只能靠 sidecar；不要凭空补。
- DOCX 高亮/批注若为修订/域/文本框中的结构，可能漏抽；漏抽如实反映在计数和 issues 中。
