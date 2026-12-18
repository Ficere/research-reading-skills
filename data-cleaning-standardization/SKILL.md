---
name: data-cleaning-standardization
description: 把一批论文抽取记录清洗成可统计的数据表：按编号规则（R01–R20）做字段映射/同义归一、单位换算（Decimal 维度算术，含复合单位/前缀/区间/误差/温度）、缺失与异常、重复检测与冲突保留，输出 cleaned.csv/json、changes.jsonl（row_id+rule_id+before/after）、pending_confirmation.json、anomalies.json 与 result.json；每个改动都能沿输入行与规则编号回到原文定位。适用于「文献抽取数据清洗标准化」「不同单位/列名/格式统一」「单位换算并保留原值与公式」「去重与冲突排查」「clean and standardize extracted paper data with provenance」等请求。
---

# 文献数据清洗与标准化：改到可统计，也留得下证据

把一批体量不一的论文抽取记录变成**统一字段、统一单位、类型一致、可统计**的表，同时交出
行级变更记录与待确认清单：能确定的自动算并写公式；不能确定的（未知/不兼容单位、未映射名称、
值冲突、条件不全）**不猜**，列入待确认。核心是编号规则库 + 配置驱动的确定性清洗 + 可重算
校验。

## 何时使用

- 「这批抽取结果列名/单位/数字格式不一致，帮我统一成一张表」「把 mg/dL、µg/mL、g/L 之类
  换算到统一单位并保留原值和公式」「识别重复抽取/同义词/冲突」「生成变更记录与待确认清单」。
- 输入：`/input/case.json`（`case_id`、`output_contract`）、`/input/task.md`、抽取记录
  （JSON/JSONL/CSV/TSV，长表或宽表），以及单位/数字规则、字段表、行身份等说明文件。
- 不适用：从 PDF 重新抽取（用抽取类 Skill）；做统计检验/建模；在证据不足时替作者裁决
  科学冲突（本 Skill 只保留候选、列待确认）。

## 不变量（任何一步都不能破）

1. **原始值永不改**：`raw_value` / `raw_unit` 原样保留；只在新字段里给换算/归一后的值。
2. **不丢行、不改行身份**：每条输入记录在 `cleaned.*` 里至少一条记录；`row_id`、`source_id`、
   原文定位写进每条记录与每条变更。
3. **不同条件/来源绝不合并**：`condition_columns`（组别/时间点/剂量/物种…）进入 identity 与
   conflict key；不同条件下的数值即使相等也不并、不互相冲突。
4. **换算不裁决科学冲突**：同量不同值（跨来源或同来源）→ 保留全部候选并列待确认，绝不选一个、
   也不靠换算"消掉"冲突。
5. **缺失≠0**：缺失标记 → `null` + `missing_value`；不填补、不写 0。
6. **不确定不硬算**：未知单位、维度不兼容（如 mg/dL→mmol/L 需摩尔质量）、缺单位、未映射名称 →
   不换算/不映射，保留原样，`standardized=false`，进 `pending_confirmation`。
7. **每个改动可追溯**：变更记录必须带 `row_id`、`rule_id`（R01–R20）、`action`、`before`、
   `after`（有换算则带 `formula`，有定位则带 `source_ref`）。
8. **确定性**：同输入 + 同配置重复运行输出字节一致（R20）。

## 运行契约

- 输入：`/input/case.json`、`/input/task.md`、记录文件与规则/字段说明文件（都在 `/input`）。
- 输出（`/app/output/`）：
  - `cleaned.csv`、`cleaned.json`：逐测量一行的可统计数据表（含 raw/换算后值、单位、条件、
    flags、duplicate_of、rules_applied、source_ref）。
  - `changes.jsonl`：行级变更记录。
  - `pending_confirmation.json`：待确认项（未知/不兼容/缺单位、未映射类别/字段、值冲突）。
  - `anomalies.json`（缺失、越界、单位问题、解析失败）、`dedupe_suggestions.json`（重复合并建议）。
  - `rules_applied.json`（规则目录 + 命中计数）、`cleaning_report.md`。
  - `result.json`：**必须含 `case_id` 与 `output_contract` 的全部键**；`status` 用
    `completed|partial|input_error`（有未决待确认项 → `partial`）；还含 `result`（summary +
    outputs + records）、`changes`、`pending_confirmation`、`anomalies`、`dedupe_suggestions`。
