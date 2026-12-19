# SUBMISSION — 网页文献阅读与翻译（web-paper-reading-translation）

## 好任务

**真实问题**：科研人员在浏览器里读到一篇网页论文时，要的不是"看懂大意"，而是一份能继续使用的材料：抓成**干净正文**（不是摘要页/订阅页/导航目录/相关推荐），章节结构还在，公式与上下标没被拆散，段落按原文顺序译成目标语言，全文术语译法一致，每一段都能回到原始页面位置核对。常见失败很集中：抓到导航/摘要/付费墙；正文混进"相关文章/引用此文献/参考文献"；动态页面只抓到一半；公式变乱码、作者期刊年份被改写；同一术语摘要一个译法、方法另一个；译文与原文段落错位；材料看似完成实则仍需人工从头核对。

**为什么值得做**：阅读材料要进入真实科研流程（精读、组会、笔记、写作引用），必须同时满足三点：抓下来的正文就是论文正文；译文逐段对得上原文；读者能凭交付物回到原始页面核对每条内容。本 Skill 把"快照优先获取（或浏览器渲染）→ 正文抽取与清洗 → 块锚定 → 术语表 → 逐段翻译 → 机械校验（覆盖/公式/数字/引用/术语/回链）→ 组装"固化为可复跑流程；平台用 3 个固定案例、基础 Agent vs Skill Agent 对照评效果与增益。

**边界**：不做论文创新性评价、领域综述、实验数据复现、出版级润色；**不绕过**付费墙/登录/验证码，只交付实际可访问内容并如实标注缺口；不调用联网翻译 API（翻译由模型按协议完成）；不修改输入快照。

## 好作品

**入口**：`SKILL.md`（合法 `name`/`description` YAML frontmatter；触发条件、11 条不可违反规则、运行契约、Step 0–8 工作流（命令可直接复制）、术语表/译文/受保护标记格式、异常恢复、效率、限制、文件分工）。读后可独立照做。

**文件清单**（34 个文本文件，约 290 KB，无二进制/符号链接）：

| 目录 | 内容 |
|---|---|
| `SKILL.md` | 主流程与全部规则 |
| `scripts/probe_env.py` | 环境探测（Playwright/Chromium/HTML/HTTP 路线、运行时工具、resources.yaml） |
| `scripts/read_case.py` | 解析 case.json：case_id、`output_contract` 映射、sources（url/path/html/snapshot）、target_language、glossary、snapshot_only |
| `scripts/acquire.py` | 快照按字节读取（sha256/不变）；无快照时 Playwright→urllib 实时抓取；`--import-html` 登记运行时浏览器工具保存的 HTML；访问提示（paywall/login/blocked/empty）；capture_meta |
| `scripts/extract_article.py` | HTML DOM（去导航/页脚/相关/广告/脚本/表单；语义正文根）+ JATS XML；标题/段落/图题/表题/表格/公式/列表/脚注/引用/参考文献分离；`~{2}~`/`^{1}^`/`$...$` 内联标记；元数据（citation_* + JSON-LD + h1/time）与冲突；块 locator+text_sha256；`page_state`；clean md、translation_template、terminology_candidates |
| `scripts/write_translations.py` | 把 `translation_input.json` 按模板写成带 `source_sha256` 的 `translations.jsonl`（不翻译、不编造；缺块/未知 id 显式打印） |
| `scripts/validate_translation.py` | 翻译门禁 T1–T7：覆盖/未知块/重复、非原文与目标语言、源绑定 sha、公式+上下标+数字+引用+URL/DOI 多重集、术语 required 一致性/禁用译法/缺 target、长度、非可译块 |
| `scripts/compose_outputs.py` | 生成全部交付物、契约映射、`result.json`、issues/limitations、trace、报告；RESULT 门禁 |
| `scripts/skilllib.py` | 文本规范化、sha256、JSON/JSONL IO、契约映射、操作日志 |
| `scripts/selfcheck.py` | 合成图文页端到端自检（正例 + 9 负例 + 付费墙摘要页 + 实时 HTTP + JATS XML） |
| `reference/*.md` | 抽取规则、翻译协议、术语策略、来源与回链、异常处置、输出契约、质量清单 |
| `templates/*.json` | terminology / translation_input / result / capture_meta 模板 |
| `examples/` | 合成文本示例输入（HTML+case+task）与示例输出（**仅示例**，非正式案例答案） |

