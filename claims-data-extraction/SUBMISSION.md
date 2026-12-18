# SUBMISSION — 文献结论与数据提取 Skill

## 好任务

**真实问题**：论文里的结论和数值一旦脱离单位、统计量、实验条件和比较对象就无法复核或
跨文献比较；只做摘要总结会把"某条件下的数值"变成"某篇论文的结论"。本题要求按组织方
给定的字段表（`/input/target-fields.json`），把真实论文（正文、表格、图注、补充材料）
抽成每个 `field_id` 都可核对的结构化结果，并让每个值回到原文位置。

**为什么值得做**：抽取里最高频的失败不是"没读到"，而是**把别处的数当成这个字段**、
**把推测写成确定结论**、**缺值写成 0**、**引文改写或编造**、**条件/单位/统计量丢失**。
这些错误靠"再让模型读一遍"很难稳定消除，需要把字段定义、证据定位、四态判定和引文校验
固化为可重复的流程与门禁。本题使用修订后的具体接口
（`concrete-reading-v2`：每个 `field_id` 输出 scalar/units/statistic/experimental
condition/comparator/paragraph_id/quote/status），正好需要一个能把"值—条件—证据"
绑定在一起并由程序校验的方案。

**明确不处理**：不做新的科学推断或统计重算（换算/派生只能作为 `derived` 附注）；不做
摘要/改写；不自行扩字段；没有文本层的扫描件不猜数，判 `extraction_failed` 并说明。

## 好作品

- **入口** `SKILL.md`：frontmatter 含 `name`/`description`；正文给出 7 条不变量、运行契约、
  Step 0–4 可照抄命令、字段规则速查、异常处理与降级路径。
- **单一证据源** `evidence_index.json`：把段落、表格行、单元格、图注、PDF 页统一成带
  稳定 `record_id` 与 `locator` 的记录；`--search` 找候选、`--exact` 验证引文。
- **四态字段结果** `field_results.json`：每个 requested `field_id` 恰好一条；
  `reported` 必须有 value + quote + 定位 + 条件；`not_reported` / `extraction_failed`
  保持 `null` 并写 reason；`source_conflict` 列 `candidates` 而不擅自选值。
- **脚本分工**（仅 Python 3 标准库；PDF 文本可选 pdftotext/pypdf/PyMuPDF）：
  - `probe_env.py` 探测环境；`read_case.py` 归一字段表/契约/材料并建索引；
  - `index_sources.py` 建索引 + 检索 + 引文定位；
  - `validate_fields.py` 硬门禁：覆盖/重复、状态枚举、引文是否真在所引位置（空白归一化、
    表格跨列宽松匹配）、数值字段无数字且未标 derived、单位不符、缺失写成 0、缺必需条件、
    推测语气误标 explicit_conclusion 等；
  - `assemble.py` 生成 `result.json`（`case_id` + `output_contract` 全部键）、
    `field_results.json`、`results.jsonl`、`claims.json`、`uncertainties.json`、
    `evidence_map.json`、`extraction_report.md`，并跑最终门禁；
  - `selfcheck.py` 合成案例全链路 + 负例自检。
- **复用方式**：换论文/换字段表只需改 `/input` 与 `target-fields.json`，脚本无需改动；
  所有规则、schema、判定顺序、自检项都在 `reference/` 下（`field_schema.md`、
  `extraction_protocol.md`、`quality_checklist.md`、`field_sheet_template.json`）。

## 好效果

**实际做过的验证**（全部在本地、合成自备样例，不涉及平台隐藏案例）：

1. `python3 scripts/selfcheck.py --work work` → `RESULT: PASS (38/38 checks)`。
   合成案例（自造论文，7 个字段、7 段正文 + 1 张表）覆盖：reported 数值/结论、
   not_reported（原文只有事件数不给率）、source_conflict（摘要 vs 结果 d=0.42 vs 0.38）、
   extraction_failed（补充材料无文本层）、含推测语气的结论（`speculation`）、表格行/单元格引文。
2. 端到端链路真实执行：`read_case.py` → `evidence_index.json`（段落/表格行/单元格/图注
   各类记录）→ `--search`（"body weight change" 首条命中 S1-P2；表格行可命中）→
   `--exact`（引文解析到 S1-P5；表格行引文解析到 T1）→ `validate_fields.py` PASS →
   `assemble.py` PASS：`result.json` 含 `case_id` 与 `output_contract` 全部键，`status=partial`
   （4/7 reported），`claims` 覆盖 3 条已报告字段并保留 `speculation`，`uncertainties`
   列出 not_reported / source_conflict / extraction_failed 各 1 条。
3. **门禁有效性（负例）**：漏字段、引文放错段落、数值无数字依据（猜数）、编造引文、
   非法状态、单位不符、把缺失写成 0、缺必需条件、过短引文警告——9 类负例全部被拦或警告；
   校验重复运行结果一致（确定性）。
4. **失败门禁**：把一条状态改成非法值后 `assemble.py` 仍写出部分文件但返回
   `RESULT: FAIL`（退出码 1），不会把坏结果当成功。

**尚未验证 / 限制**：

- 未在平台隐藏案例上运行；本地只有公开的合成 `example-input.json`（`EXAMPLE-NOT-A-TEST-CASE`），
  真实论文与隐藏期望读数只在评测时提供。
- 未在目标 Docker 镜像实跑；PDF 文本层依赖 `pdftotext`/`pypdf`/`PyMuPDF` 之一，均无时
  按 SKILL 用运行时 pdf-text-tool 转文本到 `/app/work/sources/` 再建索引（该分支未在本地实跑）。
- 抽取语义的最终正确性仍由执行 Agent 的判断决定；脚本保证的是"结构完整、引文真实、
  缺失/冲突不被填值、单位/条件不静默丢失"，不能替代人工对学科语义的复核。
- 无视觉/OCR 时无法核对纯图片文字；极长无标点文本块的分段可能不如结构化输入精细。
