# 阅读批注整理与检索报告 / Literature Annotation Notes Report

- **case_id**: `EXAMPLE-c050aaed`
- **status**: `ok`
- **generated_at (UTC)**: 2026-12-19T01:01:49Z
- **输入目录**: `outputs/examples/synthetic_case/input`；文件数: 2；问题数: 3

## 1. 范围与方法

- **盘点**：遍历输入全部文件；sha256/大小/权限/状态/元数据/块数/抽取路线；失败/需 OCR/不可读如实记录。
- **批注抽取**：PDF 内嵌批注（Highlight/Underline/Squiggly/StrikeOut/Text/FreeText/Ink）→ 页码/类型/颜色/Rect/被标注原文/评论/作者/时间；DOCX 高亮与批注（w:highlight、comments.xml + commentRangeStart/End）；HTML 剪藏（`<mark>`/highlight/comment/note 类、data-color/comment）；sidecar 导出（JSON/CSV 的 Zotero/Hypothesis 等形状）归一化；Agent/OCR 手工 sidecar（`work/annotation_sidecars/<doc_id>.json`）。
- **锚点**：批注 quote 映射到文档块（`block_id` + `char_start/char_end` + `section` + `page`）；无 quote 的便签/手写标注标 `unanchored`/低置信；OCR/手写标 `ocr_derived`。
- **版本/去重**：sha256 副本、别名、版本说明、标题/DOI 分组；旧版本/副本的同一批注合并到 canonical 的 `also_in`，不重复计数；仅旧版有的批注保留并标 `version_specific`/`independent=false`。
- **笔记结构化**：`note_plan.json` 或启发式 → 每条笔记含 type（question/method/finding/reusable/caveat/context）、summary、claims（引用 annotation_ids）、verbatim excerpt、tags/entities、anchor、来源批注；每条 claim 的数字必须能回到被引批注/源块。
- **知识关联**：共享标签/实体/同作品/同作者/同项目/共享批注/词汇相似 → 多信号组合才连边；**仅共享一个术语或仅同项目 → 只进 candidate_links，不连边**；显式链接需带 basis；记录信号、权重、解释。
- **检索**：概念扩展（同义/缩写/中英）+ 硬过滤（project/year/doc_type/file_type/tag/entity/note_type/annotation_type/color/version/permission/author/…）+ BM25/概念覆盖；返回笔记级命中与批注/页码/引文锚点；过滤不可满足如实 `not_found` + `filter_blockers`；`relaxation_preview` 仅诊断非答案；记录 recall 缺口。

## 2. 资料库清单与版本

- 状态计数: `{"indexed": 2}`
- 批注计数: `{"annotations": 5, "by_type": {"highlight": 3, "marginal_note": 1, "underline": 1}, "by_color": {"yellow": 1, "pink": 1, "(none)": 1, "blue": 1, "green": 1}, "unanchored": 0, "ocr_derived": 0, "low_confidence": 0, "merged_version_duplicates": 0, "unresolved_exports": 0}`
- 图例 color_legend: `{"yellow": "key result or claim", "pink": "important context", "blue": "questions / verify", "green": "method / reusable protocol"}`

| ID | 文件 | 类型 | 状态 | 块 | 字符 | sha256 | project/year/version/type |
|---|---|---|---|---|---|---|---|
| D001 | annotations_export.json | json | indexed | 2 | 302 | 055ae116377c | — / — / v— / json |
| D002 | clipping.html | html | indexed | 5 | 241 | f01cb741c620 | PRJ-EX / 2023 / v— / clipping |


作品数 2；版本链作品 0；sha256 重复组 0；别名 0；元数据冲突 0。批注合并的版本重复 0 条。

| 作品 | 标题 | canonical | 成员(role, * = 非独立) | 冲突字段 |
|---|---|---|---|---|
| W001 | annotations_export | D001 | D001(canonical) | — |
| W002 | Web clipping example | D002 | D002(canonical) | — |

## 3. 批注清单（带原文/位置/颜色含义）

| id | doc | page | type | color | meaning | quote | comment | block | anchor | indep | method |
|---|---|---|---|---|---|---|---|---|---|---|---|
| A001 | D002 | — | highlight | yellow | key result or claim | Recovery improved by 25% after treatment. | key result for our assay | D002:b0002 | verbatim | yes | html-markup |
| A002 | D002 | — | highlight | pink | important context | Metformin activates AMPK in liver cells. | background context | D002:b0003 | verbatim | yes | html-markup |
| A003 | D002 | — | marginal_note | — |  | Protocol: incubate for 30 minutes. | reuse this protocol | D002:b0004 | verbatim | yes | html-markup |
| A004 | D002 | — | underline | blue | questions / verify | Recovery improved by 25% after treatment. | verify the 25% number | D002:b0002 | verbatim | yes | sidecar-export |
| A005 | D002 | — | highlight | green | method / reusable protocol | Recovery was measured at 450 nm in the plate reader. | OD450 readout | D002:b0005 | verbatim | yes | sidecar-export |


