# SUBMISSION

## 好任务

科研人员交给 Agent 的往往不是一道干净的编程题，而是一批原始表格加一句需求：缺失值和重复记录怎么处理、几个分组有没有差异、结果画成什么图、最后给一份能放进组会材料的说明。这类任务的真实形态是多步骤编排——导入数据、核对字段、清洗、统计、出图、写报告，每一步都依赖上一步产物，任何一步口径走偏，后面的数字和图形就整体失真。现有 Agent 的典型失败是：任务边界不清（不知读哪张表、算哪一列）、换一份同结构数据就跑不动、过程不可复核只剩结论和截图、清洗规则与行数变化说不清、失败后无法定位恢复只能从头再来。

本作品把「从原始表到可交回报告」的五段链做成可被 Agent 调用的 Skill：导入对齐字段、清洗保留审计、统计校验假设、可视化对齐数据、报告数字回填，每一步写检查点与变更记录，失败可定位、部分成果可保留。

## 好作品

交付一个确定性、可复核的多步骤分析 Skill（`SKILL.md` + `scripts/run_pipeline.py` 编排驱动 + 复用的 `clean_data.py`/`analyze.py`/`visualize.py`（numpy/scipy/matplotlib + 标准库 sqlite3/csv）+ 手动诊断工具 `scripts/verify_chain.py` + 模板 + 示例）。

**五段链**（每段消费上一段产物、写检查点与审计）：

0. **计划自动推断（v5，默认路径）**：`--data` 直接给出原始文件即可——驱动从数据本身分类每列（字典 role 优先），选择分析形态并生成配套图组：文本 2–12 个不同值或类标签整数（如 class 1/2/3）→ 分组比较（箱/提琴图）；否则数值列 ≥2 → 回归（目标列=字典 target 或末位数值列，相关热图 + 散点 + 直方图）；测量值如 age=3/7/28/56/90 **不会**被误判为类别。推断出的每个选择与理由写入 `pipeline_plan.resolved.json`，显式 plan 任意段可覆盖推断。
1. **导入与字段对齐**：SQLite/CSV → 标准化 CSV + 推断字段映射（列、类型、缺失数）；多来源/字段名不一致可核对。
2. **清洗与异常**：精确重复去重（记录删除行数与主键）、缺失/异常标记；`change_log.jsonl` + `quality_report.json` 保留每条变更与行数影响。
3. **统计与假设校验**：Shapiro-Wilk 正态性、Levene 方差齐性；按设计选 t/ANOVA/Tukey/Kruskal/Dunn；效应量（d/η²/ε²/r）与 95% CI；多重比较校正；说明选择依据；group 列高基数给出核对提示。**回归形态除逐预测子拟合外，新增完整多元 OLS**（v5）：整体 F/p、R²/调整 R²、RMSE、系数 SE/t/p/CI、标准化 β、VIF、零方差预测子排除、秩不足结构化 NOT_ESTIMABLE；拟合模型保留供预测/情景使用。
3.5. **案例问答**（v5）：案例携带 `questions`/`scenario` 时，逐问从已计算产物回答——组间差异（检验+效应量）、相关（r+95% CI+p+n，注明观察性关联非因果）、基于拟合 OLS 的预测（**超出观测范围的外推明确标注**，未指定的预测子按均值保持并点名）、正态性（Shapiro-Wilk，注明仅为诊断）、数据质量（缺失/重复/离群）。**不能映射到列或计算结果的问题标记 unsupported 并给原因，绝不编造**（本地验证：「明年市场价格会涨多少」正确标记 unsupported）。
4. **可视化与选型**：按数据×目的选图（柱/箱/散点/折线/直方/热图）；基线不截断、轴带单位、误差线写明 SD/SEM/CI、显著性星号来自真实检验、色盲友好配色；**相关热图用以 0 为中心的发散色标（RdBu_r，v5）**；矢量 PDF + 300 dpi PNG。
5. **报告与数字回填**：报告从 `analysis.json` 回填实际数字——分组 n/mean/SD、检验方法与统计量/p、效应量与 95% CI、事后显著组、回归 r/slope/R²/CI、**多元 OLS 系数表与 VIF 警告**、**问答节（含 unsupported 原因）**——非硬编码，正文/表/图同源可回算；**design_origin（auto/explicit）记入 result.json 并在报告「人工确认项」中点名自动设计**。
6. **契约合规**（v5）：`output_contract` 必填字段从本次实际产物填充进 `result.json`；无法填充的列入 `contract_compliance.required_fields_unpopulated`，绝不伪造（本地验证：不存在的字段如实列入）。
7. **证据链内建（不额外跑审计）**：可核验性由各段自身产物承担——`change_log.jsonl` + `quality_report.json`（清洗行数/规则）、`analysis.json`（统计）、输入哈希/脚本版本/命令（`result.json.pipeline`）、`run.log`（逐段状态）。`verify_chain.py` 仅作**手动诊断**：怀疑某数字不符时才手工跑一次定位，不进自动链、不增加失败点。

