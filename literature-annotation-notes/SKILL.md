---
name: literature-annotation-notes
description: 从科研文献库（PDF 高亮/下划线/删除线/便签/页边批注/手写墨迹、Word 高亮与批注、网页剪藏 `<mark>`、Zotero/Hypothesis 等 JSON/CSV 批注导出、扫描件 OCR）抽取阅读批注，保留文件/页码/颜色/图例含义/原文片段/批注内容/坐标与锚点；按 note_plan 或启发式把批注结构化成带 type（question/method/finding/reusable/caveat/context）、verbatim excerpt、可核验 claims、tags/entities 的笔记；建立带多信号依据、可解释且控制过连的知识关联（同一术语不直接连边，单信号只进候选）；维护重复文件/版本归并与别名，不把副本重复计数；支持按主题/标签/实体/来源文献/作者/项目/年份/版本/颜色/批注类型/笔记类型检索并报告召回缺口。适用于「整理这篇论文的批注和笔记」「这些高亮分别是什么意思」「把批注做成可检索笔记」「哪些笔记相关」「找某文献里关于 X 的批注」等请求；输出 annotations.json、notes.json、associations.json、answers.json、library_index.json、evidence.json、report.md、issues.json、operations_log.json 与符合 output_contract 的 result.json。
---

# 阅读批注整理与检索：批注抽取 → 笔记结构化 → 可解释关联 → 可回链检索

输入是一个**文献库**：PDF（内嵌高亮/下划线/删除线/波浪线/便签/页边文字/墨迹）、Word（高亮与批注）、网页剪藏（`<mark>`/高亮/旁注）、批注导出（Zotero/Hypothesis/自定义 JSON/CSV）、以及扫描件（经 OCR/手写转录 sidecar）。目标：把散落的批注变成**可检索、可复用、可核对的笔记**，并且每条结论都能回到原文位置；重复文件与旧版本不重复计数；关联有依据、不过度连接；检索条件无法满足时如实说明原因。

## 何时使用

- 「把这篇 PDF/Word/网页里的批注都整理出来」「这些高亮/便签是什么意思（按颜色图例）」「把这些批注变成笔记并按问题/方法/结论/可复用/注意分类」「哪些笔记相关、为什么相关」「找出某文献/某项目中关于 X 的批注」「检查这个批注整理是否把副本当两份证据、是否过度关联」。
- 输入：`/input/case.json`（`case_id`、`questions`、`output_contract`、`color_legend`/`annotation_legend`、`documents` 元数据、`aliases`、`version_notes`、`links`、`tags/entities` 词表等）与 `/input/task.md`，以及 `/input` 下文件库。
- **不适用**：论文写作/综述、数据复现、存储系统权限建设；不修改输入文件、不绕过权限/加密；不编造未读到的批注或正文。

## 不可违反的规则

