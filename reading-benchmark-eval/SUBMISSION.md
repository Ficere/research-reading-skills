# SUBMISSION — 文献阅读题集与评测 Skill

## 好任务

**真实问题**：文献阅读 Agent 的"分数"只有能追溯到题目、题集版本、原始输出、运行配置和
判分依据时才有用。不少评测停在"一份题单 + 一个总分"：题面/来源/参考答案/评分规则不齐
（判不动）、重复运行或换环境分数飘（跑不一致）、分数顺不回原始输出（查不回）、失败无法
归因到题型并变成下一版专项题（改不动）。本题（修订版）给出 4 条来源条件化的 benchmark
草案 workorder 与段落/表格来源文本，需要把草案定稿成版本化题集、可运行评测与失败分析。

**为什么值得做**：评测基础设施的价值在于可复核的闭环——题卡冻结 + 内容 checksum（判断历史
分数可比性）、可核验引用与编造引用识别、0/1/2 规则评分 + 人工争议、按题型/难度/agent 的
结果面板、失败样例库 → 专项题 → 只重算受影响的题。这道题要求把"判得动、跑得一致、查得回、
改得动"固化成可复用流程，而不是交一份题单加几张截图。同时要**把技术/合成 checker 日志与
真实分数严格分开**，不改动公开评分口径与来源字节。

**明确不处理**：不替平台生成正式隐藏测试或白板；不把 checker 日志当分数或独立语义验证；
不修改提供的来源文本与公开评分规则；不靠外部知识补来源；不臆造运行记录或分数。

## 好作品

- **入口** `SKILL.md`：frontmatter 含 `name`/`description`；8 条不变量、运行契约、Step 0–6
  可照抄命令、评分规则速查、异常处理与限制。
- **题卡化 + 版本化**（`build_cards.py`，schema 见 `reference/card_schema.md`）：
  workorder 4 条 → 每 `item_id` 一张卡（task、题型、难度、来源、参考答案、`required_elements`、
  0/1/2 `rubric`、逐字 `evidence`、`expected_citation`、`license`、checksum）；
  证据 quote 必须在提供的段落/表格记录里 grounded（空白归一化、表格行宽松匹配），否则 FAIL；
  `question_bank_v1.json` 记录 cards checksum 与 source hashes；同内容跨版本 checksum 不变。
- **统一运行与评分**（`score.py`）：
  - 固定条件 `run_config.json`（题集版本/checksum、工具权限、prompt 版本、预算、输出格式）；
  - 候选输出归一（`work/candidates/<run_id>/<item_id>.json`，保留 `raw_output_path`）；
  - 规则评分 0/1/2：phrase / number+unit / pattern / citation 要素匹配；全中=2，部分=1，
    无=0；`expected_citation` 缺失 2→1；**编造/无依据引用**再降 1 并标 `needs_human`；
  - 人工复核 `manual_review.json` 精确到 `run_id:question_id`：覆盖 `score`、保留
    `auto_score`、标 `disputed`；1 分/争议/编造引用/缺输出进 `needs_human`；
  - 产物：`scores.jsonl`（basis、matched/partial/missing、citation_ok、card_checksum、
    raw_output_path、run_config_ref、scoring_rules）、`summary.json`（overall/per-run/
    per-question-type/per-difficulty/strengths/weaknesses/run comparison）、`result_panel.md`、
    `failures.json`（每条失败带原始输出、原因、缺失要素、专项题建议）、`checker_logs.json`
    （技术日志单独保存，永不入分数）、`result.json`（`case_id` + 契约全部键）。
- **版本对比 / 重算计划**：`--version v2 --prev cards_v1.json --scores scores.jsonl` →
  `version_diff.json`（added/changed/removed/unchanged）、`recompute_plan.json`
  （`needs_rescore`、`comparable`、`comparable_score_ids`、`stale_score_ids`）——只重算受
  影响的题，历史可比分数明确标出。
- **可重算门禁** `validate_eval.py`：输出齐全；题卡覆盖/字段/rubric/证据 grounded/checksum；
  每个 (run, question) 恰好一条分数且 0/1/2、有 basis、指向存在的原始输出、card_checksum 一致；
  summary 与 `scores.jsonl` 重算一致；失败库恰好覆盖 score<2 或 disputed；人工覆盖一致；
  版本 diff / recompute plan 一致；`result.json` 契约键；重算候选答案能复现 `auto_score`；
  checker 日志没被当成 run/score。
