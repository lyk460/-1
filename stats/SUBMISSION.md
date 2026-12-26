# SUBMISSION

## 好任务

科研人员拿到的往往不是干净表，而是实验测量、随访、组学或数据库导出结果，要回答的问题很具体：两组有没有差异、差异多大、结论多确定、能不能写进报告。现有 AI 工具几分钟就能吐出一串数字，问题出在数字之外——缺失值被当 0、异常值不识别就进均值、重复记录不删使样本量虚高、三组数据硬套两样本 t 检验、正态性方差齐性从不检验、报告只有 p 值没有效应量与置信区间、`p=0.04` 被写成"证明有效"、多重比较不校正、换个机器因包版本不同就跑不了、数据库字段单位全程无人交代。结果是数字无法真正进入科研流程。

本作品把"真实、高频、可检查"的统计分析与结果解读做成可被 Agent 调用的 Skill：以数据字典和字段语义为依据，先做数据质量检查与假设检验，再按设计结构选择检验方法，输出效应量、置信区间与可读懂的解释，全程可复核、可复跑。

## 好作品

交付一个确定性、可复核的统计分析 Skill（`SKILL.md` + `scripts/analyze.py` + `scripts/verify_stats.py`（numpy/scipy + 标准库 sqlite3/csv）+ 模板 + 示例）。

**关键流程**（框定 → 读入 → 质检 → 描述 → 假设检验 → 推断 → 效应量 → 解释 → 输出 → 复核）：

1. **框定 + 盘点快照**：先写清假设、结局/预测变量、设计（组数、独立比较）、目标效应量、多重比较家族，再列文件与 SHA-256、复制到 `/app/work/raw/`；确认性分析与探索性分析分开标注；配对/重复设计不在自动化范围内，遇之则具名标记、不套独立检验。
2. **读取**：读 `case.json` 与数据字典；SQLite 枚举表与列（`PRAGMA table_info`），CSV 嗅探分隔符、单元格按文本读取以保精度；**逐字段记录单位与类型（μg vs mg、字符串 vs 数值），字典未交代且任务需要时停止追问、不硬算**。
3. **数据质量**：缺失计数、1.5×IQR 异常识别、精确重复行去重（记录删除数）；缺失不静默当 0。
4. **描述统计**：n、均值、SD、中位数、四分位数、偏度、峰度，注明单位。
5. **假设检验**：Shapiro–Wilk 正态性、Levene 方差齐性，结果决定后续方法。
6. **推断**：两组 → t/Welch/Mann–Whitney；多组 → ANOVA+Tukey 或 Kruskal–Wallis+Dunn（Bonferroni）；连续变量 → Pearson/Spearman + 简单线性回归；**分类×分类 → 卡方独立性检验 + Cramér's V**（稀疏单元给出期望频数警告）。
7. **族级多重比较校正**：同一分组上对多个变量做检验时，除事后两两校正外，再加 **Holm-Bonferroni 族校正**——每个检验带 `p_raw`/`p_holm`/`family_size`/`significant_after_holm`，杜绝"多测几个变量总有一个显著"。
8. **分组列防护**：分组列若是连续型（>20 个不同数值）则拒绝当作因子，具名记入 `exceptions`、`status: partial` 并请求正确分组变量——字段口径不明时不硬算。
9. **效应量与区间**：Cohen's d、η²、ε²、Pearson r、**Cramér's V**，均带 95% CI（分类关联以 V 量级标注）；两组另报**原始均值差 + 95% CI（域单位）**，解释时按 CI 是否跨 0、宽窄给出「方向明确 / 检验力不足 / 一致于无效应」三态判断。
10. **解释与报告**：`report.md` 数字全部从分析结果**回填**（每组 n/mean/SD、统计量与 p、Holm 校正 p、效应量与 CI、回归 r/slope/R²/CI），不是手写文字；**非显著写作「无差异的证据不足」而非「无差异」，区分确认性与探索性，统计显著≠实际重要**。
11. **容错与诚实状态**：单变量检验失败不拖垮其余变量（具名记 `exceptions`，`status: partial`）；数据文件不可读或计划损坏时 `result.json` 仍写出 `status: failed`；stdout 强制 UTF-8，中文环境不崩。
12. **复核**：`verify_stats.py` 重开产物做自洽性审计——p∈[0,1]、CI 必含点估计、R²∈[0,1]、组 n 之和=n_total、Holm p≥原始 p、报告确实回填了分析数字。
13. **输出与契约核对**：`/app/output/result.json`（含 `case_id` 与题面 `output_contract` **全部必填字段**，交付前逐字段核对、缺一个补一个）、`report.md`、`analysis.json`、`provenance.json`（含命令与 Python 版本）、`verify_stats.json`、可选 `plots/`。

