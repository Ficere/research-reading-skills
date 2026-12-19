# SUBMISSION — 系统性文献检索与纳排筛选：找到文献，也保留筛选依据

## 好任务

**真实问题**：系统综述的结论要能被别人照着走一遍——检索式在哪个库、限定哪些字段、
覆盖到哪天；哪些记录因重复被合并、依据是什么；每条记录按哪一版标准被纳入、排除或转人工；
两位标注者不一致时谁仲裁、依据哪条标准；每一步的条目数能否首尾对上。实际工作常在这些
衔接处坏掉：标准中途口头修改但早期记录没回改，排除理由只写「不相关」，预印本与正式版被
算成两篇，相似的标题被误合并，分歧被搁置最后按一人的意见定稿，审稿人问「为什么从 1832
条变成 47 条」时答不出来。

**为什么值得做**：这个任务高频、可检查、可评价。把「协议与版本化标准 → 有依据去重 →
全量双人纳排（理由码 + 逐字证据）→ 分歧分类与仲裁 → 计数闭合审计 → 待人工确认」固化
成可复跑流程，研究者能复核每条判断，也能在标准变更后安全地全量重判；平台用固定 3 案例、
基础 Agent vs 加载 Skill 的对照来评效果与增益。

**边界**：只做题录（标题/摘要）层面的检索协议、去重、纳排、双人分歧、审计与人工确认；
不做全文精读质量评价、数据提取、Meta 分析、论文写作，不替代研究者作最终科学判断；只处理
给定有限快照，不实时联网检索、不声称全球召回、不虚构人工复核。

## 好作品

**入口**：`SKILL.md`（合法 `name`/`description` frontmatter；不可违反规则、运行契约、
Step 0–7 流程、异常处置、限制），读完即可独立照做。

**文件分工**（22 个文本文件，约 120 KB，无二进制/符号链接）：

| 路径 | 作用 |
|---|---|
| `SKILL.md` | 主流程、硬规则、输出契约与异常处理 |
| `scripts/sclib.py` | DOI/PMID/标题/作者归一化、逐字引文匹配、JSON/CSV 工具 |
| `scripts/discover_input.py` | 递归识别题录（多库 exports/JSONL/CSV）、标准、检索式、输出契约 |
| `scripts/dedup.py` | D1 同 DOI、D2 同 PMID/arXiv、D3 标题+作者+年份、D4 预印本/正式版；相似但证据不足**不合并**，报 possible/conflict |
| `scripts/validate_decisions.py` | 单标注者门禁：全覆盖、标准版本、理由码、纳入标准、逐字证据、abstract_missing 状态 |
| `scripts/conflicts.py` | A/B 分歧分类（decision/reason/missing）、仲裁校验、升级项转 `refer`、生成最终判定 |
| `scripts/audit_finalize.py` | 计数闭合、版本审计、生成协议/记录/报告/证据/人工清单与 `result.json`、契约映射 |
| `scripts/selfcheck.py` | 合成案例端到端 + 12 个负例/边界检查 |
| `reference/decision_rules.md` | 理由码体系、证据要求、去重/分歧/版本规则、人工确认政策 |
| `reference/input_shapes.md` | 支持的输入形状、字段别名、手工兜底与异常 |
| `reference/output_contract.md` | 14 个交付物与 `result.json`/`audit_log.json` 字段 |
| `reference/quality_checklist.md` | 运行后/提交前质量清单与失败模式对照 |
| `templates/*.json` | 判定、仲裁、运行备注、题录兜底模板 |
| `examples/` | 合成案例输入与真实运行得到的示例输出（明确标注示例，非正式答案） |

**关键设计（逐条对照评分点）**：

- **标准版本与回溯重判**：`criteria.json` 带 version/hash；每份判定带 `criteria_version`；
  版本不一致直接 `CRITERIA_DRIFT` 拒收并列出待重判记录；`audit_log.version_audit.all_current`
  进总门禁；标准一改必须全量重判并留变更记录。
- **理由码体系**：理由码就是当前标准 id（E1…/I1…）+ `INC`/`REFER`，不另造模糊词；
  `reason_text` 与 criteria 文本一起进表格；每行可回查标准条文。
- **逐字证据**：`validate_decisions.py` 对该记录的标题/摘要/元数据/raw 字段逐条做精确或
  空白归一化匹配，伪造/改写/跨字段拼接一律拒收；`abstract_missing` 只在确实无摘要时可用。
- **去重保留依据**：聚类带规则、逐对证据（DOI/PMID、标题相似度、共同作者键、年份、来源）、
  代表选择理由与被合并字段来源；相似标题无足够证据时只列入 `possible_duplicates` 交人工；
  同 DOI 标题矛盾报 `metadata_conflicts`。
- **双人独立 + 不按多数**：两轮判定各自校验；`conflicts.py` 分类并强制每条实质分歧
  `resolved`（决定+理由码+规则依据+逐字证据+理由）或 `escalated`（最终 `refer` 进人工）；
  一致率只作描述。
- **审计与计数闭合**：识别=唯一+移除、唯一=已筛、已筛=纳入+排除+转人工全部由脚本重算并
  进 `audit_log.json`（6 阶段、操作人、时间、依据文件）；`result.json.counts.closes`。
