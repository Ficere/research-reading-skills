# 正文抽取规则（extraction_rules）

## 1. 正文根与清洗

1. 解析 HTML 为 DOM（stdlib `html.parser`，容错闭合）。
2. **移除**：`script/style/noscript/template/iframe/svg/canvas/form/button/select/textarea/input/dialog/nav/footer`，`role=navigation/banner/contentinfo/complementary/search/menu`，`aria-hidden=true`、`hidden`、`display:none`；class/id 命中 `site-header/site-footer/global-nav/main-nav/menu/breadcrumb/related/recommend/share/social/advert/ad-slot/promo/newsletter/subscribe/signin/login/cookie/consent/sidebar/widget/popup/modal/citation-tools/toolbar/right-rail/toc/paywall/access-options`。`aside` 除非 class 含 `footnote/note` 否则移除。
3. **选正文根**：`<article>`（+500）、`<main>`/`role=main`（+300）、`itemtype` 含 `ScholarlyArticle`（+400）、class 命中 `article-body/article-content/fulltext/post-content/entry-content/content-body/...`（+300）；得分 = `<p>` 文本长度 − 0.7×`<a>` 文本 + 奖励 + 有 `h1` 奖励；最高分 <120 时回退 `<body>`。
4. **参考文献**：祖先/自身 class/id 命中 `references/ref-list/bibliography/works-cited/citation-list/文章-references/参考文献` → 收集为 `kind=reference`、`translatable=false`，不翻译；`<h2>References</h2>` 也作为 reference 块（更新 section 路径）。正文中的 `[1]` 引用标注保留在段落里。

## 2. 块类型与 translatable

| kind | 来源 | translatable | 说明 |
|---|---|---|---|
| `heading` | h1–h6 | 是 | `level`=1–6；更新 `section` 路径（`A > B > C`） |
| `paragraph` | p（非脚注/图题） | 是 | 正文主体；`<math>` 内联转 `$...$` |
| `figure_caption` | figcaption / figure 内 caption | 是 | 图题保留 `Figure N.` 等编号文本 |
| `table_caption` | table 的 caption / table-wrap caption | 是 | 表题 |
| `table` | table 行 → `单元格 | 单元格`（换行分隔行） | 否 | 保留原文；`rows` 记录行数 |
| `equation` | 块级 `<math>` 或 class 含 math/equation 的容器 | 否 | `$$...$$` |
| `list_item` | ul/ol 的 li（不含嵌套列表） | 是 | 嵌套列表继续递归 |
| `footnote` | class/id 含 footnote/endnote/note 的段落 | 是 | 段落级脚注 |
| `quote` | blockquote | 是 | 引文 |
| `reference` | 参考文献列表项/标题 | 否 | 原文保留；报告里列在末尾 |
| `paragraph`(figure 内) | figure 内非 caption 文本 | 是 | 如无 figcaption 的说明文字 |

## 3. 内联标记（必须保留）

| 原文结构 | 序列化 |
|---|---|
| `<math alttext="...">` 或 MathML `<annotation encoding="...tex">` | `$alttext$` / `$tex$`；无则拼接 MathML 文本 `$...$` |
| 块级公式 | `$$...$$`（kind=equation） |
| `<sub>x</sub>` | `~{x}~` |
| `<sup>x</sup>` | `^{x}^` |
| 图片 `<img alt="...">` | `[image: alt]` |
| 链接 `<a>` | 仅保留链接文字（不展开 URL；必要时 URL/DOI 已在正文/元数据） |
| 换行 `<br>` | 空格 |
| 引用标记 | 原样文本 `[1]`、`[1,2]`；上标引用 `^{1}^` |

空白规范化：折叠为单空格，去掉标点/括号前多余空格；表格保留换行；**不**翻译/不改写数字、单位、化学式、上下标。

## 4. 元数据

- 标题：`citation_title` > `dc.title` > `og:title` > JSON-LD `headline/name` > `h1` > `<title>`（去站点后缀）。
- 作者：多个 `citation_author`/`author`/`dc.creator`；JSON-LD `author`（`{name}` 列表）。
- 期刊：`citation_journal_title` > JSON-LD `isPartOf.name`；年份：`citation_publication_date/date`、`dc.date`、`article:published_time`、`prism.publicationDate`、JSON-LD `datePublished`、`<time datetime>`；DOI：`citation_doi`/`dc.identifier`/JSON-LD `doi`/identifier；卷期页：`citation_volume/firstpage/lastpage/pages`；许可：`citation_license`/`dc.rights`/license link；URL：`link rel=canonical`。
- 摘要：class/section 含 `abstract/摘要` 的段落拼接；meta description 兜底。
- **冲突**：meta vs JSON-LD vs h1 的 title/year/journal/doi 不一致 → `metadata_conflicts[]`（双方保留，不静默覆盖）；报告中显示。

## 5. JATS XML

`extract_jats`：`article-title`、`contrib`（surname+given-names）、`journal-title`、`pub-date/year`、`article-id[@pub-id-type=doi]`；`body` 的 `sec/title/p/fig/table-wrap/disp-formula/list/note`；`back/ref-list/ref` → reference；内联 `sub/sup`、`inline-formula/tex-math`、`xref` 保留。标准 JATS/PMC XML 可直接作为快照。

## 6. page_state（诚实状态）

| page_state | 判定（简化） |
|---|---|
| `login_required` / `blocked` | HTTP 401 / 403/451；或 access_hints 命中 login/blocked 且可译字符 < 阈值 |
| `paywall` | access_hints 命中 paywall 且正文 <2500 字符，且非仅摘要 |
| `abstract_only` | 仅摘要段（access_hints paywall 或只有 abstract section），可译字符 <2500 |
| `partial` | 只有 <2 个正文段落或明显不完整 |
| `empty` | 可译字符 <200 或 0 段（JS 需求/清洗后无正文） |
| `complete` | 其余（≥2 段、正文足够） |

`page_state_reason` 记录依据（hints 列表/HTTP/段数）。`abstract_only/paywall/login_required/blocked/empty` 必须进 `issues.json` 与 `limitations`，`result.status=partial/failed`，不得当完整正文。

## 7. 定位（locator）

每块 `locator = {dom_path: "article[1] > section[3] > p[2]", tag, element_id, element_class, html_sha256}`。`dom_path` 从所选正文根向下按同类标签序号生成；`html_sha256` 为源 HTML 字节哈希；`text_sha256 = sha256(块文本)`（精确字符串）。另有 `order`（全局顺序）与 `section`。`article_structure.json` 汇总全部块与译文绑定。

## 8. 输出文件

`work/document.json`（元数据/sources/blocks/counts/page_state/warnings）、`work/sources/<id>.blocks.json`、`work/sources/<id>.clean.md`、`work/clean_article.md`、`work/translation_template.jsonl`、`work/terminology_candidates.json`、`work/operations.jsonl`。
