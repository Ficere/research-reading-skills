# SUBMISSION — 思维导图｜证据挂接的科研思维导图

## 好任务

**面向的场景**：读论文/综述、整理实验方案、推进项目计划或开完组会后，需要把散落在
PDF/ Markdown/会议记录里的信息变成一张**有层级、有方向、有依据、能继续改**的思维导图。
基础 Agent 常见的失败是：把段落堆成节点、关系凭印象连、引文改写成转述、推断写成事实、
输出只有一段大纲、想改一处要重画整张图。

**为什么值得做**：科研导图的价值在于「抓得准、理得清、连得对、证据可追溯」——
每个节点/关系要能回到材料的具体段落，推断和空白要明示，换材料或下一轮讨论能直接编辑。
本 Skill 把「源块索引 → 模型校验 → 多视图渲染 → 交付门禁」固化下来，让导图可核对、
可复用、可持续更新。

**明确不处理**：不代写论文结论、不补造数据/文献、不做装饰性海报生图、不替代领域判断
（校验只验证结构与证据，不保证科学解释正确）。

## 好作品

- **入口** `SKILL.md`：frontmatter 中英文触发词；7 条不变量、运行契约、Step 0–5 可复制
  命令、错误码修法表、异常降级、输出契约、交付前自查与常见坑。
- **脚本分工**（纯 Python 3 标准库）：
  - `probe_env.py`：环境/工具/模块探测；
  - `read_case.py`：发现 case/task/材料，建 `source_blocks.json`（块 ID、source、page、
    section、text_sha256）与 `case_facts.json`（含 `required_topics` 识别）；
  - `mapcore.py`：抽取（MD/TXT/PDF/DOCX/HTML/JSON）+ 校验 + 渲染 + 证据映射 + 审计；
  - `validate_map.py`：结构/引文/关系/覆盖校验——单 root、父子无环/无孤儿/无重复标签、
    节点与关系引文必须是某块连续原文子串、推断需 `basis`、空白需 `note`、每条关系需证据、
    13 类关系白名单、必覆盖主题门禁、仅任务/案例证据警告、分支/深度/推断比例质量提示；
  - `render_map.py`：确定性右向树布局 SVG（虚线彩色跨关系箭头 + 状态线型 + E# 证据徽标 +
    图例）、自包含 HTML（SVG + 带证据大纲 + 关系表 + 覆盖表）、Markdown 缩进大纲、
    Mermaid flowchart、OPML 2.0、`evidence_map.json`、`issues.json`、`audit_report.md`；
  - `finalize.py`：交付门禁（校验通过、覆盖齐全、节点≥3 才 `ok`）→ 输出干净 `mindmap.json`
    与全部视图/映射/审计/保真记录/`uncertainties.json`/`change_log.json`/清单/
    `result.json`（`case_id` + 每个 `output_contract` 键）；`--strict` 在 partial 时 exit 2；
  - `selfcheck.py`：合成案例端到端 69 项断言 + 15 个负例/警告测试 + 确定性/文本性检查。
- **单一事实源**：`mindmap.json`（节点/父子/关系/证据/覆盖）→ 所有视图由它渲染；
  `render_map.py` 改后一键重渲染全部格式；OPML 可导入 XMind/FreeMind。
- **可复用**：无案例硬编码；`reference/map_model.md` 给出 schema、kind/relation 白名单与
  方向约定；`reference/evidence_and_extraction.md` 给出从材料到节点/关系的抽取与证据规则；
  合成输入与示例输出随包；公开 GitHub 目录可直接浏览。

## 好效果

**实际做过的验证**（全部本地、合成自备案例，不涉及平台隐藏案例）：

1. `PYTHONDONTWRITEBYTECODE=1 python3 outputs/scripts/selfcheck.py --work work` →
   **`RESULT: PASS (69/69 checks)`**。合成材料：虚构的「城市湖泊采样深度与细菌群落」
   教学研究（六湖、夏 2024、0.5 m vs 2.0 m、Shannon 6.1±0.4 vs 4.9±0.5、PERMANOVA
   R²=0.18 p=0.002、单季节/无绝对定量/未重复 DNA 提取等局限），明确标注非真实论文。
2. 导图：10 节点 / 6 关系 / 19 条精确引文 · 深度 2 · 5 个必覆盖主题全部 covered ·
   1 个 inference（带 basis）· 1 个 gap（带 note）；校验 `ok:true`、0 warnings。
3. 渲染自检：SVG 1122×688，含全部 10 个 `data-node-id`、6 条 `data-relation`、关系箭头
   marker、推断/空白状态属性；HTML 内嵌 SVG 且大纲含节点/证据/方法细节；Markdown 大纲
   嵌套缩进且每条证据带 locator；Mermaid 有层级实线与虚线关系；OPML 通过 XML 解析并含
   关系清单；`evidence_map.json` 19/19 已验证。
4. 负例（15 类）全部命中预期：坏引文、孤儿节点、父子环、无证据节点、未知关系端点、
   关系无证据、非法关系类型、推断无 basis、空白无 note、必覆盖主题缺失、重复标签警告、
   非法 kind、仅任务证据警告等；坏图 `finalize --strict` 退出 2 且 `result.json` 为
   `partial` 并记录 `E_EVIDENCE_QUOTE_NOT_FOUND`。
5. 确定性：重复 `finalize` 所有输出文件字节一致；14 个交付文件全为文本（JSON/MD/SVG/
   HTML/MMD/OPML），无二进制；`examples/example_output/` 即 selfcheck 真实产物。

**尚未验证 / 限制**：

- 隐藏的 3 个固定案例及材料不可见（仅公开 `example-input.json` 与通用契约）；本地只在
  合成案例与自造材料验证。未在平台隐藏案例上运行，**无平台分数**。
- 本地无 PDF 文本工具/PyMuPDF：PDF 抽取分支只做了代码路径与「扫描件 → partial」降级
  说明，未用真实 PDF/DOCX 跑过；材料抽取质量（PDF 段落/标题启发式）在真实论文上可能
  需要 Agent 对照原文调整块/引文。
- 校验是结构+证据门禁：引文精确、关系类型/端点正确，不判断「这条关系在科学上是否成立」
  或覆盖是否足够好，仍需 Agent 读原文确认。
- 布局为通用右向树 + 跨关系曲线；节点很多时跨关系标签可能局部重叠，可在
  `mindmap.json` 调层级/关系标签或用 `mindmap.md`/OPML 继续编辑。
- 未做基础 Agent 对照打分：由平台在固定案例 × 3 次重复上产生。
