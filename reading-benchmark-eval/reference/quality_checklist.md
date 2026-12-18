# Quality checklist（评分维度 → 可勾选项）

题面维度：实际效果 40 / 使用增益 25 / 创新增益 15 / 可靠体验 10 / 生态贡献 10；GitHub +5。

## 实际效果（40）

- [ ] 真正建成**可判分、可复跑**的题集与评测流程：版本化题卡（`cards_v1.json` +
      `question_bank_v1.json`/`.md`）+ 统一运行配置（`run_config.json`）+ 逐题评分
      （`scores.jsonl`）+ 结果面板（`summary.json`/`result_panel.md`）+ 失败样例库
      （`failures.json`）——不是一份题单加几张截图。
- [ ] 4 个 workorder 条目**全部**有题卡：题面、来源、参考答案、`required_elements`、
      `rubric` 0/1/2、`evidence`（quote 能在提供的段落/表格里解析）、题型、难度、授权。
- [ ] 自动分与人工结论一致：`scores.jsonl` 的 `score`/`auto_score`/`manual_score`/`basis`/
      `disputed` 与 `summary.json` 的统计由 `validate_eval.py` 重算一致；人工覆盖按
      `run_id:question_id` 精确作用。
- [ ] 六个方面齐全：任务定义（题面/要素/规则）、数据与答案管理（来源哈希、证据 grounded、
      题集版本）、评分维度（0/1/2 + 依据 + 待复核）、原始输出留存（`raw_output_path`）、
      误差分析（失败库 + 题型/难度面板 + 缺要素统计）、版本迭代（`version_diff.json`、
      `recompute_plan.json`）。
- [ ] **查得回**：每个分数行都能顺 `question_id` → `card_checksum` → `raw_output_path` →
      `run_config_ref` → 评分依据（`basis`、`scoring_rules`）追到原始输出、运行配置和评分记录。
- [ ] 引用检查：可核验引用（`citations[]` 或 `S1#p1-1`）在来源里真实存在；编造/无依据引用被
      `fabricated_citations>0` 标出并降分 + `needs_human`。
- [ ] technical / synthetic checker logs **不作为分数**：保存在 `checker_logs.json` /
      `result.json.technical_checker_logs`，不进入 `scores.jsonl`、面板或排名。
- [ ] 来源与公开评分规则不被篡改：`source_hashes` 记录原始来源哈希；不修改提供的文本/
      公开评分口径；`license` 写清授权范围。
- [ ] `result.json` 含 `case_id` 与 `output_contract` 全部键；`status` 诚实
      （无候选输出/缺题卡的项如实标 `partial`/`input_error`）。

## 使用增益（25）

- [ ] 用户能按 `SKILL.md` 的 Step 0–6 从 workorder 跑到面板：读输入 → 写 `answers.json` → 建卡 →
      （归一候选）→ 评分/人工复核 → 看面板/失败库 → 版本迭代。
- [ ] **跑得一致**：同一题卡 checksum + 同一 run 下重复运行分数确定性一致（selfcheck 验证
      产物字节一致）；`run_config.json` 固定工具权限、预算、输出格式。
- [ ] 建题/汇总/核对成本下降：要素判定、引用核实、汇总统计、失败库与重算计划全部脚本化；
      人工只需处理 `needs_human` 的行。
- [ ] 对照可验证：同一题集快照下多 run 面板（mean/分布/pass rate/Δmean vs baseline）；
      换题/换 agent 只改 candidates/answers，不重写流程。
- [ ] 失败 → 专项题：`failures.json` 每条带缺失要素与 `suggested_targeted_question`，可进入
      下一版题集；`version_diff` 只要求重算受影响的题。

## 创新增益（15）

- [ ] 题卡冻结 + 内容 checksum：同内容跨版本 checksum 不变，回答"哪些历史分数仍可比"。
- [ ] 规则评分 0/1/2 + 证据 grounded 校验 + 编造引用识别 + 人工争议标记，而不是只给一个总分。
- [ ] 版本迭代闭环：`changed/added/removed/unchanged` → `needs_rescore` / `comparable` →
      `comparable_score_ids` / `stale_score_ids`（只重算受影响的题）。
- [ ] 题集/来源/运行/评分/失败全链路可追溯（question → card checksum → raw output → run config
      → scoring rule），并显式隔离技术 checker 日志，不把预检查当独立验证。
- [ ] 结果面板分题型、难度、agent、题集版本给出优势/短板/分布，而非只有总分。

## 可靠体验（10）

- [ ] `SKILL.md` 写清何时用/不用、输入输出契约、Step 命令可照抄、评分规则、异常与降级。
- [ ] 异常处理：缺参考答案、输出为空/超长、格式不合规、来源缺 quote、候选缺题、编造引用、
      坏 JSON、无候选输出、checker 日志混入 → 都有明确处置（见 `reference/eval_protocol.md` §7）。
- [ ] 同一题集在不同目录/重复运行持续产出可用结果；`validate_eval.py` 自动发现不一致。
- [ ] 部分交付可用：即使只有部分 run / 部分题，也能写出题集、分数、面板并在 `result.json`
      诚实标 `partial`。

## 生态贡献（10）

- [ ] 文档齐全：`SKILL.md`、`reference/card_schema.md`、`eval_protocol.md`、
      `quality_checklist.md`、`answers_template.json`。
- [ ] 可复用：只依赖 Python 3 标准库；换 workorder/sources/候选只需重写 `answers.json` 与
      `work/candidates/`；题卡规范、评分表、运行器、结果模板可直接复用。
- [ ] 可分享：`SUBMISSION.md` 三节 + 公开 GitHub 链接；沉淀建题经验、失败样例类型与评测规范。
- [ ] 对应真实高频需求：题集版本化、统一运行条件、逐题 0/1/2 + 依据、失败样例库、版本对比。
