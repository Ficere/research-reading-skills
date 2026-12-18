---
name: research-mind-map-evidence
description: 把论文、综述、实验方案、项目计划或会议材料整理成可编辑、可逐条回溯的科研思维导图。先给输入材料建带块 ID/章节/页码的源块索引，再构建有层级的节点与有方向的跨关系，每个节点和关系都挂精确原文引文；自动校验覆盖、重复、孤儿、环与无依据连接，并输出 JSON 模型 + SVG/HTML 预览 + Markdown/Mermaid/OPML 可编辑视图 + 证据映射。适用于：论文与综述结构导图、研究问题/方法/证据/结论/局限梳理、实验与研究方案路线图、项目里程碑依赖图、会议纪要与决策图、概念知识体系、research mind map / literature mind map / concept map / evidence-linked diagram。
---

# 科研思维导图：有层级、有方向、有证据、可编辑

把「给定科研材料 + 任务要求」变成一张**能打开、能核对、能继续改**的思维导图：
节点有清晰的根与层级，关系有方向和类型，每个关键节点/关系都挂着**精确原文引文**
和来源定位（source/page/section/block_id），推断与空白被明确标出；并交付机器可读的
模型和多种可编辑视图，而不是一张不可编辑的截图或一段泛泛总结。

## 何时使用

触发示例：
- 「把这篇论文整理成研究问题—方法—结果—局限—结论的思维导图」
- 「从这些实验/项目材料画一张有依赖关系的路线图/里程碑图」
- 「把会议讨论整理成议题—结论—分歧—待办导图」
- 「给概念体系做分层和关系标注，每条关系要能回到原文」
- English: "build an evidence-linked mind map from these papers/reviews/protocols",
  "research map with source quotes and editable export", "concept map with traceable relations".

不触发的场景：只需要一段摘要/清单（用普通总结）；需要凭空生成研究结论或补造数据；
只做文献检索/引用格式整理；需要图片生成模型绘制装饰性海报。

## 不变量（任何一步都不能破）

1. **节点只来自材料**：核心概念、问题、方法、证据、结果、结论、局限、任务、风险、决策
   必须能在源块中找到依据；不把装饰性词语/空泛口号当节点。
2. **证据逐条精确**：每个非 root 节点、每条关系至少一条 `evidence`；`quote` 是源块
   原文的连续子串（仅允许空白/Unicode NFC 规范化），检验失败就不算通过。
3. **区分事实/概括/推断/空白**：`status` 只能是 `fact`（原文直述）、`summary`（概述，
   需要至少一条引文）、`inference`（推断，**必须写 `basis`**）、`gap`（材料未报告，
   **必须写 `note`**）；不得把推断写成事实。
4. **关系有方向有依据**：只使用白名单关系类型（`supports/depends_on/contrasts/causes/
   precedes/part_of/cites/conflicts/derived_from/answers/addresses/extends/limits`），
   每条关系必须有原文证据；材料没有依据的连接不画。
5. **层级清楚不漏不重**：单一 root；每个非 root 有 parent；无环、无孤儿、无重复节点
   标签；同一层级粒度一致，根/问题/方法/证据/结论/局限分工明确；不把重要信息埋进
   摘要字段而不成节点。
6. **输出可继续编辑**：JSON 模型（节点/父子/关系/证据）是单一事实源；同时交付
   Markdown 大纲、Mermaid、OPML、SVG、HTML；不交预置答案。
7. **不新增材料外事实**：不编造数字、样本量、页码、文献或结论；材料没写就标 `gap`
   或写进 `uncertainties`/`open_questions`。

## 运行契约（以 `/input/case.json` 与 `/input/task.md` 为准）

- 输入：`/input/case.json`（`case_id`、`task_instruction`、`source`、`output_contract`、
  可选 `required_topics`/`coverage_checklist`）、`/input/task.md`、材料（论文/综述 PDF、
  Markdown、TXT、DOCX、HTML、JSON/CSV 等）。
- 输出：`/app/output/` 下 `result.json`（必须含 `case_id` + `output_contract` 全部字段）及
  导图模型、视图、证据映射、审计、预览、清单。
- 工作目录：`/app/work`（源块索引、地图草稿、校验、渲染都在这里）。
- Skill 目录：`/skills/weekly-skill`。脚本只依赖 Python 3 标准库；渲染确定性 SVG，
  不需要浏览器/Graphviz/Pillow。PDF 文本优先用运行时 `pdf-text-tool`/OCR 工具。
