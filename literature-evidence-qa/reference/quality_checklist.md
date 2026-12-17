# 交前质量清单（逐项勾选）

## A. 结构与覆盖

- [ ] `case_id`/`paper_id`/`material_version` 与输入完全一致
- [ ] 输入的每个 `question_id` 恰好出现一次（无遗漏、无多余）
- [ ] 每题 `status` 合法；`answered` 的 `unanswered_parts=[]`；
      `partial`/`insufficient_evidence` 的 `unanswered_parts` 非空且有原因
- [ ] 问题里的每个子问（含 `(1)(2)`、并列动词、追问）都在 `answer`/`claims` 中有落点
- [ ] `coverage.read_sections` 非空；`unread_sections` 有原因

## B. 正确性与条件

- [ ] 数值、单位、比较对象、实验条件与原文一致（逐字核对，不是凭印象）
- [ ] 每条 `reported` 论断有 ≥1 条证据；每条证据的 `paragraph_id` 正确、
      `quote` 是原文连续子串（校验器已 PASS）
- [ ] 差值/比例/换算标 `inferred` 并写 `rationale`（含算式）
- [ ] 作者解释 vs 实测结果分开；未验证的解释注明"未提供验证数据"
- [ ] 条件不同/不可直接比较时已说明，不把有条件结论写成无条件
- [ ] 原文冲突时两处都引、标 `partial`、未擅自选边
- [ ] "未报告"类回答没有用模型知识补内容；未编造引文、段落、表号

## C. 可核验性

- [ ] 每个 `claim_id` 唯一（`Q1-C1` 形式）
- [ ] 引文短（≤300 字符）、无省略号、无拼接、无翻译
- [ ] 跨段结论带多条证据或分条 claim
- [ ] 表格数值的引文含表头/条件片段
- [ ] `answer` 先给结论再给依据，读者能顺引文回原文核对

## D. 不确定性与边界

- [ ] 材料不足的题没有硬答；明确写"无法从给定材料确定"
- [ ] 后续阅读建议标"尚未确认存在"，不编造其内容
- [ ] 输入读取异常时 `input_error` 答案不含 `reported` 论断

## E. 交付

- [ ] `/app/output/result.json` 是合法 JSON、非空
- [ ] `python3 "$SKILL/scripts/validate_result.py" --result /app/output/result.json --case /input/case.json`
      输出 `RESULT: PASS`（WARN 已逐条看过）
- [ ] 旧路径 `/app/answers.json` 已同步（`--also-legacy`）或说明 `/app/output` 不可写
- [ ] 没有把合成示例答案当成正式案例答案

## 常见失败自查

| 症状 | 修法 |
|---|---|
| 校验报 `quote is not a verbatim substring` | 回段落逐字复制；确认 `paragraph_id` 没串段 |
| 子问漏答 | 在 `answer` 补子问结论，或加进 `unanswered_parts` |
| 状态与缺口不一致 | 改 status 或补/清 `unanswered_parts` |
| 只有"作者说"没有数据 | 分开写两条 claim；数据引用结果段 |
| 数字对但条件没写 | 把条件补进 `conditions` 与 `answer` |
