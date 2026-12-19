# 检索与召回（retrieval_and_recall）

## 1. 查询计划（query_plan.json）

```json
{"questions": [
  {"id": "Q1", "question": "…（可省略，沿用 case.json 问题）",
   "concepts": [{"name": "metformin treatment", "variants": ["metformin", "treated with metformin", "二甲双胍"]},
                {"name": "buffer recipe", "variants": ["buffer recipe", "Tris", "NaCl", "HEPES", "缓冲液配方"]}],
   "filters": {"project": "PRJ-A", "note_type": "method", "tag": "protocol", "color": "yellow", "year": 2023},
   "required_aspects": ["Tris", "NaCl", "metformin"],
   "must_include_all": [], "must_include_any": [],
   "candidate_notes": ["N003"], "candidate_annotations": ["A004"]}
]}
```

- 没写 query_plan 时用 case.json 问题文本自动抽 token 当概念；有 query_plan 时同 id 合并、同文本合并、新 id 追加。
- **concepts**：2–6 个概念，变体 2–8 个（同义词、缩写/全称、中英写法、你读到的材料/方法/基因名、图例含义词）；可用 candidate 加权已读过的笔记/批注；`must_include_all` 要求块/辅助文本全部出现，`must_include_any` 任一。
- **required_aspects**：用实际会出现的词（如 "Tris","NaCl","metformin"；"incubation","30 minutes"），用于 coverage；不要写抽象长句（词不出现会被判缺失 → partial）。

## 2. 硬过滤（filters）

| 键 | 取值 | 说明 |
|---|---|---|
| `project` / `year` / `doc_type` / `file_type` / `path` / `title` / `work_id` / `doc_id` / `version` / `permission` / `status` / `language` | 值或列表 | 文档/作品级；缺字段=`field_missing`；`version=latest`=canonical，`version=old`=同作品旧版/副本（non-canonical，`independent=false`） |
| `note_type`（别名 `type`/`kind`） | question/method/finding/reusable/caveat/context/other | 笔记类型 |
| `annotation_type` | highlight/underline/comment/marginal_note/sticky_note/ink/… | 笔记源批注中任一类型 |
| `color` | 颜色名（yellow/green/blue/pink/…）或图例含义子串 | 源批注颜色或 `color_meaning` 匹配 |
| `tags`（别名 `tag`/`keyword`） | 字符串/列表 | 笔记 tags ∪ 文档 tags；列表=**全部**包含（支持通配/子串） |
| `entities`（别名 `entity`/`term`） | 字符串/列表 | 笔记 entities；列表=全部包含 |
| `authors`（别名 `author`） | 字符串/列表 | 文档 authors 子串匹配 |
| `question_ids`（别名 `question_id`） | Q1 等 | 笔记的 question_ids 包含 |
| `confidence` / `min_confidence` | low/medium/high | 笔记置信度 |
| `page` | 数字 | 源批注页码（任一） |
| 其他键 | 任意 | 若笔记/文档视图有该字段则比较，否则 `field_missing` |

比较规则：字符串大小写/全半角归一；列表值对 tags/entities 是全部包含，其他键是任一；`*`/`?` 通配；`year` 支持 `2020-2024` 范围；`version` 归一 `v2`=`2`；`permission=readable` 排除无读权限/元数据受限，`restricted` 要求受限；`min_confidence` 按 low<medium<high。

`filter_audit`：`total_candidates`（笔记数）、`passed`、`excluded_count`、`excluded[]`（note_id/doc_id/fails[{filter,required,doc_value,reason}]）、`excluded_by_reason`（`filter:reason` 计数）。`passed=0` → `not_found: filters_excluded_all_notes` + `filter_blockers`。**缺字段永不默认通过；不放宽过滤**；`relaxation_preview` 仅诊断（`used_as_answer=false`）且不得写进 hits/claims。

## 3. 打分与命中

- 文本：summary + claims + excerpt + 源批注 comment/quote + tags/entities + title；英文词形 + 中文二元组；SSR：`score = BM25 + 3×概念覆盖 + 1.2×短语加成 + 2×candidate`。
- 准入：非 candidate 需覆盖率≥0.34 或短语加成>0 或 BM25≥2.0；同文档最多 3 条、总 top-k 默认 8；排序：分数→独立→note_id。
- 命中是笔记级，`hit_id=Q1-H1`；附带每个源批注的 `page/block_id/section/char span/rect/type/color/color_meaning/quote/comment/ocr_derived`，以及 `also_in`（被合并的副本/版本批注）。
- 状态：有命中且要点覆盖→`answered`；有命中但要点缺失→`partial`；无命中且 passed=0→`not_found`（filters_excluded_all_notes + filter_blockers）；无命中且无笔记可查→`needs_review`（no_searchable_notes_after_filter）；无命中但存在无批注文档→`needs_review`（no_match_but_documents_without_annotations）；其他无命中→`not_found`（no_note_matched_query）。
- **召回缺口 `recall`**：`notes_passed_filters`、`notes_with_annotations`、`documents_without_annotations[{doc_id,path,status,reason}]`、`low_confidence_hits`、`ocr_derived_hits`。回答「没有」时同时说明：是过滤排除、还是文档没有批注/未 OCR、还是关键词没匹配。

## 4. 答案（answer_plan.json）

```json
{"answers": [
  {"id": "Q1", "status": "answered", "answer": "…综合结论…",
   "claims": [{"text": "The buffer recipe uses Tris 10 mM and NaCl 150 mM at pH 7.5.", "hit_ids": ["Q1-H1"]},
              {"text": "Cells were treated with 5 mM metformin for 24 h.", "hit_ids": ["Q1-H2"]}]},
  {"id": "Q4", "status": "not_found", "answer": "没有 2024 年文档：年份过滤排除全部笔记，未放宽条件。", "claims": []}
]}
```

- `hit_ids` 为该问题 hits 的 `hit_id`（也接受对应 `note_id`）；claim 数字必须在被引命中的 quote/comment/summary/section/title 或问题/过滤条件中（`E5_claim_unsupported_number`）。
- 无命中不得 `answered`；有命中不得 `not_found/needs_review`（`E6_*`）。
- 未命中时保留 `filter_blockers`/`recall`；`relaxation_preview` 注明「不是答案」。

## 5. 提高召回/精度

- 召回不足：补 concept 变体（同义/中英/缩写/批注里的实际词）；读 `notes.json` 看实际 tags/entities；`candidate_notes` 加入已读相关笔记；检查 filters 是否缺字段（补 `metadata_overrides.json` 重跑，而不是删 filter）；检查 `recall.documents_without_annotations`（补 OCR/sidecar）。
- 精度不足：`must_include_all` 加硬词；换专有名词；缩小 filters（project/year/note_type/color/tag）；`top-k` 不是解药。
- 跨版本比较：用 `version=old` 找旧版批注，确认 `independent=false` 与 `canonical_doc_id`；不要把旧版与 canonical 当两份独立证据。
- 重复运行：确定性排序。

## 6. 复核

`verify_outputs.py` 复算 filters（E5 与 search 同逻辑：`apply_filters`）、检查命中 note 存在/独立一致/canonical/evidence_group、quote 逐字存在于其批注或块、回答引用与数字支撑、状态一致、独立来源数（E7）、放宽候选不得进 hits。报告逐题列：状态/过滤审计/答案+claims/hits 表（#、hit、note、type、文件、版本、独立、页、章节、sha256）/每条 hit 的 quote/comment/summary/locator/also_in/recall/relaxation_preview。
