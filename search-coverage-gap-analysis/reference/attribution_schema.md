# Schema：adjudications / attribution_overrides / supplement_plan / 输出（reference）

## 1. `work/adjudications.json`（人工命中裁决）

```json
{
  "adjudications": [
    {
      "ref_id": "R007",
      "record_id": "D0006",
      "record_title": "Quenching procedures for colorimetric assays",
      "decision": "match",
      "reason": "Same first author and year; 'protocols' vs 'procedures' are title variants confirmed by the reference DOI 10.1000/a7.",
      "reviewer": "agent"
    }
  ]
}
```

- 参考可用 `ref_id` 或 `ref_title` 指定；记录可用 `record_id` 或 `record_title`（归一化标题精确匹配）。
- `decision`: `match` | `no_match`；`reason` 必填且 ≥10 字符，否则该裁决被忽略并告警。
- `match` 计为命中（method=`adjudicated`）；`no_match` 排除该 ref–record 对（即使标识符相同）。

## 2. `work/attribution_overrides.json`（归因人工覆盖）

```json
{
  "overrides": [
    {
      "ref_id": "R011",
      "category": "source_not_indexed",
      "why": "Reference metadata states it is indexed only in Scopus, while Q1-Q4 only queried EuropePMC and Crossref.",
      "evidence": {
        "queries_checked": ["Q1", "Q2", "Q3", "Q4"],
        "sources": ["EuropePMC", "Crossref"],
        "reference_sources": ["Scopus"],
        "note": "indexed_in=[Scopus] in reference metadata"
      },
      "next_action": "Run the distinctive title terms on Scopus and record added hits.",
      "confidence": "medium",
      "requires_review": false
    }
  ]
}
```

- `ref_id` 必须是合格参考且为**残遗漏检**（否则校验失败）。
- `category` ∈ `synonym_or_term_gap` / `field_restriction` / `time_window_cutoff` /
  `source_not_indexed` / `record_identifier_anomaly` / `record_unavailable` /
  `not_retrieved_unknown`。
- `why` ≥20 字符、具体（要含查询/字段/时间窗/来源/术语/标识符之一）。
- `evidence` 至少含 `queries_checked`/`queries`/`fields`/`date_windows`/`sources`/
  `missing_terms`/`identifiers` 之一；合并进自动计算的证据并保留 `computed_category`。

## 3. `work/supplement_plan.json`（后续查询计划）

```json
{
  "proposed_queries": [
    {
      "query_id": "Q5",
      "expression": "chromatographic purification thermostable enzymes",
      "source": "Scopus",
      "fields": ["title", "abstract"],
      "date_from": 2000,
      "date_to": 2026,
      "targets_misses": ["R011"],
      "category_targeted": "source_not_indexed",
      "rationale": "R011 is indexed only in Scopus; query the missing source with its distinctive title terms.",
      "status": "proposed_not_executed"
    }
  ]
}
```

- `expression` 非空；`targets_misses` 非空且都是残遗漏检；`rationale` ≥20 字符；
  `category_targeted` 合法；
- `status`: `proposed_not_executed`（默认）| `executed`；`executed` 要求 `query_id` 出现在
  输入查询日志（`inputs.queries`）中，否则 `supplement.py` 报
  `marked executed but query_id is not in the supplied query log`。

## 4. 主要输出文件（`/app/output`）

| 文件 | 关键字段 |
|---|---|
| `coverage_report.md` | 研究问题、分母来源/冻结、方法、各状态覆盖率表（含 `x.x%`、`hits/eligible`）、首次命中归因、残遗漏检表（ref/category/证据/下一步）、暂态漏检、补检迭代表（`x.x% → y.y%`）、停止判定、建议查询（未执行）、状态与限制、交付物 |
| `coverage.json` | `reference_set{...}`、`states[{state_id,records_available,records_added,queries_available,queries_new,hits,misses,eligible,coverage,coverage_percent,new_hits}]`、`final_state`、`final`、`first_hit_attribution{by_source,by_query}`、`unavailable`、`warnings` |
| `reference_set.json` | 冻结参考集：`set_id/version/sha256/origin/counts/included/unavailable/excluded/duplicate_groups` |
| `hit_matrix.json` | 每个合格参考在每状态的 `status/matched_record_ids/methods/sources/query_ids`、`first_state`、`final_status` |
| `misses.json` | 最终状态残遗漏检列表（= `attribution.residual_misses`）+ `categories_summary` |
| `attribution.json` | `residual_misses[]`、`per_state{}`、`resolved_later[]`、`categories_summary`、`overrides_applied` |
| `supplement_log.json` | `iterations[]`、`stop_criteria`、`stop_decision{code,reason}`、`final`、`proposed_next_queries[]`、`remote_search_performed:false` |
| `candidates.json` | 去重候选：`candidate_id/title/authors/year/venue/identifiers/sources/query_ids/states/rank/score/in_reference_set` |
| `query_log.json` | 每条查询的表达式/来源/字段/时间窗/top_k/执行时间/`retrieved_records`/`retrieved_ref_ids`/来源定位 |
| `evidence.json` | 输入文件 sha256、参考集来源/计数、匹配规则、裁决、override、计算过程（分子/分母/公式）、补检计算、限制；`remote_search_performed:false` |
| `status.json` | `status(ok/partial/failed)`、`completed`、`not_completed`、`residual_misses`、`residual_categories`、`unavailable_records`、`conflicts`、`missing_metadata_records`、`empty_queries`、`warnings`、`limitations` |
| `result.json` | `case_id`、`status`、`output_contract` 每个字段（相对路径）、`summary`、`deliverables`、`sources`、`uncertainty`、`limitations`、`remote_search_performed:false`、`run` |

## 5. 证据字段（每条漏检）

```json
{
  "queries_checked": ["Q1", "Q2"],
  "fields": ["title", "abstract"],
  "fields_restricted_to_non_abstract": false,
  "date_windows": [{"query_id": "Q1", "from": 2015, "to": 2024}],
  "date_window_excludes_ref": false,
  "covering_queries_by_date": ["Q1"],
  "sources": ["EuropePMC", "Crossref"],
  "reference_sources": ["Scopus"],
  "missing_terms": ["thermophilic", "esterase", "catalysis"],
  "overlapping_terms": [],
  "overlap_ratio": 0.0,
  "ref_year": 2020,
  "ref_identifiers": {"doi": "10.1000/a4"},
  "invalid_identifiers": {},
  "identifier_conflict": false
}
```

校验器要求：至少两类具体证据（如 `queries_checked` + `missing_terms`），
`synonym_or_term_gap` 必须有 `missing_terms`，`time_window_cutoff` 必须有带年份的
`date_windows`，`field_restriction` 必须有 `fields`。
