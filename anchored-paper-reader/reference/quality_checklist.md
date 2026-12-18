# 质量清单（对照题面评分维度）

## 实际效果（40）

- [ ] **任务完成度（15）**：在同一工作区走完「打开—定位—选中—提问—保存批注/结论—
      回看—导出」；交付可复核的 `reading_record.md/json` + 问答 + 批注 + 位置；
      不是只给一段摘要或建议。
- [ ] **结果正确性（15）**：答案对应当前页面/选中文本；每条 claim 的引文在原文中
      逐字存在；页码（物理/印刷）、段落 ID、章节定位准确；未报告的不写成事实；
      扫描件不被编造。
- [ ] **结果完整性（5）**：阅读动作（open/locate/select/ask/answer/annotate/save/
      review/export）与实际产物对应；文档表、选区原文、Q&A、claim 证据、批注、未决
      问题、不确定性齐全。
- [ ] **可核验性（5）**：每条结论 → 引文 + block_id + physical/printed page + section
      + source_id；`verify` 通过；`result.json` 含 `case_id` 与全部契约键；重复 finalize
      字节一致。

## 使用增益（25）

- [ ] **质量增益（15）**：选区上下文边界 + 证据门禁（无证据 claim 被拒）+ 精确引文
      校验 + 印刷页/物理页双定位，比基础 Agent 直接总结更可靠、更可核对。
- [ ] **效率增益（5）**：一条命令定位/选区/上下文/校验/导出；本地 Web 界面同处完成
      选区—提问—回看，无需复制到别的窗口、翻找页码、手工整理记录。
- [ ] **增益可验证性（5）**：`verify` + `evidence_map.json` + `selfcheck.py`（74 项，
      含真实本地服务器 round-trip）可复跑；Q&A 与批注可独立复核。

## 创新增益（15）

- [ ] **新增能力（5）**：选区上下文构造、答案与原文锚点绑定（claim 级证据）、
      阅读状态跨会话持久化（选区/问题/答案/批注/位置/事件）、本地客户端与 CLI 共用
      同一状态。
- [ ] **方法改进（5）**：物理页/印刷页双定位并处理题页无页码；跨连续块选区；待答
      问题 → 回答的异步闭环；错误操作不写状态；扫描件诚实 `input_error`。
- [ ] **创新证据（5）**：74 项合成端到端自检 + 本地 HTTP API round-trip + 负例
      （伪造引文/无证据 claim/坏状态/未知选区）+ 扫描件路径；与基础 Agent/复制粘贴
      阅读流程的边界在 `SUBMISSION.md` 对照说明。

## 可靠体验（10）

- [ ] **调用与易用性（3）**：frontmatter 中英文触发词；Step 0–7 可复制命令；每步预期
      输出；错误码表给修法；UI 有选区/问题/批注/阅读日志。
- [ ] **运行稳定性（4）**：纯标准库；PDF/DOCX/MD/TXT/HTML/JSON；原子写入；无外部
      依赖；重复 finalize 字节一致；900s 内可完成（先保存问答再迭代）。
- [ ] **异常处理（3）**：扫描件/无文本层、找不到材料、引文不匹配、无证据 claim、
      未知选区/问题、选区越界、页码越界、未决问题、端口占用均有识别与处置。

## 生态贡献（10）

- [ ] **文档完整性（3）**：SKILL.md + 3 份 reference + 合成输入 + 示例输出 + 自检；
      依赖、版本、路径、API、限制、维护信息齐全。
- [ ] **资源可复用性（4）**：文档模型/状态 schema 清楚；CLI + HTTP API + 可编辑 JSON；
      换论文只改输入；合成案例与 selfcheck 可直接复跑；公开 GitHub 目录。
- [ ] **分享推广价值（3）**：可迁移到论文精读、审稿、组会、文献综述、补充材料阅读；
      `GITHUB_URL.txt` 指向公开仓库目录（+5）。

## 提交前命令

```bash
PYTHONDONTWRITEBYTECODE=1 python3 /skills/weekly-skill/scripts/selfcheck.py --work /app/work
python3 /skills/weekly-skill/scripts/reader_cli.py verify --work /app/work
python3 /skills/weekly-skill/scripts/finalize.py --work /app/work --input /input --out /app/output --strict
```

- Skill 包只放文本；不要把 PDF/PNG/DOCX 等二进制放进提交包。
- 不伪造平台分数/隐藏案例；`roundEndAt` 为空表示长期开放。
