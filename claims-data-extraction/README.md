# claims-data-extraction — 文献结论与数据提取（证据绑定版）

版本：`1.0`（2026-12）。入口：`SKILL.md`（标准 frontmatter：`name` / `description`）。
适用任务：给定 `/input/target-fields.json` 字段表与论文材料，逐字段抽取结论、数值、单位、
统计量、实验条件、比较对象与定位；输出四态字段结果（reported / not_reported /
source_conflict / extraction_failed）与 `result.json`。

## 目录

| 文件 | 说明 |
|---|---|
| `SKILL.md` | Skill 本体：触发、不变量、运行契约、工作流 Step 0–5、规则速查、异常与降级 |
| `scripts/probe_env.py` | 探测 Python / PDF 库 / CLI 工具 / `/input` 文件 |
| `scripts/read_case.py` | 归一 `case.json` / `target-fields.json` / task.md / 材料，写 `case_model.json` 并建索引 |
| `scripts/index_sources.py` | 证据索引（段落/表格行/单元格/图注/PDF 页）；`--search` 检索、`--exact` 验证引文 |
| `scripts/validate_fields.py` | 硬门禁：覆盖、状态、引文真实性、单位/条件/数值有据、claim_kind |
| `scripts/assemble.py` | 生成 `result.json`、`field_results.json`、`claims.json`、`uncertainties.json`、报告并做门禁 |
| `scripts/selfcheck.py` | 合成案例端到端自检（38 项断言，含 9 类负例） |
| `reference/field_schema.md` | 字段结果 schema、四态定义、证据定位形式 |
| `reference/extraction_protocol.md` | 抽取口径、判定顺序、异常处理速查 |
| `reference/quality_checklist.md` | 评分维度 → 逐条自检项 |
| `reference/field_sheet_template.json` | 字段表模板（合成示例） |
| `SUBMISSION.md` | 好任务 / 好作品 / 好效果 |
| `GITHUB_URL.txt` | 公开仓库链接 |

## 安装与调用

无需安装：只用 Python 3 标准库（PDF 文本可选 `pdftotext` / `pypdf` / `PyMuPDF`）。
平台把本目录装到 `/skills/weekly-skill`。

```bash
SKILL=/skills/weekly-skill; W=/app/work; O=/app/output; mkdir -p "$W" "$O"
python3 "$SKILL/scripts/probe_env.py" --work "$W"
python3 "$SKILL/scripts/read_case.py" --input /input --work "$W"
python3 "$SKILL/scripts/index_sources.py" --work "$W" --search "关键词" -k 5
# ... 按 SKILL.md Step 2 写 /app/work/field_results.json ...
python3 "$SKILL/scripts/validate_fields.py" --work "$W"     # RESULT: PASS
python3 "$SKILL/scripts/assemble.py" --input /input --work "$W" --output "$O"  # RESULT: PASS
```

产物：`/app/output/result.json`（含 `case_id` 与 `output_contract` 全部键）+
`field_results.json` / `results.jsonl` / `claims.json` / `uncertainties.json` /
`evidence_map.json` / `extraction_report.md`。

## 自检

```bash
PYTHONDONTWRITEBYTECODE=1 python3 scripts/selfcheck.py --work work
# RESULT: PASS (38/38 checks)
```

合成样例（虚构论文，7 字段，正文 + 表）覆盖四种状态、表格引文、条件/单位/比较对象、
推测性结论与 9 类负例；不依赖任何隐藏案例。
