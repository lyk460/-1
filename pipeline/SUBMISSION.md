# SUBMISSION

## 好任务

科研人员交给 Agent 的往往不是一道干净的编程题，而是一批原始表格加一句需求：缺失值和重复记录怎么处理、几个分组有没有差异、结果画成什么图、最后给一份能放进组会材料的说明。这类任务的真实形态是多步骤编排——导入数据、核对字段、清洗、统计、出图、写报告，每一步都依赖上一步产物，任何一步口径走偏，后面的数字和图形就整体失真。现有 Agent 的典型失败是：任务边界不清（不知读哪张表、算哪一列）、换一份同结构数据就跑不动、过程不可复核只剩结论和截图、清洗规则与行数变化说不清、失败后无法定位恢复只能从头再来。

本作品把「从原始表到可交回报告」的五段链做成可被 Agent 调用的 Skill：导入对齐字段、清洗保留审计、统计校验假设、可视化对齐数据、报告数字回填，每一步写检查点与变更记录，失败可定位、部分成果可保留。

## 好作品

交付一个确定性、可复核的多步骤分析 Skill（`SKILL.md` + `scripts/run_pipeline.py` 编排驱动 + 复用的 `clean_data.py`/`analyze.py`/`visualize.py`（numpy/scipy/matplotlib + 标准库 sqlite3/csv）+ 新增 `scripts/verify_chain.py` 链审计 + 模板 + 示例）。

**六段链**（每段消费上一段产物、写检查点与审计）：

1. **导入与字段对齐**：SQLite/CSV → 标准化 CSV + 推断字段映射（列、类型、缺失数）；多来源/字段名不一致可核对。
2. **清洗与异常**：精确重复去重（记录删除行数与主键）、缺失/异常标记；`change_log.jsonl` + `quality_report.json` 保留每条变更与行数影响。
3. **统计与假设校验**：Shapiro-Wilk 正态性、Levene 方差齐性；按设计选 t/ANOVA/Tukey/Kruskal/Dunn；效应量（d/η²/ε²/r）与 95% CI；多重比较校正；说明选择依据；group 列高基数给出核对提示。
4. **可视化与选型**：按数据×目的选图（柱/箱/散点/折线/直方/热图）；基线不截断、轴带单位、误差线写明 SD/SEM/CI、显著性星号来自真实检验、色盲友好配色；矢量 PDF + 300 dpi PNG。
5. **报告与数字回填**：报告从 `analysis.json` 回填实际数字——分组 n/mean/SD、检验方法与统计量/p、效应量与 95% CI、事后显著组、回归 r/slope/R²/CI——非硬编码，正文/表/图同源可回算。
6. **链审计（verify，咨询性）**：`verify_chain.py` 机械核对清洗行数=质量报告=分析、图件文件齐全、报告回填、result 结构，输出 `verify.json`（`all_pass` 与逐项 pass）。**审计只报告、不裁决**：检查不过不改主链 `status`、不进 `exceptions`；主链成败只由五个核心环节决定；审计脚本自身崩溃也不影响交付（记为 skipped）。

**输入**：`/input/case.json` + `task.md` + SQLite/CSV（及字典）。**输出**：`/app/output/` 下 `result.json`（`case_id` + `steps` 逐段状态 + `pipeline`（命令/版本）+ `verify` + `uncertainty`/`exceptions`）、`report.md`、`cleaned/`、`analysis/analysis.json`、`viz/figures/`、`verify.json`、`run.log`、`provenance.json`。**适用**：以字典为依据的表格数据多步分析。**不适用**：实验设计、统计方法创新、论文写作、图像后期美化。**硬约束**：不静默丢数据、先验假设再选方法、图与数据对齐、报告数字回填、链审计可复跑。

**调用**：读字典 → 写 `pipeline_plan.json` → `python3 scripts/run_pipeline.py --plan pipeline_plan.json --work-dir /app/work --out /app/output`（单命令跑完六段，含 verify；也可按 `SKILL.md` 逐段单跑调试）。

**异常处理**：空表/列缺失/类型不符、数据库连接失败、除零/零方差、导出失败/字体缺失/权限不足，均记录到对应检查点；中间段失败不抹除前段产物，`status=partial` 并点名失败环节（详见 `SKILL.md` 与 `examples/minimal_example.md`）。

## 好效果

相比基础 Agent 的「一次性脚本出结论」，本作品在相同数据、相同任务下提供可核验增益（以下为本地合成样例实际运行结果，非平台正式案例、未编造基准分数）：

- **编排**：六段真正在同一环境串通，每段检查点可定位；单命令即可端到端重跑。
- **正确性**：清洗规则与实际执行一致（行数变化可对账）；统计先验假设、图与数据对齐、报告数字与 `analysis.json` 同源。
- **报告回填**（本地验证）：分组样例报告回填 A/B/C 三组 n/mean/SD、one-way ANOVA 统计量=20.77/p=0.0011、η²=0.8558、Tukey 2 对显著；回归样例回填各变量 Pearson r(95% CI)、slope(95% CI)、R²、p——正文数字均来自计算 JSON，非硬编码。
- **链审计**：本地分组样例与回归样例 12 项检查全部 `all_pass: true`；空目录单独运行审计不崩溃、优雅报失败。
- **可靠性**：对空表、列缺失、类型不符、除零、编码错误、连接失败、权限不足分别识别处置；失败可定位恢复、部分成果保留。本地负向验证：坏列使 analyze 失败 → `status: partial` 由核心环节决定，`exceptions` 只含 analyze 的真实错误（审计检查不过仅以 `verify.all_pass: false` 记录在案，不污染异常、不再翻转状态）；坏输入使 import 失败 → `status: failed` 且仅记录一个环节。
- **可验证**：`run.log` 逐段状态、`change_log.jsonl`、`analysis.json`、`verify.json`、图件、`report.md` 可逐项回算，平台固定案例加载本 Skill 后即可与基础 Agent 对照。
