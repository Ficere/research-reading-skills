---
name: reading-benchmark-eval
description: 把文献阅读 benchmark 草案（4 条 workorder）定稿成版本化、来源可核对的题卡与可运行评测：每题题面/来源/参考答案/评分要素/0-1-2 rubric/逐字证据，统一运行配置与候选输出归一，规则评分（要素、单位、引用、编造引用降分）+ 人工复核（disputed），输出逐题分数、按题型/难度/agent 结果面板、失败样例库与版本对比/重算计划；每个分数可顺题卡 checksum → 原始输出 → 运行配置 → 评分依据追回。适用于「文献阅读题集/评测工具」「benchmark 题卡与评分表」「逐题 0/1/2 评分与失败分析」「版本对比与只重算受影响题目」「build and run a reading benchmark with provenance」等请求。
---

# 文献阅读 Benchmark 与评测：判得动、跑得一致、查得回、改得动

把一份 **benchmark 草案 workorder（4 个条目）+ 段落/表格来源文本** 变成：版本化题卡 →
固定条件的候选输出归一 → 逐题 0/1/2 评分（自动 + 人工复核）→ 结果面板与失败样例库 →
版本对比与"只重算受影响的题"。核心是**来源可核对（evidence grounded）+ 分数可追溯
（question → card checksum → raw output → run config → scoring basis）+ 技术 checker 日志
绝不冒充分数**。

## 何时使用

- 「把这份阅读题草案定稿成题集并做评分表」「给几份候选答案按 0/1/2 打分并保留依据」
  「建失败样例库、按题型看强弱项」「改了几道题，哪些历史分数还可比、哪些要重算」
  「搭一个文献阅读 Agent 的可复跑 benchmark」。
- 输入：`/input/case.json`（`case_id`、`output_contract`）、`/input/task.md`、workorder/草案
  （JSON：条目、题型、难度、草稿答案/评分、可选候选输出与 technical checker log）、来源
  （段落/表格文本 JSON/TXT/CSV），以及可能的候选输出（`/input/runs|outputs|responses/...`）。
- 不适用：只做题不做评测（用抽取/问答类 Skill）；做新的科学推断或改写来源；把 checker 日志
  当分数；自己编造"平台分数/白板"。

## 不变量（任何一步都不能破）

1. **来源是唯一事实依据**：参考答案、评分要素与证据 quote 只能来自提供的段落/表格文本
   （不是 PDF 像素金标准），不靠外部知识补答案；用 `work/source_index.json` 的
   `record_id`/`paragraph_id` 定位。
2. **证据逐字**：`evidence[].quote` 必须是来源记录里的逐字子串（空白归一化/表格行宽松匹配），
   由 `build_cards.py` 校验；不通过就改引文或改引正确位置，绝不改来源。
3. **题卡冻结 + 版本化**：每个 workorder `item_id` 恰好一张卡；task、参考答案、要素、rubric、
   证据、来源任一变化即新版本；同内容 checksum 不变，用于判断历史分数是否可比。
4. **不改公开评分口径与来源字节**：提供的 sources 与公开评分规则原样保留（记录 `source_hashes`），
   不修改它们；修订只发生在你自己的题卡/答案里（新版本）。
5. **technical/synthetic checker log 不是分数**：只保存在 `checker_logs.json` 与
   `result.json.technical_checker_logs`，不得进入 `scores.jsonl`/`summary.json`/`failures.json`
   或当作独立语义验证。
6. **评分有据、可复核**：每条分数 0/1/2 都有 `basis`、匹配/缺失要素、引用检查、card checksum、
   raw output 路径与 run 配置引用；`needs_human`（1 分、争议、编造引用、缺输出）不自动定案。
7. **人工复核精确到 (run, question)**：`manual_review.json` 用 `run_id:question_id`（单 run 可
   裸 `question_id`）；覆盖后保留 `auto_score`、标 `disputed`。
8. **诚实**：缺候选输出记 `missing_output` 0 分并进失败库；缺参考答案/来源/校验失败要报错修；
   不编造分数、运行记录或平台对比；部分结果明确标 `partial`。

