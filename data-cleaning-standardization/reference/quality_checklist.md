# Quality checklist（评分维度 → 可勾选项）

题面维度：实际效果 40 / 使用增益 25 / 创新增益 15 / 可靠体验 10 / 生态贡献 10；GitHub +5。

## 实际效果（40）

- [ ] 端到端清洗成**可统计数据表**（`cleaned.csv` / `cleaned.json`，逐测量一行）+
      `changes.jsonl` + `pending_confirmation.json` + `anomalies.json` + `dedupe_suggestions.json`
      （不是只演示一段单位换算）。
- [ ] **规得齐**：同一指标统一到同一 canonical 字段、同一单位、同一类型/允许值集合；
      名称与类别只按显式映射（`canonical_names` / `synonyms` / `allowed_values`）。
- [ ] **换得准**：换算用 Decimal 维度算术；保留原值/原单位/换算公式/精度；复合单位、数量级前缀、
      区间、± 误差、界值都逐元素换算；`value_exact` 不丢。
- [ ] **合得对**：精确重复（R11）与身份重复（R12）分别识别；只给合并建议，不自动删；
      不同条件/来源（`condition_columns`）绝不合并；冲突列候选不裁决（R13）。
- [ ] **追得回**：每个被改动的值都能沿 `row_id` + `rule_id` 回输入行与原文定位；
      `changes.jsonl` 每条含 row_id / rule_id / action / before / after / 公式 / source_ref。
- [ ] 缺失保持 `null` 不写 0、不填补（R02）；未知/不兼容/缺单位不硬换算（R10/R17）；
      未知单位、未映射名称、冲突、重复建议都进 `pending_confirmation`。
- [ ] 越界只标记不删改（R14）；解析失败保留原文并记 anomaly。
- [ ] 字段规范、单位转换、同义词归一、缺失与异常、重复记录、来源与变更、输出格式**七方面**都交代清楚
      （`cleaning_report.md` + `rules_applied.json` + 本清单）。
- [ ] `result.json` 含 `case_id` 与 `output_contract` 全部键；`status` 诚实
      （有未决待确认 → `partial`）。

## 使用增益（25）

- [ ] 换一批表/一套列名：只改 `cleaning_config.json`（字段映射、目标单位、同义词、condition 列、
      conflict key），脚本不动即可跑完。
- [ ] 同一输入重复运行结果字节一致（幂等，R20）；校验脚本能重算换算值（`validate_outputs.py`）。
- [ ] 门禁自动拦住：丢行、改原值、错误换算、未知 rule_id、坏引用、跨条件合并、缺契约键。
- [ ] 人工核对成本下降：`pending_confirmation` 只列真正需要人判断的项；其余自动完成且可复核。

## 创新增益（15）

- [ ] 可维护规则库（R01–R20，有编号、适用条件、失效情形、优先级、可增删）。
- [ ] "规则可改"与"须人工确认"有清晰分界：能确定算的自动做并留公式；不能确定的
      （未知单位、维度不兼容、未映射值、值冲突、条件不全）一律进待确认，不猜。
- [ ] 值冲突与重复/条件分开处理：**字面换算不裁决科学冲突**；跨来源冲突保留全部候选。
- [ ] 证据链完整：输入行 → 规则 → 变更 → 输出值 → 原文定位（row_id + rule_id + source_ref）。

## 可靠体验（10）

- [ ] `SKILL.md` 写清何时用/不用、输入输出契约、Step 0–5 命令、异常处理与降级。
- [ ] 异常处理：无记录文件、列名不熟、单位无法识别、同义冲突、缺失/越界、编码/空值、
      大表（流式逐行）都有处置。
- [ ] 同一输入重复运行一致；不同规模/字段集稳定跑完；`--config` 缺失时自动推断并提示。
- [ ] 部分结果也能交付：`clean_table.py` 先写出全部文件，`validate_outputs.py` 报错供修正。

## 生态贡献（10）

- [ ] 文档齐全：`SKILL.md`、`reference/rules_catalog.md`、`cleaning_config_schema.md`、
      `quality_checklist.md`、`cleaning_config_template.json`。
- [ ] 可复用：规则表/单位表/同义词表/脚本只依赖 Python 标准库；换成自己的数据只改配置。
- [ ] 可分享：`SUBMISSION.md` 三节 + 公开 GitHub 链接；沉淀可迁移的脏数据类型与清洗经验。
- [ ] 对应真实高频需求：不同论文/抽取工具的列名、单位、数值格式差异与重复/冲突/缺值治理。
