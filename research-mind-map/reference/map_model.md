# 思维导图模型（mindmap.json schema）

```json
{
  "schema": "research-mindmap/v1",
  "case_id": "CASE-ID",
  "title": "Sampling depth and urban lake bacterial communities",
  "purpose": "paper_structure | experiment_plan | project_plan | meeting_decisions | concept_knowledge",
  "audience": "who reads the map",
  "source_scope": "which supplied materials were used",
  "version": "v1",
  "root": "N0",
  "nodes": [
    {
      "id": "N1",
      "label": "Does sampling depth change community composition?",
      "kind": "question",
      "status": "fact | summary | inference | gap",
      "parent": "N0",
      "summary": "optional one-sentence elaboration",
      "basis": "required when status=inference: what the inference rests on",
      "note": "required when status=gap: what is not reported",
      "evidence": [
        {"block_id": "B0004", "quote": "exact substring of block text", "kind": "fact | summary | inference"}
      ]
    }
  ],
  "relations": [
    {
      "id": "R1",
      "source": "N1",
      "target": "N2",
      "type": "addresses",
      "label": "sampling design",
      "confidence": "high | medium | low",
      "evidence": [{"block_id": "B0006", "quote": "exact substring"}]
    }
  ],
  "coverage": [
    {"topic": "research question", "status": "covered | partial | missing", "node_ids": ["N1"], "note": "optional"}
  ],
  "open_questions": ["Question the material does not answer"],
  "uncertainties": ["Conflict/gap/human confirmation"],
  "revision_history": [
    {"at": "2026-12-19T00:00:00Z", "op": "initial_generation | add_node | merge_nodes | add_relation | edit_label | mark_gap | mark_inference | add_evidence", "by": "skill", "detail": "..."}
  ]
}
```

## 字段规则

| 字段 | 必填 | 规则 |
|---|---|---|
| `root` | 是 | 唯一根节点 id；root 的 `parent` 为空 |
| `id` | 是 | 节点内唯一；建议 `N0/N1/...` |
| `label` | 是 | 短标签，≤96 字符为佳，>160 报错；不放整段文字 |
| `kind` | 是 | 见下表白名单 |
| `status` | 是 | `fact`/`summary`/`inference`/`gap`；推断必须 `basis`；空白必须 `note` |
| `parent` | 非 root 必填 | 必须存在；无环；所有节点从 root 可达 |
| `evidence` | 非 root 必填（gap 除外） | 至少 1 条；`block_id` 存在；`quote` 精确原文子串 |
| `relations[].type` | 是 | 见下表白名单；`source != target` |
| `relations[].evidence` | 是 | 每条关系至少 1 条精确引文 |
| `coverage` | 有 required_topics 时必填 | 每条 `node_ids` 至少 1 个有效节点；状态 `covered/partial/missing` |

## kind 白名单

`root`（唯一）、`question`、`hypothesis`、`concept`、`topic`、`method`、`material`、
`variable`、`metric`、`evidence`、`result`、`finding`、`conclusion`、`limitation`、`gap`、
`task`、`decision`、`risk`、`deliverable`、`milestone`、`person`、`note`。

渲染颜色按 kind 区分；`root` 只用于根。

## relation type 白名单与方向约定

| type | 方向约定 | 典型证据 |
|---|---|---|
| `supports` | 证据/结果 → 结论/假设 | 结果段数字或检验 |
| `depends_on` | 下游 → 上游依赖 | 步骤依赖前序步骤/材料 |
| `contrasts` | 研究/方案 A → B | 两种条件/两组结果对比 |
| `causes` | 机制/操作 → 结果 | 「because」「led to」等原文 |
| `precedes` | 先 → 后 | 时间/流程顺序 |
| `part_of` | 部分 → 整体 | 组成/分解（层级仍用 parent） |
| `cites` | 引用方 → 被引方 | 引用句 |
| `conflicts` | 相互矛盾的两方 | 两处冲突原文（各挂证据） |
| `derived_from` | 结论/指标 → 来源证据 | 结果来自某分析 |
| `answers` | 结论 → 研究问题 | 直接回答问题的句子 |
| `addresses` | 方法/任务 → 问题/局限 | 方法设计对应问题；后续工作对应局限 |
| `extends` | 新工作 → 旧工作 | 「previous studies ... here we extend」 |
| `limits` | 局限 → 结论/范围 | 「cannot separate」「does not establish」 |

## 层级设计建议

- 一层只表达包含/分解：root → 5–6 个主题分支 → 具体概念/证据（≤5 层）。
- 同级粒度一致：不要在同一层混「方法」「某个数字」「一整段讨论」。
- 每个分支 3–9 个子节点为宜；超过 9 个先归并中间层。
- 重要数字/条件独立成节点并挂证据，不要只塞在 label 里。
- 跨分支语义联系用 `relations`，不要为了连关系而改 `parent`。
- 一个概念只出现一次；不同表述的同一概念合并（避免 `W_DUPLICATE_LABEL`）。
