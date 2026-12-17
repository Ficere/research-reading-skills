# methods-statistics-review — 研究方法与统计审查 Skill

版本：`1.0`（2026-12）。入口：`SKILL.md`（标准 frontmatter `name`/`description`）。
适用任务：对论文/稿件做研究设计、变量定义、统计方法、样本量与效能、结果报告
审查，产出带原文位置、类型、严重度与修改建议的结构化审查单。

## 目录

| 文件 | 说明 |
|---|---|
| `SKILL.md` | 本体：触发、8 条不变量、输入契约（含仅 PDF 分支）、输出契约、Step 0–7、异常处理、边界 |
| `scripts/caseio.py` | 容错读取 case：段落/标识/output_contract 字段/任务；长文本切块 |
| `scripts/inspect_case.py` | 生成 `case_digest.md`（契约字段、task、段落索引）与 `case_meta.json` |
| `scripts/augment_case.py` | 把 PDF/文本抽取结果切成 P1..Pn 并合并进 case 视图 |
| `scripts/search_evidence.py` | 中英方法学/统计词表 + 正则检索（带上下文、`--json`） |
| `scripts/stats_scan.py` | 统计/设计语句扫描（p/CI/n/%/检验/效应量/显著性/设计/多重比较/效能/缺失…），`--numbers` 数值账本 |
| `scripts/build_result.py` | 草稿 → `/app/output/result.json`（合并标识、补默认值、校验、保留契约字段） |
| `scripts/validate_result.py` | 门禁：契约字段、finding 类型/严重度/状态、定位、逐字引文、type-证据一致性、summary/coverage |
| `scripts/selfcheck.py` | 合成样例端到端自检（2 正例 + 5 必须失败的负例） |
| `reference/review_framework.md` | 五检查面 + 附加审查面：看什么/怎么判/常见误判 |
| `reference/severity_and_types.md` | 类型定义、严重度校准、"未报告 vs 做错"流程、可接受做法 |
| `reference/output_contract.md` | 结果字段规则、ERROR/WARN、契约适配 |
| `reference/quality_checklist.md` | 交前勾选清单 |
| `examples/sample_case.json` | **合成**最小输入（虚构肺炎理疗试验，含 output_contract） |
| `examples/sample_draft.json` | 对应审查草稿（9 条 findings + revision_list） |
| `examples/sample_result.json` | 对应最终输出（`build_result.py` 生成） |
| `SUBMISSION.md` | 好任务 / 好作品 / 好效果 |
| `GITHUB_URL.txt` | 公开仓库链接 |

## 安装与调用

无需安装：只用 Python 3.12 标准库。平台把本目录装到 `/skills/weekly-skill`。

```bash
SKILL=/skills/weekly-skill; W=/app/work; mkdir -p "$W" /app/output
python3 "$SKILL/scripts/inspect_case.py" --case /input/case.json --work "$W"
python3 "$SKILL/scripts/search_evidence.py" --case /input/case.json --query "样本量 效能" --context 1
python3 "$SKILL/scripts/stats_scan.py" --case /input/case.json --tag p --tag ci
# ... 按 SKILL.md Step 1–4 通读、交叉核对、写 /app/work/review_draft.json ...
python3 "$SKILL/scripts/build_result.py" --case /input/case.json \
        --draft "$W/review_draft.json" --out /app/output/result.json
python3 "$SKILL/scripts/validate_result.py" --result /app/output/result.json --case /input/case.json
```

主产物：`/app/output/result.json`（含 `case_id`、`output_contract` 要求的全部顶层
字段、`findings[]`、`summary`、`coverage`）。字段规则见 `reference/output_contract.md`。

## 本地自检

```bash
cd skill-package
PYTHONDONTWRITEBYTECODE=1 python3 scripts/selfcheck.py --work /tmp/selfcheck_review
```

期望末行：`SELFCHECK PASS: 9 findings {'major': 7, 'minor': 2}, contract fields preserved; 2 positive + 5 negative checks passed`。

## 设计要点

- **类型-证据一致**：`confirmed` 的事实/统计/方法/规范/论证类 finding 必须有段落
  id + 逐字引文；`evidence_gap`/`reporting_gap` 必须有 `absent_evidence`（找过哪里）
  或原句 + `needed_evidence`；`to_verify` 必须有 `needed_evidence`。
- **严重度校准**：`reference/severity_and_types.md` 给出定义与例子；校验器对
  `suggestion=major`、`to_verify=critical` 等给 WARN。
- **契约优先**：`inspect_case.py` 从 `output_contract` 提取必填顶层字段，
  `validate_result.py` 逐一检查；`build_result.py` 保留 draft 中所有契约字段。
- **不硬凑**：可接受做法清单 + "未发现"出口；无 finding 时 `overall=pass`。
- **仅 PDF 兜底**：`augment_case.py` 将抽取文本切块合并进 case，后续校验照常工作；
  抽取失败则 `input_error`/`partial` 并披露，不猜内容。

## 已知限制

- 不重做原始数据分析（无个体数据）；不替用户做投稿/录用决定。
- 引文校验保证"逐字出现在该段"，不保证语义支持充分；复杂表格/跨页表需人工读原表。
- `output_contract` 的字段名若极端自定义（无标准提示），需按
  `reference/output_contract.md` 适配；无法识别的必填字段会在校验时报 ERROR。
- 不联网、不检索外部文献；平台隐藏案例与白板由组织方生成，本包未在隐藏案例上运行。

## 变更记录

- `1.0`（2026-12）：初版；6 个脚本（含 augment）+ 4 份参考 + 合成示例 + 自检。