- 工作目录：`/app/work`。Skill 目录：`/skills/weekly-skill`。脚本只依赖 Python 3 标准库。
- 预算：64 次模型请求 / 900 秒 / 每次响应 16384 tokens；大表直接脚本处理，不要逐行让模型抄。

## 工作流（按顺序执行，不要跳步）

```bash
SKILL=/skills/weekly-skill; W=/app/work; O=/app/output; mkdir -p "$W" "$O"
```

### Step 0 — 侦察环境（10 秒）

```bash
python3 "$SKILL/scripts/probe_env.py" --work "$W"
```

### Step 1 — 读输入、发现记录与规则

```bash
python3 "$SKILL/scripts/read_inputs.py" --input /input --work "$W"
```

产出 `input_model.json`：`records`（含 `row_id`/`source_id`）、`columns`、`record_files`、
`rule_files`（单位/数字/字段规则文件的摘要与哈希）、`suggested`（长/宽表与列角色）。

- **完整读 `/input/task.md`、`/input/case.json`、`suggested` 列出的规则/字段文件**。
  特别看：字段表/允许值、单位与数字区域规则、行身份与来源列、目标单位、条件列、
  是否提到"不同条件/来源不可错并""字面换算不能替代冲突裁决"。
- 若 `record_files` 为空：看 `/input` 下文件形状（可能是宽表或嵌套 JSON），按需手写
  `$W/input_model.json`（最小字段：`case_id`、`output_contract`、`columns`、`records`）。

### Step 2 — 写清洗配置 `cleaning_config.json`

按 `reference/cleaning_config_schema.md` 写 `$W/cleaning_config.json`（模板见
`reference/cleaning_config_template.json`）：

- `format`：`long`（metric+value+unit 每行一条）或 `wide`（每列一个指标）。
- `canonical_names` / `fields[]`：每个 canonical 字段的目标字段名、类型
  （`number`/`category`）、`target_unit`、`allowed_values`、`synonyms`、`bounds`。
- `condition_columns`：组别/时间点/剂量/物种/温度/细胞系等条件列（**必填**，用于隔离）。
- `locator_columns`：定位/引文/页码/表格行列等溯源列（**必填**，用于 `source_ref`）。
- `conflict_key`：判定同量冲突的键，默认 `["field","condition"]`；可加 `material`/`species`
  等原始列名；**不要**加 `source_id`（跨来源冲突要能被发现）。
- `target_units` 可在 `fields` 里写，也可单列 `{canonical: unit}`。
- 字段名/单位/允许值来自输入；输入没有的不要编。没有把握的字段就**不设 target_unit**
  （只做解析/归一/去重/冲突），不要把未知单位硬换成目标单位。

### Step 3 — 清洗（确定性）

```bash
python3 "$SKILL/scripts/clean_table.py" --input /input --work "$W" --output "$O"
```

脚本按 R01–R20 执行：保留身份/定位 → 缺失归一 → 数值解析（千分位/科学计数/±/区间/界）→
单位抽取/拼写归一/换算（Decimal，质量/体积/物质量/计数/长度/时间/能量/压强/温度仿射）→
有效数字舍入（保留 `value_exact`）→ 名称/类别映射 → 精确重复/身份重复/冲突 → 越界标记 →
写全部输出 + `result.json`，并调用校验门禁。`RESULT: PASS` 才算通过。

### Step 4 — 复核与修正

- 看 `RESULT: FAIL` 的 errors（丢行、改原值、换算不一致、未知 rule、坏引用、跨条件合并、
  缺契约键）→ 修配置或 `input_model.json` 后重跑 Step 3。
- 看 `pending_confirmation.json`：**必须真的保留待确认**，不能为了提高"已完成"比例而擅自
  换算/合并/选值。可在 `cleaning_report.md` 里逐项说明处置建议。
- 需要调整规则阈值/映射时只改 `cleaning_config.json`；不要改原始记录。

```bash
python3 "$SKILL/scripts/validate_outputs.py" --work "$W" --output "$O"
```

### Step 5 — 收尾

- `ls -l "$O"` 对照 `output_contract` 逐键确认（`result.json` 必须含 `case_id` 与全部契约键）。
- 可选：`python3 "$SKILL/scripts/selfcheck.py" --work "$W"` 用合成脏数据跑通全链路
  （含单位换算、区间/±、未知/不兼容单位、重复、冲突、跨条件不合并、负例）。
