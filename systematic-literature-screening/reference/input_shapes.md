# 输入形状与手工兜底

`discover_input.py` 递归扫描 `/input`，按字段别名识别题录、标准、检索式与输出契约。
隐藏/正式案例的 schema 未知，下面列出已支持形状与兜底写法。

## 1. 题录记录的识别

记录列表（list of dict）只要满足其一即被识别：

- 至少一条记录有 `title` 类字段（`title`、`article_title`、`title_text` 等），且带标题的记录
  占多数；
- 或至少两条记录同时有 `abstract` 与 `authors`/`doi`/`year`。

支持的容器位置：

- `case.json` 任意层级的列表；
- 父对象带 `source`/`database`/`name`/`label`/`export` 字段的分组
  （如 `exports: [{"source": "PubMed", "records": [...]}, ...]`）；
- 独立文件：`*.json`（顶层数组或对象内列表）、`*.jsonl`/`*.ndjson`、`*.csv`/`*.tsv`
  （表头含 title 列）。

字段别名（不区分大小写）：

| 规范字段 | 别名示例 |
|---|---|
| title | title, article_title, title_text |
| abstract | abstract, summary, abstract_text, abstractText |
| authors | authors, author, authorships, creator, author_list |
| year | year, pub_year, publication_year, pubdate, date, published |
| venue | venue, journal, container_title, journal_title, publication, source_name |
| doi | doi, digital_object_identifier |
| pmid | pmid, pubmed_id |
| arxiv | arxiv, arxiv_id, eprint |
| language | language, lang, language_code |
| type | type, publication_type, pub_type, study_type, article_type |
| id | id, record_id, rec_id, uid, key, citation_id, paper_id |
| tags | tags, keywords, mesh, labels, concepts |

原始行中的标量字段保存在记录 `raw` 中，证据可用 `raw.<字段名>` 引用。
`id` 缺失会生成 `R001`…；重复 id 会加导出来源后缀。

## 2. 标准识别

按以下键查找（大小写不敏感，递归）：`screening_criteria`、`eligibility_criteria`、
`inclusion_exclusion_criteria`、`selection_criteria`、`criteria`、`inclusion_exclusion`、
`pico_criteria`。

支持：

```json
"criteria": {
  "version": "v1",
  "inclusion": ["...", "..."],
  "exclusion": [{"id": "E1", "text": "..."}, "..."]
}
```

或顶层 `inclusion_criteria` / `exclusion_criteria`；或字符串（按行/编号拆分）。
未找到任何标准时会生成通用缺省标准并置 `fallback_defaults=true`——**必须查看
`task.md` 是否给了真实标准并替换**。

手工兜底（`$W/criteria.json`，字段含义）：

```json
{
  "version": "v1",
  "source_ref": "case.json#criteria",
  "fallback_defaults": false,
  "inclusion": [{"id": "I1", "text": "..."}],
  "exclusion": [{"id": "E1", "text": "..."}],
  "all": [{"id": "I1", "type": "include", "text": "..."}, {"id": "E1", "type": "exclude", "text": "..."}],
  "reason_codes": {"INC": "...", "REFER": "...", "E1": "..."},
  "hash": "<任意 sha256；脚本不依赖旧值，但请更新>"
}
```

## 3. 检索式识别

按 `database_queries`、`search_queries`、`queries_run`、`search_strategy`、`queries`、
`search_plan`、`search_protocol` 查找，归一化为
`{"id","query","source","fields","date_range","languages","executed","hits","filters","source_ref"}`。
支持字符串、字符串列表、`{数据库: 检索式}` 字典、对象列表。**没有就保持空**，协议写
"not specified in input"，不编造检索式。

## 4. 输出契约

`output_contract` / `outputs_contract` / `deliverable_contract` 支持 dict/list/str。
`audit_finalize.py` 按字段名关键词映射到交付物，若 spec 里写明文件名（如
`"deduplication_report.json"`）会复制一份以该文件名交付，并把字段写进 `result.json`。
未识别的字段落到 `result.json` 并在 `result.json.outputs` 标明映射。

## 5. 标准/意见 fixture 的处理

如果输入里带有两位标注者的意见（键名如 `opinions`、`annotators`、`judgments`、
`pass_A`/`pass_B`、`fixture`），把它们映射成 `decisions_A.json`/`decisions_B.json`：

- 保留 `record_id`、`decision`、`reason_code`、`evidence`、`note`、标注者 id；
- 缺 `criteria_version` 时补当前版本；缺 `criteria_met`/`evidence` 时可用
  `validate_decisions.py --lenient` 接受，但仲裁必须补逐字证据；
- 在 `run_notes.json` 记录「来源=输入 fixture，非答案，未直接采信」。
- 只有一方意见时，另一方由本 Skill 按当前标准独立完成。

## 6. 手工兜底的最小 `records_norm.json`

```json
{
  "case_id": "CASE-ID",
  "research_question": "……",
  "record_sources": [{"label": "PubMed", "path": "case.json#exports[0].records", "count": 9}],
  "count": 9,
  "records": [
    {"id": "R001", "title": "……", "abstract": "……", "authors": ["……"], "year": 2021,
     "venue": "……", "doi": "10.xxxx/yyy", "pmid": "", "arxiv": "", "language": "English",
     "type": "journal", "url": "", "tags": [], "raw": {},
     "source_exports": ["PubMed"], "source_refs": ["case.json#exports[0].records[0]"]}
  ],
  "snapshot_note": "finite snapshot; no live search"
}
```

写完后直接运行 `dedup.py`（它会读取 `records_norm.json`）。

## 7. 常见输入异常

| 现象 | 处理 |
|---|---|
| 记录列表里混有 dict 但不是题录（如方案/设备表） | 识别阈值（标题/摘要比例）会跳过；若误识别，手工重写 `records_norm.json` 并删除误识别项 |
| 同一条记录在不同 export 里 id 不同 | 正常：dedup 按 DOI/PMID/标题+作者合并；id 各自保留在 `merged_from` |
| 预印本与正式版年份差 1–2 年 | D4 合并，主记录优先正式版 |
| 标题近似但作者完全不同 | 不合并，列冲突，人工核对 |
| CSV 编码为 GBK | 用 `utf-8-sig` 读会替换坏字符；可先用 `iconv` 转码或改用记录原文字段，不要把乱码当证据 |
| PDF/DOCX 里的题录 | 先将其中的题录抄成 JSON/CSV 放入 `/input`（或在 `/app/work` 建 `records_norm.json`），记录来源定位写文件名+页码/段落；不要用 OCR 文本当逐字引文来源除非可定位 |