1. **先盘点再抽取**：列出全部文件（sha256/大小/权限/格式/状态/元数据）；不可读/加密/扫描件/损坏/不支持格式如实标 `inaccessible`/`needs_ocr`/`parse_failed`/`unsupported` 并写原因，不崩溃不编造。
2. **只认真实批注**：每条批注必须来自实际文件（PDF 注释字典、DOCX 高亮/批注、HTML 标记、批注导出或 Agent/OCR sidecar）；记录 `extraction.method`（pdflite-annot/docx-xml/html-markup/sidecar-export/agent-sidecar）、`confidence`、`ocr_derived`；不得凭空造 quote/comment/页码。
3. **颜色含义只来自图例**：`color_legend` 给出的才是 `color_meaning`；图例没有的颜色留空并进 `issues.json`（`color_not_in_legend`），不得臆测。
4. **锚定原文**：有 quote 的批注必须映射到文档块（`block_id` + `section` + `page` + `char_start/char_end`，`match=verbatim` 或 `token_overlap`）；便签/页边/手写可无 quote，标 `unanchored`/`comment_only` 并在 issues 记低置信/缺锚；页码是 PDF 物理页。`verify_outputs.py` 复核 quote 逐字存在与锚点一致。
5. **版本/副本不重复计数**：sha256 相同=副本；别名/版本说明/标题或 DOI 相同=同一作品；旧版本/副本中的批注若与 canonical 相同（type+color+quote+comment）合并进 canonical 的 `also_in`，标 `independent=false`；只在旧版存在的批注保留并标 `version_specific`/`independent=false`；只有 canonical 计为独立证据。
6. **笔记结构化**：每条笔记 type ∈ {question, method, finding, reusable, caveat, context, other}；必须 `annotation_ids` 非空、`excerpt` 逐字来自源批注 quote/comment 或源块；`claims` 每条引用 `annotation_ids`，claim 里的数字必须能在被引批注/源块中找到；不把未读到的内容写成笔记。
7. **关联可解释、控过连**：自动连边需多信号组合（共享标签/实体 + 第二信号；同作品 + 共享标签/实体/词汇相似；共享批注；或显式依据；`shared_author`/`same_project` 只是支撑信号，与同作品叠加也不足以连边，见 `reference/note_and_association_rules.md`）；**仅共享一个术语、仅同项目或仅同一篇论文的作者不连边**，只进 `candidate_links`；显式链接须有 `basis`；每条链接给出 signals/weight/explanation。`candidate_links` 永不计入 links。
8. **检索用硬过滤**：项目/年份/文件类型/文档类型/标签/实体/颜色/批注类型/笔记类型/作者/版本/权限等是硬约束；缺字段=`field_missing`，不默认满足；条件无法满足返回 `not_found` + `filter_blockers`（各过滤键排除数），`relaxation_preview` 仅诊断且 `used_as_answer=false`，绝不作答案。记录 `recall`：通过过滤的笔记数、无批注文档、低置信/OCR 命中。
9. **答案有据**：综合答案写 `answer_plan.json`；每条 claim 引用该问题 hits 的 `hit_id`（或 note_id），数字须在被引命中 quote/comment/summary/section/title 或问题/过滤中出现；区分「过滤排除 / 无批注抽取 / 检索无命中 / 低置信」。
10. **门禁**：`verify_outputs.py` 必须 `VERIFY: PASS`；`compose_outputs.py` 必须 `RESULT: PASS`。校验失败先修批注/笔记/关联/答案，不改校验器或伪造通过。
11. **诚实状态**：`status` 只取 `ok/partial/failed`，由脚本按实际填写；`partial` 时 issues/limitations 写明缺口（不可读、未解析导出、低置信/OCR、未结构化批注、候选关联、未答问题等）。
12. **不预置答案 / 最小请求**：隐藏案例从真实输入运行；`/app/output` 只放本次结果；64 请求/900 秒内先产出可交付版本再迭代。

## 运行契约

| 项 | 约定 |
|---|---|
| Skill 挂载 | `/skills/weekly-skill` |
| 输入 | `/input/case.json`、`/input/task.md`、`/input` 下文件库（PDF/DOCX/HTML/JSON/CSV/XML/TXT/MD 等；可能含扫描件、无权限、重复/旧版本、批注导出） |
| 工作目录 | `/app/work` |
| 输出目录 | `/app/output`；`result.json` 含 `case_id` + `output_contract` 全部字段 |
| 运行时工具 | 以 `environment/resources.yaml` 为准：`pdf-text-tool`、`pdf-render-tool`、`ocr-tool`、`office-renderer`、`browser-automation`。扫描件/手写/墨迹：渲染页面→读图/OCR→写 `work/sidecars/<sha256>.json`（页文本）与 `work/annotation_sidecars/<doc_id>.json`（实际看到的批注），再 `--only` 重抽。PDF 文本/批注用内置 `pdflite`（PyMuPDF/pypdf 若可用优先） |
| 依赖 | 仅 Python 3.8+ 标准库；无网络；无符号链接 |
| 资源限制 | 提交包 ≤50 个 UTF-8 文本文件、单文件 ≤500KB、总计 ≤2MB；白名单文本扩展名 |
| 输出（默认） | `annotations.json`、`notes.json`、`note_annotation_map.json`、`associations.json`、`answers.json`、`evidence.json`、`library_index.json`、`report.md`、`issues.json`、`operations_log.json`、`run_notes.json`、`result.json`；并按 `output_contract` 映射 |
| 状态 | `ok`（全部可读、有批注/笔记、问题全部 answered、无高/中问题、无 unresolved/低置信/未锚定）/`partial`（任何缺口、低置信、版本专属、未答问题、候选关联、校验警告）/`failed`（无可读文档） |

## 工作流（按顺序执行；命令可直接复制）

```bash
SKILL=/skills/weekly-skill; W=/app/work; O=/app/output; I=/input
mkdir -p "$W" "$O"
```

### Step 0 — 环境与输入侦察

