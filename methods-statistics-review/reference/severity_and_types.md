# 缺陷类型与严重度分级

> 严重度与缺陷性质相称是评分点之一：不要一律"重大缺陷"，也不要把硬伤写成建议。
> 类型决定证据要求；严重度决定优先级。二者都写进每条 finding。

## 类型（`type`）

| type | 定义 | 需要的证据 | 典型例子 |
|---|---|---|---|
| `fact_error` | 稿件内部事实/数值矛盾，或与给出材料冲突 | confirmed：`paragraph_id` + 逐字 quote（多处矛盾引关键句） | 摘要 p=0.06 vs 正文 p=0.006；正文 21/28(75%) vs 表 21/30(70%)；正文单位与表不符 |
| `statistical_error` | 统计方法用错或统计解释错误 | confirmed：quote 原文方法/结果句 | p=0.06 写 "significantly"；配对数据用独立 t 检验；多重比较未校正且影响主结论；把 OR 当 RR 解释 |
| `methodology_error` | 设计/偏倚控制缺陷（非纯统计） | confirmed：quote | 按入院顺序交替却称 randomized；主要终点由未盲主治医师判定；无对照却作因果结论；主终点事后更换 |
| `argument_gap` | 由结果到结论的推理跳跃/过度外推 | confirmed：quote 过度概括的结论句 | 60 例单中心准随机 → "effective for all patients / standard care" |
| `evidence_gap` | 判断所必需的信息**未被报告**（作者没报，不是做错） | 原句（若作者自述没做）或 `absent_evidence{searched,note}` + `needed_evidence` | 无样本量/效能计算；无失访/流程图；无混杂调整说明 |
| `reporting_gap` | 报告不完整/不规范，但方法本身未必错 | quote 或 `absent_evidence` | 未报 CI/精确 p 值/检验统计量；未说明 SD/SE；未报告亚组交互 |
| `norm_issue` | 报告规范/伦理/注册/数据可得性等规范问题 | confirmed：quote 或 `absent_evidence` | 无伦理批号/知情同意说明（视研究类型）；提及注册号但未报告方案偏离 |
| `suggestion` | 改进建议（非缺陷） | 位置/引文可选 | 建议补检验统计量与自由度；建议补敏感性分析；建议报告最小可检出效应 |
| `to_verify` | 现有材料无法确认，需作者/补充材料澄清 | `needed_evidence` + 位置/`absent_evidence` | 是否做了独立终点裁定；失访原因未知；是否预先注册 |

## 严重度（`severity`）

| severity | 定义 | 判定标准（满足其一） | 例子 |
|---|---|---|---|
| `critical` | 使主要结论/结果不可用 | 主结论被实质推翻或无法解释；关键数值错误改变方向/显著性；主终点被替换；研究实际无对照却作因果主结论 | 宣称 RCT 但实际非随机且主结论靠随机化成立；主结果分母/分子错到方向相反 |
| `major` | 实质削弱主结论/可信度，发表前须修正或加限制 | 影响主要结论的偏倚/统计错误/外推；核心信息未报告使主结论无法评估；数值矛盾改变解释 | 准随机却称随机；主要终点未盲；无效能计算且结论建立在 60 例上；摘要 p 值与正文矛盾；结论外推到所有患者 |
| `minor` | 局部问题，不改变主结论 | 报告完整性/一致性小问题；非主分析的统计细节；有限外推 | 未报检验统计量/自由度；未说明 SD/SE；未报精确 p；次要终点 CI 缺失 |
| `info` | 建议/说明，不是缺陷 | 可选改进；作者可采纳也可不采纳 | 建议补敏感性分析；建议报告最小可检出效应 |

## 校准规则（脚本会 WARN，人工必须判断）

1. `suggestion` 只能是 `info`/`minor`；写成 major/critical 说明你把"建议"当成了缺陷，
   要么改类型（如证据不足/方法错误），要么降严重度。
2. `to_verify` 不能在未确认前写 `critical`：它是"待确认"，不是"已成立硬伤"。
3. `evidence_gap` / `reporting_gap` 是"没报告"，不是"做错了"：只有当缺失信息让你
   **无法评估主结论** 时才升到 major；局部缺失多为 minor。
4. `norm_issue` 罕见 critical（除非伦理/注册造假影响可信度）。
5. 同一根因多处出现只算一条 finding（在 `issue` 里列多处位置），不要拆成多条刷数量。
6. 严重度取决于**对主结论的影响**，不是"错得多明显"：次要终点的小错不因"明显"
   升到 critical。

## "未报告" vs "做错了" 的判定流程

```
读到可能的点
  ├─ 原文有明确陈述/数值，且与内部或数据冲突、或与设计/统计规则冲突
  │     → confirmed + *_error（必须 quote）
  ├─ 原文有陈述，方法/推断可疑但需假设未报告的信息才能判断
  │     → to_verify（needed_evidence 写清需澄清什么）
  ├─ 原文没有任何相关陈述，但该信息是评估主结论所必需
  │     → evidence_gap / reporting_gap（absent_evidence + needed_evidence）
  └─ 原文缺失的只是可选的改进项
        → suggestion（info/minor）
```

## 可接受做法（不要当缺陷报）

- 单次预先设定的主检验不校正多重比较；多重比较有说明/分层主次。
- 因分布可疑而使用非参数检验（只要有说明或以稳健方法补充）。
- 小样本研究但方法/结论限定在探索性表述内（不写 "all patients"）。
- 主观结局无法完全设盲时，使用客观规则/独立评估者并报告为开放标签局限。
- 观察性研究只做关联表述、不做因果断言（即便未测某个潜在混杂，也可为 minor/suggestion）。
- 基线表使用 p 值（有争议但常见，不作为 major）。
- 使用常见共识定义/量表未逐条抄录。
- 未严格套用 CONSORT 清单但主要条目齐全。
- 报告 p<0.001 或 "not significant" 而缺精确 p：minor。
- 缺失数据比例很低（如 <5%）且做了完整病例分析并有说明。

## 输出优先级

`summary.overall`：有 critical/major → `issues`；只有 minor/info 或全为 to_verify →
`issues`（若含 confirmed minor）或 `needs_review`（全为待复核/无法确认）；无问题 →
`pass`。`revision_list`（若契约要求）按 finding 的 severity 排序：critical > major >
minor > info，同级别按影响面。
