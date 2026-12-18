# 质量清单（对照题面评分维度）

## 实际效果（40）

- [ ] **任务完成度（15）**：理解导图用途/读者/材料范围，交付可打开、可读、可编辑的导图
      与必要说明（JSON/SVG/HTML/MD/Mermaid/OPML + 证据映射/审计）。
- [ ] **结果正确性（15）**：节点内容忠于材料；关系方向正确；每个节点和关系有精确原文
      引文；没有材料中不存在的连接；数字/条件/术语与原文一致；推断/空白有标记。
- [ ] **结果完整性（5）**：覆盖 `required_topics` 和材料主要分支（问题/方法/证据/结论/
      局限/任务/风险），有必要的层级分支和证据；`evidence_map` 覆盖全部节点与关系。
- [ ] **结果可核验性（5）**：每个关键节点/关系能回到 source/page/section/block；
      `all_evidence_verified=true`；`result.json` 含 `case_id` + 全部契约键；可复跑。

## 使用增益（25）

- [ ] **质量增益（15）**：源块索引 + 证据门禁 + 覆盖/重复/孤儿/环检查，使导图比基础
      Agent 的「凭记忆总结」更完整、更少无依据连接、更容易核对。
- [ ] **效率增益（5）**：一条命令建索引、校验、渲染多视图、交付；无需手工查页码/
      抄引文/排版；改模型即重渲染所有视图。
- [ ] **增益可验证性（5）**：`issues.json`/`audit_report.md`/`evidence_map.json`/
      `selfcheck.py`（69 项）可复跑；合成案例前后对比可复核，不造假分。

## 创新增益（15）

- [ ] **新增能力（5）**：块级引文验证 + 状态语义（fact/summary/inference/gap）+ 有向
      关系证据 + 可编辑多格式导出 + 可视化预览的闭环。
- [ ] **方法改进（5）**：层级（parent）与语义（relations）分离；推断需 basis、空白需
      note；覆盖清单门禁；任务/案例/材料三级证据角色警告（防只用题面凑证据）。
- [ ] **创新证据（5）**：确定性 SVG 布局（树 + 跨关系箭头 + 图例 + 状态线型）、
      「验证→渲染→交付门禁」、合成案例自检与负例测试；与基础 Agent/通用导图工具差异
      可在 `SUBMISSION.md` 对照说明。

## 可靠体验（10）

- [ ] **调用与易用性（3）**：frontmatter 中英文触发词；Step 0–5 命令可直接复制；每步有
      预期输出；错误码表给出修法。
- [ ] **运行稳定性（4）**：纯 Python 标准库；PDF/DOCX/MD/HTML/JSON 抽取；确定性输出；
      重复 finalize 字节一致；大材料按章节处理；900s 内可完成。
- [ ] **异常处理（3）**：材料缺失、扫描 PDF、引文不匹配、节点爆炸、必覆盖主题未覆盖、
      材料冲突、无检查清单都有明确处置与 partial 说明。

## 生态贡献（10）

- [ ] **文档完整性（3）**：SKILL.md + 3 份 reference + 合成输入 + 示例输出 + 自检脚本；
      依赖、版本、路径、限制、维护信息齐全。
- [ ] **资源可复用性（4）**：脚本无案例硬编码；JSON schema 清楚；示例与 selfcheck 可
      直接复跑；公开 GitHub 目录可浏览。
- [ ] **分享推广价值（3）**：可迁移到论文阅读、综述、实验方案、项目计划、会议纪要、
      概念体系；`GITHUB_URL.txt` 指向公开仓库目录（+5）。

## 提交前命令

```bash
PYTHONDONTWRITEBYTECODE=1 python3 /skills/weekly-skill/scripts/selfcheck.py --work /app/work
python3 /skills/weekly-skill/scripts/validate_map.py --work /app/work
python3 /skills/weekly-skill/scripts/finalize.py --work /app/work --input /input --out /app/output --strict
```

- Skill 包只放文本（.md/.json/.py/.svg/.mmd/.opml/.html 等）；不要把 png/pdf/docx 放进提交包。
- 不伪造平台分数/隐藏案例；`roundEndAt` 为空表示长期开放。
