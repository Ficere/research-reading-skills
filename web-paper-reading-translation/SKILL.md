---
name: web-paper-reading-translation
description: 把给定网页论文（HTML 快照或可访问的在线页面，必要时用 Chromium/Playwright 或平台浏览器工具渲染）抓成干净正文，保留章节结构、公式与上下标、数字单位、图表标题、脚注与引用标注；按段落逐段翻译成目标语言（默认中文），用统一术语表保证全文译法一致，并让每段译文都能按块锚点、DOM locator、源 HTML 哈希与抓取记录回到原始页面核对。适用于「把这篇网页论文抓成正文并逐段翻译」「生成中英对照/双语阅读稿」「检查网页论文翻译是否漏段、公式/数字/引用是否损坏、术语是否统一」「页面只有摘要/需要登录/付费墙时如实说明」等请求；输出 clean_article.md、translation.md、bilingual.md、terminology.json、article_structure.json、trace.jsonl、reading_report.md 与符合 output_contract 的 result.json。
---

# 网页论文阅读与翻译：正文干净、逐段对齐、术语统一、回链可核

输入是一篇**网页论文**（出版社页面、预印本平台、机构仓储或已保存的 HTML/XML 快照）。交付一份能继续使用的阅读材料：**干净正文 + 逐段译文 + 术语表 + 每段可回到原文的锚点**。判断是否做对，不看抓了多少站点，而看三件事：抓下来的正文就是论文正文；译文逐段对得上原文；读者能凭交付物回到原始页面核对每一条内容。

## 何时使用

- 「打开/抓取这个网页论文，给我干净正文」「把这篇论文逐段翻成中文」「做一份中英对照」「术语保持一致」「检查这个译稿有没有漏译/公式损坏」「这个页面只有摘要/要登录，怎么办」。
- 输入：`/input/case.json`（`case_id`、`sources`/`url`/`path`/`html`、`target_language`、`glossary`/`terms`、`output_contract` 等）与 `/input/task.md`，以及 `/input` 下的 HTML/XML 快照（或可访问 URL）。
- **不适用**：论文创新性评价、领域综述、实验数据复现、出版级润色、绕过付费墙/登录/验证码、伪造页面内容或翻译接口。没有授权或页面不可访问时如实标注，不绕过。

## 不可违反的规则

1. **先取到原文再谈翻译**：有本地快照必须按字节读取、不改写（记 sha256 与 `snapshot_unchanged=true`）；无快照才联网/用浏览器，记录 URL、最终 URL、HTTP 状态、抓取时间、路由（snapshot / playwright-chromium / urllib-http / runtime-tool-snapshot）与访问提示。
2. **只翻正文**：导航、页脚、相关推荐、广告、引用工具、订阅提示、表单、脚本不是正文；参考文献列表保留为 `kind=reference`（**不翻译**）；图表标题、脚注、列表、公式块保留。
3. **逐段翻译，不整页糊成一段**：每个可译块（标题/段落/图题/表题/列表项/脚注/引文）对应 `translations.jsonl` 中一条 `{block_id, translation, source_sha256}`；不合并段、不拆分段、不漏段、不加译注到 `translation` 里（备注写 `notes`）。
4. **保留受保护内容**：公式 `$...$`/`$$...$$`、上下标 `~{...}~`/`^{...}^`、数字/小数/百分比/单位、方括号引用 `[1]`/`[1,2]`、URL/DOI 必须原样保留；不得改写数字、丢公式、拆上下标、改年份/作者/期刊。校验器按多重集对比。
5. **术语全文一致**：先建/补全 `terminology.json`（先复制 `terminology_candidates.json`，填 target，保留 required）；凡原文出现 required 术语（含别名）的块，译文必须包含其目标译法；首次出现的缩写给出中文全称+原文缩写（如「活性氧（ROS）」），后文统一。不要在同一篇里混用不同译法。
6. **忠实、不补写**：只翻译原文有的内容；不摘要、不扩写、不推测缺失段落、不补参考文献；公式/表格/参考文献保持原样。原文可读性差或句子不完整时照实翻译并在 `notes`/报告说明。
7. **页面状态诚实**：付费墙/登录/验证码/仅摘要/动态未加载/抓取失败必须识别并写入 `page_state`、`access_hints`、`issues.json`、`limitations`；只翻译实际拿到的部分，`status=partial`，不得编造正文。
8. **回链可核**：每块有 `block_id`、`section`、`locator`（DOM 路径/标签/id/class）、`text_sha256` 与源 HTML sha256；译文逐段挂 `source_sha256`；`bilingual.md` 展示原文+译文+锚点。
9. **门禁**：`validate_translation.py` 必须 `TRANSLATION: PASS`；`compose_outputs.py` 必须 `RESULT: PASS` 才交付。校验失败先改译文/术语表/抽取，不改校验器或伪造通过。
10. **不预置答案**：隐藏案例从真实页面运行；`/app/output` 只放本次运行结果；不写入凭据。
11. **高效**：64 次模型请求/900 秒内完成；先跑通抽取+翻译+校验，再迭代；长文按块批量翻译（一次写多段），不要逐块多轮往返。