## 运行契约（以 `/input/case.json` 为准）

- 输入：`/input/case.json`、`/input/task.md`、workorder（条目）、sources（段落/表格文本）、
  可选候选输出/checker 日志。
- 输出（`/app/output/`）：
  - `cards_<version>.json`（版本化题卡 + checksum）、`question_bank_<version>.json`（manifest：
    cards checksum、source hashes）、`question_bank.md`（人读题集）。
  - `scores.jsonl`（逐 run × 逐题：score/auto_score/manual_score/basis/要素/引用/flags/
    card_checksum/raw_output_path/run_config_ref/scoring_rules）、`summary.json`（overall、
    per-run、per-question-type、per-difficulty、strengths/weaknesses、run comparison）、
    `result_panel.md`、`failures.json`（失败样例库 + 专项题建议）、`run_config.json`、
    `checker_logs.json`（若有）。
  - `result.json`：**必须含 `case_id` 与 `output_contract` 全部键**；`status` 用
    `completed|partial|input_error`；还含 `result`（summary/outputs/counts）、`scores`、
    `failures`、`question_bank`、`run_config`、`technical_checker_logs`、`validation`。
  - 版本对比（做 v2 时）：`version_diff.json`、`recompute_plan.json`。
- 工作目录：`/app/work`（`workorder_model.json`、`source_index.json`、`answers.json`、
  `candidates/<run_id>/<item_id>.json`、`manual_review.json` 等）。Skill 目录：
  `/skills/weekly-skill`。脚本只依赖 Python 3 标准库。
- 预算：64 次模型请求 / 900 秒 / 每次响应 16384 tokens；读输入、写答案、跑脚本，不要手抄长表。

## 工作流（按顺序执行，不要跳步）

```bash
SKILL=/skills/weekly-skill; W=/app/work; O=/app/output; mkdir -p "$W" "$O"
```

### Step 0 — 侦察环境（10 秒）

```bash
python3 "$SKILL/scripts/probe_env.py" --work "$W"
```

### Step 1 — 读输入：workorder、来源、候选、checker 日志

```bash
python3 "$SKILL/scripts/read_workorder.py" --input /input --work "$W"
```

产出 `workorder_model.json`（items、sources、candidates、checker_logs、contract）、
`source_index.json`（可引用记录：`record_id`/`source_id`/`kind`/`text`/`locator`）、
`runs.json`、`candidates/<run_id>/<item_id>.json`。

- **完整读 `/input/task.md`、`/input/case.json`、workorder 与 sources**。确认四个条目、
  每条题的来源 id、草案答案/评分（只是草案，不是金标准）、来源文本的实际内容。
- 确认 checker 日志已被放进 `checker_logs`（不是候选 run）；确认来源哈希已记录。
- 若 workorder/sources 不在已知结构里：手动写 `$W/workorder_model.json`（最小字段：
  `case_id`, `output_contract`, `items:[{item_id, task, source_ids, ...}]`,
  `sources:[{source_id, records:[{record_id, kind, text, locator}]}], candidates:{}`）再继续；
  `read_workorder.py` 也可重跑。

### Step 2 — 定稿题卡输入 `work/answers.json`（判得动）

按 `reference/eval_protocol.md` §1 与 `reference/card_schema.md`：
逐条写 `item_id` / `task` / `question_type` / `difficulty` / `source_ids` /
`reference_answer` / `required_elements`（`phrase`/`number`+`unit`/`pattern`）/ `rubric` 0-1-2 /
`evidence`（source_id + paragraph_id/record_id + 逐字 quote）/ `expected_citation` / `license`。
模板见 `reference/answers_template.json`。要点：

- **只依据提供的 sources 回答**；用 `source_index.json` 的 `record_id` 定位；quote 逐字抄。
- 数值要素给 `value` + `unit`（需要时 `tolerance`）；比较题拆两个数值要素；结论/边界题用
  `phrase` + `aliases`（保留 "may/might" 语气、区分 "not reported" 与 "no serious adverse events"）。
