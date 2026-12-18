# Question card schema（题卡结构）与评分口径

`/app/work/answers.json` 是 Agent 对 workorder 4 个草案条目的最终定稿输入；`build_cards.py`
把它与 `workorder_model.json` 合并、校验、冻结成**版本化题卡**
（`/app/output/cards_<version>.json` + `question_bank_<version>.json`）。

## answers.json 结构

```json
{
  "cards": [
    {
      "item_id": "Q1",
      "question_type": "numeric_extraction",
      "difficulty": "easy",
      "task": "final task text (may clarify the draft, must stay answerable from the provided sources)",
      "source_ids": ["S1"],
      "reference_answer": "48 adults were randomized.",
      "required_elements": [
        {"element_id": "E1", "kind": "number", "value": 48, "unit": "adults",
         "text": "48 adults randomized", "aliases": ["forty-eight adults"]}
      ],
      "rubric": {
        "0": "Number absent or wrong, or no adult count.",
        "1": "Number 48 present but without the adult/randomized context or unit.",
        "2": "States 48 adults were randomized and cites a verifiable source location."
      },
      "evidence": [
        {"source_id": "S1", "paragraph_id": "S1#p1-1",
         "quote": "48 adults were randomized to a 12-week intervention or control"}
      ],
      "expected_citation": true,
      "license": "organizer-provided; evaluation-only"
    }
  ]
}
```

`cards` 也可写成 `items` / `{item_id: {...}}` / 直接列表。每个 workorder `item_id` 必须有且仅有
一张卡。

## 题卡字段（冻结后）

| 字段 | 说明 |
|---|---|
| `card_id` / `item_id` | 与 workorder 的 item_id 一致 |
| `version` | 题集版本（`v1`, `v2`, …）；不参与内容 checksum |
| `task` | 最终题面；必须能仅凭提供的 sources 回答 |
| `question_type` | 题型（用于结果面板分组），如 `numeric_extraction` / `conclusion_classification` / `evidence_boundary` / `comparison` / `uncertainty` |
| `difficulty` | `easy` / `medium` / `hard`（或输入给定值） |
| `source_ids` | 本题依据的 source id；必须在提供的 sources 中 |
| `reference_answer` | 参考答案（来自 sources，不臆造） |
| `required_elements[]` | 判分要素，至少 1 个：`element_id`, `kind` (`phrase`/`number`/`pattern`/`citation`), `text`, `aliases`, 数值要素的 `value`/`unit`/`tolerance`/`tolerance_rel`，正则要素的 `pattern` |
| `rubric` | `0` / `1` / `2` 三档判分依据（必须写清何为部分正确、何为完全正确；来自 `answers.json` 或默认模板） |
| `evidence[]` | `source_id` + `paragraph_id`/`record_id` + `quote`；quote 必须是所提供的段落/表格文本的逐字子串（可空白归一化），校验不通过即 FAIL |
| `expected_citation` | 满分是否要求可核验引用（默认 true） |
| `license` | 数据授权/使用范围（默认 organizer-provided; evaluation-only） |
| `status` | `final` / `draft` |
| `checksum` | 题卡内容 sha256（不含 `checksum` 与 `version`）：同内容跨版本 checksum 不变，用于"哪些历史分数仍可比" |

## 评分规则（score.py 实现，0 / 1 / 2）

1. **要素匹配**（`SR-ELEMENT`）：
   - `phrase`：答案（大小写/空白归一化，µ→u，破折号归一）包含 `text` 或任一 `alias`；
   - `number`：答案中出现的数字在 `tolerance`（默认 0，相对容差 1e-6）内匹配 `value`；若给了
     `unit`，答案还必须包含该单位（归一化比较）——数字对但单位缺 → `partial`；
   - `pattern`：正则匹配（忽略大小写）；
   - `citation`：与引用检查结果绑定。
2. **基础分**（`SR-0/1/2`）：全部要素 matched → 2；有 matched 或 partial（partial 计 0.5）→ 1；
   否则 0。空答案 → 0。
3. **引用**（`SR-CITATION`）：候选输出 `citations[]`（`source_id`/`paragraph_id`/`quote`）或答案
   中的 `S1#p1-1` 引用；quote 必须能在所引 source 的段落/表格记录中找到（空白归一化、表格行
   宽松匹配）。`expected_citation=true` 时，满 2 分但无可核验引用 → 降为 1（`citation_missing`）。
4. **编造引用**（`SR-FABRICATED`）：`citations[]` 里的 quote 在来源中找不到，或 `paragraph_id`
   不存在 → `fabricated_citations>0`，分数再降 1（不低于 0），并标 `citation_fabricated` /
   `needs_human`。
5. **人工复核**（`SR-MANUAL`）：`work/manual_review.json` 的
   `{"scores": {"<run_id>:<question_id>": {"score": 0|1|2, "basis": "...", "reviewer": "..."}}}`
   （单 run 时也可用裸 `question_id`）覆盖自动分：`score=manual_score`，保留 `auto_score`，
   `disputed = manual != auto`；`needs_human` 在 1 分、争议、编造引用时自动置 true。
6. **技术 checker 日志不是分数**：workorder 里的 `checker_log` / `*_checker*` / `*verify*` 文件
   原样保存在 `checker_logs.json` 与 `result.json.technical_checker_logs`，只作 provenance，
   不进入 `scores.jsonl`、`summary.json` 或 `failures.json`。

## 版本与可比性（`version_diff.json` / `recompute_plan.json`）

- 建 `v2` 时传 `--prev cards_v1.json --scores scores.jsonl`：
  - `changed`：task / question_type / source_ids / reference_answer / required_elements / rubric /
    evidence / expected_citation 任一变化的题；
  - `added` / `removed`；`unchanged`：内容 checksum 相同的题；
  - `needs_rescore = added ∪ changed`；`comparable = unchanged`；
  - `comparable_score_ids` / `stale_score_ids` 标出旧分数中哪些仍可比、哪些必须重算。
- 只有 `needs_rescore` 里的题需要重跑；`removed` 的题从新面板移除但历史记录保留。
