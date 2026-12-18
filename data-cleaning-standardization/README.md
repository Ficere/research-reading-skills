# data-cleaning-standardization — 文献数据清洗与标准化（规则编号 + 可追溯）

版本：`1.0`（2026-12）。入口：`SKILL.md`（标准 frontmatter：`name` / `description`）。
适用任务：把论文抽取记录（JSON/JSONL/CSV/TSV，长表或宽表）按配置与编号规则 R01–R20 清洗成
可统计数据表，并输出变更记录、待确认清单、异常与重复建议，每个改动可回到输入行与原文定位。

## 目录

| 文件 | 说明 |
|---|---|
| `SKILL.md` | Skill 本体：不变量、运行契约、Step 0–5、规则速查、降级与限制 |
| `scripts/probe_env.py` | 探测 Python/工具/`/input` 文件 |
| `scripts/read_inputs.py` | 发现记录与规则文件，归一 `row_id`/`source_id` 与列角色 |
| `scripts/clean_table.py` | 规则引擎（数值/单位/映射/去重/冲突/越界）与全部输出 |
| `scripts/validate_outputs.py` | 门禁：覆盖、原值、可追溯、换算重算、跨条件合并、契约键 |
| `scripts/selfcheck.py` | 合成 24 行脏数据端到端自检（83 项断言，含 7 类负例） |
| `reference/rules_catalog.md` | 规则库 R01–R20 全文 |
| `reference/cleaning_config_schema.md` | 配置 schema 与内置单位系统 |
| `reference/quality_checklist.md` | 评分维度 → 自检项 |
| `reference/cleaning_config_template.json` | 配置模板（合成示例） |
| `SUBMISSION.md` | 好任务 / 好作品 / 好效果 |
| `GITHUB_URL.txt` | 公开仓库链接 |

## 安装与调用

无需安装：只用 Python 3 标准库。

```bash
SKILL=/skills/weekly-skill; W=/app/work; O=/app/output; mkdir -p "$W" "$O"
python3 "$SKILL/scripts/read_inputs.py" --input /input --work "$W"
# ... 按 SKILL.md Step 2 写 /app/work/cleaning_config.json ...
python3 "$SKILL/scripts/clean_table.py" --input /input --work "$W" --output "$O"   # RESULT: PASS
python3 "$SKILL/scripts/validate_outputs.py" --work "$W" --output "$O"             # RESULT: PASS
```

## 自检

```bash
PYTHONDONTWRITEBYTECODE=1 python3 scripts/selfcheck.py --work work
# RESULT: PASS (83/83 checks)
```