```bash
python3 "$SKILL/scripts/probe_env.py" --work "$W"
python3 "$SKILL/scripts/read_case.py" --input "$I" --work "$W"
```

记下：`CASE_ID`、`OUTPUT_CONTRACT`、`QUESTIONS`、`COLOR_LEGEND`、`ALIASES`、`VERSION_NOTES`、`DOCS_META`、`EXPLICIT_LINKS`、`VOCAB`、`PDF_ROUTE` 与 `resources.yaml`。**完整读 `/input/task.md`**（可能指定笔记类型、必答问题、图例、输出要求）。问题为空时把你的问题写进 `work/query_plan.json`。

### Step 1 — 盘点 + 文档块抽取 + 版本分组

```bash
python3 "$SKILL/scripts/extract_documents.py" --input "$I" --work "$W"
python3 "$SKILL/scripts/organize_versions.py" --work "$W"
```

- `extract_documents.py`：遍历 `/input` 全部文件 → `$W/library/documents.json`（sha256/权限/状态/元数据来源/块数/页数/路线/错误）、`$W/library/blocks.jsonl`（PDF 页/段落 + bbox；DOCX 标题/段落/表格/批注；HTML 段落；CSV/JSON 记录等）。PDF 优先 PyMuPDF/pypdf，没有则内置 `pdflite`；扫描件经运行时工具写 sidecar 后 `--only <path>` 重抽（保留其他文档与 doc_id）。
- `organize_versions.py`：sha256 副本、显式别名、版本说明（supersedes/copy/older/alias/obsolete）、文件名版本标记、DOI/标题+作者分组、内容相似度 → `$W/library/versions.json`（works/canonical/role/independent/冲突/未解析说明）。检查：canonical 选对、旧版/副本 `independent=false`、别名 resolved。

### Step 2 — 抽取批注

```bash
python3 "$SKILL/scripts/extract_annotations.py" --input "$I" --work "$W"
```

来源与规则：

- **PDF**：内置 `pdflite` 读注释字典（Highlight/Underline/Squiggly/StrikeOut/Text/FreeText/Ink）→ 页/类型/颜色/Rect/被标注原文（文本按坐标映射，partial/line 置信）/评论/作者/时间。无文本层扫描件：注释若无 quote，可用 OCR 单块回退（`ocr_derived`）或由 Agent 写 `annotation_sidecars`。
- **DOCX**：`w:highlight` 高亮 run → quote（可跨连续 run）；`word/comments.xml` + `commentRangeStart/End` → 批注 quote/comment/author/date；锚定到段落块。
- **HTML 剪藏**：`<mark>`、class/id 含 highlight/hl/marked/annotation/comment/note/clip 的元素、`data-color`/`data-comment`/`data-quote`/`title`/`aria-label`；`style background` 颜色；锚定到段落块。
- **批注导出**：文件名含 annotation/highlight/zotero/hypothesis/批注/标注/划线/高亮/笔记，或 JSON/JSONL/CSV 形状为批注记录（quote/text/excerpt + page/comment/color/type/document/…）。按 `document/file/title/doi` 解析目标文档；解析不到再用 quote 在文档块中检索；仍解析不到 → `doc_id=UNRESOLVED`、`unresolved_target=true`（不丢，进 issues）。
- **Agent/OCR 手工 sidecar**（扫描件/手写/墨迹/读图得到）：`$W/annotation_sidecars/<doc_id 或 sha256 或 basename>.json`：

```json
[{"type": "highlight", "color": "blue", "quote": "samples were stored at -80 C",
  "comment": "Storage condition read from scanned appendix", "page": 1,
  "ocr_derived": true, "confidence": "low", "source_note": "read from pdf-render-tool image of page 1"}]
```

  （`.json` 也可为 `{"annotations":[...]}`；`.jsonl` 每行一条。`type` 可为 highlight/underline/squiggle/strikeout/sticky_note/marginal_note/comment/ink/handwritten/clip；颜色名 yellow/green/blue/pink/orange/purple/cyan/gray/black 或 黄/绿/蓝…；OCR/手写务必 `ocr_derived=true` 且 `confidence=low`/`medium`，不得编造。）
- **颜色含义**：`color_meaning` 仅取 `case_notes.color_legend`（来自 `case.json` 的 `color_legend/annotation_legend/color_meaning/legend/colors` 与图例文件）；未知颜色 `legend_explained=false`。
- **去重/版本**：同文档内相同 (type,color,page,quote,comment) 合并；旧版/副本批注若与 canonical 相同 → 合并到 canonical 的 `also_in`；只在旧版存在 → 保留 `version_specific=true`、`independent=false`、`canonical_doc_id` 指向 canonical。

