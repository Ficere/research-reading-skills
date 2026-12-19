# SUBMISSION — 阅读批注整理与检索（literature-annotation-notes）

## 好任务

**真实问题**：科研阅读产生的批注散落在 PDF（高亮/下划线/删除线/波浪线/便签/页边文字/手写墨迹）、Word（高亮与批注）、网页剪藏（`<mark>`/旁注）、Zotero/Hypothesis 等批注导出和扫描件里；同一篇论文还可能有改名副本、修订版、重复下载。现有工具/Agent 的典型失败：只抄高亮忽略便签/页边/手写/Word 批注/导出文件；颜色含义靠猜；引文/页码编造或无法回原文；把副本与旧版本当两份独立证据；笔记只是批注复制、没有类型/标签/实体/可核验论断；关联只靠一个共同关键词就连边、不解释依据；检索条件不满足时静默放宽或只说"没找到"，不区分"过滤排除 / 文档无批注 / 没有 OCR / 关键词没匹配"。

**为什么值得做**：批注整理要能进入真实科研流程（组会、精读、写作引用、知识库），必须同时满足：每条批注真实且能回原文（文件/页/块/引文/坐标）；笔记有类型、结构化、论断可回到源批注；重复/旧版不重复计数；关联有依据、不过度连接；检索按主题/标签/实体/来源文献/作者/项目/年份/版本/颜色/类型可行，失败可解释。本 Skill 把"盘点 → 文档块抽取 → 批注抽取（多来源+图例+锚定）→ 版本归并 → 笔记结构化 → 可解释关联 → 硬过滤检索 → 证据门禁"固化为可复跑流程；平台用 3 个固定案例、基础 Agent vs Skill Agent 对照评效果与增益。

**边界**：不做论文写作/综述、实验数据复现、存储系统权限建设；不修改输入文件、不绕过权限/加密；不编造未读到的批注、正文、颜色含义或页码；不评价科学结论正确性。手写/墨迹/扫描件只给出读图/OCR 实际看到的文本（标 `ocr_derived`/低置信），不冒充精确坐标证据。

## 好作品

**入口**：`SKILL.md`（合法 `name`/`description` YAML frontmatter；触发条件、12 条不可违反规则、运行契约、Step 0–8 工作流（命令可直接复制）、note_plan/query_plan/answer_plan/annotation sidecar schema、过滤语义、异常恢复、效率、限制、文件分工）。读后可独立照做。

**文件清单**（47 个文本文件，约 300 KB，无二进制/符号链接）：

| 目录 | 内容 |
|---|---|
| `SKILL.md` | 主流程与全部规则 |
| `scripts/probe_env.py` | 环境探测（PDF/DOCX 路线、OCR、运行时工具、resources.yaml） |
| `scripts/read_case.py` | 解析 case.json：case_id、`output_contract` 映射、questions、`color_legend`、aliases/version_notes/docs_meta、显式 links、受控词表 |
| `scripts/skilllib.py` | 文本规范化、quote 定位、分词、sha256、IO、契约映射、操作日志 |
| `scripts/pdflite.py` | 无依赖 PDF 回退：对象/对象流/Flate、页树、ToUnicode、文本行坐标、元数据、**批注字典**（Highlight/Underline/Squiggly/StrikeOut/Text/FreeText/Ink） |
| `scripts/extract_documents.py` | 盘点+多格式文档块抽取（PDF/DOCX/XLSX/PPTX/TXT/MD/CSV/JSON/HTML/XML）；权限/扫描识别；sidecar/OCR 合并；元数据来源与 overrides；`--only` 增量 |
| `scripts/organize_versions.py` | sha256 副本、别名、版本说明、标题/DOI 分组、canonical、冲突、内容相似度 |
| `scripts/extract_annotations.py` | PDF/DOCX/HTML/批注导出+Agent sidecar 抽取；类型/颜色归一；图例含义；块锚定（quote 逐字/字符区间/页/节）；版本合并 `also_in`；annotations.json |
| `scripts/structure_notes.py` | note_plan/启发式 → 类型化笔记（verbatim excerpt、claims、tags/entities、anchor、来源批注、provenance） |
| `scripts/link_notes.py` | 多信号、可解释、控过连的关联 + `candidate_links` + 索引 + 显式链接解析 |
| `scripts/search_notes.py` | query_plan 概念扩展、硬过滤（文档/笔记/批注/颜色/版本/权限…）、BM25+概念覆盖、笔记级命中、过滤审计、recall 缺口、放宽预览 |
| `scripts/verify_outputs.py` | 批注/笔记/关联/检索/答案门禁 E1–E7 |
| `scripts/compose_outputs.py` | 生成全部交付物并按 output_contract 映射；`result.json`；RESULT 门禁 |
| `scripts/selfcheck.py` | 合成库端到端自检（正例 + 12 负例 + OCR/sidecar 恢复 + 版本合并） |
| `reference/*.md` | 批注抽取、笔记与关联规则、检索与召回、版本与重复、异常处置、输出契约、质量清单 |
| `templates/*.json` | note_plan / query_plan / answer_plan 模板 |
| `examples/` | 合成文本案例输入与示例输出（**仅示例**，非正式案例答案） |