**关键设计（对应评分点）**：

- **正文干净而非整页**：移除导航/页脚/相关推荐/广告/表单/脚本；`<article>`/`<main>`/ScholarlyArticle/正文类名打分选根；参考文献单独 `reference` 不翻译；正文 `[1]` 引用保留；图表标题、表格、脚注、列表、引文都在。
- **公式/上下标/数字/引用不可破坏**：抽取时 MathML `alttext`/LaTeX `annotation` → `$...$`，`sub/sup` → `~{...}~`/`^{...}^`；校验器对公式/上下标/数字/方括号引用/URL-DOI 做**多重集**对比：丢、改、多写都报错。
- **逐段对齐而非整页一段**：`translation_template.jsonl` 每可译块一行（block_id/source_text/source_sha256）；译文逐块写回；`bilingual.md` 逐块原文+译文+锚点；`article_structure.json` 每块 `locator`（dom_path/tag/id/class）+ `html_sha256` + `text_sha256` + `translation_sha256`；`translations.jsonl` 带 `source_sha256`（`T3` 防错配）。
- **术语一致落地**：`terminology_candidates.json`（case glossary + 缩写-全称配对 + 重复专名短语 + 定义术语）→ `terminology.json`；`required` 条目一旦以主形式出现在源块，译文必须含 target（`T5_term_missing`）；`forbidden` 禁用译法；`aliases` 支持其他写法；`terminology.json` 输出每条的 blocks/occurrences/consistent/missing。
- **来源回链可核**：`capture_meta.json` 记 route（snapshot-file/runtime-tool-snapshot/playwright-chromium/urllib-http）、requested/final URL、HTTP、fetched_at、html_sha256、access_hints、errors；快照按字节不变；`trace.jsonl` 记 acquire → extract → translate_block（source/translation sha）→ validate → operation → compose。
- **异常与诚实**：付费墙/登录/验证码/仅摘要/动态骨架/抓取失败 → `access_hints` + `page_state`（complete/partial/abstract_only/paywall/login_required/blocked/empty）+ issues/limitations + `status=partial/failed`；只译实际拿到的摘要；不绕过、不编造。动态页可用 Playwright 或平台 `browser-automation` 渲染 HTML → `acquire.py --import-html S1=<path>`。
- **可复用**：无案例硬编码；仅标准库（Playwright 可选）；multi-source（`S1-`/`S2-` 块前缀）、`snapshot_only`、多目标语言、HTML+JATS XML；`--import-html` 让运行时工具接入同一管线。

**最小调用示例**（合成，非正式案例）：

```bash
SKILL=/skills/weekly-skill; W=/app/work; O=/app/output; I=/input
python3 "$SKILL/scripts/probe_env.py" --work "$W"
python3 "$SKILL/scripts/read_case.py" --input "$I" --work "$W"
python3 "$SKILL/scripts/acquire.py" --work "$W"
python3 "$SKILL/scripts/extract_article.py" --work "$W"
# 复制 terminology_candidates.json → terminology.json，填写 target
# 读 translation_template.jsonl / clean_article.md → 写 translation_input.json
python3 "$SKILL/scripts/write_translations.py" --work "$W"
python3 "$SKILL/scripts/validate_translation.py" --work "$W"
python3 "$SKILL/scripts/compose_outputs.py" --work "$W" --output "$O"
```

示例输入 `examples/synthetic_case/input/`、示例输出 `examples/example_output/`（`case_id=EXAMPLE-aac59bef`，**仅为示例**）。

## 好效果