输出 `$W/annotations.json`（+ `.jsonl`）：`counts`（by_type/by_color/unanchored/ocr_derived/low_confidence/merged_version_duplicates/unresolved_exports）、`documents` 摘要、`annotations[]`（`annotation_id`、`doc_id/path/sha256/work_id/canonical_doc_id/version/role/independent`、`type/color/color_meaning/legend_explained`、`quote/comment/quote_sha256/page/rect/author/created/tags`、`anchor{block_id,section,page,char_start,char_end,match,rect}`、`extraction{method,confidence,ocr_derived}`、`provenance`、`also_in`、`version_specific`、`unresolved_target`）。检查 `ANNOTATIONS/UNANCHORED/EXPORT` 打印与每文档计数。

**OCR/手写恢复**：渲染页面/OCR（`pdf-render-tool` + `ocr-tool`）→ 页文本写 `$W/sidecars/<sha256>.json`（`{"pages":[{"page":1,"text":"..."}],"metadata":{...}}`）→ 实际看到的批注写 `$W/annotation_sidecars/<doc_id>.json` →：

```bash
python3 "$SKILL/scripts/extract_documents.py" --input "$I" --work "$W" --only library/scan.pdf
python3 "$SKILL/scripts/organize_versions.py" --work "$W"
python3 "$SKILL/scripts/extract_annotations.py" --input "$I" --work "$W"
```

（重跑后 `annotation_id` 可能变化，后续 note_plan/answer_plan 必须按新 id 重写/重跑。）

### Step 3 — 写笔记计划并结构化

读 `$W/annotations.json`（全部批注）与 `/input/task.md`、问题，然后写 `$W/note_plan.json`（建议；不写则每个批注生成一条启发式笔记，结构化质量低）：

```json
{
  "notes": [
    {"note_id": "N001", "type": "finding", "annotation_ids": ["A004"],
     "summary": "当前（v2）缓冲液配方：Tris 10 mM + NaCl 150 mM、pH 7.5。",
     "claim": "The buffer recipe uses Tris 10 mM and NaCl 150 mM at pH 7.5.",
     "tags": ["buffer", "recipe"], "entities": ["Tris", "NaCl"], "question_ids": ["Q1"], "confidence": "high"},
    {"note_id": "N002", "type": "method", "annotation_ids": ["A006"],
     "summary": "方法批注：细胞用 5 mM metformin 处理 24 h；需核对浓度。",
     "claim": "Cells were treated with 5 mM metformin for 24 h.",
     "tags": ["metformin", "treatment"], "entities": ["Metformin"], "question_ids": ["Q1", "Q2"]}
  ]
}
```

- `annotation_ids` 可合并多个批注为一条笔记（如"方法步骤 + 注意"）；`basis_annotation_ids` 默认同 `annotation_ids`；可给 `excerpt`（必须逐字来自源批注/块，否则回退并记 plan_error）；`claims` 可多条 `{text, annotation_ids}`，`claim` 是单条快捷写法；`type` 必须合法，否则启发式+plan_error；未提及的批注自动生成启发式笔记（单批注）。
- **笔记类型判断**：question（疑问/待验证/是否/为什么/verify/check）、method（方法/流程/处理/孵育/检测/步骤）、finding（结果/发现/结论/提高/降低/表明/证据）、reusable（可复用/以后用/复用/保存）、caveat（注意/局限/风险/矛盾/不足）、context（背景/其他）；也可参考 `color_meaning`（如 "key result"→finding、"method"→method、"question"→question）。
- **tags/entities**：用受控词表（case.json `tags/entities/projects/methods` 等）、批注 tags、缩写/专有名词；不要滥用宽泛词（cell/study/data）做标签。

```bash
python3 "$SKILL/scripts/structure_notes.py" --work "$W"
```

输出 `$W/notes.json`：`stats`（notes/by_type/from_plan/heuristic/annotations_covered/without_note/plan_errors/claims/with_anchor）、`plan_errors[]`、`annotation_to_notes`、`notes[]`（`note_id/type/summary/claims[{text,annotation_ids}]/excerpt/excerpt_source/excerpt_sha256/annotation_ids/basis_annotation_ids/question_ids/tags/entities/doc_id/path/title/work_id/canonical_doc_id/version/role/independent/color/color_meaning/anchor/source_annotations/provenance`）。

