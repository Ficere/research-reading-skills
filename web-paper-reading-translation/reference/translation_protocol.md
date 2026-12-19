# 翻译协议（translation_protocol）

## 1. 单位与粒度

- **以块为单位**：`translation_template.jsonl` 每个可译块（标题/段落/图题/表题/列表项/脚注/引文）对应一条译文；`block_id` 不变，顺序按模板。
- **不合并、不拆分**：一个段落块 → 一段中文（可多句）；不要两段并一段或一段拆成两条。标题单独译，图题/表题单独译。
- **不译**：`table`（保留原表）、`equation`（保留 `$$...$$`）、`reference`（保留原文）。`translatable=false` 的块即使有 `translation_input` 条目也只 warning（`T7_translated_non_translatable`）；不要主动写。
- 目标语言来自 `document.json.target_language`（默认 `zh-CN`）；若为其他语言，按该语言翻译，校验里的 CJK 检查自动关闭。

## 2. 忠实性

1. **不增不漏**：原文每句都要有对应；不摘要、不扩写、不解释、不补背景、不删限定词（"may", "only", "significantly", "in vitro" 等）。
2. **数字/单位/统计量原样**：`25%`, `24 h`, `37 C`, `5 mM`, `p < 0.05`, `n = 3`, `2.5 h` 等数值与符号**原样出现在译文中**；中文可调整语序，但数字字符串必须一致（`25%` 不能写成 `百分之二十五`；`0.05` 不能写成 `.05`；`1,000` 保持或由校验器归一为 `1000`）。
3. **引用标注保留**：`[1]`、`[1,2]`、`[3-5]` 原样保留在对应论述附近；上标引用 `^{1}^` 原样保留。
4. **公式/上下标原样**：`$...$`、`$$...$$`、`~{...}~`、`^{...}^` 逐字复制——不翻译、不改写、不省略、不把 `$C_6H_{12}O_6$` 改成文字「葡萄糖」代替（可另加中文说明，但原符号必须保留）。`H~{2}~O~{2}~` 保持；`CO~{2}~` 保持。
5. **专名/编号**：基因/蛋白/药物/菌株/方法缩写按领域惯例或术语表；作者、期刊、年份、DOI 不翻译不改写；`Figure/Table/Eq.` 可译「图/表/式」，但编号（`Figure 1.` 的 `1`）必须保留。
6. **语义准确**：处理长句切分与跨句指代，避免机翻式语序与漏译；被动/否定/比较级要准确；不确定性（may/might/likely/associated with）不得译成确定因果。
7. **不加注释到译文**：译者说明、疑问、歧义处理写入 `notes`/报告，不写进 `translation` 字段。
8. **未翻译完不写空**：缺失块由校验器报 `T1_missing_translation`；不要用原文占位（`T2_untranslated`）或编造（`T2_no_target_language` 会抓无目标语言）。

## 3. 常见写法

| 原文 | 推荐译文 | 说明 |
|---|---|---|
| `Metformin (MF) improved recovery by 25% after treatment for 24 h at 37 C^{1}^.` | `二甲双胍（metformin, MF）在 37 C 处理 24 h 后将恢复率提高了 25%^{1}^。` | 首次给全称/缩写；数字/上标原样 |
| `We observed a significant increase in the recovery rate (p < 0.05) [1].` | `我们观察到恢复率显著升高（p < 0.05）[1]。` | 引用保留 |
| `H~{2}~O~{2}~ stress reduces cell survival [2].` | `H~{2}~O~{2}~ 应激会降低细胞存活率 [2]。` | 上下标 marker 原样 |
| `Cells were treated with $C_6H_{12}O_6$ at 37 C in 5% CO~{2}~.` | `细胞在 5% CO~{2}~ 条件下、37 C 用 $C_6H_{12}O_6$ 处理。` | 公式/标记原样；语序可调 |
| `The rate constant $k = \frac{1}{t}$ was fitted for n = 3 replicates (Fig. 1).` | `对 n = 3 次重复拟合了速率常数 $k = \frac{1}{t}$（图 1）。` | 公式逐字；`n = 3` 数字保持 |
| `Figure 1. Recovery rate over time after metformin (MF) treatment.` | `图 1. 二甲双胍（MF）处理后恢复率随时间的变化。` | 图题译；编号保留 |
| `Table 1. Baseline characteristics of participants.` | `表 1. 参与者的基线特征。` | 表题译 |

