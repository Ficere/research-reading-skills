# 输入识别、映射与字段别名（reference）

> 隐藏案例的输入 schema 不固定。`ingest.py` 自动识别常见命名，并在
> `work/ingest_report.json` 记录“从哪个文件/哪个键抽到了什么”。**先读这个报告，再决定
> 是否写 `work/mapping.json` 或 `work/reference_candidates.json`。**

## 1. 自动识别的角色

| 角色 | 常见键/文件名 | 说明 |
|---|---|---|
| 参考集 | `reference_set`, `known_relevant`, `known_set`, `gold_set`, `known_references`, `included_references`, `reference_papers`, `reference_list`, `review_references`, `core_references`, `references`；文件名含 `reference_set/known_relevant/gold_set` | 列表项需像论文（有 title 或标识符）；`reference_graph`/`graph` 不作为参考集 |
| 参考图 | `reference_graph`, `citation_graph` 等含 `graph` 的键，`nodes`/`papers` | 另存 `work/graph_nodes.json`，供 Agent 整理参考候选；不自动当分母 |
| 查询日志 | `queries`, `query_log`, `search_queries`, `query_history`, `search_log`, `strategies`, `query_plan`, `searches`；或文件名含 `quer` | 列表项含 `query/expression/query_string/q/terms/keywords/search` 等键 |
| 检索记录 | `records`, `results`, `hits`, `works`, `items`, `candidates`, `retrieved`, `documents`, `papers`, `response`, `records_list`, `matched_records`；文件名含 `record/result/export/hit/import/snapshot` | 列表项像论文 |
| 导入状态 | `states`, `import_states`, `snapshots`, `iterations`, `imports`, `incremental_states` | 列表项含 `records/results/hits/works/items/queries/imported` 等键并嵌套查询/记录；可跨多文件聚合 |
| 案例元数据 | `case.json` 或含 `case_id`/`output_contract` 的 JSON | `research_question`/`scope`/`output_contract`/`budget` 等 |

`ingest.py` **不会**把 `task.md`、`config.json`、`challenge.json` 当作数据；MD/TXT 只用于
读取研究问题；JSONL/CSV 作为无名列表按文件名判断角色。

## 2. 映射覆盖（`work/mapping.json`）

自动识别不对时，显式指定角色来源（路径为空则用整文件）：

```json
{
  "reference_lists": [{"file": "refs.json", "path": ["known_relevant"]}],
  "queries": [{"file": "search/log.json", "path": ["queries"]}],
  "records": [{"file": "search/log.json", "path": ["records"]}],
  "states":  [{"file": "search/states.json", "path": ["states"]}]
}
```

提供 mapping 时，对应角色不再自动发现；未提供的角色仍自动发现。重新运行
`ingest.py --input /input --work /app/work` 即可（默认读取 `work/mapping.json`；也可
`--mapping <file>`）。

## 3. 参考候选（Agent 整理，`work/reference_candidates.json`）

当输入只有综述/指南/专家清单/参考图，或自动参考集不完整时，Agent 阅读材料后写出：

```json
{
  "origin": {"files": ["review.md", "guideline.pdf"], "derived_from_results": false,
             "role": "known_relevant_from_review_and_guideline"},
  "reference_candidates": [
    {
      "ref_id": "R001",
      "title": "Thermostability of engineered enzymes in aqueous buffers",
      "authors": ["Alpha A"],
      "year": 2018,
      "identifiers": {"doi": "10.1000/a1"},
      "abstract": "optional abstract text used for term-gap evidence",
      "indexed_in": ["Scopus"],
      "inclusion_basis": "review section 2.1: thermostability of enzymes",
      "source_locator": "review.md#L120",
      "include": true,
      "unavailable": false,
      "unavailable_reason": ""
    }
  ]
}
```

- `inclusion_basis` 必填（为什么这篇属于已知相关集）；`source_locator` 建议填写（哪段
  综述/指南/参考图列出它）；`identifiers` 可为 `{doi,pmid,pmcid,arxiv,openalex,s2}` 或顶层
  `doi`/`pmid`。
- `include:false` 需配 `exclusion_reason`（否则被计为通用排除理由，校验会提示）；
  `unavailable:true` 配 `unavailable_reason`（撤稿/无法获取全文）。
- **`derived_from_results` 必须为 false**：若为 true，`refset.py` 以
  `E_REF_DENOMINATOR_FROM_RESULTS` 拒绝。**不要**把检索记录贴进来当参考集。