## 4. 结构化笔记

- 笔记 5 条（plan 4 / heuristic 1）；类型 {"finding": 1, "method": 1, "context": 1, "question": 1, "reusable": 1}；覆盖批注 5/5；claim 4 条；有锚点 5 条；plan_errors 0。

| note | type | summary | annotations | block | page | tags | by |
|---|---|---|---|---|---|---|---|
| N001 | finding | 关键结果：处理后恢复率提高 25%。 | A001 | D002:b0002 | — | recovery,result | note_plan |
| N002 | method | 可复用方法：孵育 30 分钟。 | A003 | D002:b0004 | — | protocol,incubation | note_plan |
| N003 | context | 背景：metformin 在肝细胞中激活 AMPK。 | A002 | D002:b0003 | — | AMPK,metformin | note_plan |
| N004 | question | 待核对：25% 这个数字是否可靠？ | A004 | D002:b0002 | — | verify | note_plan |
| N005 | reusable | OD450 readout | A005 | D002:b0005 | — | recovery,plate,reader,readout,clipping,e | heuristic |

- **N001** claims:
  - Recovery improved by 25% after treatment. `[A001]`
- **N002** claims:
  - Protocol: incubate for 30 minutes. `[A003]`
- **N003** claims:
  - Metformin activates AMPK in liver cells. `[A002]`
- **N004** claims:
  - Recovery improved by 25% after treatment. `[A004]`

## 5. 知识关联（可解释、控制过连）

- 连边 2（explicit 1 / auto 1）；候选（单信号/弱信号，不连）8；按信号类型: `{"shared_tag": 1, "same_work": 2, "shared_author": 2, "same_project": 2}`；未解析显式链接 0。

| link | from | to | weight | explicit | signals | explanation |
|---|---|---|---|---|---|---|
| L001 | N001 | N005 | 0.85 | no | shared_tag,same_work,shared_author,same_project | shared_tag=recovery; same_work=W002; shared_author=d. reader,reader; same_project=prj-ex |
| L002 | N001 | N002 | 0.50 | yes | same_work,shared_author,same_project | explicit[explicit_plan_link] basis=同一篇剪藏中的同一实验：结果与可复用方法相呼应; same_work=W002; shared_author=d. reader,reader; same_project=prj-ex |

**候选（只记录，不连边；单信号/弱信号）**

| candidate | from | to | weight | signals | explanation |
|---|---|---|---|---|---|
| C001 | N001 | N003 | 0.50 | same_work,shared_author,same_project | same_work=W002; shared_author=d. reader,reader; same_project=prj-ex |
| C002 | N001 | N004 | 0.50 | same_work,shared_author,same_project | same_work=W002; shared_author=d. reader,reader; same_project=prj-ex |
| C003 | N002 | N003 | 0.50 | same_work,shared_author,same_project | same_work=W002; shared_author=d. reader,reader; same_project=prj-ex |
| C004 | N002 | N004 | 0.50 | same_work,shared_author,same_project | same_work=W002; shared_author=d. reader,reader; same_project=prj-ex |
| C005 | N002 | N005 | 0.50 | same_work,shared_author,same_project | same_work=W002; shared_author=d. reader,reader; same_project=prj-ex |
| C006 | N003 | N004 | 0.50 | same_work,shared_author,same_project | same_work=W002; shared_author=d. reader,reader; same_project=prj-ex |
| C007 | N003 | N005 | 0.50 | same_work,shared_author,same_project | same_work=W002; shared_author=d. reader,reader; same_project=prj-ex |
| C008 | N004 | N005 | 0.50 | same_work,shared_author,same_project | same_work=W002; shared_author=d. reader,reader; same_project=prj-ex |

- **tags 索引** (12): recovery→N001,N005; result→N001; protocol→N002; incubation→N002; ampk→N003; metformin→N003; verify→N004; plate→N005; reader→N005; readout→N005; clipping→N005; example→N005
- **entities 索引** (5): recovery→N001; incubation→N002; ampk→N003; metformin→N003; od450→N005
- **authors 索引** (2): d. reader→N001,N002,N003,N004,N005; reader→N001,N002,N003,N004,N005
- **projects 索引** (1): PRJ-EX→N001,N002,N003,N004,N005