- `rubric` 三档写清"部分正确/完全正确"与要素对应；未报告的题，0 分要写"编造数值/未说明未报告"。
- 草案里的 `draft_answer`/`draft_rubric` 可参考，但必须核对 sources 与本题要素后定稿。

```bash
python3 "$SKILL/scripts/build_cards.py" --work "$W" --output "$O" --version v1
```

必须 `RESULT: PASS`。常见错误：`workorder item X has no card`（补卡）、`quote not found in
source`（重抄原文/改引正确位置）、`empty reference_answer`、`no required_elements`、
`rubric level 0/1/2 missing`（补 rubric）、`source_id ... not in provided sources`（改来源 id）。

### Step 3 — 候选输出与统一运行条件（跑得一致）

- `read_workorder.py` 已把 `candidates` 归一到 `work/candidates/<run_id>/<item_id>.json`
  （`question_id`, `answer`, `citations[]`, `status`）；`run_config.json` 固定题集版本/checksum、
  工具权限、预算、输出格式。
- **没有候选输出时**：用诚实基线——把每张卡参考答案按 `{"question_id","answer","citations"}`
  写到 `work/candidates/skill-selfrun/<item_id>.json`（`agent=skill-selfrun`），在报告里写明
  "reference-derived self-run，不是独立 Agent 运行"；不得伪造成平台/他人分数。
- 需要人工复核时写 `work/manual_review.json`：
  `{"scores": {"<run_id>:<question_id>": {"score": 0|1|2, "basis": "...", "reviewer": "..."}}}`。

### Step 4 — 评分 + 面板 + 失败库（查得回）

```bash
python3 "$SKILL/scripts/score.py" --work "$W" --output "$O"
```

写 `scores.jsonl`、`summary.json`、`failures.json`、`run_config.json`、`result_panel.md`、
`result.json` 并跑门禁：

```bash
python3 "$SKILL/scripts/validate_eval.py" --work "$W" --output "$O"
```

必须 `RESULT: PASS`。常见错误：某 `(run, question)` 分数行缺失/重复、`score` 非法、
`card_checksum` 不匹配（题卡被改后没重建）、`summary` 与重算不一致、失败库没覆盖全部
score<2/disputed、`raw_output_path` 不存在、`disputed` 与 manual/auto 不一致、checker log
被当成 run、`result.json` 缺契约键。按错误修数据后重跑 Step 4。

### Step 5 — 归因与版本迭代（改得动）

- 看 `result_panel.md` 与 `failures.json`：哪些题型/要素最常缺（如"未报告题编造 0%"、"结论题
  把 may 写成确定结论"），用 `suggested_targeted_question` 形成下一版修题/补题。
- 把修订后的完整答案写 `work/answers_v2.json`（所有条目都在），再：

```bash
python3 "$SKILL/scripts/build_cards.py" --work "$W" --output "$O" --version v2 \
  --answers "$W/answers_v2.json" --prev "$O/cards_v1.json" --scores "$O/scores.jsonl"
```

产出 `version_diff.json`（changed/added/removed/unchanged）与 `recompute_plan.json`
（`needs_rescore`、`comparable`、`comparable_score_ids`、`stale_score_ids`）——只有
`needs_rescore` 的题需重算，`comparable` 的历史分数仍可比；在报告里写清本次改动范围。
用新题集重跑 `score.py`（可加 `--cards "$O/cards_v2.json"`）并再次 `validate_eval.py`。

### Step 6 — 收尾

- `ls -l "$O"` 对照 `output_contract` 逐键确认；`result.json` 必须含 `case_id` 与全部契约键。
- 可选：`python3 "$SKILL/scripts/selfcheck.py" --work "$W"` 用合成 4 题 workorder + 3 个候选
  run 跑通全链路（含编造引用、人工争议、版本 diff、负例）。
- 不提交/上传；只交 `/app/output`。

## 评分规则速查

