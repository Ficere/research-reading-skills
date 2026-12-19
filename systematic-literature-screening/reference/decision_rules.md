# 判定、去重、分歧与版本规则

本文件是 `SKILL.md` 的展开说明。脚本会强制其中可机检的部分；其余靠执行者严格遵守。

## 1. 理由码体系（与标准一一对应）

| 判定 | reason_code | criteria_met | 证据 | 说明 |
|---|---|---|---|---|
| `include` | `INC`（也可直接写纳入标准 id） | 必填，至少 1 个当前纳入标准 id | 至少 1 条逐字片段 | 纳入是**暂定**，需研究者确认 |
| `exclude` | 必须是一条当前**排除标准 id** | 空 | 至少 1 条逐字片段（触发该标准的片段） | 不得使用标准外代码（如「不相关」） |
| `refer` | `REFER` | 空 | 尽量给；无则必须有 `note` | 信息不足/标准冲突/分歧未决，交人工 |

理由码不另造词表，直接复用 `criteria.json` 中标准的 id（`E1`…、`I1`…）；每条的完整
文本在 `criteria.json` 与 `screening.csv` 的 `reason_text` 列中可查，第三方可对照标准复核。

## 2. 每条判断的证据要求

- `evidence` 是对象数组：`{"field": "<字段>", "quote": "<逐字片段>"}`。
- `field` 取 `title/abstract/authors/venue/year/language/doi/pmid/arxiv/url/type/tags/raw.<原字段>`。
- `quote` 必须出现在**该记录**的该字段中（精确或仅空白差异）；脚本 `validate_decisions.py`
  逐条检查，找不到就报错并拒收。
- 摘要为空：`{"field":"meta","quote":"abstract_missing"}` 只在该记录**确实没有摘要**时可用；
  若记录有摘要却用此 token 会被拒。
- 语言排除：`{"field":"language","quote":"<记录里的语言值>"}`。
- 一个判断可给多条证据，但每条都必须真实存在；不要拼接不同字段的句子。
- 禁止把「我根据常识认为」写进证据；证据只能来自题录本身。

## 3. 纳入/排除的边界处理

- **部分人群重叠**（如 ICU + 普通病房混合、ICU 亚组结果未报告）：信息足够按标准判；
  不能只看标题就纳入；信息不足 → `refer` 并在 note 写清缺 ICU 亚组比例/结果。
- **仅有摘要/仅有标题**：有摘要时按摘要判；无摘要且标题足以触发标准（如明确
  systematic review）可判并注明 `meta:abstract_missing`；标题也不足 → `refer`。
- **语言不符**：按协议语言限制（标准里写明）；用 `language` 字段做证据。
- **预印本/正式版**：去重合并后只判一次，以信息更全的正式版为主记录；来源保留在
  `source_exports`/`merged_from`。
- **同一研究多篇报告**：只有在证据支持同一研究时才合并（同 DOI/同标题+作者+年份）；
  不同结局/不同随访不是重复记录，按标准分别判断。
- **标准本身含糊**：不要自行加严/放宽；把歧义写进 `refer` 的 note 或 `run_notes.json`
  的 `uncertainties`，供研究者修订标准（修订后必须全量重判）。

## 4. 去重规则（`dedup.py`）

| 规则 | 触发 | 处理 |
|---|---|---|
| `D1_same_doi` | 两记录 DOI 相同（归一化后） | 合并；若标题无关且作者无交集，同时报 `metadata_conflict` |
| `D2_same_pmid` / `D2_same_arxiv` | 稳定标识符相同 | 合并 |
| `D3_same_title_author_year` | 标题相似度 ≥0.90 + 至少 1 位共同作者 + 年份相同/缺失 | 合并 |
| `D4_preprint_published_version` | D3 且年份差 ≤2，或一方为预印本/期刊来源线索 | 合并（版本关系） |
| `P_title_similar_author_overlap` | 相似度 0.78–0.90 + 共同作者 | **不合并**，列 `possible_duplicates` 交人工 |
| `P_same_title_author_year_gap` | D3 形状但年份差 >2 | **不合并**，交人工 |
| `C_same_title_different_authors` | 标题 ≥0.92 但作者完全不重叠 | **不合并**，报冲突 |
| 标题相似但无作者/年份证据 | — | 不合并 |

代表记录选择：优先有 DOI、有摘要、有 PMID、作者完整、正式发表版本、字段更全者；
被合并记录的来源导出与来源定位保留在 `merged_from` 与 `field_provenance`。

## 5. 双人筛选与分歧分类（`conflicts.py`）

- A、B 两轮必须独立：B 不得照抄 A 的判定或理由；输入自带两份意见时原样映射为 A/B。
- 分歧类型：
  - `decision_conflict`：一人纳入、一人排除（**实质分歧**，必须仲裁或升级）。
  - `include_vs_refer` / `exclude_vs_refer`：一方待定（必须仲裁或升级）。
  - `reason_code_conflict`：都排除但理由码不同（结果相同、依据不同；仲裁给唯一依据，
    或升级交人工核对；最终排除不变但须标 `reason_unresolved`）。
  - `missing_judgment`：一方没判（补齐/第二轮复核，必要时转人工）。
- 一致率只作描述（`agreement_rate`），**不用一致率高来跳过实质分歧**，也不用多数票替代仲裁。
- 仲裁 `resolved` 需要：`resolved_decision`、合法 `resolved_reason_code`、`rule_basis`
  （引用的标准 id）、逐字 `evidence`、`rationale`（解释为何是这条标准）。
- `escalated`：写清争议点（缺什么信息/两条标准如何冲突）；最终判定为 `refer`
  （`provenance=escalated`），进 `human_review.json`。
- 仲裁不得引入题录外的事实；需要全文信息时只能升级，不能假装看过全文。

## 6. 标准版本管理与回溯重判

- 当前版本号与哈希在 `criteria.json`（`version`、`hash`）；每份判定文件都带
  `criteria_version`。`validate_decisions.py` 对版本不符直接报 `CRITERIA_DRIFT` 并列出
  需重判记录；`audit_finalize.py` 的 `version_audit.all_current` 必须为 true。
- 标准修改流程：更新 `criteria.json`（版本+1，保留变更记录）→ 重判**全部**记录（A/B 两轮）
  → 重新分歧/仲裁 → 重跑审计。旧版本判定不得与新版本混用。
- 变更写入 `run_notes.json.change_records` 或由审计自动记录 `criteria_version` 与哈希。

## 7. 人工最终确认与待复核条件

以下必须进入 `human_review.json`，模型输出只能算待复核建议：

- 全部 `include` 记录（研究者确认最终纳入）；
- 全部 `refer` 与 `escalated` 分歧；
- 未合并的 `possible_duplicates`、`metadata_conflicts`；
- 仅凭标题/缺摘要作出的判断；
- 标准缺省（`fallback_defaults=true`）或用默认标准筛选的全部结论；
- 输入提供的冲突意见 fixture（作为待仲裁输入，不作答案）。

## 8. 什么不算错误

- 中性描述、标准的合理不同措辞、等义的理由码文本不构成错误；
- 纳入/排除依据正确但 note 较简略不构成错误；
- 一条记录有多条证据、证据跨多个字段不构成错误（只要每条逐字存在）；
- 一致率高低本身不评分；被正确转人工的记录不因「未定」而算错。