**输入**：`/input/case.json` + `task.md` + SQLite/CSV（及字典）。**输出**：`/app/output/` 下 `result.json`（`case_id` + 案例 `output_contract` 全部必填字段 + `steps` 逐段状态 + `pipeline`（命令/版本）+ `uncertainty`/`exceptions`）、`report.md`、`cleaned/`、`analysis/analysis.json`、`viz/figures/`、`run.log`。**适用**：以字典为依据的表格数据多步分析。**不适用**：实验设计、统计方法创新、论文写作、图像后期美化。**硬约束**：不静默丢数据、先验假设再选方法、图与数据对齐、报告数字回填、契约字段逐项核对。

**调用**：读字典与 `output_contract` → `python3 scripts/run_pipeline.py --data raw/<file> --work-dir /app/work --out /app/output`（**默认：推断计划并单命令跑完五段**；需要指定比较时改写 `pipeline_plan.json` 并用 `--plan` 覆盖；也可按 `SKILL.md` 逐段单跑调试）。

**异常处理**：空表/列缺失/类型不符、数据库连接失败、除零/零方差、导出失败/字体缺失/权限不足，均记录到对应检查点；中间段失败不抹除前段产物，`status=partial` 并点名失败环节（详见 `SKILL.md` 与 `examples/minimal_example.md`）。

## 好效果

相比基础 Agent 的「一次性脚本出结论」，本作品在相同数据、相同任务下提供可核验增益（以下为本地合成样例实际运行结果，非平台正式案例、未编造基准分数）：

- **编排**：五段真正在同一环境串通，每段检查点可定位；单命令即可端到端重跑（输入哈希、脚本版本、命令记录在 `result.json.pipeline`）。
- **计划自动推断（v5 本地验证）**：对三种数据形态全部一次成功且形态判定正确——Concrete 类（回归）：target=strength、热图+散点+直方图，age=3/7/28/56/90 未被误判为类别；Iris 类（文本类别）：group=species、箱图+提琴图，ANOVA p=1.2e-45；Wine 类（整数类别 1/2/3）：group=class、6 个变量的分组分析；三个案例的 6 个检查点（含 infer）全 success，报告回填数字与 analysis.json 一致。
- **案例问答（v5 本地验证）**：合成 5 问全对——相关（r=0.90 + CI + p + n）、OLS 预测（与生成机制真值 26.9 相比预测 26.24）、正态性（Shapiro p=0.137 且注明仅为诊断）、数据质量（缺失/重复/离群）均 supported 且带证据定位；不可回答的「明年市场价格」正确标记 unsupported 未编造；scenario 预测标注「观察性关联非因果」并记录按均值保持的预测子；外推判定经单元测试验证（超出范围标 extrapolation，范围内不标）。
- **多元 OLS（v5 本地验证）**：合成回归数据上 F/p、调整 R²、系数 CI、标准化 β、VIF 齐全；显式 plan 兼容（design_origin=explicit），自动推断为 auto。
- **正确性**：清洗规则与实际执行一致（行数变化可对账）；统计先验假设、图与数据对齐、报告数字与 `analysis.json` 同源。
- **报告回填**（本地验证）：分组样例报告回填 A/B/C 三组 n/mean/SD、one-way ANOVA 统计量=20.77/p=0.0011、η²=0.8558、Tukey 2 对显著；回归样例回填各变量 Pearson r(95% CI)、slope(95% CI)、R²、p——正文数字均来自计算 JSON，非硬编码。
- **证据链（替代独立审计）**：清洗行数与规则在 `change_log.jsonl`/`quality_report.json` 对账，统计在 `analysis.json` 回算，逐段状态在 `run.log`；不再额外自动跑审计脚本，减少一次失败点与空转。
- **可靠性**：对空表、列缺失、类型不符、除零、编码错误、数据库连接失败、权限不足分别识别处置；失败可定位恢复、部分成果保留。本地负向验证：坏列使 analyze 失败 → `status: partial` 由核心环节决定，`exceptions` 只含 analyze 的真实错误；坏输入使 import 失败 → `status: failed` 且仅记录一个环节。
- **可验证**：`run.log` 逐段状态、`change_log.jsonl`、`analysis.json`、图件、`report.md` 可逐项回算；`result.json` 按案例 `output_contract` 逐字段核对后交付。
