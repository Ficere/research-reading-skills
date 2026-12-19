# 输出契约（output_contract）

## 1. 输入侧

`read_case.py` 读取 `case.json`：

- `case_id` / `caseId` / `case_name` / `case`（缺省用输入目录名）
- `sources` / `pages` / `articles` / `documents` / `inputs` / `urls`（字符串或 `{id,url,path,html,html_path,snapshot,title,notes}`），或单源 `source`/`page`/`article`/`url`/`page_url`/`html_path`/`snapshot`/`path`；没有时扫描 `/input` 下 `.html/.htm/.xhtml/.mhtml/.xml`。
- `target_language` / `target_lang` / `translate_to` / `output_language` / `language`（默认 `zh-CN`）
- `glossary` / `terms` / `terminology` / `termbase` / `lexicon`（dict 或 list）
- `snapshot_only` / `offline` / `offline_only`（true 时禁止实时抓取；无快照则如实失败）
- `output_contract` / `outputs` / `output_files` / `required_outputs` / `deliverables`
- `instructions` / `requirements` / `task`（写入 case_notes 供参考）

`output_contract` 字段→文件映射（`skilllib.contract_target`）：按关键词 → `clean_article`、`translation`、`bilingual`、`terminology`、`article_structure`、`trace`、`report`、`issues`、`capture`、`result`；说明含文件名则用该名（`.md/.json/.txt/.csv/.jsonl`）。`result.json` 同名字段写入根。

## 2. 输出文件

| 文件 | 必写 | 内容 |
|---|---|---|
| `clean_article.md` | 是 | 干净原文：标题/作者/期刊/年份/DOI/URL + 章节正文；图/表题带 block id；参考文献原文 |
| `translation.md` | 是 | 逐段译文（+标题/图题/表题/列表/脚注/引文）；table/equation/reference 保留原文 |
| `bilingual.md` | 是 | 每块原文+译文+锚点 `[block_id | section | dom_path]` |
| `terminology.json` | 是 | 术语表（entries + blocks/occurrences/consistent/missing_in_blocks + stats） |
| `article_structure.json` | 是 | 元数据/冲突/sources/page_state/counts/blocks（含 locator、text_sha256、translation、translation_sha256） |
| `translations.jsonl` | 是 | 每可译块 source_text/source_sha256/translation/translation_sha256/locator/source_id |
| `capture_meta.json` | 是 | 每源抓取记录（route/urls/status/fetched_at/html_sha256/access_hints/snapshot/errors） |
| `trace.jsonl` | 是 | acquire/extract/translate_block/validate/operation/compose 事件（seq/ts） |
| `reading_report.md` | 是 | 报告（元数据、抓取、抽取、术语、翻译校验、逐段对照、问题/限制、复核、trace 统计） |
| `issues.json` | 是 | `{case_id, count, issues:[{id,severity(high/medium/low),type,target,detail,action}]}` |
| `validation.json` | 是 | 校验 errors/warnings/checks/覆盖计数/术语计数 |
| `operations_log.json` | 是 | 操作台账（operations.jsonl 汇总） |
| `run_notes.json` | 是 | 技能版本/输入/来源/校验/限制/trace 数 |
| `result.json` | 是 | `case_id` + 契约字段 + `status/page_state/summary/source/metadata/metadata_conflicts/counts/translation/terminology/issues/limitations/sources/run` |
| 契约映射文件 | 每契约字段 | 按 kind 内容复制；`result[field]=filename` |

## 3. 门禁不变量

- `verify`/`validate`：无 `T0–T7` errors；`translated == translatable`；所有可译块都有非空译文。
- `compose`：契约文件全覆盖且非空；`result.json` 含 `case_id` + 全部契约字段；默认文件齐全；输出仅白名单文本扩展名。
- 阻断级：`T0_no_blocks`、`T1_missing_translation`、`T1_unknown_block`、`T2_untranslated`、`T2_no_target_language`、`T3_source_sha_mismatch`、`T4_*`、`T5_term_missing`、`T5_terminology_missing_target`、`T5_forbidden_variant`。
- 非阻断 warning：`T2_low_target_language`、`T6_length_ratio`、`T7_translated_non_translatable`、`T5_terminology_file`（缺 terminology.json）；仍会使 `status=partial` 并在 issues/limitations 记录。
- 页面状态：`page_state != complete` 不阻止交付（可用的摘要/部分内容照译），但 `status` 必须 `partial`/`failed`，issues/limitations 必须写明。

## 4. 退出码/输出

| 脚本 | 退出码 | 关键打印 |
|---|---|---|
| `probe_env.py` | 0 | `PYTHON/TOOLS/PY_MODULES/BROWSER_ROUTE/HTTP_ROUTE/RESOURCES_YAML` |
| `read_case.py` | 0 | `CASE_ID/TARGET_LANGUAGE/SOURCES/OUTPUT_CONTRACT/GLOSSARY` |
| `acquire.py` | 0（无源/失败 2） | 每源 route/status/bytes/hints/title/errors；`CAPTURED/FAILED_SOURCES` |
| `extract_article.py` | 0（无 blocks 1） | `SOURCES/TITLE/BLOCKS/PAGE_STATE/METADATA_CONFLICTS/WARNINGS` |
| `write_translations.py` | 0（缺块 1） | `TRANSLATED/UNKNOWN_IDS/MISSING_IDS/WROTE` |
| `validate_translation.py` | 0=PASS / 1=FAIL | `ERROR/WARN/CHECK/TRANSLATION` |
| `compose_outputs.py` | 0=PASS / 1=FAIL | `STATUS/PAGE_STATE/CONTRACT/FILES/GATE_ERROR/RESULT` |

## 5. 依赖与资源

仅 Python 3.8+ 标准库；可选 `playwright`（实时动态页）+ Chromium；可选 `requests`（不用也走 urllib）。不调用联网翻译 API。提交包 ≤50 文本文件/单文件 ≤500KB/总计 ≤2MB；运行产物（HTML 快照、截图、PDF）只放 `/app/work`，不进 `/app/output`、不进提交包。
