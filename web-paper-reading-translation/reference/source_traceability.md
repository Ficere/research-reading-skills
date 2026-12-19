# 来源保留与回链（source_traceability）

## 1. 抓取记录（capture_meta.json）

每个源记录：

| 字段 | 含义 |
|---|---|
| `source_id` | `S1`…（多源时 `S2`…；块 id 前缀） |
| `requested_url` | case 中给的 URL（可能为空） |
| `final_url` | 快照为 file:// 或给定 URL；实时为重定向后的 URL |
| `route` | `snapshot-file` / `runtime-tool-snapshot` / `playwright-chromium` / `urllib-http` / `failed` |
| `http_status` | 实时 HTTP 状态；快照为 null |
| `fetched_at` | UTC 时间（ISO） |
| `html_sha256` / `html_bytes` | 保存的 HTML 字节哈希与大小（快照按字节不变） |
| `snapshot` / `snapshot_unchanged` | 快照文件路径；true 表示字节未改 |
| `title` | `<title>`（仅参考） |
| `access_hints` | `paywall/login/blocked/empty` 关键词命中 |
| `errors` | 抓取错误（网络/HTTP/浏览器/快照读取） |
| `browser` | 引擎/无头/UA（Playwright 时） |

**快照优先**：有 path 时不联网；即使同时有 URL，只记录 requested URL。实时抓取仅在没有快照且 `snapshot_only != true` 时进行。`--import-html SID=PATH` 可登记运行时浏览器工具保存的 HTML（字节不变，route=runtime-tool-snapshot），用于动态/登录态页面（在权限允许范围内）。

## 2. 页面状态（document.json）

`sources[].page_state`、顶层 `page_state` + `page_state_reason`（见 extraction_rules §6）。`page_state != complete` 时：
- 只翻译实际拿到的块（如摘要）；
- `issues.json` 有 `page_state_*`、`access_hint_*`、`capture_error`；
- `limitations` 写明缺失范围；
- `result.status = partial`（无正文则 `failed`）；
- **不**补写缺失正文、不把摘要扩成全文。

## 3. 块级锚点

每块：`block_id`（`S1-p001`/`S1-h002`/`S1-fig001`/`S1-tbl001`…）、`source_id`、`order`、`kind`、`section`、`level`（标题）、`translatable`、`text`、`text_sha256`（精确原文 sha256）、`locator`：

```json
{"dom_path":"article[1] > section[3] > p[1]","tag":"p","element_id":"","element_class":"","html_sha256":"…"}
```

- `dom_path`：从正文根向下按同类标签序号；`element_id`/`element_class` 便于在浏览器 DevTools 里 Ctrl-F 定位；`html_sha256` 把块绑定到那一份源 HTML。
- `section`：标题路径（`Article > Methods`；无标题 `(root)`）；图题/表题/列表/脚注/引文沿用所在 section。
- `text_sha256`：`sha256(块文本)`；译文条目带 `source_sha256`，若块文本变了则 `T3_source_sha_mismatch`，防止译文与原文错配。
- `order`：原始文档顺序；`bilingual.md`/`translation.md` 按此顺序输出，保证段落对齐。

## 4. 译文绑定

`translations.jsonl`（每可译块）：`block_id`、`kind`、`section`、`source_text`、`source_sha256`、`translation`、`translation_sha256`、`locator`、`source_id`（compose 输出）。`write_translations.py` 从模板生成前四项绑定，防手工抄错 id/sha。`article_structure.json` 中每块也有 `translation`/`translation_sha256`（`translatable=false` 的为 null）。

## 5. 轨迹（trace.jsonl）

事件顺序：`acquire`（每源 route/url/status/fetched_at/html_sha256/access_hints/errors）→ `extract`（每源 blocks/page_state/metadata/html_sha256）→ `translate_block`（每块 source_sha256/translation_sha256/chars）→ `validate`（errors/warnings/checks）→ `operation`（operations.jsonl 的每一步）→ `compose`（输出清单）。`seq` 严格递增；`ts` UTC。轨迹由真实操作/结果生成，不手工编造。

## 6. 复核路径

1. 打开 `capture_meta.json`：确认来源 URL、route（快照/实时）、抓取时间、HTML sha256；快照文件在 `work/sources/<id>.html`（提交包不含 work，但 sha 可对照输入/重新抓取）。
2. 打开 `article_structure.json`：按 `block_id` 找到块（`section`、`locator.dom_path`、`text_sha256`、译文）；在浏览器打开源页面/HTML 按 `dom_path`/`id`/`class` 或用文本搜索定位原文。
3. 打开 `bilingual.md`：每块原文/译文/锚点相邻，逐段抽查是否对得上；`translations.jsonl` 的 `source_sha256` 可用 `sha256sum` 对块文本复核。
4. 打开 `validation.json`：覆盖/受保护 token/术语/长度的检查结果；`trace.jsonl` 看每段翻译的来源与哈希。

## 7. 边界

- HTML 无页码；不要编造页码。若另有 PDF/打印版，用 `pdf-text-tool`/`pdf-render-tool` 取文本/页码后按同样块协议记录（可作 `kind=...` 的附加源）。
- 快照与实时不同（改版/订正）：保留双方（多源）并记录 route/sha；默认快照为记录源，实时仅当 case 要求或快照缺失时使用。
- 不绕过付费墙/登录/验证码；不把缓存/摘要冒充全文。