## 6. 检索结果与答案

### Q1 — Which annotations discuss the recovery result or metformin?

- **状态**: `answered`（hits_found）
- **硬过滤**: `(none)`
- **过滤审计**: 通过 5 / 共 5；排除 0；原因 {}

**答案**：关于恢复结果：批注 N001 记录恢复率提高 25%；N003 提供背景（metformin 激活肝细胞 AMPK）。

**可核验论断**：
- Recovery improved by 25% after treatment. `[Q1-H2]`
- Metformin activates AMPK in liver cells. `[Q1-H1]`

- **召回/缺口**: passed_notes=5; docs_without_annotations=['annotations_export.json']; low_conf_hits=0; ocr_hits=0
| # | hit | note | type | 文件 | 版本 | 独立 | 页 | 章节 | sha256 |
|---|---|---|---|---|---|---|---|---|---|
| 1 | Q1-H1 | N003 | context | clipping.html | v— | yes | — | Lab blog: recovery pilot | f01cb741c620 |
| 2 | Q1-H2 | N001 | finding | clipping.html | v— | yes | — | Lab blog: recovery pilot | f01cb741c620 |
| 3 | Q1-H3 | N004 | question | clipping.html | v— | yes | — | Lab blog: recovery pilot | f01cb741c620 |

**Q1-H1** `clipping.html` (note `N003`, annotations A002, score 8.55, 独立=True, work `W002`)

- quote: Metformin activates AMPK in liver cells.
- comment: background context
- summary: 背景：metformin 在肝细胞中激活 AMPK。
- locator: page=None sections=['Lab blog: recovery pilot'] blocks=['D002:b0003'] quote_span_anchor=[('A002', 12, 52)]

**Q1-H2** `clipping.html` (note `N001`, annotations A001, score 7.71, 独立=True, work `W002`)

- quote: Recovery improved by 25% after treatment.
- comment: key result for our assay
- summary: 关键结果：处理后恢复率提高 25%。
- locator: page=None sections=['Lab blog: recovery pilot'] blocks=['D002:b0002'] quote_span_anchor=[('A001', 14, 55)]

**Q1-H3** `clipping.html` (note `N004`, annotations A004, score 5.32, 独立=True, work `W002`)

- quote: Recovery improved by 25% after treatment.
- comment: verify the 25% number
- summary: 待核对：25% 这个数字是否可靠？
- locator: page=None sections=['Lab blog: recovery pilot'] blocks=['D002:b0002'] quote_span_anchor=[('A004', 14, 55)]

### Q2 — What protocol details are annotated?

- **状态**: `answered`（hits_found）
- **硬过滤**: `{"tags": "protocol"}`
- **过滤审计**: 通过 1 / 共 5；排除 4；原因 {"tags:": 4}

**答案**：方法批注 N002：孵育 30 分钟。

**可核验论断**：
- Protocol: incubate for 30 minutes. `[Q2-H1]`

- **召回/缺口**: passed_notes=1; docs_without_annotations=['annotations_export.json']; low_conf_hits=0; ocr_hits=0
| # | hit | note | type | 文件 | 版本 | 独立 | 页 | 章节 | sha256 |
|---|---|---|---|---|---|---|---|---|---|
| 1 | Q2-H1 | N002 | method | clipping.html | v— | yes | — | Lab blog: recovery pilot | f01cb741c620 |

**Q2-H1** `clipping.html` (note `N002`, annotations A003, score 8.05, 独立=True, work `W002`)

- quote: Protocol: incubate for 30 minutes.
- comment: reuse this protocol
- summary: 可复用方法：孵育 30 分钟。
- locator: page=None sections=['Lab blog: recovery pilot'] blocks=['D002:b0004'] quote_span_anchor=[('A003', 15, 49)]

### Q3 — Find annotations from 2024

- **状态**: `not_found`（filters_excluded_all_notes）
- **硬过滤**: `{"year": 2024}`
- **过滤审计**: 通过 0 / 共 5；排除 5；原因 {"year:value_mismatch": 5}
- **过滤阻断**: `{"year:value_mismatch": 5}`

**答案**：没有 2024 年的文档：年份过滤排除了全部笔记，未放宽条件。

- **召回/缺口**: passed_notes=0; docs_without_annotations=['annotations_export.json']; low_conf_hits=0; ocr_hits=0
（无命中；按硬过滤与已抽取批注范围如实报告，未放宽过滤。）

**仅诊断：忽略过滤后的候选（不是答案，不可引用）**

