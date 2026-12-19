# 笔记与关联规则（note_and_association_rules）

## 1. 笔记类型

| type | 判定线索（批注 comment/quote 或颜色图例含义） | 例子 |
|---|---|---|
| `question` | `?`/`？`、whether/unknown/verify/check/confirm、待验证/是否/为什么/验证/疑点；图例含义 question/verify | "Was the old buffer recipe still used?" |
| `method` | method/protocol/procedure/incubat/treat/culture/assay/measure/centrifug/stain/western/pcr/sequencing；方法/流程/步骤/孵育/处理/培养/检测；图例含义 method/protocol | "Cells were treated with 5 mM metformin for 24 h." |
| `finding` | result/finding/conclude/found/show/improved/increased/decreased/reduced/significantly/evidence/suggest；结果/发现/结论/提高/降低/升高/表明/证据；图例含义 result/claim | "Recovery improved by 25% …" |
| `reusable` | reuse/reusable/keep/recall/use this；可复用/复用/备用/保存；图例含义 reuse | "Protocol: incubate for 30 minutes" |
| `caveat` | caveat/limitation/caution/warning/careful/risk/avoid/not/contradict/issue；注意/局限/谨慎/风险/矛盾/不足；图例含义 caveat/limit | "Check this concentration against the protocol." |
| `context` | context/background/introduction/review/定义/背景；图例含义 context | "Metformin activates AMPK in liver cells" |
| `other` | 不属于以上 | — |

`note_plan.json` 的 `type` 优先；非法 type → plan_error + 启发式回退。没有 plan 时每个批注生成一条启发式笔记（单批注），类型按上表。

## 2. note_plan.json

```json
{"notes": [
  {"note_id": "N001", "type": "finding", "annotation_ids": ["A004", "A005"],
   "summary": "中文/英文摘要（不是逐字原文也可以，但数字须有支撑）",
   "claim": "单条可核验论断（可选；也可用 claims 多条）",
   "claims": [{"text": "…", "annotation_ids": ["A004"]}],
   "excerpt": "可选：必须逐字来自源批注 quote/comment 或源块",
   "basis_annotation_ids": ["A004"],
   "tags": ["buffer", "recipe"], "entities": ["Tris", "NaCl"],
   "question_ids": ["Q1"], "confidence": "high|medium|low", "notes": "补充说明"},
  {"note_id": "N002", "type": "method", "annotation_ids": ["A006"], "claim": "…"}
],
 "links": [["N001", "N002", "共同来自方法段 + 同一 Figure 1"]]
}
```

- `annotation_ids` 可合并多条批注（如方法步骤 + 注意事项）；`basis_annotation_ids` 默认同 `annotation_ids`；`claims[].annotation_ids` 默认同 `annotation_ids`（可在 claim 级缩小）。
- `excerpt` 若给出且不逐字出现在源批注/块，回退到主批注 quote 并记 `excerpt_not_verbatim` plan_error；建议直接留空让脚本取主批注 quote。
- `summary` 可以是综合（如中文），但其中数字必须能在源批注/块找到（verify 也会把无 claims 时的 summary 当 claim 检查数字）。
- 未在 plan 中出现的批注 → 自动启发式笔记（`provenance.generated_by=heuristic`），不会被丢弃。
- `links` 显式链接需带原因（字符串/列表）；会进入 associations.json 的 links（explicit=true、explicit_basis）。`case.json` 的 `links/relations/associations` 同样支持（note id 或 annotation id；annotation id 会解析到包含它的笔记）。

## 3. 笔记字段（notes.json.notes[]）

`note_id, type, summary, claims[{text, annotation_ids}], excerpt, excerpt_source(annotation_quote|annotation_comment|plan|fallback_annotation_quote), excerpt_sha256, annotation_ids, basis_annotation_ids, question_ids, tags, entities, notes, confidence, doc_id, path, title, work_id, canonical_doc_id, version, role, independent, color, color_meaning, anchor, source_annotations[{annotation_id,doc_id,page,quote,comment,anchor,independent}], provenance{generated_by, plan_note_id}, created_at`。

