# 质量清单（quality_checklist）

## A. 盘点与文件
- [ ] 全部输入文件已盘点：doc_id/path/sha256/权限/格式/状态/元数据来源/块数/页数/错误
- [ ] 不可读/加密/损坏/扫描件/不支持：status/errors/issues 如实，不编造
- [ ] 重复文件/别名/版本说明/元数据冲突在 library_index/versions 可查；canonical 正确
- [ ] `--only` 重抽保留其他文档与 doc_id（恢复后无文档丢失）

## B. 批注抽取
- [ ] PDF 高亮/下划线/删除线/波浪线/便签/页边/墨迹：页码/类型/颜色/Rect/quote/comment/author/created 抽取
- [ ] DOCX 高亮与批注（quote/comment/author/date）抽取并锚定
- [ ] HTML 剪藏 mark/highlight/note、data-color/comment/quote 抽取
- [ ] 批注导出（JSON/CSV）归一化并解析目标文档；无法归属 → UNRESOLVED + issue，不在导出文件自身里找目标
- [ ] Agent/OCR sidecar（扫描件/手写）带 ocr_derived/confidence/source_note；不编造看不清的内容
- [ ] 颜色含义只来自图例；未知颜色留空 + issue（不臆测）
- [ ] 每条 quote 逐字在锚定块中（char span 正确）；page/section/sha 一致；无锚的标 unanchored
- [ ] 同文档重复合并；版本/副本同 key 合并到 canonical 的 also_in；仅旧版存在的批注 version_specific/independent=false
- [ ] 未解析导出不进笔记/命中/独立证据

## C. 笔记结构化
- [ ] 每条笔记 type 合法（question/method/finding/reusable/caveat/context/other）
- [ ] annotation_ids 非空且存在；basis_annotation_ids 有效
- [ ] excerpt 逐字来自源批注 quote/comment 或源块；无手写覆盖错误
- [ ] claims 每条引用 annotation_ids；claim 数字在源批注/块中（不四舍五入/换算/编造）
- [ ] summary 数字同样有支撑（无 claims 时 summary 也按 claim 检查）
- [ ] 未覆盖批注数量 = 0（除 unresolved 导出）；无 plan_errors
- [ ] 笔记带 tags/entities/question_ids/anchor/source_annotations/provenance

## D. 关联（可解释、不过连）
- [ ] 每条 link 有 signals/signal_types/weight/explanation；显式 link 有 basis
- [ ] 自动连边满足多信号组合（shared_tag/entity + 第二信号；同作品+第二信号；共享批注）
- [ ] 仅共享一个术语/仅同项目/仅作者/仅词汇相似 → 只在 candidate_links，不在 links
- [ ] candidate 与 links 不相交；无重复对；端点存在
- [ ] 索引 tags/entities/authors/projects 可查；note_document_links 带 annotation/path/work
- [ ] 没有把宽泛词（cell/study/data/treatment）滥用作 tags 造成过度连接

## E. 检索与答案
- [ ] query_plan concepts 覆盖同义/缩写/中英/实际用词；filters 为硬约束
- [ ] 每个问题有结果（answered/partial/not_found/needs_review）；无漏题
- [ ] filter_audit 完整（total/passed/excluded/reasons）；passed=0 时 not_found + filter_blockers
- [ ] 不放宽过滤；relaxation_preview used_as_answer=false 且不进 hits/claims
- [ ] recall 记录无批注文档/低置信/OCR 命中；未命中原因区分清楚
- [ ] 命中带 note/批注/page/block/section/quote/comment/独立性/canonical/also_in
- [ ] answer_plan claims 引用本问题 hit_id/note_id；数字有支撑；状态与命中一致
- [ ] 旧版/副本命中 independent=false，不冒充独立证据；independent 计数按 work 去重

## F. 门禁与交付
- [ ] `verify_outputs.py` VERIFY: PASS；`compose_outputs.py` RESULT: PASS
- [ ] 默认交付齐全非空；契约字段映射正确且 `result.json` 含 case_id + 全部契约字段
- [ ] result.json 内部汇总用 *_summary/issue_items，不与契约字段冲突
- [ ] `status` 诚实（ok/partial/failed）；issues/limitations 与缺口一致
- [ ] 输出仅白名单文本扩展名；无二进制/符号链接；≤50 文件/≤500KB/≤2MB
- [ ] 未写凭据/隐私；未修改输入；合成示例标注明确，不冒充正式案例

## G. 常见扣分点
- 只抽高亮忽略便签/页边/手写/Word 批注/HTML 剪藏/导出文件
- 颜色含义靠猜；quote/页码/坐标编造；引文不是逐字
- 副本/旧版重复计数；旧版当独立证据
- 笔记只是批注复制、无 type/tags/entities/claims；claim 无引用或数字无支撑
- 关联只靠一个共同关键词就连边；不解释依据；candidate 当 link
- 过滤静默放宽；缺字段当通过；"没有"不说明原因（过滤/无批注/无匹配）
- 题面问题漏答；答案无 hit 引用；状态虚报
- 校验/组装 FAIL 仍交付；输出二进制/超限