**输入**：`/input/case.json` + `task.md` + SQLite/CSV 数据（及字典）。**输出**：可复核的统计结果、效应量与区间、解释、证据与异常说明。**适用**：以字典为依据的表格数据统计（组间比较、关联、回归）。**不适用**：实验设计、样本量估算、论文写作。**硬约束**：先检验假设再选方法、p 值必配效应量与 CI、多重比较校正、不静默丢缺失/异常、不伪造数据。

**调用**：读字典 → 写 `analysis_plan.json` → `python3 scripts/analyze.py --plan analysis_plan.json --work-dir /app/work --out /app/output` → `verify_stats.py` 复核。

**异常处理**：样本量不足/组内零方差、假设不成立、缺失率过高、分组列连续误用、单变量失败、数据文件不可读、数据库连接失败，均明确报告（详见 `SKILL.md` 与 `examples/minimal_example.md`）。

## 好效果

用自备合成样例实际验证过（非平台正式案例，未编造基准分数）：

- **正确性**：三组合成数据（10 行）→ 正态+方差齐 → one-way ANOVA（F=20.77, p=0.0011）+ Tukey 事后；混凝土 SQLite 回归（80 行）→ 三个预测变量的 r/slope/R²/CI 全部带区间。
- **族级 Holm 校正**：两变量族（family_size=2）→ value2 的 p 从 1.96e-05 校正为 3.9e-05，与手算一致；单变量时不加校正（不误伤）。
- **分组列防护**：把连续型 cement 列（79 个不同值）误设为分组列 → 拒绝计算、`status: partial`、异常具名说明；缺数据文件 → 退出码 1 且 `result.json` 写出 `status: failed`。
- **分类关联**（v3 新增）：两分类列（sex×smoker）→ 卡方独立性 χ²=0.5333/df=1/p=0.4652 + Cramér's V=0.2582（medium），稀疏单元自动给出「期望频数<5、宜用 Fisher 精确检验」警告；`verify_stats.py` 对该产物 8 项检查全过。
- **结果解释措辞**（v3 强化）：生成的解释明确「统计显著≠实际重要」「CI 是估计量的范围、不是个体取值范围」「非显著＝无差异的证据不足、不是无差异」（非显著分组样例实测已出现）。
- **域单位均值差 + CI 决策**（v3 新增）：两组样例实测报 `mean difference (A-B) = -5.5, 95% CI [-7.73, -3.27]（outcome units）`，解释给出「CI 不含 0 → 方向明确」；非显著样例给出「CI 跨 0 且宽 → 检验力不足、无法下结论」。
- **报告回填与复核**：`report.md` 含每组 n/mean/SD 与全部检验数字；`verify_stats.py` 对分组与回归产物全过；把 p 篡改为 1.7 后正确判出 `p_values_in_range` 与 `holm_ge_raw` 两项失败。
- **可复现**：无随机性、稳定行序、输入哈希 + 命令与 Python 版本记录，可复跑出同一组数字。
- **确定性列解析（v5）**：UCI 形态无表头 `.data`（数值型 class 1/2/3）+ task.md 含「按 class 分组」→ 分组列经低基数整数线索正确判为 col_1、目标列不误选、6 个数值列全部按组分析（ANOVA）；case.json 显式 `group_by` 直接命中；「分组列永不为目标」守卫在 case 键与 task 线索冲突时清空 target。
- **契约归一与根层填充（v5）**：list 形态契约 9/9 字段全部以真实值落根（sources/change_records/cleaned_table/figures/outlier_scan/variance_homogeneity…）；JSON-Schema 形态（properties+required）同样归一填充；未产出字段进 `unpopulated` + `uncertainty` 如实具名；与既有根键冲突的字段保留至 `contract_field_values` 不覆盖。
- **脏输入健壮（v5）**：无表头 `.data` 首行不丢（合成 col_N 列名）、GBK 编码 + 分号分隔正确解析（组均值 A≈5.5/B≈7.0 与生成参数一致）、前导小数值 `.28` 解析正常、重复行号逐个落盘（含随机碰撞出的真实重复）。
- **图表与图表选择（v5）**：分组分析自动产 4 张箱线图并回填 `figures`/`chart_choice` 至根层与契约字段。
