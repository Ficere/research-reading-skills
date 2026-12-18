# cleaning_config.json schema（清洗配置）

由 Agent 读 `/input`（记录、规则/单位/数字区域说明）后写到 `/app/work/cleaning_config.json`。
不写也能跑（自动推断），但显式配置才能体现"规得齐/换得准/合得对/追得回"。

```json
{
  "format": "long",
  "row_id_column": "row_id",
  "source_id_column": "source_id",
  "metric_column": "metric",
  "value_column": "raw_value",
  "unit_column": "unit",
  "statistic_column": "statistic",
  "comparator_column": "comparator",
  "condition_columns": ["condition", "timepoint", "dose", "arm"],
  "locator_columns": ["locator", "quote", "page", "table", "row"],
  "canonical_names": {
    "weight change": "body_weight_change",
    "body_weight_change": "body_weight_change",
    "cell viability": "viability"
  },
  "fields": [
    {
      "canonical": "body_weight_change",
      "source_columns": ["body_weight_change", "weight change"],
      "type": "number",
      "target_unit": "kg",
      "bounds": {"min": -100, "max": 100}
    },
    {
      "canonical": "response",
      "type": "category",
      "allowed_values": ["CR", "PR", "SD", "PD"],
      "synonyms": {"complete response": "CR", "partial response": "PR",
                   "stable disease": "SD", "progressive disease": "PD"}
    }
  ],
  "conflict_key": ["field", "condition"],
  "affine_temperature": true,
  "normalize_unit_aliases": true
}
```

## 字段说明

| key | 说明 |
|---|---|
| `format` | `long`（每行一条测量：metric + value + unit）或 `wide`（每行多列，每个 `fields[].source_columns` 一列）。缺省用 `read_inputs.py` 的 `suggested.format` |
| `row_id_column` / `source_id_column` | 行身份与来源列；找不到时用 `row_id` / `source_id` 兜底（read_inputs 会补齐） |
| `metric_column` / `value_column` / `unit_column` | long 格式的字段名列、原始值列、单位列 |
| `statistic_column` / `comparator_column` | 统计量列（mean/SD/…）、比较对象列；不存在可不写 |
| `condition_columns` | 构成实验条件的列（组别、时间点、剂量、物种、温度…）。它们进入 identity/conflict key，**绝不能跨条件合并** |
| `locator_columns` | 溯源列（定位、引文、页码、表格行…）；写进每条记录的 `source_ref` 与每条变更 |
| `canonical_names` | 原始 metric 名 → canonical 字段名（显式，仅按此映射） |
| `fields[]` | 每个 canonical 字段的规格：`canonical`、`source_columns`、`type`（`number`/`category`/`string`）、`target_unit`、`unit_column`（如单位另有列）、`allowed_values`、`synonyms`（值→标准值）、`bounds`（`min`/`max`，只标记不删改） |
| `target_units` | 可选简写：`{canonical: target_unit}`（等价于 fields[].target_unit） |
| `conflict_key` | 判定"同量冲突"的键（默认 `["field","condition"]`）；可加 `material`/`species` 等记录列（取原始行同名列）。**不要**把 `source_id` 放进去（跨来源冲突要能被发现） |
| `affine_temperature` | `true`（默认）：°C/K/°F 之间按仿射换算；`false`：只按温差系数换算 |
| `normalize_unit_aliases` | `true`（默认）：同系数单位只归一拼写（R05）；`false`：保留原拼写 |
| `synonyms`（顶层） | 可选：`{field: {raw: canonical}}`，等价于 fields[].synonyms |

## 单位系统（内置，可扩展）

- **质量** g：kg/mg/ug/ng/pg + lb/oz/t；**体积** L：mL/uL/nL/pL/dL/cL/m3/cm3/mm3；
  **长度** m：km/cm/mm/um/nm/pm；**时间** s/min/h/d/wk/y；
  **物质量** mol：mmol/umol/nmol/pmol；**摩尔浓度** M/mM/uM/nM/pM（= mol/L）；
  **计数** cells/copies/CFU/PFU/particles/events/reads/counts…；
  **能量** J/kJ/mJ/cal/kcal/eV；**压强** Pa/kPa/MPa/GPa/hPa/bar/mbar/atm/mmHg/torr/psi；
  **温度** K/°C/°F（仿射）；**无量纲** %/ppm/ppb/ppt/ratio/fold/fraction/1；
  **任意单位** U/IU（只能同单位比较）。
- 复合单位：`a/b`、`a/b/c`、`a*b`、`a b^-1`、`a·b⁻¹`、`per`、`10^6 cells/mL`、`x10^6/mL`。
- 维度不兼容（如 mass/volume ↔ amount/volume，需摩尔质量）→ **不换算**，列 `unit_incompatible` 待确认。
- 未知单位（如 `furlongs`）→ **不换算**，列 `unknown_unit` 待确认。

## 自动推断（无配置时）

- `read_inputs.py` 给出 `suggested`：row_id/source_id/metric/value/unit/condition/locator 列。
- `clean_table.py` 自动建 fields：long 格式按 metric；wide 格式每个非 id/条件/定位列当数值字段；
  没有 target_unit 时只做缺失归一、数值解析、名称标准化、去重与冲突检测，**不做单位换算**。
- 正式任务强烈建议先写 `cleaning_config.json`（按题面的字段表/规则文件），再跑清洗。
