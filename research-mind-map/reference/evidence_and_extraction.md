# 证据挂接与材料抽取指南

## 从材料到节点

1. **先列结构**：用 `source_blocks.json` 按 `section` 分组、列出 `kind=heading`，
   确认章节（摘要/引言/方法/结果/讨论/局限/结论/附录，或实验方案/计划/会议议题）。
2. **抓核心问题**：研究问题/目标通常在引言末或摘要；找能直接回答「whether/what/how」
   的原句，建 `question` 节点。
3. **方法节点**：样本/材料、变量、分组与对照、流程步骤、仪器/参数/判定标准；数字和
   条件优先独立成节点并挂原文。
4. **证据/结果节点**：数字、比较、统计检验、图表编号；一条引文对应一个可核对事实。
5. **结论/意义节点**：作者明确写出的结论/局限/后续工作；不要替作者外推。
6. **局限/空白节点**：材料明确承认的局限用 `limitation`/`fact`；材料未报告但任务
   需要的内容用 `gap` + `note`（例如「未报告统计功效」「未做多季节采样」）。
7. **推断节点**：只有需要把多个证据合起来才能得出的判断才用 `inference`，并写
   `basis`（由哪些材料/节点推出），证据仍要挂原文前提。
8. **关系**：回看原文找语义连接词（because/led to/compared with/in contrast/previous
   studies/future work/limits），选择白名单类型；每条关系挂 1–2 条能支撑该连接的原句。
   找不到依据就不画（宁可写进 `open_questions`）。

## 引文规则

- 引文必须是**单个块**的连续原文子串（`source_blocks.json` 中该 `block_id` 的 `text`）。
- 允许的规范化：Unicode NFC、不换行空格转空格、连续空白折叠；大小写与标点保持原样。
- 不要用省略号拼接两个句子；跨句/跨块就写多条 `evidence`。
- 引文长度建议 8–260 字符：太短易误配，太长可能是整段搬运；抓能独立支撑节点的最短连续片段。
- 每个节点 1–3 条引文；重要数字/条件必须从材料原文出现（不要改写成不同单位或舍入）。
- 证据 `kind` 可标 `fact/summary/inference`，与节点 `status` 对应；`source/page/section`
  会在 `evidence_map.json` 自动补全，不要手写假页码。

## 覆盖（required_topics）

- `case.json` 给出的每个必覆盖主题都要在 `coverage` 中有条目：
  `{topic, status, node_ids}`；`covered` 必须给有效 `node_ids`。
- 主题没有材料依据时：`status: "partial"`（已有相邻内容）或 `"missing"`（完全未报告），
  并写 `note` 与 `uncertainties`；不能为了过关硬造节点或把无关节点挂上去。
- 没有 `required_topics` 时，在 `uncertainties` 说明覆盖为自拟，仍写 `coverage` 方便复核。

## 冲突与不确定

- 两处材料数字/结论不一致：两处都建节点并各挂证据，加 `conflicts` 关系，写进
  `uncertainties` 与 `open_questions`；不要静默选边或改数字。
- 模型/仪器/单位缺失：标 `gap` 或写入 `open_questions`，不补造。
- 材料是合成/教学示例（selfcheck）：在 `uncertainties` 明确标注，不冒充真实研究。

## 质量检查（节点/关系粒度）

- 节点是「概念/事实单元」，不是句子切分；一句话一个可核对事实。
- 同级节点长度相近、类型一致；一个分支下不要混「方法」和「结论」。
- 重复语义（同义词、缩写与全称）合并为一个节点，标签用材料中的主术语，其他写法放
  `summary` 或 `note`。
- 关系不重复（同一 `source-target-type` 只留一条）；层级关系用 `parent`，不要用
  `part_of` 关系重复表达同一层级。
- 可视性：根和一级分支优先，细节节点用短标签；规模 >40 节点时考虑拆主干/分支。