- 不提交/上传；只交 `/app/output`。

## 规则速查（完整版见 `reference/rules_catalog.md`）

| 规则 | 一句话 |
|---|---|
| R01/R19 | 保留 row_id/source_id/source_ref；每个改动带 row_id + rule_id + before/after |
| R02 | 缺失标记 → null + `missing_value`；不填补、不写 0 |
| R03 | 解析千分位、科学计数、± 误差、区间、`<`/`≤`/`>`/`≥`/`~` 界 |
| R04/R05 | 值内单位抽取；同系数只归一拼写（KG→kg、µg→ug） |
| R06/R16/R18 | Decimal 维度换算；区间/±/界逐元素换算；保留原值/原单位/公式/精度 |
| R07 | 按输入有效数字（ROUND_HALF_EVEN）舍入；`value_exact` 不舍入 |
| R08/R09 | 只按显式映射；未映射类别/字段保留原值 + 待确认 |
| R10/R17 | 未知/不兼容/缺单位 → 不换算、原样保留、`standardized=false`、待确认 |
| R11/R12 | 精确重复 / 身份重复（同来源+字段+条件+值）→ `duplicate_of` + 合并建议，不删行 |
| R13 | 同 field+condition 不同值 → 冲突候选 + 待确认；不裁决 |
| R14 | 越界只标记 + anomaly；不删、不 clamp |
| R15 | 条件/来源隔离：不同条件永不合并；缺条件不参与冲突分组 |
| R20 | 确定性、幂等（重复运行字节一致） |

## 环境与降级

- **正常路径**：Python 3 标准库即可（`decimal`/`csv`/`json`）。
- **记录在别的格式里**：`read_inputs.py` 支持 JSON list / `{rows|records|extractions|…}` /
  JSONL / CSV / TSV / `case.json` 内嵌；都不行就手写 `input_model.json`（`records` 列表）。
- **规则文件非 JSON**（md/txt）：`input_model.json.rule_files[].excerpt` 有前 1500 字；
  按它写 `canonical_names`/`fields`/`target_units`。
- **单位不在内置表**：不要自行猜；保持原样 + `unit_incompatible`/`unknown_unit` 待确认，
  在 `cleaning_report.md` 说明需要哪条换算规则（换算因子/摩尔质量）。
- **空表/无记录**：`read_inputs.py` 退出码 2 并提示；输出 `status=input_error` 的
  `result.json` 与空表，说明原因（不伪造数据）。
- **时间不够**：先跑通默认配置产出全部文件（`status=partial`），再逐项补映射/目标单位重跑。

## 文件分工

| 文件 | 作用 |
|---|---|
| `scripts/probe_env.py` | 探测 Python/工具/输入文件 |
| `scripts/read_inputs.py` | 发现记录与规则文件，归一 `row_id`/`source_id`，写 `input_model.json` |
| `scripts/clean_table.py` | 规则引擎 R01–R20：解析、映射、换算、去重、冲突、输出全部交付文件 |
| `scripts/validate_outputs.py` | 门禁：覆盖/原值/变更可追溯/待确认引用/换算重算/跨条件合并/契约键 |
| `scripts/selfcheck.py` | 合成 24 行脏数据全链路自检 + 7 类负例 |
| `reference/rules_catalog.md` | 规则库全文（适用条件/失效/优先级） |
| `reference/cleaning_config_schema.md` | 配置 schema 与内置单位系统 |
| `reference/quality_checklist.md` | 评分维度 → 逐条自检 |
| `reference/cleaning_config_template.json` | 配置模板（合成示例） |

## 限制

- 本 Skill 只清洗**已抽取**的记录，不回到 PDF 重新抽取；不判断哪条原文更可信（冲突只列候选）。
- 单位换算覆盖常见 SI/科学单位与仿射温度；特殊单位（酶活、滴度、经验标度、需摩尔质量的
  质量↔摩尔浓度换算）不硬算，列待确认。
- 冲突检测基于 `conflict_key` 的字符串相等；同义名未映射时可能错过冲突 —— 先把名称映射配全。
- 区间/界的越界判断按 `bounds` 端点比较；不推断统计显著性；不删异常值（只标记）。
- 宽表自动推断只把非 id/条件/定位列当数值字段；正式使用请显式写 `fields`。