- 预算：64 次模型请求 / 900 秒 / 每次 16384 tokens。**先落盘再优化**：Step 1 读源、
  Step 2 建最小可用图（root + 5–8 节点 + 关系 + 证据）、Step 4 finalize（可 partial），
  再补覆盖/批注/视图。

## 工作流（按顺序执行）

```bash
SKILL=/skills/weekly-skill; W=/app/work; O=/app/output; IN=/input
mkdir -p "$W" "$O"
```

### Step 0 — 侦察环境

```bash
python3 "$SKILL/scripts/probe_env.py" --work "$W"
```

### Step 1 — 读题、发现材料、建源块索引

```bash
python3 "$SKILL/scripts/read_case.py" --input "$IN" --work "$W"
```

- 读完整 `/input/task.md` 和 `case.json` 的 `task_instruction`、`required_topics`；
  确认导图用途（论文结构/实验方案/项目计划/会议决策/概念体系）与目标读者。
- `$W/source_blocks.json` 列出所有块：`block_id`、`source`、`role`（material/task/case）、
  `page`、`section`、`section_path`、`text`、`text_sha256`。**引文只能引用这些块的
  原文子串**；科学内容优先引 `role=material` 的块。
- 若 `case.json` 用其他字段名给出检查清单，可 `--required-topics "a,b,c"` 覆盖；
  `read_case.py` 也识别 `coverage_topics`/`must_cover`/`coverage_checklist`。
- 材料多/长时先按 `section` 和 `kind=heading` 列出章节清单，再挑关键段落精读；
  不要只凭文件名或标题猜内容。PDF 无文本层时按「异常与降级」处理。

### Step 2 — 设计层级与节点（先骨架后细节）

写 `$W/mindmap.json`，schema 见 `reference/map_model.md`。推荐骨架：

- `root`：材料主题/任务对象（引任务或摘要原文作为证据）；
- 一级分支（按用途选 4–7 个）：研究问题 / 方法（材料、变量、流程）/ 证据与结果 /
  结论与意义 / 局限与未报告项 / 后续任务或风险；
- 二级分支：具体方法、关键数字、对照、机制、图表编号、负责/依赖；
- 跨关系：问题→方法 `addresses`，证据→结论 `supports`/`derived_from`，方法→结果
  `causes`/`depends_on`，结论→局限 `limits`，新旧研究 `contrasts`/`extends`，
  时间顺序 `precedes`，流程组成 `part_of`；
- 每个节点写 `summary`（可选，≤1 句）与 `evidence`（1–3 条精确引文）；
- 推断节点写 `basis`；材料未报告的写 `gap` + `note`（不要写成「显著为阴性」）；
- `coverage` 逐条回应 `case.json.required_topics`：`{topic,status:covered|partial|missing,
  node_ids:[...]}`（`missing` 必须写明原因到 `uncertainties`/`open_questions`）。

**节点命名**：短标签（≤60 字符为佳，>96 触发警告，>160 报错），把数字/条件放摘要或
证据引文里；同类节点粒度一致；避免把整段话当标签。

### Step 3 — 校验与自检（必须 `VALIDATE ok:true`）

```bash
python3 "$SKILL/scripts/validate_map.py" --work "$W"
```

会输出 `issues.json` + `audit_report.md`。常见错误与修法：