**不要**：

- 把 `p < 0.05` 译成「p 值小于 0.05」（数字虽在但符号 `p < 0.05` 变了——`<` 属受保护内容的一部分吗？数字对比仍过，但建议保持原统计写法）。
- 把 `$k = \frac{1}{t}$` 译成「k 等于 1/t 的公式」或舍去 `$...$`（`T4_math_preserved`）。
- 把 `[1]` 改成 `（文献 1）`（`T4_citations_preserved`）。
- 整段摘要成一句（漏信息、数字/引用丢失）。
- 在译文里追加「（译者注：…）」。

## 4. 工作方式

1. 读 `work/translation_template.jsonl`（或 `document.json` 的 blocks）与 `work/clean_article.md` 了解上下文；读 `terminology.json` 记住必须使用的译法。
2. 按块翻译；把结果写入 `work/translation_input.json`（`{block_id: "译文"}`）——可分批写；每批保持合法 JSON（最后合并）或使用多个文件再合并。
3. `python3 scripts/write_translations.py --work /app/work` 生成 `translations.jsonl`（自动带 `source_sha256`，按模板顺序；缺块/未知 id 会打印）。
4. `python3 scripts/validate_translation.py --work /app/work`；按错误码修：`T1_missing_translation` 补块；`T4_math_preserved`/`T4_numbers_preserved`/`T4_citations_preserved`/`T4_identifiers_preserved` 从原文逐字补回；`T5_term_missing` 改成术语表 target；`T2_untranslated` 真正翻译；`T2_no_target_language` 译成目标语言。
5. 重跑 validate → `compose_outputs.py`。

## 5. 校验错码速查（validate_translation.py）

| code | 含义 | 修法 |
|---|---|---|
| `T1_missing_translation` | 可译块缺译文 | 补译并重写 translations |
| `T1_unknown_block` / `T1_duplicate_translation` | 未知/重复 block_id | 用模板 id；去重 |
| `T2_untranslated` | 译文=原文 | 翻译 |
| `T2_no_target_language` | 目标中文但译文无汉字 | 译为中文（公式/实体可保留） |
| `T3_source_sha_mismatch` | 译文来源 sha 与块不符 | 重跑 `write_translations.py` |
| `T4_math_preserved` | 公式/上下标多重集不一致 | 逐字复制 `$...$`/`~{...}~`/`^{...}^` |
| `T4_numbers_preserved` | 数字多重集不一致 | 补回/去掉多写数字，不改值 |
| `T4_citations_preserved` | `[n]` 引用不一致 | 原样保留 |
| `T4_identifiers_preserved` | URL/DOI 不一致 | 原样保留 |
| `T5_terminology_missing_target` | required 术语无 target | 补 `terminology.json` |
| `T5_term_missing` | 源含术语但译文无 target | 统一为目标译法 |
| `T5_forbidden_variant` | 用了禁用译法 | 改掉 |
| `T6_length_ratio` / `T2_low_target_language` | 长度/汉字比例异常（warning） | 检查漏译/堆砌 |
| `T7_translated_non_translatable` | 给不可译块写了译文（warning） | 删除该条目 |

## 6. 质量自检（人工可读）

- 对照 `bilingual.md` 抽 3–5 段核对：信息是否等价、限定词/否定/比较级是否正确、术语是否一致、数字与单位是否对上、引用位置是否合理。
- 标题/图题/表题/脚注是否覆盖；参考文献是否保留原文；是否混入导航/相关推荐文字。
- 摘要页（`abstract_only`）只译摘要；不要因为正文缺失就改写/扩写摘要。
