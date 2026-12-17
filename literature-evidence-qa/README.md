# literature-evidence-qa — 文献智能问答（证据链版）

版本：`1.0`（2026-12）。入口：`SKILL.md`（标准 frontmatter：`name` / `description`）。
适用任务：给定带段落编号的论文文本 + 问题清单，逐题作答并给出可核对的段落级证据。

## 目录

| 文件 | 说明 |
|---|---|
| `SKILL.md` | Skill 本体：触发、不变量、输入/输出契约、工作流 Step 0–7、异常处理、边界 |
| `scripts/caseio.py` | 容错读取 `/input/case.json`（自动发现段落/问题/标识；只读不改写） |
| `scripts/inspect_case.py` | 生成 `case_digest.md`（问题、段落索引、section、warnings） |
| `scripts/search_paragraphs.py` | 中文→英文同义词/正则检索定位候选段（`--context`/`--json`） |
| `scripts/build_result.py` | 答案草稿 → `/app/output/result.json`（合并标识、补默认值、调用校验） |
| `scripts/validate_result.py` | 门禁：题覆盖、状态一致性、逐字引文、段落存在、claim_id 唯一 |
| `scripts/selfcheck.py` | 合成样例端到端自检（2 项正例 + 3 项必须失败的负例） |
| `reference/output_schema.md` | 字段逐项规则与状态表 |
| `reference/answering_playbook.md` | 问题类型 → 作答策略与常见误读 |
| `reference/quality_checklist.md` | 交前勾选清单 |
| `examples/sample_case.json` | **合成**最小输入示例（虚构 Zn-TiO2 光催化，3 问） |
| `examples/sample_answers_draft.json` | 对应草稿 |
| `examples/sample_result.json` | 对应最终输出（Q3 为 `insufficient_evidence` 示例） |
| `SUBMISSION.md` | 好任务 / 好作品 / 好效果 |
| `GITHUB_URL.txt` | 公开仓库链接 |

## 安装与调用

无需安装：只用 Python 3.12 标准库。平台把本目录装到 `/skills/literature-qa`。

```bash
SKILL=/skills/literature-qa; W=/app/work; mkdir -p "$W" /app/output
python3 "$SKILL/scripts/inspect_case.py"   --case /input/case.json --work "$W"
python3 "$SKILL/scripts/search_paragraphs.py" --case /input/case.json --query "关键词" --context 1
# ... 按 SKILL.md Step 1–5 读段、写 /app/work/answers_draft.json ...
python3 "$SKILL/scripts/build_result.py"   --case /input/case.json \
        --draft "$W/answers_draft.json" --out /app/output/result.json --also-legacy
python3 "$SKILL/scripts/validate_result.py" --result /app/output/result.json --case /input/case.json
```

输出：`/app/output/result.json`（主产物；同时写 `/app/answers.json` 兼容旧路径）。
字段见 `reference/output_schema.md`。

## 本地自检

```bash
cd skill-package
PYTHONDONTWRITEBYTECODE=1 python3 scripts/selfcheck.py --work /tmp/selfcheck_litqa
```

期望末行：`SELFCHECK PASS: 3 answers / 6 claims / 7 evidence items; 2 positive + 3 negative checks passed`。

## 设计要点

- **单一事实源是输入段落**：答案的每个 `reported` 论断绑定 `paragraph_id + quote`，
  `validate_result.py` 逐条验证 quote 是该段逐字子串；编造/拼接/~改写/串段都会失败。
- **区分 reported / inferred**：推得的值（差值、比例、换算）必须标 `inferred` + 算式。
- **缺口显式化**：`partial` / `insufficient_evidence` 必须给出 `unanswered_parts` 与原因；
  回答"材料未报告"是被鼓励的有效答案。
- **每题必答**：校验器检查题覆盖，避免漏题；子问提醒作为 WARN 输出。
- **容错输入**：`caseio.py` 结构发现，字段名变体（`id`/`paragraph_id`、`question`/`text`、
  嵌套/顶层）都能读；读不了就按契约输出 `input_error`，不猜内容。

## 已知限制

- 只处理文本化材料（段落/表格文字/图注/参考文献著录）；不做 PDF 版面解析、图像
  像素识别或曲线取数。
- 引文校验只保证"该串在原文该段"，不保证"该段足以支持该结论"；后者依赖 agent 按
  `reference/answering_playbook.md` 与 `quality_checklist.md` 判断。
- 中文→英文同义词表覆盖常见实验词；冷门术语需在检索时直接给英文词。
- 不联网、不引外部知识；不做翻译/润色/综述/审稿评分。
- 平台隐藏案例与白板结果由组织方生成；本包未在隐藏案例上运行，见 `SUBMISSION.md`
  "好效果"中的诚实说明。

## 变更记录

- `1.0`（2026-12）：初版；4 个脚本 + 3 个参考文档 + 合成示例 + 自检。
