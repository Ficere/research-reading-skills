# 网页文献阅读与翻译报告 / Web Paper Reading & Translation Report

- **case_id**: `EXAMPLE-aac59bef`
- **status**: `ok`
- **generated_at (UTC)**: 2026-12-19T01:02:41Z
- **目标语言**: `zh-CN`
- **页面状态 (page_state)**: `complete`（ok）

## 1. 元数据

| 字段 | 值 |
|---|---|
| 标题 | Metformin boosts recovery in a pilot trial |
| 作者 | Alice Smith; Bob Lee |
| 期刊/来源 | Journal of Tests |
| 年份 | 2024 |
| DOI | 10.1234/jot.2024.001 |
| URL | https://example.org/articles/1234 |
| 发表日期 | 2024/05/01 |
| 许可 | — |

## 2. 获取与来源（快照 vs 实时）

| source | route | requested_url | final_url | HTTP | fetched_at | sha256(16) | bytes | access_hints |
|---|---|---|---|---|---|---|---|---|
| S1 | snapshot-file | https://example.org/articles/1234 | https://example.org/articles/1234 | — | 2026-12-19T01:02:41Z | fbdc4b3e29bece41 | 2843 | {} |

- 快照（本地 HTML）按字节读取、未修改（sha256 见上）；实时页面走 Playwright/Chromium（若可用）否则 urllib；`snapshot_unchanged`、`route`、`http_status`、`fetched_at` 均写入 `capture_meta.json`。

## 3. 正文抽取

- 块计数: `{"blocks": 15, "translatable": 11, "headings": 5, "paragraphs": 4, "figure_captions": 1, "table_captions": 1, "tables": 1, "equations": 0, "list_items": 0, "footnotes": 0, "references": 3, "quotes": 0}`
- 仅提取正文：去掉导航/页脚/相关推荐/广告/脚本/表单；参考文献以 `kind=reference` 保留原文、**不翻译**；图/表标题、脚注、公式、列表保留；上下标→`~{...}~`/`^{...}^`，公式→`$...$`；每块有 `block_id`、`section`、`locator`、`text_sha256`。

| block_id | kind | translatable | section | text | locator |
|---|---|---|---|---|---|
| S1-h001 | heading | yes | Metformin boosts recovery in a pilot trial | Metformin boosts recovery in a pilot trial | article > h1[1] |
| S1-h002 | heading | yes | Metformin boosts recovery in a pilot trial > Abstract | Abstract | article > section[1] > h2[1] |
| S1-p001 | paragraph | yes | Metformin boosts recovery in a pilot trial > Abstract | Metformin (MF) improved recovery by 25% after treatment for 24 h at 37 C^{1}^. We observed | article > section[1] > p[1] |
| S1-h003 | heading | yes | Metformin boosts recovery in a pilot trial > Introduction | Introduction | article > section[2] > h2[1] |
| S1-p002 | paragraph | yes | Metformin boosts recovery in a pilot trial > Introduction | Prior work showed that H~{2}~O~{2}~ stress reduces cell survival [2]. The concentration ra | article > section[2] > p[1] |
| S1-h004 | heading | yes | Metformin boosts recovery in a pilot trial > Methods | Methods | article > section[3] > h2[1] |
| S1-p003 | paragraph | yes | Metformin boosts recovery in a pilot trial > Methods | Cells were treated with $C_6H_{12}O_6$ at 37 C in 5% CO~{2}~. The rate constant $k = \frac | article > section[3] > p[1] |
| S1-fig001 | figure_caption | yes | Metformin boosts recovery in a pilot trial > Methods | Figure 1. Recovery rate over time after metformin (MF) treatment. | article > section[3] > figure[1] > figcaption[1] |
| S1-tab001 | table_caption | yes | Metformin boosts recovery in a pilot trial > Methods | Table 1. Baseline characteristics of participants. | article > section[3] > table[1] > caption[1] |
| S1-tbl001 | table | no | Metformin boosts recovery in a pilot trial > Methods | Group / n / Age Control / 30 / 45.2 Treatment / 30 / 46.1 | article > section[3] > table[1] |
| S1-h005 | heading | yes | Metformin boosts recovery in a pilot trial > Results | Results | article > section[4] > h2[1] |
| S1-p004 | paragraph | yes | Metformin boosts recovery in a pilot trial > Results | Recovery was 25% higher in the metformin (MF) group than in controls [1,2]. No adverse eve | article > section[4] > p[1] |
| S1-ref001 | reference | no | Metformin boosts recovery in a pilot trial > References | References | article > section[5] > h2[1] |
| S1-ref002 | reference | no | Metformin boosts recovery in a pilot trial > References | [1] Smith A. et al. Metformin study. J Test. 2020. | article > section[5] > ol[1] > li[1] |
| S1-ref003 | reference | no | Metformin boosts recovery in a pilot trial > References | [2] Lee B. et al. Oxidative stress. J Test. 2019. | article > section[5] > ol[1] > li[2] |

