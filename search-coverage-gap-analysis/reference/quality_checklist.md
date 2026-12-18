# 质量清单（对照评分维度）

| 维度 | 评分点 | 本 Skill 的落点 | 复核方式 |
|---|---|---|---|
| 实际效果·任务完成度 | 针对给定参考集完成“算覆盖—列漏检—做补检”闭环 | `ingest→refset→coverage→gaps→supplement→export` 全链路；`coverage_report.md` 含各状态覆盖、逐条漏检、补检迭代与停止判定 | `selfcheck.py` 76 项；`coverage_report.md` |
| 实际效果·正确性 | 覆盖率算得对、漏检归因成立、参考集与命中记录如实使用 | 独立冻结分母；命中必须指向真实记录；重算校验；人工裁决/override；`time_window`/`field`/`term`/`source`/`identifier` 规则带证据 | `validate.py` 重算；合成案例 60%→80% |
| 实际效果·完整性 | 逐条覆盖所有未命中并把遗漏类型分全 | 每状态每条漏检均分类（不把未命中删掉）；7 类；不可用/排除单列；`resolved_later` 保留暂态漏检 | `attribution.json`、`misses.json`、报告 §5 |
| 实际效果·可核验性 | 参考集、逐条命中、补检记录、结论可独立复算 | `reference_set.sha256`、`hit_matrix.json`、`coverage.json`（分子/分母/公式）、`evidence.json`、`supplement_log.json`；校验器从 `inputs.json` 重算 | `validate.py`；任意人可重跑 |
| 使用增益·质量 | 同参考集/预算下比基础 Agent 更可信的覆盖率、更少遗漏 | 分母不被结果污染；补检按新增记录算边际收益；漏检有可操作下一步；停止规则避免补检空转 | 平台对照；合成示例 |
| 使用增益·效率 | 减少逐条比对、重复补检、二次核对 | 自动归一化 26 条记录/4 查询/2 状态；自动归因；查询/记录/状态一次解析；`coverage_report.md` 直接可读 | 命令流程（Step 1–6） |
| 使用增益·可验证性 | 同参考集对照证明遗漏下降 | 各状态覆盖表 + 补检迭代表（`x.x% → y.y%`、added_records/added_hits/marginal_hit_rate）；平台做基础 Agent/Skill 对照 | 报告 §4/§6；`coverage.json` |
| 创新增益·新增能力 | 参考集对齐、漏检归因、定向补检 | 冻结分母+去重+不可用处理；命中证据链（identifier/title_fuzzy/adjudicated）；规则化归因+override；补检边际收益+停止判据；建议查询按类别生成 | `reference/method.md` |
| 创新增益·方法改进 | 覆盖口径、分类体系、补检触发规则 | 累计状态语义与首命中归因；7 类漏检证据模板；`no new records ⇒ no coverage gain`；停止规则 5 条；未执行计划与已执行区分 | 负例（伪造 hit、泛泛归因、补检假增益、未执行写成已执行） |
| 创新增益·证据 | 证明价值与边界 | 负例列表 + `status.json` 限制；`remote_search_performed:false`；不在无记录时声称覆盖 | `selfcheck.py` 负例段 |
| 可靠体验·调用/易用 | 正确触发、按说明从参考集跑到报告 | 中英文 description 触发词；Step 0–8 可复制命令；每步输出与核对点 | `SKILL.md` |
| 可靠体验·稳定 | 不同规模参考集/数据源/重复运行一致 | 纯标准库、确定性输出、任意 schema 自动/映射；`selfcheck` 重复可复现 | `selfcheck.py` |
| 可靠体验·异常 | 撤稿/重复记录/无法获取/标识冲突/来源超时等 | 不可用单列；去重合并+冲突标记；无效标识符归因；空结果查询列入 `status`；缺 state 告警；override 校验 | `status.json`、`reference_set.duplicate_groups` |
| 生态贡献·文档 | 参考集来源、覆盖率口径、漏检分类、补检流程与限制齐全 | `SKILL.md`、`reference/` 4 篇、4 个模板、`examples/`、报告模板化输出 | 文件清单 |
| 生态贡献·可复用 | 参考集模板、命中矩阵、分类表、脚本可复用 | 参数化 `--input/--work/--outputs`；`reference_candidates.template.json`；`mapping.json`；任意 `output_contract`；无案例硬编码 | README/示例 |
| 生态贡献·分享 | 可分享的覆盖率报告范式与漏检治理经验 | 方法口径文档、归因证据 schema、门禁与负例、停止规则 | `reference/` |
| GitHub 公开链接 | 5 分 | `GITHUB_URL.txt` 指向公开仓库目录 | 未登录可打开 |

## 提交前自查

```bash
python3 scripts/selfcheck.py --work /tmp/search-selfcheck   # RESULT: PASS (76/76)
python3 scripts/validate.py --work /app/work --outputs /app/output
# 确认 outputs 只有文本、无凭据；report 中的数字与 result.json 一致；remote_search_performed=false
```
