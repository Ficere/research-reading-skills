# 异常与恢复（failure_handling）

## 1. 获取阶段

| 现象 | 识别 | 处置 |
|---|---|---|
| 有本地快照 | `source.path` 存在，route=snapshot-file | 按字节读取、不改写；sha256 记入 capture；**不联网** |
| 无快照、需实时页面 | route=playwright-chromium / urllib-http | 记录 status/final_url/fetched_at；失败进 `errors`；动态页用平台 `browser-automation` 渲染后 `--import-html` |
| HTTP 401/403/451 | http_status / `access_hints.blocked/login` | 不绕过；`page_state=login_required/blocked`；只处理可得内容；issues/limitations 写明 |
| 付费墙/订阅 | access_hints.paywall（subscribe/purchase/access options/rent/订阅/购买全文…） | `page_state=paywall` 或 `abstract_only`；只译摘要；`status=partial` |
| 仅摘要页 | 只有 abstract section/少量段落 + hints | `abstract_only`；完整翻译摘要并说明正文不可得 |
| 验证码/反爬 | access_hints.blocked（captcha/verify/access denied/403/429/checking browser） | 停手、如实记；不重试轰炸；由用户决定是否用有授权的快照/浏览器工具 |
| 动态页面只有 JS 骨架 | 抽取 `empty` + access_hints.empty（enable javascript） | 用 Playwright 或平台 `browser-automation` 等页面渲染后保存 HTML → `--import-html`；否则如实 `empty` |
| 快照读取失败 | capture errors.snapshot_read_failed | 检查路径/权限；用 `--force` 重试或提供其他源 |
| 网络超时/连接失败 | urllib error / playwright_failed | 重试一次（换 urllib/浏览器）；仍失败如实记录；多源时继续其他源 |
| 多源 | sources 多个 | 每源独立 capture/page_state；块 id 前缀 `S1-/S2-`；全部可译块都要覆盖 |

## 2. 抽取阶段

| 现象 | 处置 |
|---|---|
| 选错正文根（混入导航/相关推荐） | 查看 `document.json` 块文本与 `counts`；检查 class/id 是否命中清洗规则；把页面另存为带 `<article>` 的快照或用更干净源；将原因写进 issues/limitations（不手工删原文块冒充干净） |
| 参考文献被当正文 | 检查 section/class 是否命中 `references/ref-list/bibliography`；可翻译块不应含 ref 列表；reference 块 translatable=false |
| 图题/表题丢失 | `<figcaption>`/`<caption>` 未识别时可用更结构化快照；检查 `counts.figure_captions/table_captions`；缺失的图题不能编造 |
| 公式/上下标错乱 | 检查 MathML `alttext`/`annotation encoding=tex`；无则 MathML 文本回退（可能丢失结构）；记录限制；不要编造公式 |
| 表格被折叠进段落 | `<table>` 应作为 `kind=table`；检查 HTML 结构；表格保留原文，不翻译 |
| JATS XML 解析失败 | `warnings` 有 `jats_parse_failed`；回退 HTML 解析；检查 XML 是否命名空间/畸形；如实记录 |
| 多栏/懒加载漏段 | access_hints.empty 或段落数异常少 → `partial`/`empty`；用浏览器渲染/滚动截图或 `--import-html`；不补写 |
| 元数据冲突 | `metadata_conflicts` 保留双方；报告列明；不静默覆盖 |

## 3. 翻译阶段

| 现象 | 处置 |
|---|---|
| 漏块 | `T1_missing_translation` → 补 `translation_input.json`，重跑 `write_translations.py` → validate |
| 块 id 写错/重复 | `T1_unknown_block`/`T1_duplicate_translation` → 按模板 id 改、去重 |
| 数字/公式/引用丢失 | `T4_*` → 从 `source_text` 逐字复制受保护 token（数值不改）；校验多重集 |
| 术语不统一 | `T5_term_missing` → 改为 `terminology.json` 的 target；`forbidden` 列禁用译法；补 required target |
| 译文=原文 / 无中文 | `T2_untranslated`/`T2_no_target_language` → 真正翻译；目标语言其他时按 `target_language` 译 |
| source_sha 不匹配 | 块被改动/复制错 → 重跑 `write_translations.py` 重新绑定（不要手改 sha） |
| 译文过长/过短 | `T6_length_ratio` warning → 检查是否漏译/加解释；重译 |
| 给 table/equation/reference 写了译文 | `T7_translated_non_translatable` → 删除该条目；非可译块保留原文 |
| 可选术语未译 | 不报错；但重要概念建议补 target 并置 required 或在报告中说明 |
| 预算不足 | 先完成所有可译块的基本忠实翻译（保覆盖），再润色；绝不用原文占位 |

## 4. 组装/门禁

| 现象 | 处置 |
|---|---|
| `RESULT: FAIL` | 看 `GATE_ERROR`：翻译校验错误、契约文件缺失/空、覆盖不足、result.json 缺 case_id/契约字段 → 对应修复 |
| 契约字段名陌生 | `read_case.py` 已把 `output_contract` 映射为 kind/filename；`compose` 按 kind 写文件并在 `result.json[field]` 填文件名；若映射不合理可查 `input_manifest.json.output_contract` |
| 输出含非白名单扩展名 | 只允许 .md/.json/.jsonl/.py/.txt/.csv/.yaml/.yml/.html/.svg；不要放截图/PDF/图片 |
| 提交包超限 | 文本 ≤50 文件/≤500KB/≤2MB；运行产物（截图、HTML 快照）放 `/app/work`，不放 `/app/output` |

## 5. 不能做的事

- 不绕过付费墙/登录/验证码/访问控制；不使用来源不明的全文。
- 不伪造 HTML/正文/元数据/页码；不编造公式；不把摘要扩写成全文。
- 不把原文占位当译文；不删除校验错误；不修改校验器/组装器绕过门禁。
- 不在输出/报告中写入凭据、cookie、token、API key；不保存个人隐私数据。

## 6. 恢复后的重跑

```bash
python3 scripts/acquire.py --work /app/work [--force | --import-html S1=/path/page.html]
python3 scripts/extract_article.py --work /app/work
# 更新 /app/work/translation_input.json（按新块 id / 新模板）
python3 scripts/write_translations.py --work /app/work
python3 scripts/validate_translation.py --work /app/work
python3 scripts/compose_outputs.py --work /app/work --output /app/output
```

重跑抽取后 `block_id` 可能变化（如块数增减），**必须**按新 `translation_template.jsonl` 重新绑定并校验。
