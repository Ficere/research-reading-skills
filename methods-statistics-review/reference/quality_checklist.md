# 交前质量清单（逐项勾选）

## A. 结构与契约

- [ ] `case_id`/`paper_id`/`material_version` 与输入一致
- [ ] `output_contract` 列出的每个顶层字段都出现在 result.json 顶层且非空
- [ ] 顶层 `status` 合法；`input_error` 时有 `error` 字段且无实质 findings
- [ ] `summary.overall` 与 findings 最强严重度一致；`checked_facets`/`not_checked` 如实
- [ ] `coverage.read_sections` 覆盖实际读过的章节；未读部分写原因
- [ ] 额外契约产物（`revision_list`、`audit_report.md` 等）已生成

## B. 每个 finding 的质量

- [ ] `facet` 与问题性质匹配（设计→research_design、数值矛盾→results_reporting/fact_check…）
- [ ] `type` 正确区分"做错"（*_error/argument_gap）与"没报告"（evidence_gap/reporting_gap）
      与"建议"（suggestion）与"待确认"（to_verify）
- [ ] `severity` 与缺陷性质相称（critical=主结论失效；major=实质削弱；minor=局部；
       info=建议）；没有把硬伤写成 info，也没有把建议写成 critical
- [ ] `location` 精确（paragraph_id + section/table）；表/图问题能指到表号/图号
- [ ] `quote` 是原文逐字连续子串（校验器 PASS），包含关键数值/关键词，无省略号
- [ ] `issue` 说清"哪一段/哪张表/哪一句，错在哪"；`basis` 给出方法学/统计依据
- [ ] `revision` 是作者可执行的改法（不是"建议补充"一句话）
- [ ] `evidence_gap`/`to_verify` 有 `needed_evidence`（要作者补什么），并有
      `absent_evidence.searched` 说明找过哪里
- [ ] 不把"作者没报告"写成"作者做错了"；不把 `to_verify` 写成 confirmed

## C. 覆盖与校准

- [ ] 五个检查面（研究设计/变量定义/统计方法/样本量效能/结果报告）都检查过；
      未发现问题的面在 `summary.checked_facets` 记录
- [ ] 读完了全文关键章节（摘要/方法/结果/表/讨论）；没有只查关键词就下结论
- [ ] 数值一致性核对：摘要 vs 正文 vs 表格的 n、分子/分母、%、p、CI、单位
- [ ] 显著性一致性：p 值与 "significant/not significant" 表述一致
- [ ] 审查结论与稿件原文/方法学常识一致；没有为了凑数量硬报"可接受做法"
- [ ] 同一根因没有拆成多条 finding
- [ ] 没有编造稿件未报告的方法、数据、引文、注册号

## D. 交付

- [ ] `python3 "$SKILL/scripts/validate_result.py" --result /app/output/result.json --case /input/case.json`
      输出 `RESULT: PASS`（WARN 已逐条看过）
- [ ] `/app/output/result.json` 是合法 JSON、非空
- [ ] 若用 `build_result.py` 时出现 `.partial` 文件，确认已修好并删除/忽略它
- [ ] 没有把合成示例的输出当作正式案例结果

## 常见失败自查

| 症状 | 修法 |
|---|---|
| `quote is not a verbatim substring` | 回原段逐字复制；确认段落 id 没串段 |
| `confirmed fact_error requires a verbatim quote` | 补 quote，或把类型改成 evidence_gap/to_verify |
| `output_contract field X missing` | 在 draft 顶层加 X（从 case.json 的 output_contract 读要求） |
| `evidence_gap requires needed_evidence` | 补"作者需要报告什么" |
| `to_verify requires needed_evidence` | 补"需要什么证据才能确认" |
| `summary.overall=pass but findings non-empty` | 改 overall 为 issues，或删掉真正的缺陷 |
| `suggestion should be info/minor` | 把类型改成 evidence_gap/methodology_error 或降 severity |
