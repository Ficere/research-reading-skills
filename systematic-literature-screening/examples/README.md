# Examples — SYNTHETIC, not official cases

`synthetic_case/` is a self-authored demo (fictional ICU early-mobilisation literature) used by
`scripts/selfcheck.py`. It is **not** a real study, not one of the organizer's fixed cases, and
not a prepared answer.

- `synthetic_case/case.json` — 11 exported records from 2 "databases" → 9 unique after dedup;
  structured criteria v1; two query strings.
- `synthetic_case/decisions_A.json` / `decisions_B.json` — two independent screening passes
  with 2 disagreements (one reason-code conflict, one include-vs-exclude conflict).
- `synthetic_case/adjudications.json` — 1 resolved conflict and 1 escalated to a human.
- `example_output/` — key files from a real run of the pipeline on that synthetic case
  (`result.json`, `screening.json`, `audit_log.json`, `dedup_report.json`,
  `conflicts_report.json`, `search_protocol.md`, `human_review.json`, `criteria.json`).

Reproduce:

```bash
python3 scripts/selfcheck.py --work /tmp/screen-selfcheck
# expected: RESULT: PASS (35/35 checks)
```
