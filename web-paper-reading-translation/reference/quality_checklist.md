# 质量清单（quality_checklist）

对照评分点：实际效果（完成度/正确性/完整性/可核验性）、使用增益（质量/效率/可验证）、创新（能力/方法/证据）、可靠体验（易用/稳定/异常）、生态（文档/复用/分享）。

## A. 抓取与页面状态
- [ ] 有快照时按字节读取、未改（sha 对得上，`snapshot_unchanged=true`），未联网
- [ ] 实时抓取记录 route/status/final_url/fetched_at/html_sha256；动态页用 Playwright/平台浏览器/`--import-html`
- [ ] `access_hints`（paywall/login/blocked/empty）被识别；`page_state` 与原因一致
- [ ] 付费墙/登录/验证码/仅摘要：只处理可访问内容，`status=partial/failed`，issues/limitations 写明；未绕过
- [ ] 源 URL/最终 URL/抓取时间/哈希可复核

## B. 正文抽取（干净、完整、有序）
- [ ] 导航/页脚/相关推荐/广告/引用工具/订阅提示/脚本/表单已去除；正文无「Related articles」「Buy now」等
- [ ] 章节标题层级/`section` 路径正确；段落顺序与原文一致
- [ ] 图题、表题、表格、脚注、列表、引文保留；表格保留原文不译
- [ ] 参考文献单独为 `reference`（不翻译），正文引用标注 `[1]` 保留
- [ ] 公式 `$...$`/`$$...$$`、上下标 `~{...}~`/`^{...}^`、图片 alt 正确
- [ ] 元数据（标题/作者/期刊/年份/DOI/URL）来自 citation_* / JSON-LD / 页面；冲突保留双方并记录
- [ ] 每块有 block_id/section/locator/text_sha256；`counts` 合理；无空块/重复块

## C. 翻译质量与忠实度
- [ ] 所有可译块均有译文（`translated == translatable`）；无漏段/多段/并段/拆段
- [ ] 标题、图题、表题、列表项、脚注、引文都译；table/equation/reference 未译
- [ ] 数字/单位/百分比/范围/`p` 值原样；无改值/丢小数/换算单位
- [ ] 公式/上下标逐字保留；未用文字替代公式
- [ ] 方括号引用/上标引用保留；URL/DOI 保留
- [ ] 不摘要、不扩写、不加译者注、不编造背景/结果；限定词/否定/因果强度忠实
- [ ] 中文表述自然、专业术语准确；长句切分与指代正确
- [ ] 人工抽查 3–5 段 `bilingual.md`：原文与译文信息等价、可逐段对上

## D. 术语一致性
- [ ] `terminology.json` 基于候选+glossary；required 全部有 target
- [ ] 每个出现 required 术语（含 aliases）的块译文都含 target
- [ ] 首次缩写给中文全称+（ABBR）或统一用目标写法；全文无混用
- [ ] 可选关键术语已补；`forbidden` 未出现
- [ ] 术语表含 blocks/occurrences/consistent/missing 统计

## E. 回链与可核验
- [ ] `bilingual.md` 每块有原文+译文+锚点
- [ ] `article_structure.json` 每块 locator（dom_path/id/class）+ html_sha256 + text_sha256 + translation_sha256
- [ ] `translations.jsonl` 的 source_sha256 与块文本一致
- [ ] `capture_meta.json` 可追溯到源 URL/快照/抓取时间/哈希
- [ ] `trace.jsonl` 有 acquire/extract/translate_block/validate/compose；`validation.json` 可重跑
- [ ] 报告写清路由、状态、计数、缺口、限制、复核步骤

## F. 异常与稳定
- [ ] 付费墙/登录/验证码/摘要页：不崩溃、不编造、有 status/issue/limitation
- [ ] 动态页失败：如实记录并尝试浏览器/import-html；仍失败 `empty/partial`
- [ ] 抽取/翻译错误按错误码修复；校验/组装均 PASS
- [ ] 多源页面：每源单独记录与 page_state；块 id 不冲突；全部可译块覆盖
- [ ] 缺 Playwright 时 urllib 仍可抓静态页；仅标准库可运行

## G. 交付与合规
- [ ] `result.json` 含 `case_id` + 全部契约字段；状态诚实（ok/partial/failed）
- [ ] `output_contract` 映射正确；默认文件齐全非空
- [ ] 输出仅白名单文本扩展名；无二进制/符号链接；≤50 文件/≤500KB/≤2MB
- [ ] 未写入凭据/cookie/token/隐私；未修改输入快照
- [ ] 合成示例明确标注，不冒充正式案例结果；未预置答案

## H. 常见扣分点
- 抓到导航/摘要/订阅页当正文；只译摘要却写完整
- 译文整段摘要、漏段、公式/数字/引用被改或丢
- 术语全文不一致（摘要一个译法、方法另一个）
- 图表标题/脚注/参考文献处理错误（把 ref 列表当正文翻译）
- 无可回链锚点（block_id/locator/sha/抓取记录缺）
- 页面半截/付费墙不说明或编造全文
- 校验器/组装门禁 FAIL 仍交付；输出二进制/超大文件
- 翻译生硬、误译否定/比较级/因果，跨句指代错
