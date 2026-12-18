# Examples — synthetic self-check case (NOT a hidden/organizer case)

Self-made fixture for local verification only. It is not one of the platform's 3 fixed cases
and must not be presented as formal results.

- `synthetic_case/` — 11 synthetic known-relevant references (`reference_set.json`, one
  retracted), 2 organizer-local import states (`search_state1.json`, `search_state2.json`)
  with 4 queries and 26 records, `case.json` (research question, scope, output_contract),
  `task.md`, `adjudications.json` (R007 title-variant match), `attribution_overrides.json`
  (R011 indexed only in Scopus), `supplement_plan.json` (Q5 on Scopus for R011).
- `example_output/` — complete output of `export.py`: `coverage_report.md`, `coverage.json`,
  `reference_set.json`, `hit_matrix.json`, `misses.json`, `attribution.json`,
  `supplement_log.json`, `candidates.json`, `query_log.json`, `evidence.json`,
  `status.json`, `result.json`.

Result of the synthetic run: state-1 6/10 = 60.0% → state-2 8/10 = 80.0% (supplement added
8 records, 2 new hits, marginal hit rate 0.25); residual misses R009
(`record_identifier_anomaly`: invalid DOI) and R011 (`source_not_indexed` override; auto
fallback `synonym_or_term_gap`); stop decision `no_further_local_state`; Q5 proposed but
not executed.

Reproduce end to end:

```bash
python3 scripts/selfcheck.py --work /tmp/search-selfcheck
# RESULT: PASS (76/76 checks)
```

The self-check includes 8 negative cases: denominator derived from results, tampered
coverage number, generic miss attribution, supplement gain without matching coverage,
"executed" plan query absent from the query log, report claiming a different coverage,
tampered output hit matrix, empty reference set.
