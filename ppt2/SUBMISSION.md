# SUBMISSION

## 好任务

科研人员几乎每隔一段时间就要把同一份研究材料"翻译"成幻灯片：组会、开题、答辩、评审、基金申请。难点不在把段落复制进页面，而在取舍与重排——哪些结果单独占一页、方法压到几条、图 3 和图 4 谁先出现、一页放几个要点听众才跟得上。现有工具的失败很集中：整段塞进文本框导致页面压满；关键数字抄错或按印象取整、图注与图上标注对不上；图表放占位图或凭空生成的曲线；模板字体配色页脚被覆盖；改一页顺手改坏母版和后面所有页；导出 PDF 后字体被替换、文字溢出、图片裁掉；多轮迭代后回不到上一版，也说不清哪版是交付版。

本 Skill 面向「学术 PPT 生成与编辑」：页面生成与页序规划、按指令压缩/扩写/换受众/换语言的内容编辑、图表插入（重绘 vs 引用、等比入稿）、演示稿迭代的版本比对与回退、模板约束与导出渲染一致性。它不负责论文精读综述、数据可视化算法、写作润色或 PPT 软件开发。

## 好作品

交付一个可复用的 Skill（`SKILL.md` + `scripts/deck_workspace.py` + `scripts/build_deck.py` + `scripts/inspect_template.py` + `scripts/check_deck.py` + `scripts/check_export.py`（python-pptx + 标准库）+ 模板 + 示例）：

1. **页面生成**：从材料提取主线，写 `deck_outline.json`（一页一主张、要点短语、证据定位、备注）。**每页声明叙事角色**（`role`: hook/background/method/results/conclusion/…），标题采用 action title（陈述结论的完整句，ghost deck 测试：只读标题序列可复述论证）。
2. **内容编辑**：按 `edit_instruction_template.json` 的指令只改目标页，术语/符号/数值逐字保持与来源一致。
3. **图表插入**：每张图标注 `mode: redraw|cite`，只有有数据的图才重绘，位图/示意图只能引用原图；带 `image` 路径的图**等比插入版面**（不拉伸变形），图源缺失时插入带标注的占位文本并记 exception。**每页底部自动渲染页内引用行**（Source: figure Fig. 2 (p.1)，8pt 灰色），不再只存旁挂 JSON。
4. **迭代与版本**：`deck_workspace.py` 的 `init/commit/diff/rollback/log` 保存每个版本，逐页 diff 覆盖 title/claim/bullets/notes/**figures**/evidence 六个字段——换图、改图注也在 diff 中可见；回退任意版本，history 记录每轮改动与原因。
5. **模板约束与版面**：`inspect_template.py` 探查母版/版式/占位符/主题字体；`build_deck.py` 选用真正正文版式，`min_font_pt` 字号下限，机器校验**备注不重复页面文字**，输出 `deck.layout_map.json` 逐页继承记录与角色序列；`check_deck.py` 对照主题字体与字号下限做整册校验，并支持 **数字审计**（`--material`）：逐页提取页面数字 token 对照论文正文（千分位/百分号归一化），未命中者逐页列出（潜在抄错、按印象取整或编造），供修正、重新定位来源或在备注中说明。
6. **导出一致性**：`check_export.py` 核对导出 PDF 页数=页数、纵横比不变、字体已嵌入、图片不丢失、文本页不空白。

**输入**：论文/材料 + 模板 + 听众/时长/页数 + 编辑指令。**输出**：`deck.pptx`/`deck.pdf`、`evidence_map.json`、`layout_map.json`、`summary.json`、`template_report.json`、`deck_check.json`、`export_check.json`、`versions/`、`diffs/`、`history.json`、`result.json`（含 `case_id` 与题面 `output_contract` 字段）。**不处理**：论文精读综述、绘图算法、写作润色、PPT 软件开发。**硬约束**：不编造数字图表、术语一致、一页一主张、改页不坏母版、每版可 diff 可回退、导出与 pptx 一致可机器核对、可复跑。

## 好效果

用自备合成样例实际验证过（非平台正式案例，未编造基准分数）：

- **版本化**：init v1 → commit v2（压缩 s1、改 s3/s4 标题、给 s3 插入 Fig. 3 图片）后，逐页 diff 精确报出 s1 要点/备注变化、s3 标题与 **figures** 变化、s4 标题/要点/备注变化；`rollback --to v1` 正确恢复；`log` 完整记录版本、信息、时间戳与父版本。
- **图表等比入稿**：4×2 英寸测试图插入版面实测比例不变；缺失图源记 exception。
- **备注复述检测**：正常大纲 `notes_distinct_from_bullets: true`；把备注改成与要点逐字相同即被点名。
- **批量与导出校验**：`check_deck.py` 主题字体对照与字号下限共 8 项全过；`check_export.py` 对 5 页含图 PDF 5 项全过（页数/纵横比/字体嵌入/图片不丢/文本页不空白）。
- **叙事角色与页内引用（v4）**：合成 2 页大纲构建成功，summary 记录 role 序列 [hook, results]、ghost deck 标题 2 条、页内引用 2/2（pptx 内实测存在 8pt 灰色 Source 行）；页数上限检查 within_slide_limit=true。
- **数字审计（v4）**：在含 42/1030/3.7%/18.5%/<0.001 的合成原文下，页面上一处故意编造的 "99.9" 被唯一列出于 `numbers_unmatched`（slide 2 含上下文），真实数字全部命中——抄错/取整/编造可被逐页定位。
- **输入自动发现（v5）**：`discover.py` 按结构（版式数 + 页面文本量）而非文件名识别模板/起始稿/论文——本地测试：空模板与 1 页含 55 字正文的起始稿正确区分（初版 200 字阈值误判已修正为 20），ambiguous 要求显式指定、not_found 给出诚实降级路径。
- **残留占位符硬门（v5）**：`scan_placeholders.py` 扫描全部页形状/表格/备注，命中 lorem/TODO/TBD/[insert]/待填写 等模式逐页指名（本地负向测试：TODO 标题与 [insert ref] 均被定位，rc=1）；干净稿 rc=0——不交付带占位符的半成品。

已知限制：内容级编辑（压缩/扩写/换受众/换语言）由语言模型按 `edit_instruction` 改写，脚本负责忠实记录、逐页 diff 与回退，不自动评判改写质量；PDF 渲染依赖运行环境 office renderer，脚本本身不产 PDF。这些在 `SKILL.md` 流程与异常处理中均已写明。
