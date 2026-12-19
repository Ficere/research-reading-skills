# 版本与重复（versions_and_duplicates）

## 1. 盘点与元数据

`extract_documents.py` 为每个文件记录：`path`, `sha256`, `size`, `mode`, `readable`, `type`, `status`（indexed/needs_ocr/inaccessible/empty_text/unsupported/parse_failed）, `blocks`, `pages`, `text_chars`, `metadata`, `metadata_provenance`, `inferred`, `errors`, `extraction_route`。元数据来源优先级：`metadata_overrides.json`（带 source）> `case.json` 逐文件 documents/files/metadata > 文件内嵌（DOCX/XLSX/PPTX core、PDF Info/XMP、MD frontmatter、JSON 顶层、HTML meta）> 文件名推断（标 `filename_inferred`）> 标题回退（首 heading）> 扩展名推断 `doc_type`。

## 2. 副本、别名、版本

`organize_versions.py` 生成 `library/versions.json`：

- **副本**：sha256 相同。同作品内保留一个 primary（非 copy 命名、可读、路径短），其余 `role=duplicate` 或显式 alias 的 `role=alias`；永远 `independent=false`。
- **别名**：`case.json` 的 `aliases/alias_map/renames/previous_names`；版本说明文本里的别名/曾用名；解析结果 `aliases[]`（alias/target/alias_doc/target_doc/source/resolved）；未解析 → `issues`。
- **版本**：同作品内内容不同且版本标记不同（或说明/相似度指示修订）。顺序：显式 `supersedes/replaces/旧版/最新` → 版本号（draft<preprint<submitted<accepted<published<final 或数值 v1<v2）→ 年份 → doc_id。相邻版本默认后者 supersedes 前者。
- **作品分组键**：DOI → 显式别名/版本说明/复制说明 → 规范化标题 + 第一作者（泛标题 notes/data/protocol/report/… 回退到路径 stem）→ 内容 token Jaccard（≥0.85 且 token≥30 合并；0.6–0.85 仅记 near_duplicate）。
- **canonical**：显式别名 target（若可读）→ 最新版本中可读、非副本/非别名者 → 最晚可读成员。只有 canonical 且可读成员 `independent=true`。**检测**：`doc_membership[doc_id] = {doc_id, path, sha256, version, work_id, canonical_doc_id, role, independent, supersedes, superseded_by, content_copy_of}`；`works[]`（members、version_order、duplicates、conflicts）、`duplicates[]`、`aliases[]`、`note_directives[]`、`unresolved_notes[]`。
- **元数据冲突**：同作品不同成员 year/authors/journal/doi/project/batch/version 不一致 → `works[].conflicts`（字段/成员值/裁决：work 级偏 canonical，其他保留审计）+ issue `metadata_conflict`。

## 3. 版本说明文本解析

`case_notes.json.version_notes` 来自 `case.json` 的 `version_notes/revision_notes/administrative_notes/file_notes/notes/changelog/version_history/revisions` 与输入目录里文件名含 version/changelog/notes/admin/alias/readme/manifest/metadata/index/revision/catalog/inventory/log/说明/版本/备注/元数据/目录/索引 的文本/JSON/CSV。关键词：`supersedes/replaces/latest/replaces/取代/替代/更新/最新版`、`copy/duplicate/identical/副本/复制`、`previous/older/prior/旧版/上一版`、`alias/renamed/formerly/又名/别名/曾用名`、`retract/withdraw/obsolete/deprecated/作废/撤回`。识别到的文件名（basename/stem/相对路径）解析为指令；未提到已知文件名 → `unresolved_notes`（不丢）。

## 4. 批注层面的版本合并（extract_annotations）

- 旧版/副本成员上的批注：key = `(type, color, norm(quote)[:200], norm(comment)[:120])`。若 canonical 文档有同 key → 合并：canonical 批注 `also_in += [{annotation_id, doc_id, path, version, role, independent:false, sha256}]`，非 canonical 批注从列表移除（`counts.merged_version_duplicates` 计数）。
- 若 canonical 没有同 key → 保留为非 canonical 批注：`version_specific=true`、`independent=false`、`canonical_doc_id` 指向 canonical；用于旧版检索（`version=old`）与历史对比。
- 笔记/检索：每条笔记/命中带 `work_id, canonical_doc_id, version, role, independent, evidence_group`；`independent_evidence` 只按 `work_id` 去重 canonical 命中；`also_in` 随命中/批注携带，不重复计数。`verify` 检查：
  - `E5_hit_independence_mismatch`（命中/笔记独立性与 membership 不符）、`E5_independent_not_canonical`（非 canonical 标独立）、`E5_evidence_group`；
  - `E7_independent_count`（独立来源数不等于独立命中按 work 去重）；
  - `E2_annotation_sha_mismatch`（批注 sha 与文档 sha 不符）。

## 5. 人工修正

- `work/metadata_overrides.json`：`{ "library/paper_v1.pdf": {"version":"1","year":2022,"source":"case.json#documents[0]"} }` → `extract_documents.py --only <path>`（保留其他文档/doc_id）→ `organize_versions.py` → `extract_annotations.py` → 后续全重跑。
- 别名/版本说明：可在 `work/case_notes.json` 的 `aliases`/`version_notes` 补充（可手工写，带来源），重跑 organize；或在 case.json 本身补（不改输入？输入只读；用 case_notes 或 overrides）。**不要**直接手改 versions.json/annotations.json 的独立性字段；改源头重跑。
- 重跑后 `annotation_id`/`note_id`/`hit_id` 可能变化，note_plan/answer_plan 必须按最新 json 更新；`verify` 会报 `E3_*/E5_*` 提醒。

## 6. 报告要写清

作品/成员/role/版本顺序；副本/别名/冲突；版本专属批注与合并数；旧版命中 `independent=false`、canonical 指向；未解析说明与 overrides 来源。