- `N002` (D002): 可复用方法：孵育 30 分钟。 — 违反: [{"filter": "year", "required": 2024, "doc_value": 2023, "reason": "value_mismatch"}]
- `N001` (D002): 关键结果：处理后恢复率提高 25%。 — 违反: [{"filter": "year", "required": 2024, "doc_value": 2023, "reason": "value_mismatch"}]
- `N005` (D002): OD450 readout — 违反: [{"filter": "year", "required": 2024, "doc_value": 2023, "reason": "value_mismatch"}]

## 7. 问题、限制与恢复

| ID | 严重度 | 类型 | 对象 | 详情 | 处置 |
|---|---|---|---|---|---|
| IS001 | low | association_candidates_only | associations | 8 candidate pair(s) had only one/weak signal and were NOT linked | review candidate_links; add explicit basis in note_plan.json if a link is justified |
| IS002 | low | question_not_found | Q3 | status=not_found reason=filters_excluded_all_notes blockers={"year:value_mismatch": 5} docs_without_annotations=['annotations_export.json'] | inspect filters/query plan/notes extraction; never relax hard filters silently |

- Annotation extraction relies on embedded PDF annotations, DOCX highlights/comments and HTML markup; handwritten/ink/scan marks need rendered-page reading and agent sidecars (marked ocr_derived/low confidence).
- Associations are explainable multi-signal links (shared tag/entity, same work/author/project, lexical similarity); single shared terms are candidates only. Semantic links not backed by these signals are left to note_plan/case explicit links.

## 8. 操作记录（可复核）

- 操作条数 36；汇总 `{"extract/start/ok": 1, "extract/index_document/ok": 2, "extract/finish/ok": 1, "organize/work_group/ok": 2, "annotate/exports/ok": 1, "annotate/document/no_annotations": 1, "annotate/document/ok": 1, "annotate/finish/ok": 1, "notes/note/ok": 5, "link/link/ok": 12, "link/associations/ok": 2, "search/question/answered": 4, "search/question/not_found": 2, "compose/assemble_outputs/ok": 1}`