## 运行契约

| 项 | 约定 |
|---|---|
| Skill 挂载 | `/skills/weekly-skill` |
| 输入 | `/input/case.json`、`/input/task.md`、快照 HTML/XML（或 URL）；`target_language` 默认 `zh-CN` |
| 工作目录 | `/app/work` |
| 输出目录 | `/app/output`；`result.json` 含 `case_id` + `output_contract` 全部字段 |
| 运行时工具 | 见 `environment/resources.yaml`：`browser-automation`（Chromium/Playwright）、`pdf-text-tool`、`pdf-render-tool`、`ocr-tool`、`office-renderer` 等。脚本优先用本地 Playwright（若已安装）；否则 urllib 静态抓取；动态页面/反爬请用平台 `browser-automation` 得到 HTML 后用 `acquire.py --import-html S1=<保存的html>` 登记（字节不变、记录 route）。若同一论文另有 PDF 版本，可用 `pdf-text-tool` 取文本，但最终块协议/校验仍用本 Skill |
| 依赖 | 仅 Python 3.8+ 标准库；Playwright/requests 可选；无网络翻译 API（翻译由本 Agent 完成） |
| 资源限制 | 提交包 ≤50 个 UTF-8 文本文件、单文件 ≤500KB、总计 ≤2MB；仅白名单文本扩展名；无二进制/符号链接 |
| 输出（默认） | `clean_article.md`、`translation.md`、`bilingual.md`、`terminology.json`、`article_structure.json`、`translations.jsonl`、`capture_meta.json`、`trace.jsonl`、`reading_report.md`、`issues.json`、`operations_log.json`、`validation.json`、`run_notes.json`、`result.json`；并按 `output_contract` 映射 |
| 状态 | `ok`（正文完整、全部可译块已译、校验通过）/`partial`（仅摘要/付费墙/部分提取/校验警告/元数据冲突）/`failed`（无可用正文） |

## 工作流（按顺序执行；命令可直接复制）

```bash
SKILL=/skills/weekly-skill; W=/app/work; O=/app/output; I=/input
mkdir -p "$W" "$O"
```

### Step 0 — 环境与输入侦察

```bash
python3 "$SKILL/scripts/probe_env.py" --work "$W"
python3 "$SKILL/scripts/read_case.py" --input "$I" --work "$W"
```

记下：`CASE_ID`、`TARGET_LANGUAGE`、`SOURCES`（`url` / `path` / `origin`）、`OUTPUT_CONTRACT`、`GLOSSARY` 数量、`snapshot_only`、`BROWSER_ROUTE`、`resources.yaml`。**完整读 `/input/task.md`**（可能指定目标语言、必须覆盖的章节/要点、输出要求）。

### Step 1 — 获取页面（快照优先）

```bash
python3 "$SKILL/scripts/acquire.py" --work "$W"
```

- **快照**：`path`/`html` 存在 → 按字节读取到 `work/sources/<id>.html`，不改写，`route=snapshot-file`、`snapshot_unchanged=true`、sha256 记录；即使同时给了 URL 也不用联网。
- **实时**：无快照且 `snapshot_only` 不为 true → `route=playwright-chromium`（若装了 Playwright）否则 `urllib-http`；记录 `http_status`、`final_url`、`fetched_at`、`access_hints`（paywall/login/blocked/empty 关键词）。
- **运行时浏览器工具**：若平台提供 `browser-automation`（见 resources.yaml）且需要动态渲染/登录态，按工具说明打开页面、等待正文、保存渲染后 HTML（例如 `/app/work/rendered_S1.html`），然后：

```bash
python3 "$SKILL/scripts/acquire.py" --work "$W" --import-html S1=/app/work/rendered_S1.html
```