**关键设计（对应评分点）**：

- **多来源批注抽取**：PDF 注释字典（pdflite：页码/类型/颜色/Rect/被标注原文/评论/作者/时间，文本坐标映射+置信）；DOCX 高亮 run 与 comments.xml+range 批注；HTML `<mark>`/highlight/note 类 + data-color/comment/quote；Zotero/Hypothesis 形状 JSON/CSV 导出（按 document/file/title/doi 解析目标，否则 quote 搜索，绝不把导出文件自身当目标）；Agent/OCR sidecar（扫描件/手写，带 `ocr_derived`/`confidence`/`source_note`）。
- **颜色含义只来自图例**：`color_legend` 多形状解析 + 图例文件；未知颜色 `legend_explained=false` + issue，不臆测。
- **锚点与回链**：每条批注 `quote` 映射到文档块 `block_id` + `section` + `page` + `char_start/char_end` + `match`；便签/页边可无 quote 标 `unanchored`；`verify` 复核引文逐字、页/节/sha/span 一致。`library_index.json` 保存文件 sha256/权限/元数据来源/版本关系。
- **版本/副本不重复计数**：sha256 副本、别名、版本说明；批注同 key 合并进 canonical 的 `also_in`；仅旧版存在的批注保留 `version_specific`/`independent=false`/`canonical_doc_id`；独立来源按 `work_id` 去重；`E5/E7` 复核。
- **笔记结构化**：type 七类（question/method/finding/reusable/caveat/context/other），note_plan 可合并多批注、给 summary/claims/tags/entities/question_ids/confidence；excerpt 逐字来自源批注/块；claim 引用 `annotation_ids` 且数字有支撑；未计划批注自动启发式笔记；`plan_errors` 显式报错。
- **关联可解释、控过连**：signals（shared_tag/shared_entity/same_work/shared_annotation 强信号 + shared_author/same_project/lexical_neighbor 支撑）、权重、explanation；连边规则要求强信号+第二信号；**单共享术语/仅同项目/仅同作品+同作者不连边**，只进 `candidate_links`；显式链接需 basis；`E4` 复核强规则、候选不得进 links、无重复。
- **硬过滤检索 + 召回缺口**：filters 覆盖 project/year/doc_type/file_type/tag/entity/note_type/annotation_type/color/version/permission/authors/work/doc/question_id/confidence/page/…；缺字段=`field_missing`；`filter_audit` 记录每个被排除笔记及原因；`passed=0`→`not_found`+`filter_blockers`；`relaxation_preview` 仅诊断；`recall` 记录通过过滤笔记数、无批注文档、低置信/OCR 命中；`needs_review` 区分无批注/低置信。
- **答案有据**：`answer_plan.json` claims 引用 hits/notes；数字来自被引命中原文或问题/过滤；未命中区分过滤/无批注/无匹配；`verify` 复核引用、数字、状态一致、独立来源计数。
- **异常与恢复**：权限 000/加密/损坏/无文本层/不支持格式不崩溃不编造；扫描件/手写经 `pdf-render-tool`/`ocr-tool`/`pdf-text-tool` → `work/sidecars/<sha>.json` + `work/annotation_sidecars/<doc_id>.json` → `extract_documents --only` → organize → extract_annotations 重启（保留其他文档/doc_id）；未解析导出保留 UNRESOLVED+issue；`recovery_log.json` 并入 operations；`status` 诚实。
- **可复用**：无案例硬编码；仅 Python 3 标准库；`--only` 增量；`metadata_overrides.json` 带来源；HTML/JSON/CSV/文本示例与二进制自检分离。

**最小调用示例**（合成，非正式案例）：

```bash
SKILL=/skills/weekly-skill; W=/app/work; O=/app/output; I=/input
python3 "$SKILL/scripts/probe_env.py" --work "$W"
python3 "$SKILL/scripts/read_case.py" --input "$I" --work "$W"
python3 "$SKILL/scripts/extract_documents.py" --input "$I" --work "$W"
python3 "$SKILL/scripts/organize_versions.py" --work "$W"
python3 "$SKILL/scripts/extract_annotations.py" --input "$I" --work "$W"
# 读 annotations.json → 写 $W/note_plan.json
python3 "$SKILL/scripts/structure_notes.py" --work "$W"
python3 "$SKILL/scripts/link_notes.py" --work "$W"
# 读 case/task + notes → 写 $W/query_plan.json
python3 "$SKILL/scripts/search_notes.py" --work "$W"
# 读 search_results.json → 写 $W/answer_plan.json（claims 引用 hit_ids）
python3 "$SKILL/scripts/verify_outputs.py" --work "$W"
python3 "$SKILL/scripts/compose_outputs.py" --input "$I" --work "$W" --output "$O"
```

示例输入 `examples/synthetic_case/input/`、示例输出 `examples/example_output/`（`case_id=EXAMPLE-c050aaed`，**仅为示例**）。

## 好效果