## 4. 术语表与一致性

| source | target | required | category | aliases | first_block |
|---|---|---|---|---|---|
| Metformin | 二甲双胍 | yes | case-glossary |  | S1-h001 |
| MF | MF | yes | case-glossary | metformin | S1-p001 |

- 必需术语若出现在原文块中，其译文目标词必须出现在该块译文；不一致/缺失由 `validate_translation.py` 报 `T5_*`。

## 5. 逐段翻译与校验

- 覆盖: 11/11 可译块已译（共 15 块）
- 校验: **PASS**（0 errors, 0 warnings）
- blocks: 15 total / 11 translatable / 11 translated
- terminology: 2 entries (2 required with target), 7 occurrences checked, 0 violations
- protected tokens: math 0, numbers 0, citations 0, URLs/DOIs 0 mismatches
- target_language: zh-CN (cjk_target=True)
- page_state: complete

**逐段对照（block → 原文首句 → 译文首句）**

| block_id | section | source (head) | translation (head) |
|---|---|---|---|
| S1-h001 | Metformin boosts recovery in a pilot tri | Metformin boosts recovery in a pilot trial | 二甲双胍促进试点试验中的恢复 |
| S1-h002 | Metformin boosts recovery in a pilot tri | Abstract | 摘要 |
| S1-p001 | Metformin boosts recovery in a pilot tri | Metformin (MF) improved recovery by 25% after treatment for 24 h at 37 C^{1}^. W | 二甲双胍（metformin, MF）在 37 C 下处理 24 h 后将恢复率提高了 25%^{1}^。我们观察到恢复率显著升高（p < 0.05）[1]。 |
| S1-h003 | Metformin boosts recovery in a pilot tri | Introduction | 引言 |
| S1-p002 | Metformin boosts recovery in a pilot tri | Prior work showed that H~{2}~O~{2}~ stress reduces cell survival [2]. The concen | 先前研究表明，H~{2}~O~{2}~ 应激会降低细胞存活率 [2]。浓度范围为 5 mM 至 10 mM，半衰期为 2.5 h。 |
| S1-h004 | Metformin boosts recovery in a pilot tri | Methods | 方法 |
| S1-p003 | Metformin boosts recovery in a pilot tri | Cells were treated with $C_6H_{12}O_6$ at 37 C in 5% CO~{2}~. The rate constant  | 细胞在 5% CO~{2}~ 条件下、37 C 用 $C_6H_{12}O_6$ 处理。对 n = 3 次重复拟合了速率常数 $k = \frac{1}{t}$（图 1）。 |
| S1-fig001 | Metformin boosts recovery in a pilot tri | Figure 1. Recovery rate over time after metformin (MF) treatment. | 图 1. 二甲双胍（MF）处理后恢复率随时间的变化。 |
| S1-tab001 | Metformin boosts recovery in a pilot tri | Table 1. Baseline characteristics of participants. | 表 1. 参与者的基线特征。 |
| S1-h005 | Metformin boosts recovery in a pilot tri | Results | 结果 |
| S1-p004 | Metformin boosts recovery in a pilot tri | Recovery was 25% higher in the metformin (MF) group than in controls [1,2]. No a | 二甲双胍（MF）组的恢复率比对照组高 25% [1,2]。未报告不良事件。 |

## 6. 问题与限制

（无记录到的问题）

- Translation is produced by the agent (LLM) from the extracted source blocks; automatic checks verify coverage, protected tokens (math/numbers/citations/URLs), terminology and length, not semantic nuance.
- Source anchors are DOM locators (dom_path/id/class + source HTML sha256) because HTML has no page numbers; if a PDF/print version is provided separately, use pdf-text-tool and the same block protocol.

## 7. 操作轨迹（可复核）

- `trace.jsonl` 事件数 19；`capture_meta.json` 记录来源 URL/最终 URL/HTTP/抓取时间/哈希/访问提示；`article_structure.json` 给出每块 locator 与源 HTML 哈希；`bilingual.md` 逐段给出原文+译文+锚点。

复现：`python3 scripts/acquire.py --work /app/work`（有快照则不联网）→ `extract_article.py --work /app/work` → 写 `translations.jsonl` 与 `terminology.json` → `validate_translation.py --work /app/work` → `compose_outputs.py --work /app/work --output /app/output`。

_本报告由 Skill 脚本根据实际抓取、抽取与翻译校验结果生成；未预置案例答案，未编造未读到的正文。_
