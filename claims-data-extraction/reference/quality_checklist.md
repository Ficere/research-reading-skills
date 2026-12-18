# Quality checklist（评分维度 → 可勾选项）

题面 5 个维度：实际效果 40 / 使用增益 25 / 创新增益 15 / 可靠体验 10 / 生态贡献 10，
GitHub 公开链接 +5。下面是交付前逐条自检项。

## 实际效果（40）

- [ ] `/input/target-fields.json` 的每个 `field_id` 在 `field_results.json` 中**恰好一条**，
      没有漏、没有多造字段（`validate_fields.py` 的 `missing_field` / `unknown_field_id`）。
- [ ] 每个 `reported` 的值与原文**字面一致**：数值/单位/误差/统计量未被改写、合并、
      张冠李戴；跨页表格、图注、补充材料被当作同一字段表的不同来源处理。
- [ ] 每个 `reported` 有 verbatim quote，且 quote 能在索引里的**所引位置**解析
      （`validate_fields.py` 的 `quote_not_in_cited_location` / `quote_not_in_sources`）。
- [ ] 数值都带着它成立的条件：`experimental_condition`、`comparator`、`statistic`、
      时间点/剂量/组别；字段 spec 要求条件的没有缺（`missing_condition`）。
- [ ] 作者明确结论 / 限制条件 / 推测性表述被区分（`claim_kind`；推测语气没被写成事实）。
- [ ] `not_reported` 与 `extraction_failed` 分开；`not_reported` 的值是 `null` 不是 0；
      `source_conflict` 保留 `candidates` 而不是擅自选一个。
- [ ] 定位粒度足够第二个人独立抽查：`paragraph_id`/`table_id`+`row`/`page`/图注编号
      至少一个，最好同时有 `page`。
- [ ] 字段定义与抽取口径随结果提交：`field_results.json` + `extraction_report.md`
      （以及 `result.json.result.summary` 的统计），别人能按同一份字段表复跑。
- [ ] `result.json` 含 `case_id` 与 `output_contract` 的**全部**键（`status` 用
      `answered|partial|insufficient_evidence|input_error`，与真实覆盖一致）。

## 使用增益（25）

- [ ] 工作流可重复：同一论文、同一字段表重跑，输出结构稳定（脚本确定性；校验可重复）。
- [ ] 先定位后取值：每个字段先写"找什么"，再搜证据、读上下文、抄 quote，减少凭印象填写。
- [ ] 校验门禁能在交付前自动发现漏字段、假 quote、猜数、单位错、把缺失写成 0
      （见 `selfcheck.py` 的负例）。
- [ ] 运行成本可控：`index_sources.py` 一次建索引；搜索/校验均为本地纯文本、无网络依赖。

## 创新增益（15）

- [ ] 字段级证据定位：值、单位、条件、比较对象、quote 与位置在**同一条**结果里绑定。
- [ ] 四态状态机（reported / not_reported / source_conflict / extraction_failed）把
      "没报告""读失败""冲突"与"抽到了"分开，避免把推测或缺失当事实。
- [ ] 证据索引统一处理段落/表格行/单元格/图注与 PDF 页，并能验证引文（含空白归一化、
      表格跨列宽松匹配），而不是只靠模型自述。
- [ ] 数值有据检查：数值字段必须能在引文里找到数字，或显式标 `derived` + 公式。

## 可靠体验（10）

- [ ] `SKILL.md` 写清何时用/不用、输入输出契约、Step 0–5 命令可直接照抄。
- [ ] 异常处理：缺 `target-fields.json`、PDF 无文本层、未知 JSON 结构、表格跨页、
      单位缺失/冲突、预算不足 → 都有明确处置（见 `reference/extraction_protocol.md` §5）。
- [ ] 长文/多表论文能跑完：索引 + 逐字段检查，不依赖一次性把全文塞进上下文。
- [ ] 部分完成也能交付：每个字段先写诚实状态，`assemble.py` 仍产出合法 `result.json`。

## 生态贡献（10）

- [ ] 文档齐全：`SKILL.md`、`reference/field_schema.md`、`extraction_protocol.md`、
      `quality_checklist.md`、`field_sheet_template.json`。
- [ ] 资源可复用：脚本只依赖 Python 标准库（PDF 文本可选 pdftotext/pypdf/PyMuPDF），
      字段表/索引/校验与具体论文无关，换论文只需重做字段表与抽取。
- [ ] 可分享：`SUBMISSION.md` 三节 + 公开 GitHub 链接（`GITHUB_URL.txt` 第一行）。
- [ ] 对应真实高频需求：每一条数值/结论都带条件、单位、统计量与原文位置，可复核、可跨文献比较。
