# reading-benchmark-eval — 文献阅读题集与评测（版本化题卡 + 可追溯评分）

版本：`1.0`（2026-12）。入口：`SKILL.md`（标准 frontmatter：`name` / `description`）。
适用任务：把文献阅读 benchmark 草案（4 条 source-conditioned workorder）定稿成版本化题卡、
统一运行条件、逐题 0/1/2 评分（自动 + 人工复核）、结果面板、失败样例库与版本对比/重算计划。

## 目录

| 文件 | 说明 |
|---|---|
| `SKILL.md` | Skill 本体：不变量、运行契约、Step 0–6、评分速查、异常处理、限制 |
| `scripts/probe_env.py` | 探测 Python/工具/`/input` 文件 |
| `scripts/read_workorder.py` | 读 workorder/sources/candidates/checker logs，建 `workorder_model.json` + `source_index.json` |
| `scripts/build_cards.py` | 校验并冻结版本化题卡/manifest；版本 diff 与重算计划 |
| `scripts/score.py` | 规则评分 0/1/2 + 引用/编造检查 + 人工复核；面板、失败库、`result.json` |
| `scripts/validate_eval.py` | 门禁：覆盖、grounded/checksum、重算一致、面板一致、版本计划、契约键 |
| `scripts/selfcheck.py` | 合成 4 题 + 3 个 run 端到端自检（71 项断言，含 7 类负例） |
| `reference/card_schema.md` | 题卡字段、评分规则、版本可比性 |
| `reference/eval_protocol.md` | 定稿→运行→评分→归因→迭代全流程与异常处理 |
| `reference/quality_checklist.md` | 评分维度 → 自检项 |
| `reference/answers_template.json` | answers.json 模板（合成示例） |
| `SUBMISSION.md` | 好任务 / 好作品 / 好效果 |
| `GITHUB_URL.txt` | 公开仓库链接 |

## 安装与调用

无需安装：只用 Python 3 标准库。

```bash
SKILL=/skills/weekly-skill; W=/app/work; O=/app/output; mkdir -p "$W" "$O"
python3 "$SKILL/scripts/read_workorder.py" --input /input --work "$W"
# ... 按 SKILL.md Step 2 写 /app/work/answers.json ...
python3 "$SKILL/scripts/build_cards.py" --work "$W" --output "$O" --version v1
python3 "$SKILL/scripts/score.py" --work "$W" --output "$O"
python3 "$SKILL/scripts/validate_eval.py" --work "$W" --output "$O"
```

## 自检

```bash
PYTHONDONTWRITEBYTECODE=1 python3 scripts/selfcheck.py --work work
# RESULT: PASS (71/71 checks)
```
