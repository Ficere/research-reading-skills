# 术语策略（terminology_policy）

## 1. 术语表从哪来

`extract_article.py` 生成 `work/terminology_candidates.json`：

- **case glossary**（`case.json` 的 `glossary/terms/terminology/termbase/lexicon`）：`required=true`，target 已给或待填；
- **缩写/全名**：单块内 `Full Name (ABC)` → 生成 `full-name` 与 `abbreviation` 两条（大写词序列，避免跨句噪声）；
- **重复专名短语**（≥2 次、首字母大写的多词短语，top 30）→ `term`，`required=false`；
- **定义术语**（called/termed/referred to as/known as "…"）→ `defined-term`，`required=false`。

复制为 `work/terminology.json`，填 `target`，按需加 `aliases`（原文中出现的其他写法/缩写）、`forbidden`（禁用译法）、`targets`（多个可接受译法）；`required` 决定是否强制。

## 2. required 与一致性

- `required=true` 且 `target` 非空：**任何包含该术语主形式 `source`（拉丁词按词边界、CJK 按子串、大小写不敏感）的源块**，其译文必须包含 `target`（或 `targets` 任一 / target 中 `;；|｜` 分隔的可选写法）。校验报 `T5_term_missing`。`aliases` 是同一术语的其他写法（用于统计与术语表展示）；若希望某个别名形式也被强制，请**另建一条以该别名为 `source` 的条目**并给同 target。
- `required=true` 但无 target → `T5_terminology_missing_target`（必须补）。可选条目可留空（不会报错，也不会被强制）。
- `forbidden` 列表：译文出现其中任一字符串 → `T5_forbidden_variant`。
- 首次出现缩写：建议 target 写「中文全称（ABBR）」或在正文首次出现处写「中文全称（ABBR）」，后文用「ABBR」/统一简称；只要 target 在译文中出现即通过。**同一篇里同一术语不能有两种译法**。
- 缩写与全称建议是**两条各自 required** 的条目（如 `Reactive oxygen species`→`活性氧`，`ROS`→`ROS`），各自按主形式出现触发；只在 alias 里列另一种写法不会被强制。

## 3. 常见处理

| 类型 | 建议 |
|---|---|
| 药物/化合物 | 中文通用名 + 首次附英文原名与缩写（如 二甲双胍（metformin, MF））；无通用名保留英文 |
| 基因/蛋白 | 人源基因斜体大写（如 *TP53*）与蛋白正体（p53）可保留原写法；中文名首次可补，后文统一 |
| 缩写/首字母缩略 | 首次给中文全称+（ABBR），后文统一；或保留 ABBR（如 DNA、RNA、ATP 等通行缩写直接保留） |
| 菌株/细胞系/试剂 | 保留原文（如 HeLa、HEK293T、DMEM）；必要中文说明一次 |
| 方法/统计量 | 统一译法（如 p 值、置信区间、n = 3 保留 n）；数字/符号原样 |
| 单位 | 保留国际单位与符号（mM、µM、h、min、C/K、%）；不擅自换算 |
| 期刊名/作者/DOI | 不翻译、不改写 |
| 图/表编号 | 可译「图/表」，但编号保留（Figure 1 → 图 1 中的 1 仍要出现） |

## 4. 术语表输出（compose）

`terminology.json` 会附每条的 `blocks`（出现该术语的可译块）、`occurrences`、`consistent`（译文是否都用了 target / 无坏块）、`missing_in_blocks`、`first_block`、`forbidden`；统计见 `stats`。报告中列 source/target/required/category/aliases/first_block。

## 5. Anti-patterns

- 同一术语在摘要与方法里用两种译法（`T5_term_missing` 会在方法块报错）。
- 给 required 条目留空 target 或直接删掉条目。
- 把整句注释放进 target（target 应为术语译法）。
- 过度通用词（如 `cell`、`study`）设为 required → 触发大量无意义强制；只把真正需要统一的词设为 required。
- 在译文里首次给缩写但后文随意换全名/简称导致 target 缺失。