### Step 4 — 知识关联

```bash
python3 "$SKILL/scripts/link_notes.py" --work "$W"
```

输出 `$W/associations.json`：`links[]`（`link_id/from/to/signals[{type,values,weight}]/signal_types/weight/explanation/explicit/explicit_basis`）、`candidate_links[]`（单信号/弱信号，**不连边**）、`note_document_links[]`、`indexes{tags,entities,authors,projects}`、`unresolved_explicit_links`、`stats`。连边规则（详见 reference）：共享标签/实体 + 第二信号；同作品 + 第二信号；共享批注；显式链接带 basis；仅一个共享术语/仅同项目 → 候选。若要加显式链接：在 `note_plan.json` 写 `"links": [["N001","N002","共同来自方法段 + 同一 Figure 1"]]` 或 `case.json` 的 `links`/`relations`，重跑 link_notes。

### Step 5 — 检索与答案

读 `/input/case.json` 问题、`$W/notes.json`、`$W/annotations.json`，写 `$W/query_plan.json`：

```json
{
  "questions": [
    {"id": "Q1", "question": "Which annotations discuss metformin treatment or the buffer recipe?",
     "concepts": [
       {"name": "metformin treatment", "variants": ["metformin", "metformin treatment", "treated with metformin", "二甲双胍"]},
       {"name": "buffer recipe", "variants": ["buffer recipe", "Tris", "NaCl", "HEPES", "缓冲液配方"]}],
     "filters": {"project": "PRJ-A"},
     "required_aspects": ["Tris", "NaCl", "metformin"],
     "must_include_all": [], "candidate_notes": [], "candidate_annotations": []}
  ]
}
```

- **filters 硬约束**（键名见下）；`note_type`（question/method/finding/reusable/caveat/context）、`annotation_type`（highlight/underline/comment/marginal_note/…）、`color`（颜色名或图例含义子串）、`tags`（列表=全包含）、`entities`、`authors`、`project`、`year`、`doc_type`、`file_type`、`path`、`work_id`、`doc_id`、`version`（`latest`/`old`/版本号）、`permission`、`question_ids`、`confidence`/`min_confidence`、`page`、`title`、`status`、`language`。
- **concepts**：2–6 个概念，每个 2–8 个变体（同义/缩写/中英/你读到的术语）；可用 `candidate_notes`/`candidate_annotations` 加权你已读过的相关笔记/批注；`must_include_all/any` 为硬词。
- `required_aspects` 用实际会出现的关键词（便于覆盖率检查）。

```bash
python3 "$SKILL/scripts/search_notes.py" --work "$W"
```

输出 `$W/search_results.json`：每问题 `status/answered|partial|not_found|needs_review`、`reason`、`filters`、`filter_audit`、`query`、`hits[]`、`coverage`、`independent_evidence`、`recall`（notes_passed_filters/notes_with_annotations/documents_without_annotations/low_confidence_hits/ocr_derived_hits）、`filter_blockers`、`relaxation_preview`。命中是**笔记级**：`hit_id(Q1-H1)/note_id/note_type/summary/claims/annotation_ids/annotations[]`（每个源批注的 page/block_id/section/char span/type/color/color_meaning/quote/comment/ocr_derived）、`doc_id/path/title/sha256/work_id/canonical_doc_id/version/role/independent/evidence_group`、`page/sections/block_ids/quote/comment/color/color_meaning/confidence/ocr_derived`、`score/score_breakdown/concept_matches/also_in`。

读命中原文后写 `$W/answer_plan.json`：

```json
{
  "answers": [
    {"id": "Q1", "status": "answered",
     "answer": "缓冲液配方：N001 批注 Tris 10 mM + NaCl 150 mM、pH 7.5；方法批注 N002：细胞用 5 mM metformin 处理 24 h。",
     "claims": [
       {"text": "The buffer recipe uses Tris 10 mM and NaCl 150 mM at pH 7.5.", "hit_ids": ["Q1-H1"]},
       {"text": "Cells were treated with 5 mM metformin for 24 h.", "hit_ids": ["Q1-H2"]}]},
    {"id": "Q4", "status": "not_found",
     "answer": "资料库中没有 2024 年的文档：年份过滤排除了全部笔记，未放宽条件。", "claims": []}
  ]
}
```