（字节不变；`route=runtime-tool-snapshot`；仍会用 `url` 作 requested URL。**不绕过**付费墙/登录/验证码；拿不到全文就如实停在可访问内容。）
- 输出 `capture_meta.json`（每源 route/url/final_url/status/fetched_at/html_sha256/html_bytes/access_hints/errors/snapshot）。若失败，看 `errors` 与 `access_hints`，不要编造 HTML。

### Step 2 — 抽取干净正文（块锚定）

```bash
python3 "$SKILL/scripts/extract_article.py" --work "$W"
```

输出：

- `work/document.json`：`metadata`（title/authors/journal/year/doi/volume/pages/url/abstract…）、`metadata_conflicts`、`sources[]`（含 `page_state`）、`blocks[]`、`counts`、`warnings`、`target_language`。
- `work/clean_article.md`、`work/sources/<id>.clean.md`：正文（含原文标题/作者/期刊/年份/DOI 头 + 章节正文；图/表题带 block id；参考文献列在末尾）。
- `work/translation_template.jsonl`：**每个可译块**一行 `{block_id, kind, section, source_text, source_sha256}`——翻译就是填这张表。
- `work/terminology_candidates.json`：case glossary + 自动候选（缩写/全名、重复出现的专名短语、定义术语），`target` 待填。
- 块类型 `kind`：`heading` / `paragraph` / `figure_caption` / `table_caption` / `table` / `equation` / `list_item` / `footnote` / `reference` / `quote`。`translatable=false` 的块（table/equation/reference）**不翻译、保留原文**。
- 内联标记：下标 `~{2}~`、上标 `^{1}^`、公式 `$...$`/`$$...$$`、图片 `[image: alt]`、引用 `[1]`；标题路径 `section="Article > Methods"`。
- `page_state`：`complete` / `partial` / `abstract_only` / `paywall` / `login_required` / `blocked` / `empty`（由正文量 + access hints + HTTP 状态判定；`page_state_reason` 给出依据）。`abstract_only`/`paywall` 时只译已有摘要块，并在报告/`limitations`/`issues.json` 写明。

### Step 3 — 建术语表（翻译前）

```bash
cp "$W/terminology_candidates.json" "$W/terminology.json"
```

用 `read` 看 `terminology.json` 与 `document.json` 的标题/摘要/章节，然后**一次 write** 修改：

- 每个 `required=true` 的条目必须填 `target`（case glossary 给的照抄）；`aliases` 保留（如 `metformin` → `MF` 的别名关系）；可选条目填你认为需要统一的关键术语（方法名、材料名、基因/蛋白名、缩写、统计量）。
- 建议补：全文反复出现的核心概念、首次定义的缩写（source 保留原文，target 写中文全称；如需首次出现带缩写，可在 `target` 写「活性氧（ROS）」或把缩写另列条目）。
- 字段：`{"source":"...", "target":"...", "required":true, "aliases":["..."], "category":"term|abbreviation|full-name", "first_block":"S1-p001", "forbidden":["错误译法"]}`。`required` 术语一旦出现在源块，其目标译法必须出现在该块译文（校验 T5）。

### Step 4 — 逐段翻译并写回

1. 读 `work/translation_template.jsonl`（每个可译块：block_id/source_text/source_sha256）与 `work/document.json`/`clean_article.md` 理解上下文。**逐块翻译**（以段落为单位，不要整页一段），按目标语言（默认中文）产出译文。
2. 翻译规则（逐条对照校验器）：
   - **完整**：每块都译，不遗漏、不合并/拆分块；标题、图题、表题、列表项、脚注、引文都译；`table`/`equation`/`reference` 保留原文不译。
   - **受保护标记原样**：`$...$`/`$$...$$`、`~{...}~`、`^{...}^`、所有数字（含小数/百分比/范围/单位数值）、方括号引用 `[1]`/`[1,2]`、URL/DOI **一个不能少、不能多、不能改**；数字与单位可放在中文语序中，但符号本身不变（如 `37 C^{1}^` → `37 C^{1}^`；`p < 0.05` 保持）。
   - **术语**：凡用到术语表条目（含别名）的块，译文必须含 `target`（或 `targets` 中任一）；不要在译文中换成别的说法；首次出现缩写可写「中文全称（ABBR）」。
   - **忠实**：不摘要、不扩写、不加译者注（注释放 `notes` 或报告）；不把公式解释掉、不把引用删掉；不编造作者/期刊/年份。
   - **语法自然**：中文语序、专业表达；长句可调整语序但保留全部信息；跨句指代要译对；引用标记放在对应成分附近。
3. 写 `work/translation_input.json`（block_id → 译文），再生成绑定：

