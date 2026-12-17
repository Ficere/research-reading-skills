# SUBMISSION — 研究方法与统计审查 Skill（methods-statistics-review）

## 好任务

**面向的场景**：稿件进入发表流程前的方法学与统计审查。真实痛点是：审稿式意见常常
只有一句"统计方法不当/建议补充样本量说明"，指不出是第几节、哪张表、哪一句；把
"作者没有报告"和"作者做错了"混为一谈；把可接受做法判成硬伤，把真正影响主结论的
缺陷写成建议；复核人无法按记录重跑。题目要求围绕研究设计、变量定义、统计方法、
样本量与检验效能、结果报告五个检查面，对固定稿件给出**逐条可定位、有依据、严重度
相称、可执行修改**的审查单，并区分事实错误、证据不足、规范问题与建议，对无法确认
的标待复核。

**为什么值得做**：这是高频、可复用、可核验的任务：每篇稿件都要过同一套方法学
清单（随机化/盲法/对照/终点/检验与数据匹配/多重比较/效能/效应量+CI/报告一致性），
而 AI 自由发挥时最容易"泛泛而谈"或"无中生有"。把五面清单、类型-证据映射、严重度
校准与"未报告 vs 做错"判定固化成 Skill + 门禁脚本，能让每次审查都落回原文、可被
第三方复核，并让"没发现问题的面"与"待复核项"如实呈现而不是硬凑。

**明确不处理**：文献检索与综述、全文翻译、语言润色、代写审稿结论或投稿/录用决策；
不重做原始数据分析（无个体数据）；不判断学术不端。

## 好作品

- **入口 `SKILL.md`**：标准 frontmatter；正文 8 条不变量、输入契约（含仅 PDF 分支）、
  输出契约、Step 0–7 工作流（侦察→通读建三张账本→逐面检查→写 findings→汇总排序→
  草稿→门禁→复核）、异常处理表、适用边界。
- **方法学框架**（`reference/review_framework.md`）：五检查面逐项"看什么/怎么判/
  常见误判"，覆盖随机化与分配隐藏、盲法、终点预设定、变量口径、检验与数据结构
  匹配、多重比较、效能与脱落、效应量+CI/精确 p/统计量/df、表-文一致性、报告规范；
  附加 `fact_check`/`citation_support`/`argument_chain`/`academic_norm`。
- **类型与严重度校准**（`reference/severity_and_types.md`）：9 种类型（fact_error、
  statistical_error、methodology_error、argument_gap、evidence_gap、reporting_gap、
  norm_issue、suggestion、to_verify）+"未报告 vs 做错"判定流程+可接受做法清单+
  严重度定义与例子，避免"一律重大缺陷"。
- **脚本分工**（仅 Python 3.12 标准库）：
  - `caseio.py`：容错发现段落、标识与 **`output_contract` 必填字段**（顶层
    `required_fields`/`fields`/`properties`/自由文本反引号等；跳过 `findings_fields`
    这类逐项字段表）；
  - `inspect_case.py`：打印契约字段清单与原始契约、task、段落索引；
  - `search_evidence.py`：约 80 个方法学/统计中英词 + 正则检索；
  - `stats_scan.py`：句子级扫描 17 类标签（p/CI/n/%/均值±SD/检验统计量/效应量/
    显著性/设计/多重比较/效能/缺失/回归/相关/重复测量/假设/规范），`--numbers`
    输出数值账本；
  - `augment_case.py`：PDF/文本抽取结果切块合并进 case 视图（仅 PDF 兜底）；
  - `build_result.py` + `validate_result.py`：**门禁**——契约字段必须齐全；每个
    finding 的 facet/type/severity/status 合法；confirmed error 类必须有段落 id +
    逐字引文（子串校验）；evidence_gap/reporting_gap 必须有 `absent_evidence` 或
    quote + `needed_evidence`；to_verify 必须有 `needed_evidence`；`quote` 必须在
    所指段落逐字存在；summary/coverage 完整性；严重度校准 WARN。
- **可复用**：不含隐藏案例内容；换稿件只需按 Step 0–5 重做；契约字段名变化按
  `reference/output_contract.md`"契约适配"处理（保留规范字段并满足契约顶层字段）。

## 好效果

**诚实说明**：本题的三个固定案例、白板对照与评分由平台生成，本包**未提交、未在
隐藏案例上运行**，因此没有平台分数。以下是本地用**自拟合成样例**验证到的效果：

1. **端到端自检**：`scripts/selfcheck.py` 用虚构的肺炎理疗试验 9 段（`examples/
   sample_case.json`，带 `output_contract` 要求 `revision_list`）跑
   `inspect → search → stats_scan → build → validate`，输出 9 条 findings
   （major 7 / minor 2），contract 字段 `revision_list` 保留；末行
   `SELFCHECK PASS`。
2. **样例展示审查能力**：摘要 p=0.06 却写 "significantly"（statistical_error，
   major）；按入院顺序交替却称 randomized（methodology_error）；主要终点由未盲
   主治医师判定（methodology_error）；按可入组人数定样本量、无效能计算
   （evidence_gap，带 `absent_evidence` 与 `needed_evidence`）；正文 21/28(75.0%)
   vs 表 21/30(70.0%)（fact_error）；摘要 p=0.06 vs 正文/表 p=0.006（fact_error）；
   结论外推"所有肺炎患者/标准治疗"（argument_gap）；缺检验统计量/df（suggestion，
   minor）；缺受试者流程（to_verify + needed_evidence）。覆盖五检查面 + 事实核验 +
   论证链，"未发现"的变量定义/引用/规范面写入 `not_checked`/notes，不硬凑。
3. **门禁抓错**：5 个负例全部被拒——伪造引文（"central computer-generated
   sequence"）、confirmed fact_error 无 quote、缺契约字段 `revision_list`、
   非法 severity、to_verify 缺 `needed_evidence`；报错逐条指出 finding 与字段。
4. **统计扫描实证**：`stats_scan --tag p` 命中 P1/P7/P8；`--tag power` 无命中
   （与 F4 的"未报告效能计算"互证）；`search_evidence --query "样本量 效能"` 命中 P6。

**相对于无 Skill 基线的预期改善**（待平台对照验证，不写成已有事实）：五面清单+
交叉核对清单减少漏检（表-文数值矛盾、效能缺口、未盲终点）；类型/严重度校准减少
"未报告=做错"和"一律重大缺陷"；逐字引文门禁减少无法核验的泛泛意见；可接受做法
清单减少误报。是否改善、幅度多少以平台白板对照为准。

**已知限制**：不重做统计分析；不检索文献；引文校验不判断语义支持；复杂表格需人工
读原表；隐藏案例 `output_contract` 若使用非常规字段名，依赖契约适配规则。
