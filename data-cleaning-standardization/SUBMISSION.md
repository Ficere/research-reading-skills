# SUBMISSION — 文献数据清洗与标准化 Skill

## 好任务

**真实问题**：不同论文/不同抽取工具给出的抽取表，把同一指标写成多种列名、单位、数字格式，
还夹着重复抽取、缺值、未知单位和互相矛盾的值。直接把这类表拿去做统计，会在三个地方出错：
同一指标没对齐（规不齐）、单位换算错（换不准）、把不同实验/不同物质的记录错并成一条
（合不对）；出了错还找不回来源。本题（修订版）提供了实际原论文抽取记录、单位/数字区域规则
和行身份，正是练习"同名同单位同口径"清洗的真实脏数据。

**为什么值得做**：单位对齐不等于实验条件相同；字面换算不能替代科学冲突裁决；未知单位和
未映射名称是最容易被模型"硬猜"的地方。本题需要把**可维护的编号规则库 + 配置驱动清洗 +
可重算校验**固化下来：能确定算的自动算并留公式；不能确定的保留原样并列入待确认；每个改动
都能沿规则编号回到输入行与原始文献。

**明确不处理**：不回到 PDF 重新抽取；不做统计检验/建模；不替作者裁决冲突（只保留候选、
列待确认）；不删除异常值或重复行（只标记 + 给建议）。

## 好作品

- **入口** `SKILL.md`：frontmatter 含 `name`/`description`；8 条不变量、运行契约、Step 0–5
  可照抄命令、规则速查表、降级路径与限制。
- **编号规则库 R01–R20**（`reference/rules_catalog.md`）：每条有适用条件、动作、失效情形与
  冲突优先级；`rules_applied.json` 输出目录与命中计数；每个变更/待确认项都带 `rule_id`。
- **配置驱动清洗**（`cleaning_config.json`，schema 见 `reference/cleaning_config_schema.md`）：
  字段映射 `canonical_names`、目标单位与允许值/同义词/边界 `fields[]`、条件列
  `condition_columns`、溯源列 `locator_columns`、冲突键 `conflict_key`、温度仿射开关；
  换一批表只改配置。
- **确定性规则引擎** `clean_table.py`：
  - 数值：千分位/小数逗号/科学计数（`1.2e3`、`1.2 × 10^3`）、`±` 误差、区间（`10–20`）、
    界值（`<`/`≤`/`>`/`≥`/`~`）；Decimal 运算。
  - 单位：质量/体积/长度/时间/物质量/摩尔浓度/计数/能量/压强/温度（K/°C/°F 仿射）/
    无量纲（%/ppm/ppb/ppt）；复合单位 `a/b/c`、`a b^-1`、`per`、`10^6 cells/mL`、`x10^6`
    前缀；维度不兼容（mg/dL→mmol/L 需摩尔质量）与未知单位一律不换算。
  - 语义：有效数字舍入（ROUND_HALF_EVEN）+ `value_exact` 不舍入；区间/± 逐元素换算并保留
    形状/运算符；缺失→`null`（不补 0）；类别只按显式同义表/允许值映射；未映射→保留+待确认；
    越界只标记；精确重复/身份重复分别识别并只给合并建议；同 field+condition 不同值 → 冲突
    候选保留全部、列待确认；不同条件/来源绝不合并。
  - 输出：`cleaned.csv/json`、`changes.jsonl`（row_id、rule_id、action、before、after、
    formula、source_ref）、`pending_confirmation.json`、`anomalies.json`、
    `dedupe_suggestions.json`、`rules_applied.json`、`cleaning_report.md`、`result.json`
    （`case_id` + `output_contract` 全部键）。
- **可重算门禁** `validate_outputs.py`：丢行/多行、原始值被改、变更缺 rule_id、待确认/异常
  引用坏行、换算值与 `raw_value + raw_unit + 配置` 重算不一致、`standardized=false` 却被换算、
  身份重复跨条件/来源、冲突候选少于 2 个不同值、`result.json` 缺契约键 → 全部 FAIL。
- **合成自检** `selfcheck.py`：24 行合成脏数据 + 7 类负例，`RESULT: PASS (83/83 checks)`。

## 好效果

**实际做过的验证**（本地、合成自备样例，不是平台隐藏案例）：

1. `python3 scripts/selfcheck.py --work work` → `RESULT: PASS (83/83 checks)`。
   合成批次 24 行覆盖：`-2400 g → -2.4 kg`、`5.4 mM → 5.4 mmol/L`、`1.2 ± 0.3 µg/mL →
   1200 ± 300 ng/mL`、`309.65 K → 36.5 °C`（仿射）、`1,250 pg/mL → 1.25 ng/mL`、
   `2.5e3 pg/mL → 2.5 ng/mL`、`10-20 ng/mL` 区间保留、`NA`/`n.r.` → null、`KG→kg` 归一、
   `complete response→CR`、`surprise outcome` 未映射保留 + 待确认、`furlongs` 未知单位不换算、
   `mg/dL→mmol/L` 不兼容不换算、缺单位不硬套、精确重复与身份重复、三来源 2.4/-2.4/3.1 kg
   冲突保留候选、24 周同值不并入 12 周、越界 999 kg 只标记不删改。
2. **追得回**：24 条记录全部保留 `row_id`/`source_id`/`source_ref`；`changes.jsonl` 21 条变更
   全部带 rule_id（R02/R05/R06/R07/R08/R10/R11/R12/R13/R14/R17 等）与 before/after，换算
   变更带公式（含温度仿射公式）；`pending_confirmation.json` 7 项（不兼容单位、未知单位、
   缺单位、未映射类别、未映射字段、两组跨来源冲突）；`anomalies.json` 8 项。
3. **门禁有效**（负例）：删掉一行、篡改 `value_exact`（与从 raw 重算不符）、篡改
   `raw_value`、变更写未知 rule_id、待确认引用不存在的行、result.json 缺契约键、把 24 周
   行并进 12 周重复组——7 类全部被 `validate_outputs.py` 拦住；正常输出重算校验通过
   （≥14 条数值记录逐条重算一致）。
4. **幂等**：同输入同配置连续运行两次，`cleaned.csv`、`cleaned.json`、`changes.jsonl`、
   `pending_confirmation.json`、`anomalies.json`、`dedupe_suggestions.json` 字节一致（sha256
   相同）。
5. **状态诚实**：有 7 项待确认 → `result.json.status = "partial"`，`status_reason` 写明是
   未知/不兼容单位、未映射名称还是冲突；不把"有待确认"写成"全部完成"。

**尚未验证 / 限制**：

- 未在平台隐藏案例上运行；真实输入 schema/规则文件由评测时提供，本地只用合成 24 行验证。
- 未在目标 Docker 镜像实跑（只依赖 Python 3 标准库，本地 macOS 通过）。
- 单位表覆盖常见科学单位；酶活/滴度/经验标度/需摩尔质量的换算不做，按 R10 列待确认。
- 冲突检测依赖 `conflict_key` 与名称映射；同义名未映射时可能漏检冲突，需在配置里补全。
- 宽表自动推断只把非 id/条件/定位列当数值字段；正式使用需显式 `fields` 配置。
