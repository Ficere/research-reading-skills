# Sampling depth and urban lake bacterial communities

- case_id: `SYN-MAP-01`
- purpose: paper_structure
- source scope: synthetic material.md (summer 2024 urban lake teaching study)
- version: v1

> Editable outline: node hierarchy = Markdown indentation; `[kind · status]` tag; `E:` = verified evidence locators; cross-relations listed separately. Inference nodes state their basis; gap nodes state what is not reported.

- **Depth and urban lake bacterial communities** `[root · fact]`
  - summary: Synthetic teaching study on sampling depth and community composition in six urban lakes.
  - E: `B0002` material.md p.1 §1. Abstract — "the effect of sampling depth on observed bacterial communities is rarely reported"
  - **Does sampling depth change community composition?** `[question · fact]`
    - E: `B0004` material.md p.1 §2. Introduction — "whether sampling depth (0.5 m versus 2.0 m) changes the observed bacterial community composition in urban lakes"
  - **Triplicate sampling at 0.5 m and 2.0 m in six lakes** `[method · fact]`
    - summary: 36 samples; 16S rRNA V4; DADA2 ASVs; PERMANOVA on Bray-Curtis distances.
    - E: `B0006` material.md p.1 §3. Methods — "Water was collected in triplicate from 0.5 m and 2.0 m depth at each of six urban lakes, giving 36 samples in total."
    - E: `B0006` material.md p.1 §3. Methods — "the 16S rRNA V4 region was amplified and sequenced, and amplicon sequence variants were inferred with DADA2"
  - **Lower Shannon diversity at 2.0 m** `[result · fact]`
    - E: `B0008` material.md p.1 §4. Results — "At 0.5 m, Shannon diversity was 6.1 ± 0.4 (mean ± SD, n = 18), compared with 4.9 ± 0.5 at 2.0 m."
    - **Depth explains 18% of community variance** `[evidence · fact]`
      - E: `B0008` material.md p.1 §4. Results — "PERMANOVA showed that depth explained 18% of the variance in community composition (R² = 0.18, p = 0.002)."
  - **Single season and six lakes limit separation** `[limitation · fact]`
    - E: `B0010` material.md p.1 §5. Limitations — "The study sampled only one season (summer 2024) and six lakes, so seasonal and lake-specific effects cannot be separated."
    - E: `B0010` material.md p.1 §5. Limitations — "No absolute quantification was performed"
    - **Causal attribution to depth remains tentative** `[conclusion · inference]`
      - basis (inference): The limitation states that seasonal and lake-specific effects cannot be separated, and no absolute quantification was performed; therefore an association is reported, not a causal depth effect.
      - E: `B0010` material.md p.1 §5. Limitations — "seasonal and lake-specific effects cannot be separated"
      - E: `B0010` material.md p.1 §5. Limitations — "No absolute quantification was performed"
    - **Winter and other seasons not sampled** `[gap · gap]`
      - gap note: The material reports only summer 2024; no cold-season or inter-annual samples are described.
      - E: `B0010` material.md p.1 §5. Limitations — "The study sampled only one season (summer 2024)"
  - **Depth is associated with composition, not proven across seasons** `[conclusion · fact]`
    - E: `B0012` material.md p.1 §6. Conclusion — "Sampling depth was associated with bacterial community composition in the six lakes studied, but the single-season design does not establish that the association persists across seasons."
  - **Follow-up: replicate across seasons and measure absolute abundance** `[task · fact]`
    - E: `B0012` material.md p.1 §6. Conclusion — "Future work should replicate the sampling across seasons and include absolute abundance measurements."

## Cross-relations

- **addresses** — Does sampling depth change community composition? → Triplicate sampling at 0.5 m and 2.0 m in six lakes (sampling design)
  - E: `B0006` material.md p.1 — "Water was collected in triplicate from 0.5 m and 2.0 m depth at each of six urban lakes"
- **derived_from** — Lower Shannon diversity at 2.0 m → Depth explains 18% of community variance (PERMANOVA support)
  - E: `B0008` material.md p.1 — "PERMANOVA showed that depth explained 18% of the variance in community composition"
- **limits** — Single season and six lakes limit separation → Depth is associated with composition, not proven across seasons (single-season design)
  - E: `B0012` material.md p.1 — "the single-season design does not establish that the association persists across seasons"
- **answers** — Depth is associated with composition, not proven across seasons → Does sampling depth change community composition? (answer to research question)
  - E: `B0012` material.md p.1 — "Sampling depth was associated with bacterial community composition in the six lakes studied"
- **supports** — Lower Shannon diversity at 2.0 m → Does sampling depth change community composition? (diversity evidence)
  - E: `B0008` material.md p.1 — "At 0.5 m, Shannon diversity was 6.1 ± 0.4 (mean ± SD, n = 18), compared with 4.9 ± 0.5 at 2.0 m."
- **addresses** — Follow-up: replicate across seasons and measure absolute abundance → Single season and six lakes limit separation (follow-up addresses limits)
  - E: `B0012` material.md p.1 — "Future work should replicate the sampling across seasons and include absolute abundance measurements."

## Coverage

| required topic | status | nodes |
|---|---|---|
| research question | covered | N1 |
| methods | covered | N2 |
| evidence | covered | N3, N4 |
| limitations | covered | N5, N7 |
| conclusion | covered | N8, N6 |

## Open questions & uncertainties

- [ ] Does the depth effect persist across seasons and in other lake types?
- [uncertain] Synthetic teaching material; not a real publication. Only summer 2024, six lakes.