| 错误码 | 含义 | 修法 |
|---|---|---|
| `E_EVIDENCE_QUOTE_NOT_FOUND` | 引文不是块原文子串 | 从 `source_blocks.json` 逐字复制（注意 ±、°C、上下标、连字符）；不要改写引文 |
| `E_EVIDENCE_REQUIRED` | 非 root 节点无证据 | 给节点补至少一条 `evidence`，或确实未报告则改 `status=gap` + `note` |
| `E_EVIDENCE_BLOCK_NOT_FOUND` | block_id 不存在 | 用 `source_blocks.json` 的真实 block_id |
| `E_RELATION_EVIDENCE_REQUIRED` | 关系无证据 | 给关系补证据；无依据就不画这条关系 |
| `E_RELATION_TARGET_NOT_FOUND` / `E_RELATION_SOURCE_NOT_FOUND` | 端点不存在 | 改成真实节点 id |
| `E_BAD_RELATION_TYPE` | 关系类型不在白名单 | 用 `supports/depends_on/contrasts/causes/precedes/part_of/cites/conflicts/derived_from/answers/addresses/extends/limits` |
| `E_ORPHAN_NODE` | 节点无 parent 或不可从 root 到达 | 补 `parent`；确认不是漏挂分支 |
| `E_PARENT_CYCLE` / `E_PARENT_SELF` | 父子成环/自指 | 重新组织层级；跨层联系放到 `relations` |
| `E_INFERENCE_WITHOUT_BASIS` | 推断无依据 | 写 `basis` 说明由哪些材料推出，或改成 `fact`/`summary` |
| `E_GAP_WITHOUT_NOTE` | 空白无说明 | 写 `note` 说明「材料未报告什么」 |
| `E_REQUIRED_TOPIC_UNCOVERED` | 必覆盖主题未覆盖 | 补节点并放进 `coverage`，或在 `coverage` 标 `partial` 并写缺口 |
| `E_LABEL_TOO_LONG` / `W_LONG_LABEL` | 标签过长 | 拆成节点或缩短标签，细节放 `summary` |
| `W_DUPLICATE_LABEL` | 标签重复 | 合并重复节点或改成可区分的标签 |
| `W_HIGH_BRANCHING` / `W_DEEP_HIERARCHY` | 分支过多/层级过深 | 归并中间层，同级粒度统一 |
| `W_TASK_ONLY_EVIDENCE` | 只引任务/案例文本 | 科学论断改引 material 块 |
| `W_COVERAGE_UNLISTED` | 节点提到必覆盖主题但 coverage 没列 | 更新 `coverage` |

> 校验是结构与证据门禁，不是领域正确性判定：关系方向与范围仍需你读原文确认。

### Step 4 — 渲染多视图并自检

```bash
python3 "$SKILL/scripts/render_map.py" --work "$W" --out-dir "$W/render"
```

输出 `mindmap.svg`（确定性右向树布局 + 虚线彩色关系箭头 + 图例/证据徽标）、
`mindmap.html`（自包含预览：SVG + 带证据的大纲 + 关系表 + 覆盖表 + 未决问题）、
`mindmap.md`（缩进大纲，每条证据带 block/source/page/section）、`mindmap.mmd`（Mermaid
flowchart，层级实线 + 关系虚线）、`mindmap.opml`（可直接导入 XMind/FreeMind 等）、
`evidence_map.json`、`issues.json`、`audit_report.md`。

自检（能看图就打开 `mindmap.html` / `mindmap.svg`）：
- 节点是否都在、没有重叠/被裁切；长标签是否换行；关系箭头是否落在正确端点；
- 根→分支层级是否符合材料逻辑；同级是否同粒度；有没有把「讨论/方法」混成一层；
- 每个数字/条件节点是否有引文；推断/空白是否有视觉标记（虚线/点线 + badge）；
- 覆盖表是否回应了 `required_topics`；`issues.json` 是否 `ok:true`，警告是否可解释。

发现问题改 `mindmap.json` 重跑 Step 3–4，不要只改 SVG。

### Step 5 — 交付门禁

```bash
python3 "$SKILL/scripts/finalize.py" --work "$W" --input "$IN" --out "$O" --strict
```

- 必须 `status: "ok"`（校验通过、覆盖齐全、节点 ≥3）；否则先修或交付 partial 并在
  `uncertainties.json` 中写明白缺什么。
- 交付文件（全文本）：`mindmap.json`（无私有字段的干净模型）、`mindmap.svg`、
  `mindmap.html`、`mindmap.md`、`mindmap.mmd`、`mindmap.opml`、`evidence_map.json`、
  `issues.json`、`audit_report.md`、`preserved_facts.json`、`uncertainties.json`、
  `change_log.json`、`deliverable_manifest.json`、`result.json`。
- `result.json` 必须保留 `case_id` 与 `output_contract` 的**每个键**（常见：
  `deliverable`、`preserved_facts`、`evidence_map`、`change_log`；未知键自动映射或取
  `$W/contract_extra.json`）。额外字段：`status`、`version`、`summary`、`uncertainties`、
  `files`。
- 可选：把修改过程写入 `mindmap.json.revision_history`（`{at, op, by, detail}`），
  finalize 会并入 `change_log.json`；把人工确认项写入 `$W/uncertainties.json`。

## 输出契约速查

