# 输入与输出契约（科研思维导图）

## 输入（运行时）

- `/input/case.json`：`case_id`、`task_instruction`、`source`（title/doi/url）、
  `output_contract`（键可能变化）、可选 `required_topics` / `coverage_topics` /
  `must_cover` / `coverage_checklist` / `required_coverage`（字符串或 `{topic, keywords}`）。
- `/input/task.md`：完整题面；用途、目标读者、材料范围、交付格式与异常要求都在里面。
- 材料：论文/综述 PDF、Markdown、TXT、DOCX、HTML、TeX、JSON/CSV（实验方案、项目计划、
  会议记录、概念笔记等）。固定案例由平台提供。

## 发现的输入

`read_case.py` 写：
- `case_facts.json`：case_id、output_contract 键、required_topics、材料清单、约束；
- `source_blocks.json`：有序块列表与文件清单：
  - `role=case`（`CASE-*`）：case.json 的 task_instruction/source/title；
  - `role=task`（`T*`）：task.md 的块；
  - `role=material`（`B*`）：实际科学材料，带 `source`、`page`（PDF 物理页 1-based）、
    `section`/`section_path`、`text_sha256`、字符/词数；
  - 规则：`quote` 必须是**某一个块**的原文连续子串（Unicode NFC + 空白规范化后比较）。

## 输出（`/app/output`）

| 文件 | 说明 |
|---|---|
| `result.json` | `case_id` + `output_contract` 每个键；`status`、`version`、`summary`、`uncertainties`、`files` |
| `mindmap.json` | 干净的可编辑模型（无 `_` 私有字段）：节点/父子/关系/证据/覆盖/未决 |
| `mindmap.html` | 自包含预览：SVG + 带证据大纲 + 关系表 + 覆盖表 + 未决问题 |
| `mindmap.svg` | 确定性矢量图：右向树布局、虚线彩色关系箭头、状态线型、E# 证据徽标、图例 |
| `mindmap.md` | 缩进大纲：层级 + `[kind · status]` + 每条证据的 block/source/page/section |
| `mindmap.mmd` | Mermaid `flowchart LR`：层级实线 + 关系虚线标签 |
| `mindmap.opml` | OPML 2.0（XMind/FreeMind 可导入）：层级嵌套 + 跨关系清单 |
| `evidence_map.json` | 每个节点/关系的证据：quote、verified、kind、locator（source/page/section/order）、source_sha256 |
| `issues.json` | 校验结果：`ok`、`errors`、`warnings`、`stats`（覆盖、深度、证据计数） |
| `audit_report.md` | 人类可读审计：错误、警告、覆盖表、未引用章节、阅读提示 |
| `preserved_facts.json` | 源文件哈希、块数、引文总数/已验证数、含数字的引文摘录、覆盖 |
| `uncertainties.json` | 材料缺口/冲突/无检查清单/校验错误/人工确认项 |
| `change_log.json` | 版本、`revision_history`、校验统计、交付后修改入口 |
| `deliverable_manifest.json` | 每个输出文件字节数与 sha256 |

## `result.json` 字段映射

`finalize.py` 按契约键映射：
- `case_id` → 原样保留；
- `deliverable` / `*map*` / `*mindmap*` / `*outline*` / `*result*` / `*node*` / `*relation*`
  → 交付物对象（预览/矢量/可编辑模型/大纲/Mermaid/OPML/节点与关系数）；
- `preserved_facts` / `*fact*` → 源保真摘要；
- `evidence_map` / `*evidence*` / `*source*` / `*quote*` / `*citation*` → 证据映射摘要；
- `change_log` / `*change*` / `*version*` / `*history*` → 修改历史与校验统计；
- `status` → `ok`/`partial`；`uncertainties`/`*limit*`/`*gap*`/`*manual*` → 不确定性；
- 其他未知键：先取 `$W/contract_extra.json` 同名值，再按关键词映射，否则指向
  `deliverable_manifest.json`。**不得删键或改名**。

## 状态语义

- `ok`：`validate_map` 无错误（引文全部验证、结构/关系/覆盖通过）、覆盖清单无缺失、
  节点数 ≥3；
- `partial`：存在校验错误/未覆盖主题/节点过少。`uncertainties.json` 和
  `result.json.summary.errors` 必须写明错误码、缺口和可人工接管的位置。