**本地真实执行（合成库，非隐藏案例）**：

```bash
python3 scripts/selfcheck.py --work /tmp/selfcheck-c050aaed
# => RESULT: PASS (53/53 checks)
```

自造合成库（虚构）：**PDF v1/v2**（内嵌黄色高亮+绿色下划线；v2 为 canonical，v1 为旧版；v1 有一条仅旧版存在的 HEPES 批注）、**DOCX**（`w:highlight` + comments.xml 批注锚定"5 mM metformin / 24 h"）、**两份 HTML 剪藏**（mark/note/data-color/data-comment）、**批注导出 JSON**（一条解析到 v2、一条无法归属）、**无文本层扫描 PDF**（注释 + 空白页）、`chmod 000` PDF、颜色图例（5 色）、版本说明、显式链接、场景问题 5 个 + query_plan + note_plan（7 条 plan 笔记）+ answer_plan。53 项断言全部通过：

- 抽取：PDF/DOCX/HTML/导出/扫描件批注全部识别（highlight/underline/comment/marginal_note）；颜色含义来自图例；PDF 批注锚定 block/page；DOCX comment + highlight 锚定段落块；HTML mark/note 锚定；导出记录解析到 v2，无法归属的标 `UNRESOLVED`；扫描件 OCR 前为 comment-only 无锚。
- 版本：v1/v2 同一作品、v2 canonical/独立、v1 非独立；v1 专属批注保留 `version_specific=true`；v1 与 v2 同 key 批注合并（`also_in` 含 v1）。
- 恢复：写 OCR sidecar + annotation sidecar 后 `--only` 重抽保留其余 7 文档；扫描 PDF `indexed`（sidecar-json）；OCR/手写批注锚定、`ocr_derived=true`、`confidence=low`、图例含义（cyan/blue）正确；sidecar 方法 `agent-sidecar` 被保留。
- 笔记：plan 7 条（finding/method/context/question 等）+ 启发式覆盖剩余；excerpt 逐字、claims 带 basis、旧版笔记非独立且 `canonical_doc_id=v2`；无 plan_errors。
- 关联：显式 N001–N002（带 basis）保留；只有共享标签 `assay` 的 N003–N006 **未连边**、进入 candidate；多信号链接带 explanation；候选与 links 不相交。
- 检索：Q1（project=PRJ-A）answered 覆盖 N001/N002；Q2（tag=protocol）只命中 N005；Q3（version=old）命中旧版笔记且 `independent=false`、canonical v2；Q4（year=2024）`not_found` + `filter_blockers` + `used_as_answer=false` 的放宽预览；Q5（color=yellow）只命中黄色批注对应笔记。
- 门禁：正例 `VERIFY: PASS`、`RESULT: PASS`；**12 个负例**均被拒并命中预期错误码：`E2_annotation_quote_not_in_block`、`E3_note_excerpt_not_verbatim`、`E3_claim_unsupported_number`、`E4_over_connected_link`、`E4_candidate_also_link`、`E4_explicit_link_no_basis`、`E5_hit_independence_mismatch`、`E5_filter_violation`、`E1_missing_question`、`E6_status_without_hits`、`E5_claim_bad_hit`、`E5_claim_unsupported_number`。
- 组装：`result.json` 含 `case_id` + 全部契约字段；内部汇总用 `*_summary`/`issue_items` 不与契约字段冲突；输出仅白名单文本；`status=partial` 如实反映 unresolved 导出 / 不可读文件 / 低置信批注等缺口；issues 覆盖 `annotation_unresolved_target`、`document_inaccessible`、`annotation_low_confidence` 等。

**示例**：`examples/synthetic_case`（纯文本 HTML 剪藏 + 批注导出 + case/plans）→ `examples/example_output`（`case_id=EXAMPLE-c050aaed`）：5 条批注全带锚点与图例含义、5 条笔记（4 plan + 1 启发式）、2 条链接（显式 + 同作品词汇近邻）+ 8 条候选（弱信号不连）、Q1/Q2 answered、Q3 过滤排除 `not_found`，`VERIFY: PASS`、`RESULT: PASS`。

**示例 vs 基础 Agent 的差别（设计层面，非平台分数）**：基础 Agent 往往只抄高亮、猜颜色、无页码/位置、副本重复计数、把同关键词当关联、检索只按字面；本 Skill 给出多源批注抽取+图例+块级锚点、版本合并/独立计数、类型化笔记+可核验 claims、多信号可解释关联+候选隔离、硬过滤审计+召回缺口+非答案放宽预览、E1–E7 门禁。平台隐藏案例的实际对照分数以平台评测为准，本文件不声称任何平台分数。

**诚实限制**：示例为合成数据；未在目标隐藏案例/容器实跑；手写/墨迹/扫描件需读图 sidecar（低置信，非精确坐标）；内置 PDF 抽取为回退实现（复杂版式/跨行高亮可能 partial）；关联/检索是词面+结构信号（无嵌入模型）；`status=partial` 是如实报告缺口而非失败。详见 `SKILL.md` 局限与 `REPORT.md`。