- **人工最终确认**：全部 include 为暂定、全部 refer/升级分歧、未合并疑似重复、元数据冲突、
  缺摘要仅标题判断均进 `human_review.json`；`omissions.json` 写明有限快照/无实时检索/
  无全球召回声明。
- **输入自带冲突意见**：按标注者输入映射为 A/B（`--lenient` 校验缺证据项），逐条仲裁；
  标注为 fixture 的意见不是答案，不直接采信。
- **契约与可复用**：无案例硬编码；`output_contract` 字段按关键词映射并复制目标文件；
  输入 schema 不固定时由 Agent 按 `reference/input_shapes.md` 手工写 `records_norm.json`
  兜底；脚本只依赖 Python 3 标准库，换综述主题/库/记录数可复用。

**最小调用示例**（合成，非正式案例）：

```bash
SKILL=/skills/weekly-skill; W=/app/work; O=/app/output; I=/input
mkdir -p "$W" "$O"
python3 "$SKILL/scripts/discover_input.py" --input "$I" --work "$W"
python3 "$SKILL/scripts/dedup.py" --work "$W"
# 读 records_unique.json + criteria.json → 写 work/decisions_A.json、decisions_B.json
python3 "$SKILL/scripts/validate_decisions.py" --work "$W" --decisions decisions_A.json
python3 "$SKILL/scripts/validate_decisions.py" --work "$W" --decisions decisions_B.json
python3 "$SKILL/scripts/conflicts.py" --work "$W" --a screen_A.json --b screen_B.json
# 读 conflicts.json → 写 work/adjudications.json（resolved 或 escalated）
python3 "$SKILL/scripts/conflicts.py" --work "$W" --a screen_A.json --b screen_B.json --adjudications adjudications.json
python3 "$SKILL/scripts/audit_finalize.py" --input "$I" --work "$W" --output "$O"
```

`examples/synthetic_case/` 与 `examples/example_output/` 演示完整输入输出（`case_id=SELF-SCREEN-01`，
**仅为示例**）；复现：`python3 scripts/selfcheck.py --work /tmp/screen-selfcheck`。

## 好效果

**本地真实执行证据（合成自备案例，不涉及任何隐藏/正式案例）**：

1. `python3 scripts/selfcheck.py --work work` → **`RESULT: PASS (35/35 checks)`**：
   - 识别：2 个导出源 11 条原始记录、4 条纳入标准/6 条排除标准（v1）、2 条检索式；
   - 去重：11→9（移除 2）；`R001+R007` 按同 DOI 合并；`R003+R008`（正式版+medRxiv 预印本）
     按 `D4_preprint_published_version` 合并并保留两边来源；`R005` 与 `R010` 标题相似度 0.87、
     有共同作者但年份差 3 → **不合并**、进 `possible_duplicates`；
   - 双人筛选：A 4 纳入/5 排除，B 3 纳入/6 排除，均 `VALIDATE PASS`；2 处分歧
     （1 处 `reason_code_conflict` 由仲裁定为 E4、1 处 `decision_conflict` 升级人工）；
     一致率 0.7778；最终 3 纳入 / 5 排除 / 1 转人工，计数 11=9+2、9=3+5+1 闭合；
   - 审计：6 个阶段（含操作人、时间、依据文件）、`closure_ok=true`、`all_current=true`；
     14 个交付物非空；`result.json` 含 case_id、status、counts、included_records、sources、
     uncertainties、missing_info、change_records；
   - **负例 12 项**全部命中预期：伪造引文、漏记录、标准版本漂移、标准外理由码、有摘要却用
     `abstract_missing`、缺仲裁、少一条仲裁、空 `criteria_met`（lenient 警告）、篡改计数
     （`unique=screened:False` 且 `FINALIZE` 失败）、外部无证据意见 lenient 通过、
     `output_contract` 字段映射与文件复制。
2. **确定性**：同一组输入重复运行，去重/校验/审计输出一致（除时间戳）；所有计数由脚本从
   题录与判定重算，不靠手写。
3. **可回查**：`screening.csv`/`screening.json` 每条含理由码+理由文本+逐字证据+来源导出；
   随机抽取证据能在原始 `case.json` 的记录字段中逐字找到（脚本已逐一校验）。

**尚未验证 / 限制（如实说明）**：

- 未在平台 3 个固定隐藏案例（含真实 9 篇论文与 search09 的 fixture 意见）上运行，
  **没有平台分数**；本报告不含任何 benchmark 分数；
- 未做本地基础 Agent vs Skill Agent 对照——该对照由平台在固定案例 × 3 次重复上产生；
- 输入 schema 未知：若题录/标准嵌在非常规结构或 PDF/DOCX 里，`discover_input.py` 可能漏识别，
  需按 `reference/input_shapes.md` 手工写 `records_norm.json`（SKILL 已写明检查点）；
- 标准文本若是自由散文而非条目列表，`discover_input.py` 可能只抓到部分条目，需人工补全
  标准后再重跑（报告中会标 `fallback_defaults`/`uncertainties`）；
- 判定是模型在标题/摘要层面的判断，需要研究者最终确认；仲裁只依据题录，不代替全文阅读；
- 不联网、不执行真实数据库检索；`search_log.json` 明确记录 `live_search_performed=false`。