**本地真实执行（合成页，非隐藏案例）**：

```bash
python3 scripts/selfcheck.py --work /tmp/selfcheck-aac59bef
# => RESULT: PASS (45/45 checks)
```

自造合成论文页（虚构 `Metformin boosts recovery in a pilot trial`）含导航/页脚/广告/相关推荐、`<article>`（Abstract/Introduction/Methods/Results/References）、`H~{2}~O~{2}~`、`CO~{2}~`、MathML `alttext` + LaTeX `annotation` 公式、图题+表题+表格、上标引用 `^{1}^` 与 `[1]`/`[1,2]`、meta `citation_*` + JSON-LD、作者/期刊/年/DOI/URL。45 项断言全部通过：

- 抓取：快照按字节不变、sha 与输入文件一致；`route=file`；`page_state=complete`。
- 抽取：导航/页脚/相关/广告未进入正文；标题+section 路径；`H~{2}~O~{2}~`、`$C_6H_{12}O_6$`、`$k = \frac{1}{t}$`、`CO~{2}~` 正确；图题/表题保留；表格多行且 `translatable=false`；参考文献 3 块且全部不翻译；引用 `[1]`/`[2]`/`[1,2]` 保留；元数据标题/作者/期刊/年/DOI 正确；每块有 locator + text_sha256。
- 术语：case glossary 的 Metformin→二甲双胍、MF→MF 进入候选；机械译文 11/11 块。
- 校验：正例 `TRANSLATION: PASS`（0 errors/0 warnings）；**9 个负例**全部被拒并给出预期错误码：缺译 `T1_missing_translation`、改数字 `T4_numbers_preserved`、丢公式 `T4_math_preserved`、丢引用 `T4_citations_preserved`、术语错译 `T5_term_missing`、未翻译 `T2_untranslated`、未知块 `T1_unknown_block`、sha 不匹配 `T3_source_sha_mismatch`、无目标语言 `T2_no_target_language`。
- 组装：`compose_outputs.py` `RESULT: PASS`；`result.json` 含 `case_id` + 全部契约字段；输出仅白名单文本扩展名；`bilingual.md` 带 `[S1-p001 | … | dom_path]` 锚点；`trace.jsonl` 含 acquire/extract/translate_block（=可译块数）/validate 事件。
- 异常：付费墙/仅摘要页（只有 Abstract + "Subscribe to continue reading"）→ `page_state=abstract_only`、付费墙文字不进正文、只译摘要、`status=partial`、issues 含 `access_hint_paywall` + `page_state_abstract_only`、`RESULT: PASS`（交付可用摘要并声明缺口）。
- 实时：本地 `http.server` 提供同一 HTML，`acquire.py` 走 `urllib-http`（无 Playwright 时）→ HTTP 200、记 sha、抽取完整（`page_state=complete`、4 段）。
- JATS XML：标题/作者/年/DOI、正文 2 段、`H~{2}~O`、`$p < 0.05$`、参考文献 1 条、`[1]` 引用全部正确。

**示例 vs 基础 Agent 的差别（设计层面，非平台分数）**：基础 Agent 容易返回导航/摘要、整段意译、公式/数字/引用丢失、术语不统一、无回链；本 Skill 给出块级原文-译文锚点、受保护 token 多重集校验、术语 required 强制、`T1–T7` 门禁、来源哈希/抓取路由/页面状态与 issues/limitations。平台隐藏案例的实际对照分数以平台评测为准，本文件不声称任何平台分数。

**诚实限制**：示例为合成数据；未在目标隐藏案例/容器实跑；翻译质量由模型完成，自动校验只覆盖机械约束（语义忠实/风格仍需人工抽查）；正文抽取为启发式（复杂交互/多栏/懒加载页可能漏段，需浏览器渲染/更干净快照）；无页码（DOM 锚点）；不绕过付费墙；Playwright 未在本地安装（实时测试走 urllib-http）。详见 `SKILL.md` 局限与 `REPORT.md`。