- `hit_ids` 必须是该问题 hits 的 id（也接受对应 note_id）；claim 里的数字必须来自被引命中的 quote/comment/summary/section/title 或问题/过滤；没有命中不得写 `answered`。
- 未命中时区分：过滤排除（`filter_blockers`）、无批注/低置信（`recall`）、检索无命中；`relaxation_preview` 永不作答案。

### Step 6 — 证据门禁与组装

```bash
python3 "$SKILL/scripts/verify_outputs.py" --work "$W"
python3 "$SKILL/scripts/compose_outputs.py" --input "$I" --work "$W" --output "$O"
```

必须 `VERIFY: PASS` 和 `RESULT: PASS`。常见 ERROR 与修法：

- `E2_annotation_quote_not_in_block` / `E2_annotation_span` / `E2_annotation_*_mismatch`：批注 quote 不在锚定块、锚点/页/节/sha 不一致 → 检查抽取/手工 sidecar 的 quote（必须逐字）；或修改锚点来源（可写 sidecar 精确 quote）。
- `E3_note_excerpt_not_verbatim`：笔记 excerpt 不在源批注/源块 → 改成源批注原文（plan `excerpt` 也须逐字）。
- `E3_claim_unsupported_number`：claim 数字不在源批注/块 → 改 claim 或补正确引用；`E3_claim_unknown_annotation`/`E3_note_unknown_annotation`：id 不存在 → 用最新 annotations.json 的 id；`E3_note_bad_type`：改合法 type。
- `E4_over_connected_link` / `E4_single_signal_link`：自动连边只有单信号/弱组合 → 删除该 link（只留 candidate）或在 note_plan/case 中给显式 basis；`E4_explicit_link_no_basis`：显式链接补 basis；`E4_candidate_also_link`：候选不得同时在 links；`E4_duplicate_link`：去重。
- `E5_filter_violation`：命中违反硬过滤 → 修 filters 或更换命中；`E5_hit_independence_mismatch`/`E5_independent_not_canonical`：独立性以 versions/notes 的 membership 为准；`E5_hit_quote_not_found`：命中 quote 不在批注/块 → 重跑 search；`E5_claim_bad_hit`/`E5_claim_unsupported_number`：修 answer_plan；`E5_relaxation_in_answers`：别把放宽候选写进 hits。
- `E1_missing_question`：case 问题缺结果 → 写进 query_plan 重跑 search；`E6_status_without_hits`/`E6_hits_with_notfound`：状态与命中不一致 → 按实际改。
- `E7_independent_count`：独立来源数不一致 → 重跑 search（不要手改计数）。

### Step 7 — 异常与恢复

| 情况 | 处置 |
|---|---|
| PDF 无文本层/扫描件 | `extract_documents` 标 `needs_ocr`；用 `pdf-render-tool`+`ocr-tool` 得文本写 `work/sidecars/<sha256>.json`；实际看到的批注写 `work/annotation_sidecars/<doc_id>.json`（带 `ocr_derived:true`、`confidence:low`、`source_note`）；`extract_documents --only` → organize → extract_annotations；仍无则如实标 unanchored/low |
| 手写/墨迹（PDF Ink） | 渲染页面读图，把实际文字/批注写 annotation_sidecar（quote+comment+color+page，`ocr_derived:true`）；不要虚构转写；读不清就保留 `type=ink`、无 quote、`ocr_derived:true` 并进 issues |
| 权限 000/加密/损坏/不支持 | 记录 status/errors；不绕过、不编造；issues 中给处置；相关问题的答案写明缺口 |
| 批注导出无法归属文档 | `doc_id=UNRESOLVED`、`unresolved_target=true`；不进笔记、不计入命中；issues `annotation_unresolved_target`；若能从 `document`/`title`/`doi` 补目标，改导出文件或 sidecar 后重跑 |
| 颜色未知 | `legend_explained=false`，`color_meaning` 留空；issues `color_not_in_legend`；需要时在 case.json `color_legend` 补色（以真实图例为准，不臆测） |
| 版本/别名分组错 | 写 `work/metadata_overrides.json`（`{path: {field: value, source: "..."}}`）→ `extract_documents --only <path>` → organize → 后续；或在 `work/case_notes.json` 补 aliases/version_notes；不要直接手改 versions.json |
| 笔记 plan 错误 | 看 `notes.json.plan_errors`：`unknown_annotation_id`（用新 annotations.json 的 id）、`invalid_note_type`、`excerpt_not_verbatim`（改 excerpt 或删除让其回退）；修 note_plan 重跑 structure_notes |
| 关联过少/过多 | 过少：补 note_plan 的 tags/entities（用受控词表/真实专有名词），给显式 links（带 basis）；过多：收窄 tags/entities（去掉宽泛词），多信号不足自动降为 candidate；**不要**手工往 links 里加单信号边 |
| 检索无结果 | 看 `filter_blockers`（放宽不是答案）、`recall.documents_without_annotations`（去补 OCR/sidecar）、`recall.low_confidence_hits`（补 sidecar 修正 quote）；扩 concepts/候选；仍无则如实 not_found/needs_review |
| 脚本异常 | 读 stderr；用 `--only` 缩小范围；写 `work/recovery_log.json`（`[{"action","target","status":"in_progress|ok|failed","detail"}]`）；compose 并入 operations；最终 status 如实 |
| 预算紧 | 先跑 Step 0–2（已有 annotations/library）→ 默认启发式 notes + link + search → compose（可能 partial）→ 再写 note_plan/query/answer 迭代覆盖 |

