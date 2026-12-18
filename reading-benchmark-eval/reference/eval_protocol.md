# Evaluation protocol（题集定稿 → 运行 → 评分 → 归因 → 版本迭代）

本文件展开 `SKILL.md` 的工作流。四个关注点：**判得动**（题面/来源/参考答案/评分规则齐备且
来源可核对）、**跑得一致**（固定条件 + 可复算分数 + 波动记录）、**查得回**（分数 → 题卡
checksum → 原始输出 → 运行配置 → 评分依据）、**改得动**（失败归因 → 专项题 → 只重算受影响的题）。

## 0. 先读输入，区分四类东西

1. **workorder / benchmark draft**：4 个草案条目（题面、来源 id、草稿答案/评分、难度、题型、
   可选候选输出、可选 technical checker log）。
2. **sources**：提供的段落/表格文本（不是 PDF 像素金标准；不要把图片里"看起来"的内容当来源）。
   每个 source 有 `source_id`、记录（`paragraph_id` / `table_id`+`row`）与哈希。
3. **候选输出 / runs**（若有）：文件在 `/input/runs|outputs|responses|candidates/...` 或条目字段
   `candidate_output`。只作为被评测对象；`read_workorder.py` 会归一为
   `work/candidates/<run_id>/<item_id>.json`，保留原始引用。
4. **technical / synthetic checker log**：预检查日志，**不是** DSH 分数，也不是独立语义验证；
   只记录为 provenance（`checker_logs.json`、`result.json.technical_checker_logs`），不得写进
   `scores.jsonl`。workorder 的原始来源字节与公开评分规则保持不变（不修改 sources，不改
   公开评分口径）。

## 1. 定稿题卡（判得动）

对每个 workorder 条目：

1. 读该题依据的 sources 全文（段落 + 表格），确认题目**仅凭来源可回答**。若草案题的来源
   不足/含糊：收窄题面或换到有来源支撑的问法，并在 `notes` 写明；不要靠外部知识补答案。
2. 写 `reference_answer`（与来源字面一致；数值保留单位/条件/比较对象；推测性措辞保留
   "may/suggest"）。
3. 写 `required_elements`（可自动判分的要素；通常 1–4 个）：
   - 数值题：`kind=number`，给 `value` 与 `unit`（必要时 `tolerance`/`tolerance_rel`）；
     比较题拆成两个数值要素；区间用两个数值要素或 `pattern`；
   - 结论题：`kind=phrase`，取关键措辞（如 "may improve weight management"、
     "not powered for clinical outcomes"），给同义 `aliases`，避免把推测改写成确定结论；
   - 边界题（未报告）：`kind=phrase`（"not reported" + aliases，如 "does not report a rate"）
     加"来源实际说了什么"的要素（"no serious adverse events"）；
   - 需要特定格式时用 `kind=pattern`（谨慎，确保不会误杀合理表述）。
4. 写 `rubric` 的 `0/1/2` 三档：0=无正确要素/与来源矛盾/空答；1=部分正确（说明缺什么）；
   2=全部要素正确（含单位/条件）且满足引用要求。评分档位与 `required_elements` 对齐。
5. 写 `evidence`：至少一条，`source_id` + `paragraph_id`/`record_id`（来自 `source_index.json`
   的 `record_id`）+ **逐字 quote**。`build_cards.py` 会在来源记录里核对 quote（空白归一化、
   表格行宽松匹配）；不通过就重抄原文或改引正确位置。
6. `question_type` 与 `difficulty` 用于面板分组（题型例如 `numeric_extraction` /
   `comparison` / `conclusion_classification` / `evidence_boundary` / `uncertainty`）；
   `license` 写清数据授权/使用范围（默认 organizer-provided; evaluation-only）。

冻结：`build_cards.py --version v1` 产出 `cards_v1.json`（每题 checksum）+ `question_bank_v1.json`
（manifest：cards checksum、source hashes、item ids）+ `question_bank.md`。校验必须 `RESULT: PASS`。

## 2. 统一运行条件（跑得一致）

`run_config.json` 固定：题集版本 + cards checksum、工具权限（只读输入 + 任务提供的工具、无网络）、
prompt 版本（题卡 task 文本）、预算（64 请求 / 900 s / 16384 tokens）、输出格式
（`work/candidates/<run_id>/<item_id>.json`：`question_id`, `answer`, `citations[]`,
`status`）。每个候选 run 有 `run_id`、`agent`、`model`、`source`、`outputs`。

- 输入已给候选输出 → `read_workorder.py` 自动归一；保留 `raw_output_path`。
- 没有候选输出 → 用诚实基线：把你在 Step 1 的参考答案按 `answer + citations` 写入
  `work/candidates/skill-selfrun/<item_id>.json`（`agent` 标 `skill-selfrun`，
  `status=answered`），并在报告里写明"这是参考派生基线，不是独立 Agent 运行"；不得伪装成
  平台/他人分数。
- 有多 run 时面板可比：同一题集 checksum 下比较 `mean`、分布、`needs_human`。

## 3. 评分与人工复核（判得动 + 查得回）

