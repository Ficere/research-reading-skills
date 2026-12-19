# 输出契约（output_contract）

## 1. 输入侧

`read_case.py` 读取 `case.json`：

- `case_id`/`caseId`/`case_name`/`case`（缺省输入目录名）
- `output_contract`（或 `outputs`/`output_files`/`required_outputs`/`deliverables`；dict/list/str）
- `questions`/`queries`/`search_questions`/`asks`/`information_needs`/`retrieval_questions`/`user_questions`（字符串或含 `question/text/query`、`filters`、`required_aspects` 的对象）
- 文档元数据：`documents`/`files`/`library`/`corpus`/`materials`/`file_metadata`/`metadata`/`catalog`（list 或按路径 dict）
- 别名/版本：`aliases`/`alias_map`/`renames`/`previous_names`；`version_notes`/`revision_notes`/`administrative_notes`/`file_notes`/`notes`/`changelog`/`version_history`/`revisions`
- 图例：`color_legend`/`annotation_legend`/`color_meaning`/`color_meanings`/`legend`/`colors`/`annotation_colors`/`colour_legend`（dict/list/str）以及输入目录中文件名含 legend/color/图例/颜色/色标 的 JSON/文本
- 显式关联：`links`/`relations`/`associations`/`note_links`/`explicit_links`/`related_notes`（[a,b,basis] / {from,to,basis}）
- 词表：`tags`/`entities`/`vocabulary`/`controlled_vocabulary`/`projects`/`authors`/`methods`/`topics`/`subjects`
- 输入文件：`/input` 下全部文件（排除 case.json/task.md/隐藏文件），保留相对路径与 doc_id（`D001`…按相对路径排序）。

`output_contract` 字段→文件（`skilllib.contract_target`）：关键词→ `annotations`/`notes`/`associations`/`answers`(search/query/retriev/answer)/`evidence`/`library_index`(index/inventory/library/metadata/version/duplicate)/`report`/`issues`/`operations`(log/trace/audit)/`result`；说明含文件名则用该名。`result.json` 同名字段写入根并生成文件。

## 2. 输出文件

| 文件 | 必写 | 内容 |
|---|---|---|
| `annotations.json` | 是 | `{case_id, generated_at, color_legend, counts{annotations,by_type,by_color,unanchored,ocr_derived,low_confidence,merged_version_duplicates,unresolved_exports}, documents[], export_files[], annotations[]}`；`.jsonl` 版也写在 work |
| `notes.json` | 是 | `{case_id, generated_at, note_plan_used, allowed_types, stats{annotations,notes,by_type,from_plan,heuristic,annotations_covered,annotations_without_note,annotations_in_multiple_notes,plan_errors,claims,with_anchor}, plan_errors[], annotation_to_notes{}, notes[]}` |
| `note_annotation_map.json` | work | annotation_id → [note_id] |
| `associations.json` | 是 | `{case_id, generated_at, stats, policy, links[], candidate_links[], note_document_links[], indexes{tags,entities,authors,projects}, unresolved_explicit_links[]}` |
| `answers.json` | 是 | `{case_id, generated_at, status, questions:[{id, question, status, reason, answer, claims[], auto_generated, filters, filter_audit, filter_blockers, coverage, independent_evidence, recall, hits[], relaxation_preview}]}` |
| `evidence.json` | 是 | `{case_id, generated_at, evidence:[hit + question_id + question], count, independent_sources[]}` |
| `library_index.json` | 是 | `{case_id, input_dir, summary, documents[], works[], duplicates[], aliases[], version_note_directives[], unresolved_version_notes[], doc_membership{}, color_legend{}, permissions[], annotation_summary{counts,by_doc,export_files}, stats}` |
| `report.md` | 是 | 中文为主；结构见 SKILL Step 8 / compose |
| `issues.json` | 是 | `{case_id, count, issues:[{id, severity(high/medium/low), type, target, detail, action}]}` |
| `operations_log.json` | work/output | `{case_id, count, operations:[{ts, step, action, target, status, detail}]}` |
| `run_notes.json` | work/output | 技能/版本/输入/note_plan/answer_plan 标记/校验/限制/恢复标记 |
| `result.json` | 是 | `{case_id, status(ok/partial/failed), generated_at, summary{}, outputs{field:filename}, answer_status{}, library_summary, annotations_summary, notes_summary, associations_summary, evidence_summary{hits,independent_sources}, issue_items[], limitations[], sources, run, <contract fields>}` |
| 契约映射文件 | 每契约字段 | 按 kind 内容写同名文件；`result[field]=filename` |