```bash
python3 "$SKILL/scripts/write_translations.py" --work "$W"
```

（读 `translation_input.json`，按模板顺序写 `work/translations.jsonl`，自动带 `source_sha256`；缺块/未知 id 会打印，补齐后重跑。）

示例 `translation_input.json`：

```json
{
  "S1-h001": "二甲双胍促进试点试验中的恢复",
  "S1-p001": "二甲双胍（metformin, MF）在 37 C 处理 24 h 后将恢复率提高了 25%^{1}^。我们观察到恢复率显著升高（p < 0.05）[1]。",
  "S1-fig001": "图 1. 二甲双胍（MF）处理后恢复率随时间的变化。"
}
```

### Step 5 — 翻译校验（门禁）

```bash
python3 "$SKILL/scripts/validate_translation.py" --work "$W"
```

必须 `TRANSLATION: PASS`。常见 ERROR 与修法：

- `T1_missing_translation`：有可译块未译 → 补 `translation_input.json` 后重跑 `write_translations.py`。
- `T1_unknown_block`：block_id 不存在/拼错 → 按模板 id 改；`T1_duplicate_translation`：重复 id → 只保留一条。
- `T2_untranslated`：译文与原文完全相同 → 真的翻译；`T2_no_target_language`：中文目标下译文没有汉字 → 翻译成中文（公式/实体可保留）。
- `T3_source_sha_mismatch`：模板与译文来源不一致（block 改过/复制错）→ 重跑 `write_translations.py` 重新绑定。
- `T4_math_preserved`：公式/上下标缺失或被改 → 从原文块逐字复制 `$...$`/`~{...}~`/`^{...}^`。
- `T4_numbers_preserved`：数字缺失/多出/改值 → 对照原文补回；不要把 `25%` 写成 `百分之二十五`（数字需保留）或 `26%`。
- `T4_citations_preserved`：`[1]`/`[1,2]` 丢失或改写 → 原样保留。
- `T4_identifiers_preserved`：URL/DOI 丢失 → 原样保留。
- `T5_term_missing`：源块含术语但译文没用规定译法 → 改成 `terminology.json` 的 target；`T5_forbidden_variant`：用了禁用译法 → 改掉；`T5_terminology_missing_target`：required 条目没填 target → 补全。
- `T6_length_ratio`/`T2_low_target_language` 是 warning：检查是否有漏译/机器堆字，必要时改进。

### Step 6 — 组装交付

```bash
python3 "$SKILL/scripts/validate_translation.py" --work "$W"
python3 "$SKILL/scripts/compose_outputs.py" --work "$W" --output "$O"
```

必须 `RESULT: PASS`。输出：

| 文件 | 内容 |
|---|---|
| `clean_article.md` | 干净原文（标题/作者/期刊/年份/DOI + 章节正文；图表标题带 block id；参考文献原文） |
| `translation.md` | 逐段译文（标题/段落/图题/表题/列表/脚注/引文；表格、公式、参考文献保留原文） |
| `bilingual.md` | 逐块原文+译文+锚点（`[block_id | section | dom_path]`） |
| `terminology.json` | 术语表（source/target/required/aliases/category/first_block/blocks/occurrences/consistent/missing_in_blocks） |
| `article_structure.json` | 元数据、来源、page_state、每块（text、section、kind、translatable、locator、text_sha256、translation、translation_sha256） |
| `translations.jsonl` | 每可译块 source_text/source_sha256/translation/translation_sha256/locator |
| `capture_meta.json` | 抓取记录（requested/final URL、route、HTTP、fetched_at、html_sha256、access_hints、errors） |
| `trace.jsonl` | 事件轨迹：acquire → extract → translate_block（每块 source/translation sha）→ validate → operations → compose |
| `reading_report.md` | 元数据、抓取、抽取计数、术语表、翻译覆盖/校验、逐段对照表、问题与限制、复核方法 |
| `issues.json` | 访问提示/页面状态/抓取/抽取/元数据冲突/翻译校验/术语缺口（严重度+处置） |
| `validation.json` / `operations_log.json` / `run_notes.json` | 校验明细、操作台账、运行记录 |
| `result.json` | `case_id` + 约定字段（文件名）+ `status/page_state/summary/source/metadata/metadata_conflicts/counts/translation/terminology/issues/limitations/run` |

`status`：`failed`（无 blocks/无正文）、`partial`（`page_state != complete`、校验 errors/warnings、元数据冲突、未全部翻译、高/中问题）、`ok`（正文完整、全部可译块已译、校验无 errors/warnings）。

