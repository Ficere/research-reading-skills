# Systematic search and screening protocol — case SELF-SCREEN-01

Generated: 2026-12-19T07:54:46+08:00  
Criteria version: **v1** (source: `criteria.inclusion`; hash `7fe6496d1ea5`)

## 1. Research question

In critically ill adults, does early mobilisation started within 48 h of ICU admission reduce ICU-acquired weakness or improve muscle strength compared with standard care?

## 2. Search scope (finite snapshot)

Only the records supplied in the input snapshot were screened. No live database query was executed and no claim of exhaustive recall is made.

| Query id | Source / database | Query string | Fields | Date range | Languages | Executed | Filters |
|---|---|---|---|---|---|---|---|
| Q1 | PubMed | ("critical illness"[MeSH] OR "intensive care"[tiab]) AND "early mobilisation"[tiab] AND ("ICU-acquired weakness"[tiab] OR "muscle strength"[tiab]) | title/abstract | 2015-01-01 to 2025-12-31 | English | 2026-12-18 | not specified in input |
| Q2 | Embase | ('intensive care'/exp OR 'critically ill') AND ('early mobilisation' OR 'early mobilization') AND ('icu-acquired weakness' OR 'muscle strength') | title/abstract/keywords | 2015-2025 | English | 2026-12-18 | not specified in input |

Other scope fields supplied: `date_range`=2015-01-01 to 2025-12-31; `languages`=English; `language`=English

## 3. Eligibility criteria

| Type | Code | Criterion |
|---|---|---|
| include | `I1` | Adults (>=18 years) admitted to an intensive care unit (critically ill adults). |
| include | `I2` | Early mobilisation (started within 48 h of ICU admission), any dose, versus standard care or usual care. |
| include | `I3` | Reports ICU-acquired weakness or muscle strength (e.g. MRC sum score). |
| include | `I4` | Primary comparative study (randomised controlled trial or prospective comparative study). |
| exclude | `E1` | Non-human (animal or in-vitro) population, or the population cannot be restricted to critically ill adults. |
| exclude | `E2` | Intervention is not early mobilisation (e.g. passive range-of-motion only, late rehabilitation). |
| exclude | `E3` | No outcome of interest (ICU-acquired weakness or muscle strength) is reported. |
| exclude | `E4` | Not a primary study: review, meta-analysis, editorial, commentary, or protocol without results. |
| exclude | `E5` | Not written in English (protocol language limit: English). |
| exclude | `E6` | No abstract and the title alone is insufficient to judge eligibility. |

Exclusion decisions cite one exclusion code as `reason_code`; inclusion decisions use `reason_code=INC` and list the inclusion codes met in `criteria_met`. `REFER` marks unresolved or insufficient-information cases for human adjudication.

## 4. Workflow and decisions

1. Normalise every exported record and preserve its source export(s) and source reference.
2. Consolidate duplicates using identifier or title+author+year evidence (preprints vs published versions merged with basis); possible duplicates without enough evidence are NOT merged and are flagged for human check.
3. Screen ALL deduplicated records twice, independently (annotators A and B), reason code + verbatim evidence snippet per record.
4. Classify disagreements, then adjudicate each with a criterion id, verbatim evidence and rationale; unresolved disagreements are referred to a human, never decided by majority or averaging.
5. Reconcile counts and write the audit log. Criteria changes require re-screening ALL records under the new version.

## 5. Count ledger

| Stage | Count |
|---|---:|
| Records identified (snapshot exports) | 11 |
| Duplicates removed (merged, with basis) | 2 |
| Unique records screened | 9 |
| Excluded | 5 |
| Included (provisional, human confirmation required) | 3 |
| Referred / escalated to human | 1 |

Closure checks: identified = unique + removed → True; unique = screened → True; screened = included + excluded + referred → True.

Excluded by reason code: `E1`=1, `E2`=1, `E3`=1, `E4`=1, `E5`=1

### Provisional inclusion list

| Record | Title | Year | Reason | Evidence |
|---|---|---|---|---|
| R001 | Early mobilisation within 48 hours of ICU admission and ICU-acquired weakness: a randomised controlled trial | 2021 | INC (criteria met: I1, I2, I3, I4) | [title] a randomised controlled trial \| [abstract] We randomised 120 critically ill adults admitted to the ICU to early mobilisation within 48 h of admission o |
| R002 | Early mobilisation and muscle strength in critically ill adults: a randomised trial | 2022 | INC (criteria met: I1, I2, I3, I4) | [abstract] We enrolled 90 adults in the intensive care unit and randomly assigned them to early mobilisation or usual care. \| [abstract] Muscle strength was me |
| R003 | Early mobilisation in the ICU and ICU-acquired weakness: the MOBILISE randomised trial | 2023 | INC (criteria met: I1, I2, I3, I4) | [abstract] 200 critically ill adults were assigned to early mobilisation started within 24 h of ICU admission or standard care. \| [abstract] The primary outcom |

## 6. Files and provenance

- `search_log.json`
- `criteria.json`
- `dedup_report.json`
- `screening.json`
- `screening.csv`
- `conflicts_report.json`
- `adjudication_report.json`
- `audit_log.json`
- `human_review.json`
- `omissions.json`
- `evidence.json`
- `result.json`

## 7. Limits

- Title/abstract screening only; full-text eligibility and risk of bias are out of scope.
- Model decisions are provisional; final inclusion and all escalated conflicts require a human researcher.
- Reason codes are limited to the criteria version listed in criteria.json.