### Step 8 — 复核

- `verify_outputs.py --work /app/work` 重跑；按 `report.md` 的批注表（id/doc/page/type/color/meaning/quote/comment/block/anchor）+ `annotations.json` 的 anchor 回到源文件核对；`notes.json` 查 excerpt/claims；`associations.json` 查 signals/explanation/candidates；`books`? `answers.json` 查 claims 引用与过滤审计。
- 报告的 issues/limitations 必须与实际缺口一致（不可读、needs_ocr、低置信、OCR、未解析导出、未结构化批注、候选关联、未答问题）。

## 关键 schema 速查

**annotation**（`annotations.json.annotations[]`）：

```json
{"annotation_id": "A004", "doc_id": "D003", "path": "library/paper.pdf", "sha256": "…", "work_id": "W003",
 "canonical_doc_id": "D003", "version": "2", "role": "canonical", "independent": true,
 "type": "highlight", "color": "yellow", "color_meaning": "key result or claim", "legend_explained": true,
 "quote": "The buffer recipe uses Tris 10 mM and NaCl 150 mM at pH 7.5.", "comment": "Key buffer recipe note",
 "page": 1, "rect": [70, 715, 560, 735], "author": "Reader", "created": "D:20260101000000Z",
 "anchor": {"block_id": "D003:b0001", "section": "(root)", "page": 1, "char_start": 0, "char_end": 61, "match": "verbatim"},
 "extraction": {"method": "pdflite-annot", "confidence": "high", "ocr_derived": false},
 "also_in": [{"annotation_id": "A007", "doc_id": "D005", "role": "version", "independent": false}],
 "tags": [], "provenance": {"source_file": "library/paper.pdf"}, "version_specific": false, "unresolved_target": false}
```

**note**（`notes.json.notes[]`）：`note_id, type, summary, claims[{text,annotation_ids}], excerpt, excerpt_source, excerpt_sha256, annotation_ids, basis_annotation_ids, question_ids, tags, entities, doc_id, path, title, work_id, canonical_doc_id, version, role, independent, color, color_meaning, anchor, source_annotations[], provenance{generated_by,plan_note_id}, created_at`。

**link**（`associations.json.links[]`）：`link_id, from, to, signals[{type,values,weight}], signal_types, weight, explanation, explicit, explicit_basis, explicit_types, strong_signals, support_signals`。

**result.json**：`case_id, status, generated_at, summary, outputs{field:filename}, answer_status{id:status}, library_summary, annotations_summary, notes_summary, associations_summary, evidence_summary{hits,independent_sources}, issue_items[], limitations[], sources, run, <contract fields>`。`output_contract` 字段以「字段名 → 相对文件名」写入根并生成同名字段文件。

## 效率建议（64 请求 / 900 秒）

- Step 0–2 一条 batch（probe_env + read_case + extract_documents + organize_versions + extract_annotations）；Step 3 读一次 annotations.json 写 note_plan → structure_notes；Step 4–5 写 query_plan → link_notes + search_notes；Step 6 读 search_results 写 answer_plan → verify + compose。约 5–7 个模型请求。
- 长批注列表：先让启发式 notes 跑起来保证交付，再补 note_plan；answer_plan 可先引用自动命中。
- 校验报错按 code 批量修（改 plan 重跑比逐个手改输出可靠）。

## 局限

