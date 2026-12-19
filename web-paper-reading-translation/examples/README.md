# 示例（合成案例，非正式案例答案）

- `synthetic_case/input/article.html`：自造的虚构论文页（`Metformin boosts recovery in a pilot trial`）：含站点导航/页脚/广告/相关推荐、`<article>` 正文（Abstract/Introduction/Methods/Results）、`<h1>`/`<h2>`、段落、`H~{2}~O~{2}~` 上下标、MathML `alttext` 与 LaTeX `annotation` 公式、图题+图片 alt、表题+表格、上标引用 `^{1}^` 与方括号引用 `[1]`/`[1,2]`、参考文献列表；meta `citation_*` 与 JSON-LD 元数据（标题/作者/期刊/年份/DOI/URL）。
- `synthetic_case/input/case.json` + `task.md`：`target_language=zh-CN`、glossary（Metformin→二甲双胍、MF→MF）、快照源、`output_contract`。
- `synthetic_case/translation_input.example.json`：示例译文（11 个可译块；保留全部数字/公式/上下标/引用/术语）。
- `example_output/`：用本 Skill 在合成案例上运行得到的**示例输出**：`clean_article.md`、`translation.md`、`bilingual.md`、`terminology.json`、`article_structure.json`、`translations.jsonl`、`capture_meta.json`、`trace.jsonl`、`reading_report.md`、`issues.json`、`validation.json`、`operations_log.json`、`run_notes.json`、`result.json`，以及 `translation_input.example.json`/`terminology.input.example.json`。`case_id = EXAMPLE-aac59bef`，**不是任何正式案例的结果**。

示例要点：

- 抽取：正文 15 块（5 标题/4 段/1 图题/1 表题/1 表/3 引用参考文献），`translatable=11`；导航/广告/相关推荐未进入正文；表格保留原文；参考文献不翻译；公式 `$C_6H_{12}O_6$`、`$k = \frac{1}{t}$` 与 `~{2}~`/`^{1}^`/`CO~{2}~` 保留。
- 翻译：11/11 块逐段中文译文；`validation.json` 0 errors/0 warnings；`bilingual.md` 每块带 `[block_id | section | dom_path]` 锚点；`article_structure.json` 记录 `text_sha256` + `translation_sha256` + `locator`。
- 抓取：`capture_meta.json` 记录 `route=snapshot-file`、`snapshot_unchanged=true`、HTML sha256；`result.status=ok`、`page_state=complete`。

付费墙/仅摘要、实时 HTTP 抓取、JATS XML、9 个翻译负例与二进制格式在 `scripts/selfcheck.py` 中构造并运行（不在示例目录放无关二进制；示例 HTML 为纯文本，允许提交）。

复现：

```bash
cd /path/to/skill
python3 scripts/selfcheck.py --work /tmp/selfcheck-aac59bef
```
