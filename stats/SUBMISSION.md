# SUBMISSION

## 好任务

科研人员拿到的往往不是干净表，而是实验测量、随访、组学或数据库导出结果，要回答的问题很具体：两组有没有差异、差异多大、结论多确定、能不能写进报告。现有 AI 工具几分钟就能吐出一串数字，问题出在数字之外——缺失值被当 0、异常值不识别就进均值、重复记录不删使样本量虚高、三组数据硬套两样本 t 检验、正态性方差齐性从不检验、报告只有 p 值没有效应量与置信区间、`p=0.04` 被写成"证明有效"、多重比较不校正、换个机器因包版本不同就跑不了、数据库字段单位全程无人交代。结果是数字无法真正进入科研流程。

本作品把"真实、高频、可检查"的统计分析与结果解读做成可被 Agent 调用的 Skill：以数据字典和字段语义为依据，先做数据质量检查与假设检验，再按设计结构选择检验方法，输出效应量、置信区间与可读懂的解释，全程可复核、可复跑。

## 好作品

交付一个确定性、可复核的统计分析 Skill（`SKILL.md` + `scripts/analyze.py` + `scripts/verify_stats.py`（numpy/scipy + 标准库 sqlite3/csv）+ 模板 + 示例）。

**关键流程**（读入 → 质检 → 描述 → 假设检验 → 推断 → 效应量 → 解释 → 输出 → 复核）：

1. **盘点快照**：列文件与 SHA-256，复制到 `/app/work/raw/`，永不覆盖原件。
2. **读取**：读 `case.json` 与数据字典；SQLite 枚举表与列（`PRAGMA table_info`），CSV 嗅探分隔符、单元格按文本读取以保精度。
3. **数据质量**：缺失计数、1.5×IQR 异常识别、精确重复行去重（记录删除数）；缺失不静默当 0。
4. **描述统计**：n、均值、SD、中位数、四分位数、偏度、峰度，注明单位。
5. **假设检验**：Shapiro–Wilk 正态性、Levene 方差齐性，结果决定后续方法。
6. **推断**：两组 → t/Welch/Mann–Whitney；多组 → ANOVA+Tukey 或 Kruskal–Wallis+Dunn（Bonferroni）；连续变量 → Pearson/Spearman + 简单线性回归。
7. **族级多重比较校正**：同一分组上对多个变量做检验时，除事后两两校正外，再加 **Holm-Bonferroni 族校正**——每个检验带 `p_raw`/`p_holm`/`family_size`/`significant_after_holm`，杜绝"多测几个变量总有一个显著"。
8. **分组列防护**：分组列若是连续型（>20 个不同数值）则拒绝当作因子，具名记入 `exceptions`、`status: partial` 并请求正确分组变量——字段口径不明时不硬算。
9. **效应量与区间**：Cohen's d、η²、ε²、Pearson r，均带 95% CI。
10. **解释与报告**：`report.md` 数字全部从分析结果**回填**（每组 n/mean/SD、统计量与 p、Holm 校正 p、效应量与 CI、回归 r/slope/R²/CI），不是手写文字。
11. **容错与诚实状态**：单变量检验失败不拖垮其余变量（具名记 `exceptions`，`status: partial`）；数据文件不可读或计划损坏时 `result.json` 仍写出 `status: failed`；stdout 强制 UTF-8，中文环境不崩。
12. **复核**：`verify_stats.py` 重开产物做自洽性审计——p∈[0,1]、CI 必含点估计、R²∈[0,1]、组 n 之和=n_total、Holm p≥原始 p、报告确实回填了分析数字。
13. **输出**：`/app/output/result.json`（含 `case_id` 与题面 `output_contract` 字段）、`report.md`、`analysis.json`、`provenance.json`（含命令与 Python 版本）、`verify_stats.json`、可选 `plots/`。

**输入**：`/input/case.json` + `task.md` + SQLite/CSV 数据（及字典）。**输出**：可复核的统计结果、效应量与区间、解释、证据与异常说明。**适用**：以字典为依据的表格数据统计（组间比较、关联、回归）。**不适用**：实验设计、样本量估算、论文写作。**硬约束**：先检验假设再选方法、p 值必配效应量与 CI、多重比较校正、不静默丢缺失/异常、不伪造数据。

**调用**：读字典 → 写 `analysis_plan.json` → `python3 scripts/analyze.py --plan analysis_plan.json --work-dir /app/work --out /app/output` → `verify_stats.py` 复核。

**异常处理**：样本量不足/组内零方差、假设不成立、缺失率过高、分组列连续误用、单变量失败、数据文件不可读、数据库连接失败，均明确报告（详见 `SKILL.md` 与 `examples/minimal_example.md`）。

## 好效果

用自备合成样例实际验证过（非平台正式案例，未编造基准分数）：

- **正确性**：三组合成数据（10 行）→ 正态+方差齐 → one-way ANOVA（F=20.77, p=0.0011）+ Tukey 事后；混凝土 SQLite 回归（80 行）→ 三个预测变量的 r/slope/R²/CI 全部带区间。
- **族级 Holm 校正**：两变量族（family_size=2）→ value2 的 p 从 1.96e-05 校正为 3.9e-05，与手算一致；单变量时不加校正（不误伤）。
- **分组列防护**：把连续型 cement 列（79 个不同值）误设为分组列 → 拒绝计算、`status: partial`、异常具名说明；缺数据文件 → 退出码 1 且 `result.json` 写出 `status: failed`。
- **报告回填与复核**：`report.md` 含每组 n/mean/SD 与全部检验数字；`verify_stats.py` 对分组与回归产物全过；把 p 篡改为 1.7 后正确判出 `p_values_in_range` 与 `holm_ge_raw` 两项失败。
- **可复现**：无随机性、稳定行序、输入哈希 + 命令与 Python 版本记录，可复跑出同一组数字。