- **合成自检** `selfcheck.py`：4 题 workorder + 3 个合成候选 run（强/混合/弱）+ 人工复核 +
  checker 日志 + v2 版本变更 + 7 类负例，`RESULT: PASS (71/71 checks)`。

## 好效果

**实际做过的验证**（本地、合成自备样例，不涉及平台隐藏案例）：

1. `python3 scripts/selfcheck.py --work work` → `RESULT: PASS (71/71 checks)`。
2. **端到端真实执行**：`read_workorder.py` 识别 4 个条目、来源 `S1`（4 段正文 + 表格行）、
   3 个候选 run（`agent_response_{good,mixed,weak}`）、1 条 technical checker log（单独保存，
   未成为 run）；`build_cards.py v1` 生成 4 张卡（每题 ≥1 要素、rubric 0/1/2、证据 grounded、
   checksum 与 manifest 一致）；`score.py` 产出 12 条分数行；`validate_eval.py` PASS。
3. **评分与复核证据**：强 run 4 题全 2 分（mean 2.0，引用 grounded）；弱 run 4 题全 0
   （mean 0.0；Q1 猜 50、Q2 无数值、Q4 编造 0%；Q3 编造引用被 `fabricated_citations=1` 标出）；
   混合 run：Q1 数值对但缺必需单位 → auto 1；Q2 缺比较组数值 → auto 1，经
   `manual_review`（`agent_response_mixed:Q2`）改判 2 并标 `disputed`；Q3 2 分；Q4 引用缺失
   → 降 1 分、`citation_missing`、`needs_human`；混合 run mean 1.5、needs_human 3；整体
   `overall`：12 条分数、分布 0/1/2 = 4/2/6、mean 1.1667、failures 7 条（恰好覆盖 score<2
   或 disputed）。人工复核只作用于对应 run（强 run Q2 未被误改）。
4. **失败样例库**：7 条（weak 4 + mixed Q1/Q2 争议/Q4），每条带 `question_id`、`run_id`、
   `raw_output_path`、`reason`（如 "missing elements: E1, E2"、"expected citation missing or
   ungrounded"、"fabricated/ungrounded citation"）、缺失要素与 `suggested_targeted_question`。
5. **版本迭代**：只改 Q2（参考答案 + 增加 "12 weeks" 要素）建 `v2` →
   `version_diff.changed=["Q2"]`、`unchanged=["Q1","Q3","Q4"]`、`needs_rescore=["Q2"]`；
   `recompute_plan` 把 9 条旧分数（Q1/Q3/Q4 × 3 run）标为可比、3 条 Q2 分数标为需重算，
   未改动的卡 checksum 不变。
6. **幂等**：同一题卡与 run 连续评分两次，`scores.jsonl`/`summary.json`/`failures.json`
   字节一致（sha256 相同）。
7. **门禁有效**（负例）：篡改分数、删一条分数行、失败库题号与分数不符、篡改 summary、
   编辑题卡（checksum 破坏）、把 checker 日志当 run、`result.json` 缺契约键、缺
   `question_bank.md` —— 8 类全部被 `validate_eval.py` 拦住；未 grounded 的证据 quote、
   缺卡/空参考答案在 `build_cards.py` 被拦住。

**尚未验证 / 限制**：

- 未在平台隐藏案例上运行；真实 workorder/sources 的 schema 与 candidate 输出由评测时提供，
  本地只用合成 4 题 + 3 个候选 run 验证。`read_workorder.py` 对未知结构给出手动写
  `workorder_model.json` 的降级路径（未在真实隐藏输入上实跑）。
- 规则评分是确定性匹配，不替代语义评审：1 分与争议行总标 `needs_human`，由人工在
  `manual_review.json` 定案；同义改写未列入 `aliases` 时 phrase 可能漏判（设计要素时补别名
  或用 `pattern`）。
- 引用检查只针对提供的段落/表格文本记录；答案引用图片/附录像素内容而无文本记录会被判
  无依据（这是"来源是段落/表格文本，不是 PDF 像素金标准"的边界）。
- 未在目标 Docker 镜像实跑（只依赖 Python 3 标准库，本地通过）。