**注意**：`result.json` 的内部汇总键使用 `*_summary` / `issue_items`，避免与常见契约字段名（`annotations`/`notes`/`associations`/`issues`/`evidence` 等）冲突；契约字段始终在根上以「字段→文件名」出现。

## 3. 门禁不变量

- `verify_outputs.py`：`E1` 问题覆盖、`E2` 批注（文档/sha/锚点/页/节/引文逐字/版本合并）、`E3` 笔记（type/annotation_ids/excerpt 逐字/claims 引用与数字）、`E4` 关联（显式 basis、多信号、候选不得进 links、重复）、`E5` 命中（note 存在、过滤复算、独立性/canonical/evidence_group、quote 逐字、answer claims 引用与数字）、`E6` 状态一致、`E7` 独立来源数。
- `compose_outputs.py`：默认交付齐全非空；每个契约字段文件存在非空；`result.json` 含 `case_id` + 全部契约字段；输出仅白名单文本扩展名；`RESULT: PASS`。
- 阻断错误：`E2_annotation_*`、`E3_*`、`E4_over_connected_link`/`E4_single_signal_link`/`E4_explicit_link_no_basis`/`E4_candidate_also_link`/`E4_duplicate_link`/`E4_link_unknown_note`、`E5_hit_*`/`E5_claim_*`/`E5_filter_violation`/`E5_audit_passed`/`E5_relaxation_*`、`E6_*`、`E7_independent_count`、`E1_*`。
- 非阻断 warning：`E2_annotation_unanchored`（无块锚的 quote）、`E3_claim_low_overlap` / `E3_claim_basis_outside_note` / `E3_note_unresolved_annotation`、`E5_claim_low_overlap`、`E1_no_results`、`E5_plan_missing_question`。

## 4. 退出码

| 脚本 | 退出码 | 打印 |
|---|---|---|
| `probe_env.py` | 0 | PYTHON/TOOLS/PY_MODULES/PDF_ROUTE… |
| `read_case.py` | 0 | CASE_ID/CORPUS_FILES/OUTPUT_CONTRACT/QUESTIONS/COLOR_LEGEND/EXPLICIT_LINKS/VOCAB |
| `extract_documents.py` | 0 | 每文件 doc_id/type/status/blocks/chars；SUMMARY |
| `organize_versions.py` | 0 | WORKS/canonical/conflicts |
| `extract_annotations.py` | 0 | ANNOTATIONS/by_type/by_color/UNANCHORED/OCR_DERIVED/LOW_CONF/MERGED_DUP/UNRESOLVED_EXPORTS/每文档 |
| `structure_notes.py` | 0 | NOTES/by_type/from_plan/heuristic/COVERED/PLAN errors |
| `link_notes.py` | 0 | LINKS/candidates/explicit/unresolved/SIGNAL TYPES/INDEXES |
| `search_notes.py` | 0（无问题 2） | QUESTIONS/每问题 status/reason/hits/filter_blockers |
| `verify_outputs.py` | 0=PASS / 1=FAIL | ERROR/WARN/CHECK/VERIFY |
| `compose_outputs.py` | 0=PASS / 1=FAIL | STATUS/ANNOTATIONS/NOTES/LINKS/ANSWERS/CONTRACT/FILES/GATE_ERROR/RESULT |

`compose_outputs.py` 即使校验失败也写出已生成交付物（保底），但 `RESULT: FAIL` 不得视为完成；按 ERROR 修后重跑。

## 5. 资源与依赖

仅 Python 3 标准库；无网络、无符号链接；提交包 ≤50 文本文件/≤500KB/≤2MB；运行产物（渲染图、PDF 等二进制）只放 `/app/work`，不进 `/app/output`。