## 4. 关联（associations.json）

### 4.1 信号

| 信号 | 计算 | 权重 | 强度 |
|---|---|---|---|
| `shared_tag` | 笔记 tags 交集（大小写/标点归一） | 0.35 | strong |
| `shared_entity` | 笔记 entities 交集 | 0.35 | strong |
| `same_work` | 同一作品（canonical 可能不同）work_id 相同 | 0.25 | strong |
| `shared_annotation` | 共享批注（plan 把同一批注分到多条笔记） | 0.30 | strong |
| `shared_author` | 源文档作者交集（含姓氏归一） | 0.15 | support |
| `same_project` | 源文档 project 相同 | 0.10 | support |
| `lexical_neighbor` | 笔记文本（summary+excerpt+claims+批注 comment）token Jaccard ≥0.25 | 0.5×jaccard | support |

### 4.2 连边规则（任一成立才自动连）

- `shared_annotation`；
- `shared_tag` 且（`shared_entity` 或 `same_work` 或 `lexical ≥ 0.35`）；
- `shared_entity` 且（`same_work` 或 `same_project` 或 `lexical ≥ 0.35`）；
- `same_work` 且（`shared_tag` 或 `shared_entity` 或 `lexical ≥ 0.35`）；
（`shared_author`、`same_project` 是**支撑信号**：单独或与同作品叠加不足以连边——同一篇论文的所有笔记本来就共享作者/作品，不能因此两两相连。）
- （`shared_tag` 或 `shared_entity`）且 `lexical ≥ 0.5`；
- 显式链接（case/plan）且 basis 非空。

**不连边**（进 `candidate_links`，不计入 links）：只共享一个术语（shared_tag 或 shared_entity 单信号）、只有 same_project、只有 shared_author、只有 lexical、或 shared_tag+same_project 但无第二强信号等。`candidate_links` 带 `reason`（`single_or_weak_signal_only` / `combination_below_link_rule`）与 signals/explanation，供人工审阅/补显式依据。

### 4.3 链接记录

`link_id(L001…), from, to, signals[], signal_types[], weight(0–1), explanation("shared_tag=a,b; same_work=W001; lexical_neighbor=0.42"), explicit, explicit_basis[], explicit_types[], strong_signals, support_signals`。`from/to` 为 note_id（explicit 支持 annotation id，自动解析为包含它的笔记）。无向（from<to 字典序）；不重复。

### 4.4 其他关联（直接来源，不是相似性连边）

- `note_document_links[]`：note→doc/work/version/canonical/annotation_ids/anchor，basis `source_annotation, doc_id`。
- `indexes`：`tags`、`entities`、`authors`、`projects` → 笔记 id 列表（检索用）。
- `unresolved_explicit_links[]`：引用不存在的笔记/批注 id；issue `explicit_link_unresolved`。

### 4.5 控过连检查（verify E4）

- 非 explicit 链接必须满足 4.2 的组合；否则 `E4_over_connected_link` / `E4_single_signal_link`。
- explicit 链接必须 `explicit_basis` 非空（`E4_explicit_link_no_basis`）。
- 候选对不得同时出现在 links（`E4_candidate_also_link`）；同一对不得重复（`E4_duplicate_link`）；端点必须是已存在笔记（`E4_link_unknown_note`）。

### 4.6 调参建议

- 关联过少：补 controlled 词表里的 tags/entities（真实专有名词、方法名、材料名，而非 cell/study 等泛词）；同一作品多条笔记用 `same_work` + 共享 tag/entity；显式链接需真实理由（同一实验/同一图/同一方法/论证链）。
- 关联过多：收窄 tags/entities（去掉泛词）；不要用宽泛项目名/作者作唯一依据；确认每个 link 的 explanation 站得住。
- 单信号候选不是失败：把它留在 candidate_links 并写进报告，说明为什么没有自动连（避免过度连接）。