| time | step | action | target | status | detail |
|---|---|---|---|---|---|
| 2026-12-19T01:01:29Z | extract | start | 2 files | ok | input=outputs/examples/synthetic_case/input prefer_sidecar=False |
| 2026-12-19T01:01:29Z | extract | index_document | annotations_export.json | ok | doc_id=D001 type=json status=indexed blocks=2 chars=302 route=stdlib-json |
| 2026-12-19T01:01:29Z | extract | index_document | clipping.html | ok | doc_id=D002 type=html status=indexed blocks=5 chars=241 route=stdlib-html |
| 2026-12-19T01:01:29Z | extract | finish | library | ok | {"files": 2, "indexed": 2, "needs_ocr": 0, "inaccessible": 0, "parse_failed": 0, "empty_text": 0, "unsupported": 0, "blocks": 7, "text_chars": 543, "b |
| 2026-12-19T01:01:29Z | organize | work_group | W001 | ok | canonical=D001 members=[D001=canonical] |
| 2026-12-19T01:01:29Z | organize | work_group | W002 | ok | canonical=D002 members=[D002=canonical] |
| 2026-12-19T01:01:29Z | annotate | exports | sidecar-exports | ok | files=1 records=2 |
| 2026-12-19T01:01:29Z | annotate | document | annotations_export.json | no_annotations | annotations=0 by_type={} by_color={} |
| 2026-12-19T01:01:29Z | annotate | document | clipping.html | ok | annotations=5 by_type={"highlight": 3, "marginal_note": 1, "underline": 1} by_color={"yellow": 1, "pink": 1, "(none)": 1, "blue": 1, "green": 1} |
| 2026-12-19T01:01:29Z | annotate | finish | annotations | ok | {"annotations": 5, "by_type": {"highlight": 3, "marginal_note": 1, "underline": 1}, "by_color": {"yellow": 1, "pink": 1, "(none)": 1, "blue": 1, "gree |
| 2026-12-19T01:01:33Z | notes | note | N001 | ok | type=finding annotations=A001 from=note_plan anchor=D002:b0002 |
| 2026-12-19T01:01:33Z | notes | note | N002 | ok | type=method annotations=A003 from=note_plan anchor=D002:b0004 |
| 2026-12-19T01:01:33Z | notes | note | N003 | ok | type=context annotations=A002 from=note_plan anchor=D002:b0003 |
| 2026-12-19T01:01:33Z | notes | note | N004 | ok | type=question annotations=A004 from=note_plan anchor=D002:b0002 |
| 2026-12-19T01:01:33Z | notes | note | N005 | ok | type=reusable annotations=A005 from=heuristic anchor=D002:b0005 |
| 2026-12-19T01:01:33Z | link | link | N001<->N005 | ok | weight=0.85 explicit=False signals=shared_tag,same_work,shared_author,same_project |
| 2026-12-19T01:01:33Z | link | link | N001<->N002 | ok | weight=0.50 explicit=True signals=same_work,shared_author,same_project |
| 2026-12-19T01:01:33Z | link | link | N001<->N003 | ok | weight=0.50 explicit=False signals=same_work,shared_author,same_project |
| 2026-12-19T01:01:33Z | link | link | N001<->N004 | ok | weight=0.50 explicit=False signals=same_work,shared_author,same_project |
| 2026-12-19T01:01:33Z | link | link | N002<->N003 | ok | weight=0.50 explicit=False signals=same_work,shared_author,same_project |
| 2026-12-19T01:01:33Z | link | link | N002<->N004 | ok | weight=0.50 explicit=False signals=same_work,shared_author,same_project |
| 2026-12-19T01:01:33Z | link | link | N002<->N005 | ok | weight=0.50 explicit=False signals=same_work,shared_author,same_project |
| 2026-12-19T01:01:33Z | link | link | N003<->N004 | ok | weight=0.50 explicit=False signals=same_work,shared_author,same_project |
| 2026-12-19T01:01:33Z | link | link | N003<->N005 | ok | weight=0.50 explicit=False signals=same_work,shared_author,same_project |
| 2026-12-19T01:01:33Z | link | link | N004<->N005 | ok | weight=0.50 explicit=False signals=same_work,shared_author,same_project |
| 2026-12-19T01:01:33Z | link | associations | notes | ok | {"notes": 5, "pairs_scored": 10, "links": 10, "candidate_links": 0, "explicit_links": 1, "auto_links": 9, "by_signal_type": {"shared_tag": 1, "same_wo |
| 2026-12-19T01:01:33Z | search | question | Q1 | answered | filters={} passed=5 hits=3 distinct_works=1 |
| 2026-12-19T01:01:33Z | search | question | Q2 | answered | filters={"tags": "protocol"} passed=1 hits=1 distinct_works=1 |
| 2026-12-19T01:01:33Z | search | question | Q3 | not_found | filters={"year": 2024} passed=0 hits=0 distinct_works=0 |
| 2026-12-19T01:01:42Z | link | link | N001<->N005 | ok | weight=0.85 explicit=False signals=shared_tag,same_work,shared_author,same_project |
| 2026-12-19T01:01:42Z | link | link | N001<->N002 | ok | weight=0.50 explicit=True signals=same_work,shared_author,same_project |
| 2026-12-19T01:01:42Z | link | associations | notes | ok | {"notes": 5, "pairs_scored": 10, "links": 2, "candidate_links": 8, "explicit_links": 1, "auto_links": 1, "by_signal_type": {"shared_tag": 1, "same_wor |
| 2026-12-19T01:01:42Z | search | question | Q1 | answered | filters={} passed=5 hits=3 distinct_works=1 |
| 2026-12-19T01:01:42Z | search | question | Q2 | answered | filters={"tags": "protocol"} passed=1 hits=1 distinct_works=1 |
| 2026-12-19T01:01:42Z | search | question | Q3 | not_found | filters={"year": 2024} passed=0 hits=0 distinct_works=0 |
| 2026-12-19T01:01:45Z | compose | assemble_outputs | outputs/examples/example_output | ok | status=partial answers=3 hits=4 issues=2 contract=9 |

## 9. 复核方法

1. `python3 scripts/verify_outputs.py --work /app/work` — 复核批注锚点/引文逐字、笔记摘录与 claim 引用、关联多信号、过滤、独立性、claim 数字。
2. `annotations.json` 按 `annotation_id` 查文档、页码、颜色含义、quote、comment、anchor(block_id/section/char span/match)；用 `library_index.json` 的 path+sha256 打开原文核对。
3. `notes.json` 查每条笔记的 annotation_ids、excerpt、claims、tags、entities；`associations.json` 查每条连边的 signals/weight/explanation 与 candidate_links（未连）。
4. 扫描件/手写批注在 `issues.json` 标 `annotation_low_confidence`/`ocr_derived`；按处置补 OCR 文本或 `annotation_sidecars/<doc_id>.json` 后重跑 extract_annotations → structure_notes → link_notes → search_notes → compose。

_本报告由 Skill 脚本根据实际输入、抽取与校验结果生成；未预置案例答案，未编造未读到的批注/正文。_
