# 质量清单（运行后 / 提交前）

## A. 流程是否真的跑通

- [ ] `discover_input.py` 找到全部题录来源；`RECORDS_TOTAL` 与输入实际条数一致（逐来源核对）。
- [ ] `criteria.json` 的纳入/排除标准来自输入（或已用 `task.md` 的真实标准替换默认）；
      `fallback_defaults=false` 或已在报告/`uncertainties` 中声明。
- [ ] `queries.json` 只含输入给出的检索式；没有编造库、日期、检索词。
- [ ] `dedup.py` 的合并组逐组能说出依据（D1–D4）；`possible_duplicates` 没有强行合并。
- [ ] `validate_decisions.py` 对 A、B 均 `RESULT: PASS`（全覆盖、理由码、逐字证据）。
- [ ] `conflicts.py` 对每条需要仲裁的分歧都有 `resolved` 或 `escalated`；无「多数票」。
- [ ] `audit_finalize.py` `FINALIZE: PASS`；`audit_log.closure_ok=true`、`all_current=true`。

## B. 每条记录

- [ ] 去重后每条题录恰好一条最终判定（`screening.json` 记录数 = 唯一题录数）。
- [ ] 排除的理由码是当前排除标准 id，且证据片段真实存在并触发该标准。
- [ ] 纳入列出满足的纳入标准 id，证据支持「人群 + 干预 + 结局 + 设计」。
- [ ] `refer` 有清晰 note（缺什么信息/为何不能定；是否升级人工）。
- [ ] 预印本/正式版合并后的主记录保留了两边来源；同 DOI 但标题矛盾已进人工清单。

## C. 计数与审计

- [ ] `identified = unique + duplicates_removed`。
- [ ] `unique = screened`。
- [ ] `screened = included + excluded + referred`。
- [ ] 每条判断有 `criteria_version` 且等于当前版本；旧版本判定不存在。
- [ ] 各阶段操作人、时间、依据文件写入 `audit_log.json`。

## D. 人工确认与诚实性

- [ ] `human_review.json` 列出全部 include、refer、升级分歧、未合并疑似重复、
      元数据冲突、仅凭标题判断项。
- [ ] `omissions.json` 写明「有限快照、无实时检索、无全球召回声明」。
- [ ] `result.json` 的 `uncertainties`/`missing_info`/`limitations` 与实际情况一致。
- [ ] 没有把预置答案/编造文献/虚构标注者写进任何文件；`status` 由脚本填写。

## E. 交付形态

- [ ] `/app/output` 下 14 个默认文件均存在且非空（或契约字段对应文件均非空）。
- [ ] `result.json` 含 `case_id` 与输入 `output_contract` 的每个字段。
- [ ] 所有输出是文本类；运行时若产生二进制（PDF/PNG/截图）只放在 `/app/work`，
      不要放进提交包。
- [ ] `screening.csv` 可被表格软件打开（UTF-8，逗号分隔；字段内引号已转义）。
- [ ] 若时间/预算临近上限：已保存「双人判定 + 仲裁/升级 + 审计」最小闭环，并在
      `limitations` 写清未完成部分。

## F. 常见失败模式（自检时对照）

| 症状 | 原因 | 修正 |
|---|---|---|
| `validation` 报 `ALL_RECORD_SCREENING violated` | 只筛了部分记录/改ID后没重导 | 对 `records_unique.json` 全部记录补齐/更新 |
| `CRITERIA_DRIFT` | 标准改了但只重判了部分或没改 `criteria_version` | 全量重判，版本号+1，保留变更记录 |
| `evidence quote not found` | 引文有意译/拼接/来自别的记录 | 回该记录逐字复制 |
| `reason_code ... not an exclusion criterion id` | 用了标准外理由或纳入理由 | 改用当前排除标准 id |
| `include decision must list ... criteria_met` | 纳入没写满足的纳入标准 | 填 `criteria_met`（当前纳入 id） |
| `... has no adjudication entry` | 有分歧没仲裁/没升级 | 写 `adjudications.json` 的 resolved 或 escalated |
| `X... evidence quote not verbatim` | 仲裁证据不是原文 | 从该记录复制逐字片段 |
| `unique=screened:False` | 最终判定缺记录 | 补齐 `decisions_final` 对应来源重跑 |
| 契约字段映射不对 | `output_contract` 形状特殊 | 手工复制文件为契约要求的名字，并在 `result.json` 加字段，记录到 `run_notes.json` |