| 字段 | 内容 | 文件 |
|---|---|---|
| `deliverable` | 预览/矢量/可编辑模型/大纲/Mermaid/OPML、节点与关系数 | `mindmap.html`、`mindmap.json` 等 |
| `preserved_facts` | 源文件哈希、块数、引文总数/已验证数、覆盖 | `preserved_facts.json` |
| `evidence_map` | 每个节点与关系的证据（引文、验证、来源/页/节/块） | `evidence_map.json` |
| `change_log` | 版本、修改历史、校验错误/警告统计、人工确认项 | `change_log.json` |

## 异常与降级

| 情况 | 识别 | 处置 |
|---|---|---|
| 材料为空/找不到 | `read_case` 的 `material_files=[]` 或块数 0 | 检查输入目录/路径；仍无则 partial，说明无法从材料建图，不编造 |
| PDF 无文本层（扫描件） | `files[].no_text_layer=true` | 用运行时 OCR 工具（ocr-tool / pdf-render-tool）先转文字再加入；仍无则 partial 并列出可人工接管步骤 |
| 材料超长 | 块数/字符数很大 | 先按 `section` 列清单，优先必覆盖主题相关章节；不把全文塞进节点；摘要标 `summary` 并引原文 |
| 引文匹配失败 | `E_EVIDENCE_QUOTE_NOT_FOUND` | 重新从块原文复制；跨段引用拆成多条证据（不要用省略号拼接） |
| 覆盖主题未定义 | case 无 `required_topics` | 在 `uncertainties` 说明「无检查清单，覆盖为自拟」；仍写入自拟 `coverage` |
| 节点规模爆炸 | >40–60 节点或层级 >5 | 合并同级节点、把细节放 `summary`、拆成主干+可选分支；保留关键证据 |
| 视图渲染异常 | SVG/HTML 打不开 | 检查 `mapcore.py` 是否被改坏；备选用 `mindmap.md`/`mindmap.opml` 交付 |
| 材料自相矛盾 | 两处数字/结论冲突 | 两处都做节点并各挂证据，加一条 `conflicts` 关系；不要擅自选边，写进 `uncertainties` |

所有命令错误打印 `{"ok": false, "error": ...}` 或 `VALIDATE ok:false` 并退出非零；校验失败
不会改写 `source_blocks.json`，源材料只读。

## 环境与资源

- Python 3 标准库；PDF/DOCX/HTML/Markdown/JSON/CSV 提取（外部工具可选，非必需）。
- 渲染不需要浏览器/字体文件/生图模型；SVG/HTML 用系统字体族（含 CJK 回退）。
- 运行时工具：`pdf-text-tool`、`pdf-render-tool`、`ocr-tool`、`office-renderer`、
  `browser-automation`（见 `environment/resources.yaml`）。
- 提交包 ≤50 个 UTF-8 文本文件、单文件 ≤500KB、总计 ≤2MB；本包纯文本。

## 交付前自查

- [ ] `validate_map.py` 输出 `ok: true`；`issues.json.errors=[]`（警告可解释）
- [ ] 每个非 root 节点、每条关系至少一条精确引文，`evidence_map.all_evidence_verified=true`
- [ ] `coverage` 回应了每个 `required_topics`，或明确标 `missing/partial` 且有说明
- [ ] root 唯一；无孤儿、无环、无重复标签；层级 ≤5，分支 ≤9
- [ ] 推断节点有 `basis`，空白节点有 `note`；没有把未报告写成阴性结论
- [ ] SVG/HTML 可打开；Markdown 大纲可读；OPML 是合法 XML；Mermaid 可渲染
- [ ] `result.json` 含 `case_id` 与全部 `output_contract` 键；输出目录无二进制混入
- [ ] 没有编造材料外数字/文献/页码；没有把任务说明当科学材料（`W_TASK_ONLY_EVIDENCE`）

## 常见坑

- 只引任务说明（`T*`/`CASE-*`）而不引材料：科学节点必须落回 `B*` 块。
- 引文用转述或跨句省略号：校验只认单块连续子串；把两个片段拆成两条 evidence。
- 关系方向混淆：证据→结论通常是 `supports`，结论→证据是 `derived_from`；
  方法→问题 `addresses`，局限→结论 `limits`，前后工作 `extends`/`contrasts`。
- 每句话都建节点：节点是概念/证据单元，不是段落切分；用 `summary` 收细节。
- 用 `parent` 表达因果/对比：层级只表达包含/分解；跨层语义放到 `relations`。
- 为了让校验通过而删掉困难的必覆盖主题：应标 `partial`/`missing` 并写清缺口。
- 只交 SVG 或 HTML 截图：必须同时交可编辑 JSON + 大纲 + Mermaid/OPML + 证据映射。