### Step 7 — 异常与恢复

| 情况 | 处置 |
|---|---|
| 付费墙/登录/验证码/仅摘要 | `acquire.py` 会记录 `access_hints`；`extract_article.py` 给 `page_state=abstract_only/paywall/login_required/blocked`；只翻译已有内容，`issues.json`/`limitations` 写明未获得全文，`status=partial`；不得绕过、不得编造 |
| 动态页只拿到骨架 | 用平台 `browser-automation` 渲染后保存 HTML → `acquire.py --import-html S1=<path>` → 重跑 extract；仍不完整则 `page_state=partial/empty` 如实写 |
| 快照与实时冲突 | 快照优先（记录 requested URL + snapshot）；需要实时版本时另存为 `S2`（sources 多源）并分别记录 route/sha |
| 页面无 `<article>`/结构怪异 | 脚本按语义标签 + 文本密度选正文根并去导航/相关/广告；检查 `document.json` 是否混入导航/参考文献（`counts`/块文本）；必要时在 `extract_article.py` 后手工在 `translation_input` 排除明显噪声？**不要**——噪声应从抽取端修：可把页面另存为带 `<article>` 的快照或在 `case.json` sources 指定；如仍混入，把问题写进 `issues.json` 并在报告中说明 |
| 公式/上下标被解析坏 | 检查 `document.json` 对应块；若 MathML 无 alttext/annotation，会退化为 MathML 文本；可用 `pdftotext`/官方 LaTeX 输入校正后写入 sidecar？本 Skill 的块文本来自 HTML；可在 `work/translation_input.json` 中保留原文标记并注明限制。不要编造公式 |
| 翻译漏块/错块 | 重跑 `write_translations.py`（按模板顺序绑定）→ validate；`T1_*` 全部修掉 |
| 术语不一致 | 改 `terminology.json` 或在译文统一为 target；`forbidden` 可列禁用译法 |
| 运行时工具/Py 库缺失 | 脚本仅标准库；Playwright 缺失时 urllib 抓静态 HTML；动态/登录页面用平台 `browser-automation` + `--import-html` |
| 多源页面 | `sources` 多个源时 extract 合并所有块的 `block_id` 前缀（`S1-`/`S2-`）；译文覆盖所有可译块；`sources[]` 各自记录 route/state |
| 超时/预算紧 | 先保证 Step 0–2 + 一次 `write_translations` + validate + compose 的可交付版本（即使 `partial`），再迭代译文质量；不要逐块多轮请求 |

### Step 8 — 复核与报告

- `python3 scripts/validate_translation.py --work /app/work` 重跑；`bilingual.md` 逐段看原文/译文/锚点；`capture_meta.json` 看来源与访问提示；`article_structure.json` 找块 locator。
- 报告与 `result.json` 写明：抓取路由（快照 vs 实时）、页面状态、抽取计数、术语条数与必需条目、翻译覆盖、受保护 token 校验、问题/限制、未完成项。
- 不把 `reading_report.md` 的自述当作运行证据；证据是实际块、译文、校验输出与 trace。

## 数据格式速查

**`terminology.json`**：

```json
{
  "case_id": "…", "target_language": "zh-CN",
  "entries": [
    {"source": "Metformin", "target": "二甲双胍", "required": true, "aliases": [], "category": "term", "first_block": "S1-h001"},
    {"source": "MF", "target": "MF", "required": true, "aliases": ["metformin"], "category": "abbreviation"},
    {"source": "ROS", "target": "活性氧（ROS）", "required": true, "aliases": ["reactive oxygen species"], "forbidden": ["活性氧自由基"]}
  ]
}
```

**`translations.jsonl`**（每行）：`{"block_id":"S1-p001","translation":"…","source_sha256":"<block text sha256>"}`；`source_sha256` 可由 `write_translations.py` 自动绑定。**`translation_input.json`** 可写 `{block_id: "译文"}`。

**块内标记**：`$...$` 行内公式、`$$...$$` 块公式、`~{...}~` 下标、`^{...}^` 上标、`[image: alt]` 图片替代、`[n]` 引用标注、`[1,2]` 多引用。

## 效率建议（64 请求 / 900 秒）