- 批注抽取依赖 PDF 内嵌注释、DOCX 高亮/批注、HTML 标记与批注导出；**手写/墨迹/扫描件**需渲染读图后由 Agent 写 sidecar（标 `ocr_derived=true`/低置信），文字转录可能有误，不作为精确坐标证据；未读到的批注不会自动出现。
- 内置 PDF 抽取（`pdflite`）是回退实现：复杂版面/加密/无文本层可能只有有限文本或空；注释文字若跨行/部分覆盖（`partial_line_approx`）可能不精确——以 `quote` 原文为准，必要时手工 sidecar 修正。
- 笔记类型/标签/实体是启发式或来自 note_plan；关联是词面/结构信号（共享标签/实体/同作品/同作者/同项目/词汇相似）+ 显式依据，可能漏掉语义关联（留 candidate 或显式链接）；不保证覆盖所有隐藏关联。
- 检索是词面+概念覆盖（无嵌入模型）；召回依赖 query_plan 变体与批注/笔记文本质量；过滤严格（缺字段=不满足）。
- 不评价文献质量或科学结论正确性；不修改输入；不绕过权限/加密；不联网。
- 未在目标隐藏案例/容器实跑，无平台分数；自检为合成数据。

## 文件分工

| 路径 | 作用 |
|---|---|
| `scripts/probe_env.py` | 环境探测（PDF/DOCX 路线、OCR、运行时工具、resources.yaml） |
| `scripts/read_case.py` | 解析 case.json：case_id、output_contract、questions、color_legend、aliases/version_notes/docs_meta、explicit_links、vocab；写 manifest/questions/case_notes |
| `scripts/skilllib.py` | 文本规范化、quote 定位、分词、sha256、IO、契约映射、操作日志 |
| `scripts/pdflite.py` | 无依赖 PDF 回退（页文本/坐标/元数据/批注字典） |
| `scripts/extract_documents.py` | 盘点+多格式文档块抽取（PDF/DOCX/XLSX/PPTX/TXT/MD/CSV/JSON/HTML/XML）；权限/扫描识别；sidecar/OCR 合并；元数据来源与 overrides |
| `scripts/organize_versions.py` | sha256 副本、别名、版本链、作品分组与 canonical、冲突 |
| `scripts/extract_annotations.py` | PDF/DOCX/HTML/批注导出发注 + Agent sidecar；归一化类型/颜色/图例；块锚定；版本合并/去重；annotations.json |
| `scripts/structure_notes.py` | note_plan/启发式 → 类型化笔记（verbatim excerpt、claims、tags/entities、anchor） |
| `scripts/link_notes.py` | 多信号、可解释、控过连的关联 + candidate_links + 索引 |
| `scripts/search_notes.py` | query_plan 概念扩展、硬过滤、BM25+概念覆盖、笔记级命中、过滤审计、召回缺口、放宽预览 |
| `scripts/verify_outputs.py` | 批注/笔记/关联/检索/答案门禁 E1–E7 |
| `scripts/compose_outputs.py` | 生成全部交付物并按 output_contract 映射；result.json；RESULT 门禁 |
| `scripts/selfcheck.py` | 合成库端到端自检（正例 + 12 负例 + OCR/sidecar 恢复 + 版本合并） |
| `reference/*.md` | 批注抽取、笔记与关联规则、检索与召回、版本与重复、异常处置、输出契约、质量清单 |
| `templates/*.json` | note_plan / query_plan / answer_plan 模板 |
| `examples/` | 合成文本案例输入与示例输出（**仅示例**，非正式案例答案） |

## 本地自检

```bash
python3 scripts/selfcheck.py --work /tmp/selfcheck-c050aaed
# 预期 RESULT: PASS (53/53 checks)
```

自造合成库（PDF v1/v2 内嵌批注、DOCX 高亮+批注、两份 HTML 剪藏、批注导出 JSON、无文本层扫描 PDF 批注、chmod 000、图例、版本说明、显式链接）：版本归并/旧版专属批注、OCR+annotation sidecar 恢复、note_plan 结构化 + 启发式、显式关联与"单标签不连边"候选、硬过滤检索（含不存在年份的 not_found+blockers+非答案预览）、answer_plan 与 verify/compose 正例，以及 12 个负例（伪造批注 quote、伪造笔记 excerpt、claim 数字无支撑、单信号过连、候选又进 links、显式链接缺 basis、命中独立性翻转、命中违反过滤、缺问题结果、无命中却 answered、claim 引用不存在 hit、答案 claim 数字无支撑）全部被门禁拒绝。自检在 `/tmp` 下运行，不写提交包。