`score.py`：
- 逐题按 `reference/card_schema.md` 的规则算 `auto_score`（要素匹配、单位、引用、编造引用
  降分）；每条 `scores.jsonl` 行保留：`question_id`、`card_version`、`card_checksum`、
  `run_id`、`agent`、`model`、`score`、`auto_score`、`manual_score`、`disputed`、`basis`、
  `matched/partial/missing_elements`、`citation_ok`、`fabricated_citations`、`flags`、
  `needs_human`、`raw_output_path`、`run_config_ref`、`scoring_rules`。
- `needs_human=true` 的行（1 分、争议、编造引用、缺失输出）不自动定案：在
  `work/manual_review.json` 里按 `run_id:question_id` 写人工 0/1/2 与依据；重跑 `score.py`
  后 `score=manual_score`、`disputed=manual!=auto`，面板与失败库同步更新。
- 分数只来自规则 + 人工复核；technical checker logs 不进入分数。

## 4. 结果面板与失败归因（查得回 + 改得动）

- `summary.json`：overall（0/1/2 分布、mean/2、pass rate、needs_human、disputed、
  citation_ok、missing outputs）、per-run、per-question-type、per-difficulty、strengths /
  weaknesses、top missing elements、run comparison（排名与相对 baseline 的 Δmean）。
- `result_panel.md`：人读版面板（run 对比、题型表、逐题得分与依据、失败库）。
- `failures.json`：**每个 score<2 或 disputed 的行**一条：question_id/type、run/agent、
  原始输出路径与摘录、`reason`、缺失/部分要素、引用问题、`suggested_targeted_question`
  （基于缺失要素的专项练习题草案）；可检索（按 question_id/type/run）。
- 失败归因要落到**具体题型/要素**（如"数值题缺比较组数值"、"未报告题编造 0%"），用于下一版
  题集补专项题，而不是只写"模型表现不好"。

## 5. 版本迭代与可比性（改得动）

1. 根据失败库修题/补题：把新答案写入 `work/answers_v2.json`（全部 4 题都要在，改动只在目标题）。
2. `build_cards.py --version v2 --answers work/answers_v2.json --prev output/cards_v1.json
   --scores output/scores.jsonl` → `version_diff.json`（added/changed/removed/unchanged）与
   `recompute_plan.json`（`needs_rescore` / `comparable` / `comparable_score_ids` /
   `stale_score_ids`）。
3. 只重算 `needs_rescore` 里的题；`comparable` 的历史分数仍可比（同内容 checksum）。
   在 `question_bank.md` / 报告里记录本次改动及覆盖范围。
4. 重跑 `score.py`（用新 cards）后重新校验；旧版本分数归档保留（不要覆盖历史证据）。

## 6. 校验与交付（门禁）

```bash
python3 /skills/weekly-skill/scripts/build_cards.py --work /app/work --output /app/output --version v1
python3 /skills/weekly-skill/scripts/score.py --work /app/work --output /app/output
python3 /skills/weekly-skill/scripts/validate_eval.py --work /app/work --output /app/output
```

`validate_eval.py` 检查：输出齐全；题卡覆盖/字段/rubric/证据 grounded/checksum；每个
(run, question) 恰好一条分数且 0/1/2、有 basis、指向存在的原始输出、card_checksum 一致；
summary 与 `scores.jsonl` 重算一致；失败库恰好覆盖 score<2 或 disputed；人工覆盖一致；
版本 diff/recompute plan 一致；`result.json` 含 `case_id` 与 `output_contract` 全部键；
重算候选答案能复现 `auto_score`；checker log 未被当作 run/score。只有 `RESULT: PASS` 才交付。

## 7. 异常处理速查

| 情况 | 处理 |
|---|---|
| workorder 结构不熟（条目不在已知键下） | 读 `/input` 全部 json，手动写 `work/workorder_model.json`（`items` + `sources` + `candidates` + `output_contract`） |
| sources 是 PDF 像素/无法读的格式 | 用运行时 pdf-text-tool / OCR 转成文本存 `work/sources/`，或让 `read_workorder.py` 索引文本；仍不行就在卡片里标 `extraction_failed` 类题面，不臆造 |
| 草案题无来源支撑 | 收窄题面到可回答范围或在 `notes` 说明；参考答案必须能在 sources 找到 quote |
| 某题 `reference_answer` 未知 | 用来源原文作答；证据 quote 必须 grounded；不能留空（build_cards 会 FAIL） |
| 候选输出缺失某题 | 该题记 `status=missing_output`、score 0、失败库 `no candidate output`；不编造输出 |
| 候选引用是编造的 | `fabricated_citations>0`：降分 + `needs_human`，失败库记 `fabricated/ungrounded citation` |
| 有 technical checker log | 只放 `checker_logs.json` / `result.json.technical_checker_logs`；永不进分数 |
| 多 run 人工复核 | `manual_review.json` 用 `run_id:question_id` 键（单 run 可用裸 `question_id`），否则按歧义处理 |
| 预算/时间不足 | 先定稿 v1 四题 + `build_cards` + 至少一个 run 的 `score.py` + `validate_eval` 产出部分交付；再补版本迭代/人工复核 |