- 若同时在输入中给了 `reference_set`，需确认两者一致；`refset.py` 优先使用
  `work/reference_candidates.json`（显式人工整理）。

## 4. 字段别名（规范化时识别）

| 概念 | 识别的键 |
|---|---|
| DOI | `doi`, `DOI`, `paper_doi`, `doi_url`, `DOIURL`, `identifiers.doi`, `ids.doi`, `externalIds.DOI`；URL 含 `doi.org/`；字符串 `doi:10.x/...` |
| PMID | `pmid`, `PMID`, `pubmed`, `pubmed_id`, `ids.pubmed`；URL 含 `pubmed/<digits>` |
| PMCID | `pmcid`, `PMCID`, `pmc_id` |
| arXiv | `arxiv`, `arxiv_id`, `eprint`, `ids.arxiv` |
| OpenAlex / S2 | `openalex`, `openalex_id`, `corpusId`, `corpus_id`, `s2`, `semantic_scholar_id` |
| 标题 | `title`, `Title`, `ti`, `display_name`, `paper_title`, `article_title` |
| 作者 | `author`, `authors`, `author_list`, `authorList`, `creators`, `byline`；支持字符串/字符串列表/`{name}`/`{given,family}` |
| 年份 | `year`, `publication_year`, `pub_year`, `issued`, `published`, `published_print`, `published_online`, `pubdate`, `date`；可嵌套/列表/字符串 |
| 期刊/会议 | `venue`, `journal`, `container_title`, `container-title`, `host_venue`, `journal_title`, `source_title`, `publication` |
| 摘要 | `abstract`, `abstractText`, `abstract_text`, `summary`, `description` |
| 查询式 | `query`, `q`, `expression`, `query_string`, `search_query`, `query_text`, `search`, `terms`, `keywords`, `strategy`, `query_expression`, `term` |
| 查询来源 | `source`, `database`, `db`, `provider`, `source_name`, `platform`, `endpoint`, `source_db` |
| 检索字段 | `fields`, `field`, `search_fields`, `field_list`, `fieldnames`, `scope`, `filters.fields`；`all/any/*/full` 归一化为 `["all"]`；缺失为 `["unspecified"]` |
| 时间窗 | `date_from/from/start_date/from_year/year_from/start/begin/since`、`date_to/to/end_date/to_year/year_to/end/until`、`date_range/date_window/window/date/publication_date/year_range`、`filters.*` |
| top-k | `top_k`, `topk`, `limit`, `max_results`, `top`, `n_results`, `max_records`, `page_size` |
| 记录所属查询 | `query_id`, `queryId`, `qid`, `query`, `query_ref`（缺省时若该状态只有一条查询则归给它） |
| 记录所属状态 | `state_id`, `import_state`, `state`, `import`, `snapshot`, `iteration`，或来自嵌套 state 容器 |
| 记录来源 | `source`, `database`, `db`, `provider`, `source_name`, `platform` |
| 排名/分数 | `rank`, `position`, `order`, `hit_rank`；`score`, `relevance`, `relevance_score`, `similarity`, `weight` |

嵌套元数据会自动合并：`metadata`、`biblio`、`work`、`paper`、`bibliographic`、`record`、
`document`；若 `source` 是对象也展开其字段（但不覆盖已有键）。

## 5. 状态归属规则

1. 嵌套 state 容器里的记录/查询直接继承该 state；
2. 扁平记录/查询用自身 `state_id` 字段；
3. 记录缺 state 时，若其 `query_id` 属于某个 state 的 `query_ids` 则归入该 state；
4. 仍缺失且只有一个 state → 归入它；多个 state → 归入最后一个 state 并在
   `coverage.json.warnings` 告警；
5. 状态顺序：`order`/`sequence`/`index`，否则取 `state_id` 中最后的数字，否则按出现顺序。

## 6. 质量/复核工作流（输入可能提供）

若 `case.json` 或单独文件含 `quality_workflow`/`quality`/`adjudication`/`screening` 等，
`ingest.py` 会保留在 `inputs.json.quality_workflow` 并写入 `evidence.json`；如果包含
逐条命中/归因的人工标注，Agent 应把可用于裁决的部分转成 `adjudications.json` /
`attribution_overrides.json`（带理由），并在报告中说明抽检/一致性范围。
