# 异常与恢复（failure_handling）

## 1. 文档层面

| status | 含义/识别 | 处置 |
|---|---|---|
| `indexed` | 有文本或结构化记录 | 可抽取批注/锚定 |
| `needs_ocr` | PDF 无文本层（text_chars<40 且有页） | `pdf-render-tool` 渲染 + `ocr-tool`/`pdf-text-tool` 取按页文本 → `work/sidecars/<sha256>.json`（`{"pages":[{"page":1,"text":"..."}],"metadata":{...}}`）→ `extract_documents.py --only <path>`；批注 quote 靠 `work/annotation_sidecars/<doc_id>.json`（读图确认的 quote/comment，`ocr_derived:true`）；无 sidecar 时批注保留 comment-only/unanchored/low |
| `inaccessible` | 权限位无读位、打开失败、加密无密码 | 记录 errors；不绕过、不编造；issues `document_inaccessible`；相关答案写明未读到 |
| `parse_failed` | 解析异常 | 读 errors；试 sidecar/转换；如实 issues |
| `empty_text` | 可读但 0 字符 | 检查空白/图片；侧车或 sidecar |
| `unsupported` | 旧 Office/未知格式 | `office-renderer`/`pdf-render-tool` 转换或提供替代格式；否则如实 |

`documents.json` 每个文件的 `errors[]` 保留原始原因；`issues.json` 逐条给严重度/处置；报告列明。

## 2. 批注层面

| 现象 | 处理 |
|---|---|
| PDF 批注有 Rect 但页面无文本（扫描） | quote 可能空；OCR sidecar 单块回退（`ocr_derived`）；建议写 annotation_sidecar 提供真实 quote/comment（低置信） |
| 手写/墨迹 (Ink) | 渲染读图，把实际读到的文字写 annotation_sidecar（`type=handwritten`/`highlight`，`ocr_derived:true`，`confidence:low`，`source_note`）；看不清就不要写 quote（保留 comment/ink） |
| 批注 quote 跨行/部分覆盖 | `quote_method=partial_line_approx`、confidence=medium；verify 以块中逐字为准；必要时手工 sidecar 用完整原句 |
| 批注导出无法归属文档 | `doc_id=UNRESOLVED`、`unresolved_target=true`；不进笔记/命中；issues `annotation_unresolved_target`；修正导出 `document/file/title/doi` 后重跑 |
| 颜色不在图例 | `color_meaning=""`、`legend_explained=false`、issue `color_not_in_legend`；若要补图例，只能依据真实说明/原图例，写进 `work/case_notes.json.color_legend`（或 case.json 若有）后重跑 |
| 批注锚号变 | 重跑 extract_annotations 后 id 重新编号 → 用新 annotations.json 更新 note_plan/answer_plan/query_plan candidate ids；`verify` 报 unknown id 提醒 |
| 同文档重复批注 | key 相同合并（`merged_sources` 记录来源）；不同 key（quote/comment 异）都保留 |
| 旧版/副本批注 | 见 versions_and_duplicates：同 key 合并 `also_in`；仅旧版存在保留 version_specific/independent=false |
| 批注文字与块文本大小写/空白差异 | `find_quote_span` 规范化后匹配并记录 char span；若确实不同（PDF 抽取误差）→ verify `E2_annotation_quote_not_in_block`；修 sidecar quote 为块内原文，或用 OCR 正确文本 |

## 3. 笔记/关联/检索层面

| 现象 | 处理 |
|---|---|
| `plan_errors` unknown_annotation_id | 用最新 `annotations.json` 的 id；重写 note_plan |
| `plan_errors` invalid_note_type | 改成 question/method/finding/reusable/caveat/context/other |
| `plan_errors` excerpt_not_verbatim | 删掉 plan `excerpt`（让其回退主批注 quote）或改成源批注/块中逐字片段 |
| 笔记 excerpt 不在源 | 删掉手写覆盖，使用 plan 自动取主批注 quote；或选含该文本的批注 |
| claim 数字无支撑 | claim 数字必须出现在被引批注 quote/comment/源块；改 claim 或换 basis_annotation_ids；数字别四舍五入/换算 |
| 未覆盖批注 | `stats.annotations_without_note` → 补进 note_plan（多批注合并或单独笔记）；unresolved 导出批注不生成笔记（属预期） |
| 关联过少 | 补真实 tags/entities（受控词表/专名/方法名/材料名）；同作品+共享 tag/entity；显式 links 带依据 |
| 关联过多/可疑 | 去掉泛词（cell/study/data/treatment），只留具体材料/方法/基因/项目词；把依据写清；单信号只会是 candidate；不要手加 links |
| 候选太多 | `candidate_links` 仅记录不连边；报告说明为何未连（single signal）；必要时加显式依据或忽略 |
| 检索无结果 | 见 `filter_blockers`（不放宽）、`recall.documents_without_annotations`（补批注/OCR）、`recall.low_confidence_hits`（补 sidecar）；扩 concepts/candidate_notes；仍无则如实 not_found/needs_review |
| 过滤缺字段 | 补 `metadata_overrides.json`（带 source）→ `extract_documents --only` → organize → annotations → notes → links → search；不要删 filter |
| 命中违反过滤/独立性 | 修 query_plan filters/重新 search；独立性来自 membership，不要手改 |
| 答案 claim 引用不存在/数字无支撑 | 更新 answer_plan：用本问题 hits 的 hit_id/note_id；数字来自被引命中原文 |
| 脚本报错 | 读 stderr；`--only` 缩小；写 `work/recovery_log.json`（`[{"action","target","status","detail"}]`）→ compose 并入 operations；最终 status 如实 |

## 4. 不能做的事

- 不绕过权限/加密；不修改/删除输入文件；不编造批注、页码、颜色含义、正文。
- 不把单信号/单术语关联塞进 links；不把候选关联写成结论；不把旧版/副本算成独立证据。
- 不放宽硬过滤凑答案；不把 relaxation_preview 当答案。
- 不改 verify/compose 让门禁通过；不把 unresolved/低置信/OCR 批注当精确证据。
- 不在输出/报告写入凭据/隐私；不预置隐藏案例答案。

## 5. 恢复后的重跑顺序

```bash
# OCR/手写 sidecar 或 metadata overrides 变化后：
python3 scripts/extract_documents.py --input /input --work /app/work --only <path1>,<path2>
python3 scripts/organize_versions.py --work /app/work
python3 scripts/extract_annotations.py --input /input --work /app/work
# 用新 annotations.json 更新 note_plan.json（annotation_id 可能变化）
python3 scripts/structure_notes.py --work /app/work
python3 scripts/link_notes.py --work /app/work
# 用新 notes/hits 更新 query_plan/answer_plan
python3 scripts/search_notes.py --work /app/work
python3 scripts/verify_outputs.py --work /app/work
python3 scripts/compose_outputs.py --input /input --work /app/work --output /app/output
```
