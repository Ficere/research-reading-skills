# Field result schema（字段结果结构）

`/app/work/field_results.json`（`assemble.py` 也会把它写进 `/app/output/field_results.json`
和 `result.json.result.fields`）保存**每个 requested `field_id` 恰好一条**的结构化结果。

```json
{
  "case_id": "EXAMPLE-NOT-A-TEST-CASE",
  "fields": [
    {
      "field_id": "body_weight_change_intervention",
      "status": "reported",
      "value": -2.4,
      "units": "kg",
      "statistic": "mean change",
      "experimental_condition": "intervention arm, 12 weeks",
      "comparator": "control arm (-0.3 kg)",
      "error": null,
      "claim_kind": "reported_value",
      "evidence": {
        "source_id": "paper",
        "paragraph_id": "S1-P2",
        "page": 2,
        "table_id": null,
        "row": null,
        "column": null,
        "quote": "mean body weight change was -2.4 kg in the intervention arm versus -0.3 kg in the control arm"
      },
      "reason": null,
      "notes": "Synthetic example only; not a real paper and not a hidden case."
    }
  ]
}
```

## Required keys per field result

| key | required when | meaning |
|---|---|---|
| `field_id` | always | exactly the `field_id` from `/input/target-fields.json` |
| `status` | always | one of `reported` / `not_reported` / `source_conflict` / `extraction_failed` |
| `value` | `reported` | the extracted value, literal from the paper (number / string / list). Must stay `null` for the other three statuses |
| `units` | `reported` + field spec has `unit` | the unit **as reported**, no silent conversion |
| `statistic` | recommended for numeric | mean / median / SD / SE / CI / % / count / ratio / p-value … |
| `experimental_condition` | required if spec has `requires_condition` | arm, dose, timepoint, species, cell line, setting … |
| `comparator` | required if spec has `requires_comparator` | baseline / control / compared group / reference method |
| `evidence.quote` | `reported` (and helpful for conflicts) | verbatim substring of the source; not paraphrased |
| `evidence.source_id` | whenever `evidence` exists | index source id (file stem, e.g. `paper`) |
| location | `reported` | `paragraph_id` from the evidence index, or `table_id`+`row`(+`column`), or `page`, or `figure_id`/`caption` |
| `reason` | non-`reported` statuses | why (not reported / conflicting citations / extraction failure) |
| `candidates` | `source_conflict` | list of conflicting values with their own evidence (never silently pick one) |
| `derived` + `calculation` | converted/computed value | set `derived: true` and give the formula; the raw quote stays unchanged |
| `claim_kind` | conclusion fields | `reported_value` / `explicit_conclusion` / `limitation` / `speculation` / `method` / `result` / `other` |

## Status semantics (never collapse these)

| status | when | what must be present |
|---|---|---|
| `reported` | the paper states the requested quantity for the requested condition | value + unit + location + verbatim quote |
| `not_reported` | the paper (all provided sources) does not report it | `value: null` + reason; **do not** write 0 or a guess |
| `source_conflict` | two source locations disagree (e.g. abstract vs table) and both are about the requested quantity/condition | `value: null` + reason + `candidates` with citations |
| `extraction_failed` | the material exists but cannot be read (scan without text layer, corrupted table, missing page, unreadable encoding) | `value: null` + reason; say what the agent needs (OCR, page image, human) |

`reported` and `not_reported` must not be guessed from a field label, the paper title, or a
similar sentence about another condition. A literal quote that does not answer the requested
quantity/condition is **not** extraction. If a value is in a different unit than the field
spec, record the reported unit and the literal value; if you also give a converted value, mark
`derived: true` with the formula and keep the quote as-is.

## Evidence location forms

- Structured inputs keep their own ids: use `paragraph_id` (e.g. `S1-P2`) or `table_id` + `row`
  (+ `column`) exactly as in the evidence index, and `source_id` = index `source_id`.
- Plain text / PDF pages: `paragraph_id` is `<source_id>#p<page>-<n>`; `page` is 1-based.
- Table cells: cite `paragraph_id` = `<table_id>#r<row>#c<column>` or `table_id`+`row`+`column`;
  the quote is the cell text or the row text (`a | b | c`).
- A quote must resolve in the evidence index (`index_sources.py --exact "<quote>"` or
  `validate_fields.py`). Keep enough context (normally a full sentence or row) to be
  independently checkable.