- 要素全部 matched → 2；有 matched 或 partial（数值对但缺单位）→ 1；否则 0；空答 0。
- `expected_citation=true` 且满 2 分但无可核验引用 → 降为 1（`citation_missing`）。
- 编造引用（quote/位置在来源里找不到）→ `fabricated_citations>0`，再降 1（≥0），
  `citation_fabricated` + `needs_human`。
- 0 分/2 分且无争议自动定案；1 分、争议、编造引用、缺输出 → `needs_human=true`（人工复核）。
- 人工 `manual_score` 覆盖 `score`，保留 `auto_score`，`disputed = manual != auto`。
- 技术 checker 日志永不进入分数/面板/失败库。

## 异常处理速查

| 情况 | 处理 |
|---|---|
| 草案题无来源支撑/答案不知 | 收窄题面到来源可回答；参考答案必须能在 sources 找到 quote；不要靠外部知识 |
| 来源是 PDF 像素或不可读 | 用运行时 pdf-text-tool/OCR 转文本再索引；仍不行如实标注，不臆造 |
| 候选输出缺某题 | 该题 `missing_output` 0 分 + 失败库 "no candidate output"；不编造输出 |
| 输出为空/格式不合规 | 视为 0 分并进失败库（`empty_answer`/缺失要素）；不抛异常中断其他题 |
| 引用编造/位置不存在 | `fabricated_citations>0` 降分 + `needs_human`，失败库记明 |
| checker log 混入输入 | 只进 `checker_logs.json` 与 `result.json.technical_checker_logs`；校验器会拦"checker 当 run" |
| 多 run 人工复核 | `manual_review.json` 用 `run_id:question_id`；单 run 才允许裸 `question_id` |
| 只有部分 run/题 | 先产出完整的题卡/分数/面板/失败库，`result.json` 诚实标 `partial`；再补全重跑 |
| 时间/预算不够 | 先 `build_cards v1` + 至少一个 run 的 `score.py` + `validate_eval` 出部分交付；版本迭代随后补 |

## 文件分工

| 文件 | 作用 |
|---|---|
| `scripts/probe_env.py` | 探测 Python/工具/输入文件 |
| `scripts/read_workorder.py` | 读 workorder/sources/candidates/checker logs，建 `workorder_model.json` + `source_index.json` |
| `scripts/build_cards.py` | 从 answers.json 生成并校验版本化题卡/manifest；版本 diff 与重算计划 |
| `scripts/score.py` | 规则评分 0/1/2 + 引用/编造检查 + 人工复核；面板、失败库、`result.json` |
| `scripts/validate_eval.py` | 门禁：输出齐全、题卡 grounded/checksum、分数覆盖/重算、面板一致、失败库、版本 plan、契约键 |
| `scripts/selfcheck.py` | 合成 4 题 + 3 个 run 全链路自检（71 项断言，含 7 类负例） |
| `reference/card_schema.md` | 题卡字段、评分规则、版本可比性 |
| `reference/eval_protocol.md` | 定稿→运行→评分→归因→迭代全流程与异常处理 |
| `reference/quality_checklist.md` | 评分维度 → 逐条自检项 |
| `reference/answers_template.json` | answers.json 模板（合成示例） |

## 限制

- 规则评分基于 `required_elements` 的字符串/数值/正则匹配，不能替代语义判断：部分正确
  （1 分）与争议行总是标 `needs_human`，人工在 `manual_review.json` 里定案。
- `phrase` 匹配要求答案出现要素文本或 alias；同义改写若未列入 aliases 可能被判缺失——
  设计要素时同时给常见同义写法（`aliases`），或对开放表述用 `pattern` 并接受人工复核。
- 数值匹配按给定 `value`/容差/单位；单位换算不在评分器里自动做（答案是原文单位，要素应写
  来源单位）。
- 引用检查基于提供的来源文本记录；若答案引用图片/附录像素里的内容而无文本记录，会被视为
  无依据（这正是"来源是段落/表格文本"的边界）。
- 版本对比只对"内容 checksum 相同"的题判定可比；改题面/参考答案/要素/rubric/证据任一都会
  要求重算，即使分值可能未变。
