# Rules catalog（清洗规则库 R01–R20）

每条规则有编号、适用条件、动作、失效情形与冲突时的处理顺序。脚本实现与
`rules_applied.json` 一一对应；输出里每个变更/待确认项都带 `rule_id`。

| 规则 | 名称 | 何时适用 | 动作 | 失效/不做 |
|---|---|---|---|---|
| **R01** | 行身份与溯源 | 每条输入记录 | 保留 `row_id`、`source_id` 与 `source_ref`（定位/引文/页码）；一条输入记录对应至少一条输出记录 | 不丢行、不重编号、不改写原始定位 |
| **R02** | 缺失归一 | 值命中缺失标记（空、NA、N/A、N.R.、NR、ND、—、–、-、?、n.d.、未报告、未测…） | 值置 `null`，`flags` 加 `missing_value`，记 anomaly；若原字符串非空记一条 before/after 变更 | **不填补、不写 0**；缺失不是异常数值 |
| **R03** | 字面数值解析 | 可解析的数值/范围/±/不等式 | 解析千分位、小数点逗号、科学计数（`1.2e3`、`1.2 × 10^3`）、`±` 误差、区间、`<`/`≤`/`>`/`≥`/`~` 界；保留运算符 | 解析失败保留原文、标 `unparsed_number` + anomaly |
| **R04** | 值内单位抽取 | 单位列空、值单元格带单位（如 `12.3 mg/dL`） | 把尾部单位拆出作为 `raw_unit`，标 `unit_extracted_from_value` | 值单元与单位列冲突时不动值，列 `unit_source_conflict` 待确认 |
| **R05** | 单位拼写归一 | 同维度、换算系数为 1（`KG`→`kg`、`µg/mL`→`ug/mL`、`mM`→`mM`） | 只改显示拼写，不改数值，记变更 | 不把别名归一当成换算；不同系数走 R06 |
| **R06** | 单位换算 | 配置给了 target_unit 且源/目标维度一致 | 用 Decimal 维度算术精确换算：质量/体积/物质量/计数/长度/时间/能量/压强/温度（仿射）；记原单位、目标单位、公式与因子 | 维度不兼容（如 mg/dL→mmol/L 需摩尔质量）→ 不换算按 R10 |
| **R07** | 有效数字舍入 | 发生换算 | 按输入主值自身有效数字、`ROUND_HALF_EVEN` 舍入写入 `value`；`value_exact` 保留未舍入精确值；误差/区间各自按自身精度舍入 | 无换算不改数值；`value_exact` 永不丢 |
| **R08** | 字段/同义词映射 | metric 名或类别值与配置映射匹配 | 只按显式 `canonical_names`/`synonyms`/`allowed_values` 映射；记 before/after | 不按相似度自行猜映射 |
| **R09** | 未映射项保留 | 类别/字段名不在映射或允许值内 | 保留原值、标 `unmapped_category`/`unmapped_field`，列 `pending_confirmation` | 不发明类别、不丢行 |
| **R10** | 未知/不兼容单位 | 单位无法解析，或维度与目标不一致 | 不换算；保留原数值与原单位，`standardized=false`；标 `unknown_unit`/`unit_incompatible`，列待确认（附所需信息，如摩尔质量/换算规则） | 不猜换算系数、不把未知单位硬当目标单位 |
| **R11** | 精确重复 | 两行去 row_id 后内容完全相同 | 后续行标 `duplicate_of=<首行>`、`exact_duplicate_of:*`；行仍保留；给合并建议 | 不自动删行；合并需确认 |
| **R12** | 身份重复 | 同 `source_id`+`field`+`condition`+换算后值/单位完全相同 | 后续行标 `duplicate_of`、`identity_duplicate_of:*`；给合并建议 | 不同条件/不同来源不得并（见 R15） |
| **R13** | 值冲突 | 同 `conflict_key`（默认 field+condition）下出现 ≥2 个不同值（跨来源或同来源） | 所有候选都保留并列入 `pending_confirmation`（`source_conflict`/`same_source_conflict`，附每条候选的 raw/换算值/来源）；记录 `conflict_group:*` 标记 | **换算不裁决科学冲突**；不擅自选一个值；不同条件不归入同组 |
| **R14** | 越界检查 | 配置 `bounds`（min/max） | 越界仅标 `out_of_range` + anomaly，`value` 保持原样 | 不删除、不截断（clamp） |
| **R15** | 条件/来源隔离 | 任何分组、去重、冲突、合并 | `condition_columns` 进 identity/conflict key；不同条件/来源上下文永不合并；缺 condition 的数值记录标 `identity_incomplete` 不参与冲突组 | 不能为"看起来一样"而跨条件合并 |
| **R16** | 区间/界/± 换算 | 发生换算且记录形态为区间/`±`/不等式 | 逐元素换算（低、高、误差分别换算）；保留区间形状与运算符 | 不把区间压成均值；不丢误差 |
| **R17** | 数值缺单位 | 数值可解析但单位为空，且配置有 target_unit | 不换算；标 `unit_missing`，列待确认 | 不默认套用目标单位 |
| **R18** | 精度留痕 | 发生换算 | 记录 `significant_figures` 与舍入标记 (`rounded_to_input_significant_figures`)，`value` vs `value_exact` 可对照 | 不静默改变精度 |
| **R19** | 可追溯变更 | 任何修改/标记 | 每条变更含 `row_id`、`rule_id`、`action`、`before`、`after`（+ `formula`/`source_ref`）；可沿 row_id + rule_id 回输入行与原文定位 | 不允许无 rule_id 的改动 |
| **R20** | 确定性与幂等 | 重复运行同输入+同配置 | 输出顺序固定、JSON 排序稳定、字节一致；重复运行不产生新冲突/新合并 | 不做随机/时间相关内容比较 |

## 处理优先级（冲突时）

1. 先判**身份与条件**（R01/R15）：不同条件/来源不比较、不合并；
2. 再判**缺失**（R02）：缺失不做数值比较；
3. 再判**单位**（R04→R05→R06/R16/R17/R18）：能解析同维度才换算，否则 R10 保持原样；
4. 再判**名称/类别**（R08/R09）：仅显式映射；
5. 最后做**重复与冲突**（R11/R12/R13）：重复只是建议，冲突只列候选不裁决；
6. 全程 **R14** 越界只标记、**R19** 变更必留痕、**R20** 幂等。

## 复跑与配置修改

- 规则阈值/单位表/映射都在 `cleaning_config.json`（见 `reference/cleaning_config_schema.md`）；
  改配置后重跑 `clean_table.py` 即可，无需改代码。
- 每次运行保存 `rules_applied.json`（规则表 + 命中计数）与 `run.config_sha256`，便于对比版本。