- Step 0–2 一次 batch 命令（`probe_env` + `read_case` + `acquire` + `extract_article`）完成；Step 3 一次 write `terminology.json`；Step 4 读一次 `translation_template.jsonl`/`document.json`，一次 write `translation_input.json`（可分批 append 后合并），跑 `write_translations.py`；Step 5–6 一条 batch 跑 validate+compose。
- 长文（>60 可译块）可分组翻译：每次写一部分 `translation_input.json`（或拆成 `translation_input_p1.json` 等再合并），保持 block_id 与顺序；先保覆盖再润色。
- 译文一次写全比逐块往返更省请求；校验报错时按 code 批量修。

## 局限

- **翻译质量**由本 Agent 完成，自动校验只覆盖机械约束（覆盖、受保护 token、术语、长度），不能判断语义忠实/风格；最终质量仍需逐段抽查（`bilingual.md`）。
- HTML 正文抽取基于语义标签 + 文本密度启发式：极少数交互式/多栏/懒加载页面可能漏段或混入噪声；此时页面状态/issue 如实标注，需用 `browser-automation` 渲染或提供更干净的快照。
- 源锚点是 **DOM locator**（`dom_path` + id/class + 源 HTML sha256），HTML 本身没有页码；若同时提供 PDF/打印版，需另用 `pdf-text-tool` 取文本并按同一块协议记录页码。
- 页面访问边界（付费墙/登录/验证码/地区限制）不绕过；只交付实际可访问内容并标记缺口。
- 实时页面可能因站点改版/网络失败而抓取失败：记录 route/errors，不伪造；可重试或改用快照/`--import-html`。
- 不负责论文创新性评价、领域综述、数据复现、出版级润色；不做联网翻译 API 调用（翻译由模型完成）。

## 文件分工

| 路径 | 作用 |
|---|---|
| `scripts/probe_env.py` | 环境探测（Playwright/Chromium/HTML/HTTP 路线、运行时工具、resources.yaml） |
| `scripts/read_case.py` | 解析 case.json：case_id、output_contract 映射、sources（url/path/snapshot）、target_language、glossary、snapshot_only；写 manifest/sources/case_notes |
| `scripts/acquire.py` | 获取页面：快照按字节读取（sha256、不变）或 Playwright/urllib 实时抓取；`--import-html` 登记运行时工具保存的 HTML；访问提示（paywall/login/blocked/empty）；capture_meta |
| `scripts/extract_article.py` | HTML/JATS 正文抽取：去导航/页脚/相关/广告/脚本；标题/段落/图题/表题/表格/公式/列表/脚注/引用/参考文献分离；内联标记；元数据+冲突；块 locator+sha；page_state；clean md、translation_template、terminology_candidates |
| `scripts/write_translations.py` | 把 `translation_input.json` 按模板写成带 `source_sha256` 的 `translations.jsonl`（不翻译、不编造） |
| `scripts/validate_translation.py` | 翻译门禁 T1–T7（覆盖/非原文/源绑定/公式数字引用URL/术语/长度/非可译块） |
| `scripts/skilllib.py` | 文本规范化、sha256、JSON/JSONL IO、hash、契约映射、操作日志 |
| `scripts/compose_outputs.py` | 生成全部交付物、契约映射、`result.json`、issues/limitations、trace、报告；RESULT 门禁 |
| `scripts/selfcheck.py` | 合成图文页端到端自检（正例 + 9 负例 + 付费墙抽象页 + 实时 HTTP + JATS XML） |
| `reference/*.md` | 抽取规则、翻译协议、术语策略、来源与回链、异常处置、输出契约、质量清单 |
| `templates/*.json` | terminology / translation_input / result 模板 |
| `examples/` | 合成文本示例输入与示例输出（**仅示例**，非正式案例答案） |

## 本地自检

```bash
python3 scripts/selfcheck.py --work /tmp/selfcheck-aac59bef
# 预期 RESULT: PASS (45/45 checks)
```

自造合成论文页（正文/摘要/引言/方法/结果/参考文献，含导航、页脚、相关推荐、广告、图题、表题、表格、`H2O2`、`CO2`、MathML/LaTeX 公式、上标引用 `[1]`/`[1,2]`、元数据 meta+JSON-LD），机械译文覆盖全部可译块并跑通校验/组装；9 个负例（缺译、改数字、丢公式、丢引用、术语错译、未翻译、未知块、sha 不匹配、无目标语言）全部被校验器拒绝；另有付费墙/仅摘要页（`page_state=abstract_only`，status=partial，只译摘要）、本地 HTTP 实时抓取（urllib-http 200/完整抽取）、JATS XML 抽取（标题/作者/年/DOI/sub/sup/公式/参考文献）。自检在 `/tmp` 下运行，不写提交包。
