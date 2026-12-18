# Reading record — SYN-READ-01

- overall status: **answered** · run_status: **ok**
- documents: 1 · selections: 3 · questions: 3 (open: 0) · answers: 3 · annotations: 2 · claims: 5
- anchor verification: PASS (0 problems)

## Reading loop
- [x] open
- [x] locate
- [x] select
- [x] ask
- [x] answer
- [x] annotate
- [x] save
- [x] review
- [x] export

## Documents

| doc | title | format | pages | blocks | no text layer | sha256 (16) |
|---|---|---|---:|---:|---|---|
| D1 | Synthetic teaching study: oxygen gradients and sulfate reduction in sediment cores | txt | 2 | 15 | False | 5615f058ffdd50cf |

## Reading positions
- D1: physical page 1 (updated 2026-12-18T23:10:50Z)

## Selections & Q&A

### SEL-001 — p.2 (printed 1) · §3. Results
- blocks: D1-B0009 · doc: D1

> Oxygen penetrated 3.2 ± 0.4 mm in low-organic-carbon cores and 1.1 ± 0.2 mm in high-organic-carbon cores (p = 0.003).

**Question (QA-001, answered):** What is the relationship between organic carbon and oxygen penetration in these cores?

**Answer:** High organic carbon is associated with reduced oxygen penetration (1.1 ± 0.2 mm vs 3.2 ± 0.4 mm; p = 0.003) and with higher sulfate reduction (2.4-fold; 0.48 vs 0.20 µmol cm⁻³ d⁻¹) in the supplied cores.

**Claims & evidence:**
- [C-001] Oxygen penetration was shorter in high-organic-carbon cores (1.1 ± 0.2 mm) than in low-organic-carbon cores (3.2 ± 0.4 mm), with p = 0.003.
  - evidence `['D1-B0009'] p.2 / printed 1 · §3. Results` — “Oxygen penetrated 3.2 ± 0.4 mm in low-organic-carbon cores and 1.1 ± 0.2 mm in high-organic-carbon cores (p = 0.003).”
- [C-002] Sulfate reduction was 2.4-fold higher in high-organic-carbon cores (0.48 vs 0.20 µmol cm⁻³ d⁻¹).
  - evidence `['D1-B0009'] p.2 / printed 1 · §3. Results` — “Sulfate reduction was 2.4-fold higher in high-organic-carbon cores (0.48 versus 0.20 µmol cm⁻³ d⁻¹).”
- uncertainty: The Discussion states the experiment cannot separate respiration from chemical oxygen demand.

### SEL-002 — p.2 (printed 1) · §4. Discussion
- blocks: D1-B0011 · doc: D1

> The radiotracer assay measures sulfate reduction, not total carbon mineralization.

**Question (QA-002, insufficient_evidence):** What fraction of carbon mineralization is due to sulfate reduction?

**Answer:** The supplied text states that the radiotracer assay measures sulfate reduction, not total carbon mineralization; no fraction of total carbon mineralization is reported.
- uncertainty: No total carbon mineralization measurement is reported in the supplied paper.

### SEL-003 — p.2 (printed 1) · §4. Discussion
- blocks: D1-B0011 · doc: D1

> The shorter oxygen penetration in high-organic-carbon cores is consistent with higher oxygen consumption, but this experiment cannot separate respiration from chemical oxygen demand. The radiotracer assay measures sulfate reduction, not total carbon mineralization.

**Question (QA-003, answered):** What does the radiotracer assay measure, and what does it not measure?

**Answer:** The radiotracer assay measures sulfate reduction; the text explicitly says it does not measure total carbon mineralization.

**Claims & evidence:**
- [C-003] The radiotracer assay measures sulfate reduction, not total carbon mineralization.
  - evidence `['D1-B0011'] p.2 / printed 1 · §4. Discussion` — “The shorter oxygen penetration in high-organic-carbon cores is consistent with higher oxygen consumption, but this experiment cannot separate respiration from chemical oxygen demand. The radiotracer assay measures sulfate reduction, not total carbon mineralization.”
- uncertainty: This is about the assay scope only; no total carbon mineralization rate is reported.

## Annotations

- **ANN-001** (p.2 / printed 1, §3. Results): Main quantitative result for oxygen penetration; note printed page 1 corresponds to physical page 2.
  - anchor: D1-B0009 — “Oxygen penetrated 3.2 ± 0.4 mm in low-organic-carbon cores and 1.1 ± 0.2 mm in high-organic-carbon cores (p = 0.003).”

- **ANN-002** (p.2 / printed 1, §4. Discussion): Assay-scope limitation: reports sulfate reduction only, not total carbon mineralization.
  - anchor: D1-B0011 — “The shorter oxygen penetration in high-organic-carbon cores is consistent with higher oxygen consumption, but this experiment cannot separate respiration from chemical oxygen demand. The radiotracer assay measures sulfate reduction, not total carbon mineralization.”

## Uncertainties & limits
- *qa_uncertainty*: The Discussion states the experiment cannot separate respiration from chemical oxygen demand.
- *qa_uncertainty*: No total carbon mineralization measurement is reported in the supplied paper.
- *qa_uncertainty*: This is about the assay scope only; no total carbon mineralization rate is reported.

## Reproducibility
- Reading state: `reading/state.json` (documents, selections, questions, Q&A, annotations, positions, events).
- All anchors are verified against the indexed blocks; evidence locators use physical page + printed label + section + block id.
- Files: reading_record.json, evidence_map.json, annotations.json, qa.json, doc_index.json, preserved_facts.json, change_log.json, uncertainties.json, deliverable_manifest.json, result.json.
- No external retrieval or unverified facts were used; scanned pages without text require OCR.
