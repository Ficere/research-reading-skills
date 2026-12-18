# SUBMISSION — 阅读客户端｜证据锚定的科研论文阅读闭环

## 好任务

**面向的场景**：读论文时常见三个断点——把选区复制到另一个窗口提问会丢失页码/上下文；
答案找不到回原文的位置；批注和问答散落、会话结束就没了。本 Skill 面向「打开文献 →
定位段落 → 选中提问 → 保存带原文锚点的结论/批注 → 回看 → 导出交接」这一高频阅读
任务，要求每个结论都能一键回到物理页/印刷页、章节、段落块和原文片段。

**为什么值得做**：科研阅读的可信度取决于「对得上原文、留得下来、讲得清楚」。基础
Agent 往往能总结，但答案没有锚点、物理页与印刷页混淆、批注与原文分离。本 Skill 用
文档模型 + 选区上下文 + claim 级证据门禁 + 持久化状态 + 本地客户端，把阅读变成
可复核、可继续、可交接的工作流。

**明确不处理**：不联网检索/不补造文献，不把 Agent 推断写成原文事实，不替用户做
科学判断；扫描件无文本层需先 OCR，否则如实报 `input_error`。

## 好作品

- **入口** `SKILL.md`：frontmatter 中英文触发词；7 条不变量、Step 0–7 可复制命令、
  答案 JSON 规范、状态语义、输出契约、异常表与交付前自查。
- **脚本分工**（纯 Python 3 标准库）：
  - `probe_env.py`：PDF 引擎/工具/模块探测；
  - `read_case.py`：发现材料并建文档模型——页（物理页 + 页眉页脚识别的印刷页）、
    段落块（`block_id`、section、文本哈希）、文档哈希；写 `case_facts.json`、
    `docs_index.json`、`reading/state.json`；
  - `readerlib.py`：引文定位（单块/连续块）、选区、上下文、待答问题、Q&A 证据验证
    （claim 级锚点解析：selection / block+quote / quote）、批注、阅读位置、完整性校验；
  - `reader_cli.py`：`locate/select/context/question/pending/record-qa/annotate/
    position/list/status/verify`；错误 exit 2、JSON error、不写状态；
  - `reader_server.py`：本地阅读客户端 MVP（`http.server`，无外部依赖）——点击段落或
    段内选字创建选区、显示原文/位置/上下文、保存问题/批注/阅读位置、回看问答与日志；
    与 CLI 共用同一状态文件；接口 `/api/state`、`/api/doc`、`/api/select`、
    `/api/question`、`/api/annotate`、`/api/position`、`/api/health`；
  - `finalize.py`：重新验证所有锚点，导出 `reading_record.md/json`、`evidence_map.json`、
    `qa.json`、`annotations.json`、`doc_index.json`、`preserved_facts.json`、
    `change_log.json`、`uncertainties.json`、清单与 `result.json`（`case_id` +
    每个 `output_contract` 键；阅读契约 `status` + `run_status`）；
  - `selfcheck.py`：合成论文端到端 74 项断言（含真实本地服务器 round-trip、负例、
    扫描件 input_error、确定性、纯文本检查）。
- **状态即记录**：选区、问题、Q&A、批注、位置、事件都在 `reading/state.json`，CLI 与
  Web 客户端、导出共用；`verify` 重查每条引文是否仍在文档中。
- **可复用**：无案例硬编码；`reference/` 给出文档/状态 schema、锚点与问答政策、质量
  清单；换论文只改输入，合成输入与示例输出随包。

## 好效果

**实际做过的验证**（全部本地、合成自备论文，不涉及平台隐藏案例）：

1. `PYTHONDONTWRITEBYTECODE=1 python3 outputs/scripts/selfcheck.py --work work` →
   **`RESULT: PASS (74/74 checks)`**。合成论文 2 页（第 1 页题页无页码，第 2 页页脚
   印刷页 `1`），15 个块；内容为虚构的「氧梯度与硫酸盐还原」教学研究。
2. 全链路：`locate`（关键词/章节/物理页/印刷页/块）→ `select` 精确原文（SEL-001，
   page 2 / printed 1 / §3. Results / D1-B0009）→ `context`（选区+邻居+规则）→
   `question` Q-001 → 5 类非法回答（伪造引文、无证据 claim、answered 无 claims、未知
   选区、非法 status）全部 exit 2 且状态 sha 不变 → `record-qa` QA-001 answered（2 条
   claim，位置/章节/来源完整）→ SEL-002 + QA-002 `insufficient_evidence`（说明缺总碳
   矿化数据）→ `annotate` ANN-001 → `position` page 2 → `verify` ok。
3. 本地阅读客户端真实 round-trip：启动 `reader_server.py`，`GET /`（UI）、`GET
   /api/state`（2 选区）、`GET /api/doc`（15 块）、`POST /api/select`（SEL-003）、
   `POST /api/question`（Q-003 open）、`POST /api/annotate`（ANN-002）、`POST
   /api/position`（page 1）、非法选区返回 400 JSON；随后 CLI `pending` 看到 Q-003、
   `record-qa --question-id Q-003` 写入 QA-003，`verify` 仍 ok（3 选区/3 问答/2 批注/
   0 未决）。
4. 交付：`finalize --strict` → `status=answered`、`run_status=ok`；11 个文本文件；
   `reading_record.md` 含闭环勾选、文档表、选区原文、Q&A、claim 证据（`p.2 / printed 1
   · §3. Results`）、批注、限制；`reading_record.json` 3 QAs/3 selections/2 annotations/
   5 claims，动作全 true；`evidence_map.json` 5/5 claims verified；`result.json` 含
   `case_id` 与 5 个契约键，`claims` 每条带 kind/evidence/source_id/location/verified，
   `result.primary_answer=QA-003`；重复 finalize 字节一致。
5. 扫描件路径：空文本 PDF → `no_text_layer=true` → `finalize --strict` 退出 2，`status=
   input_error`、`run_status=partial`，`uncertainties` 含 `no_text_layer`，未编造原文。
6. `examples/example_output/` 为 selfcheck 真实产物（全文本，无 PDF/PNG）。

**尚未验证 / 限制**：

- 隐藏的 3 个固定案例与论文不可见（仅公开 `example-input.json` 与通用契约）；本地只在
  合成论文与自造材料验证。未在平台隐藏案例上运行，**无平台分数**。
- 本机无 `pdftotext`/PyMuPDF/pypdf：真实 PDF 抽取分支只做了代码路径与「无文本层 →
  input_error」验证，未用真实 PDF 跑过；DOCX 分支实现但未用真实 DOCX 测试。运行时
  依赖 `pdf-text-tool`/`ocr-tool`。
- 印刷页码识别是页眉/页脚启发式：复杂版式（双栏页脚、罗马数字前言、跨页表格）可能
  识别不到或识别错，此时记录 `printed_page=null` 或需 Agent 人工核对后写进
  `uncertainties.json`；物理页始终可靠。
- 选区上下文是固定窗口（默认 ±1 块）；长段落/跨页跨节问题的证据需要 Agent 用
  `block_id+quote` 显式锚定选区外材料，不能只靠选区。
- 本地 Web 界面是单页 MVP（点击/段内选字选区、问题/批注/日志），不做 PDF 原版式渲染
  （按解析后的页/段文本显示）；PDF 页图可用运行时 pdf-render 工具查看。
- 未做基础 Agent 对照打分：由平台在固定案例 × 3 次重复上产生。
