# 示例（合成案例，非正式案例答案）

- `synthetic_case/input/`：自造的虚构网页剪藏 + 批注导出（纯文本，无二进制）：
  - `clipping.html`：带 `<mark data-color="yellow" data-comment="key result for our assay">`（恢复率 25%）、`<mark data-color="pink">`（metformin/AMPK 背景）、`<span class="note">`（protocol/孵育 30 分钟）、一段 OD450 读数文本；
  - `annotations_export.json`：两条批注导出（一条 underline/blue 对 25% 提出核对，一条 highlight/green 对 OD450 读数），均按 `document: clipping.html` 解析到目标文档；
  - `case.json`：`color_legend`（黄=关键结果、粉=背景、蓝=核对问题、绿=方法/可复用）、3 个问题（含 `year=2024` 过滤排除全部）、`output_contract`；`task.md` 说明任务。
- `synthetic_case/note_plan.example.json`：4 条 plan 笔记（finding/method/context/question）+ 1 条显式链接（N001–N002，带依据）；剩余 1 条批注由启发式生成笔记。
- `synthetic_case/query_plan.example.json`：3 个问题的概念/变体/必需要点/过滤。
- `synthetic_case/answer_plan.example.json`：答案与 claims（引用 `hit_ids`；Q3 为过滤排除的 `not_found`）。
- `example_output/`：用本 Skill 在合成案例上运行得到的**示例输出**：`annotations.json`、`notes.json`、`note_annotation_map.json`、`associations.json`、`answers.json`、`evidence.json`、`library_index.json`、`report.md`、`issues.json`、`operations_log.json`、`run_notes.json`、`result.json`，以及 3 个 plan 示例。`case_id = EXAMPLE-c050aaed`，**不是任何正式案例的结果**。

示例要点：

- 批注：5 条（yellow/pink highlight、note、blue underline、green highlight），全部带 `color_meaning` 与锚点（block_id + char span）；导出目标解析到 `clipping.html`。
- 笔记：5 条（plan 4 + 启发式 1）；`excerpt` 逐字来自源批注；claims 引用 `annotation_ids`；数字（25%、30、450）有支撑。
- 关联：2 条 link（显式 N001–N002 + 同作品+词汇近邻的另一条），8 条弱信号只进 `candidate_links`（未连边）——例如只有同作品/同作者/同项目或只有共享一个词的笔记不会被自动连。
- 检索：Q1/Q2 answered（带 hits 与独立性），Q3（year=2024）`not_found` + `filter_blockers` + 非答案 `relaxation_preview`；`verify_outputs.py` `VERIFY: PASS`、`compose_outputs.py` `RESULT: PASS`。
- 二进制格式（PDF 内嵌批注、DOCX 高亮/批注、扫描件 OCR+annotation sidecar、chmod 000、版本/副本合并、12 个负例）在 `scripts/selfcheck.py` 中构造并运行（不放进示例目录，避免二进制进入提交包）。

复现：

```bash
cd /path/to/skill
python3 scripts/selfcheck.py --work /tmp/selfcheck-c050aaed
```
