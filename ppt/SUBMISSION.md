# SUBMISSION

## 好任务

论文是连续叙述，学术 PPT 是页级离散表达：一页一个主张，主张背后要挂论文里的某张图、某张表或某段结论，还要在给定模板里排得下、讲得通、打开就能放映。这个转换不是"把段落切成行"，而是一次结构重写。现有工具最常见的失败是：按摘要和正文顺序贴页面导致主线丢失；图表编号与正文引用错位（讲到第三页引用了不存在的图）；把示意图当实验数据、搬运中改写数值与单位；长句塞进窄文本框溢出或被缩放成看不清的字号；模板的标题/页脚/配色被覆盖；讲解备注缺失或只是重复页面文字；导出 PDF 或换机打开后字体被替换、版面崩坏。

本 Skill 面向「论文转学术 PPT」：提取论文主线、设计页级主张与讲解顺序、按模板生成可编辑演示文件与讲稿备注、为每页保留论文定位并检查导出渲染。它只负责"论文内容如何变成可讲、可核验、可编辑的学术 PPT"，不负责论文精读结论生成、科研绘图设计或写作润色。

## 好作品

交付一个可复用的 Skill（`SKILL.md` + `scripts/inspect_template.py` + `scripts/build_deck.py` + `scripts/check_deck.py` + `scripts/check_export.py`（python-pptx + 标准库）+ 模板 + 示例）：

1. **主线提取**：读论文（pdf-text，仅图片页用 OCR），形成问题/方法/关键结果/局限四拍骨架，区分主结论与支撑细节，不按段落顺序搬运。
2. **页结构与分层**：`deck_outline.json` 一页一主张，要点为短句，层级受控，页数不超约束。
3. **图表引用与证据保留**：每页 `evidence` 定位论文图/表/章节/页码并附原句，`figures` 用论文原始编号与图注；带 `image` 路径的图**等比插入版面右半区，正文占位符自动收窄到左半区**（不拉伸变形、文字不与图重叠），图源缺失时插入带标注的占位文本并记 exception。
4. **讲解备注**：每页 `notes` 写过渡、强调点与被问时的补充证据；构建时机器校验**备注不重复页面文字**（`notes_distinct_from_bullets`，复述页被点名）。
5. **模板约束与版面**：`inspect_template.py` 探查母版/版式/占位符/主题字体；`build_deck.py` 选用真正的正文版式（OBJECT/BODY 占位符），`min_font_pt` 字号下限，并输出 `deck.layout_map.json`——逐页记录母版/版式/占位符继承关系；`check_deck.py` 对照主题字体与字号下限做整册批量校验。
6. **导出渲染与可编辑**：office renderer 导出 PDF 后，`check_export.py` 核对页数=页数、纵横比不变、字体已嵌入、图片不丢失、文本页不空白，失败项逐一点名。

**调用**：`inspect_template.py` 探查 → `build_deck.py --outline deck_outline.json --template template.pptx --output deck.pptx --work-dir <dir>` → `check_deck.py` → `check_export.py`（`--template blank` 则建默认版式）。**输入**：论文 PDF + 模板 PPTX + 听众/时长/页数约束。**输出**：`deck.pptx`、`deck.pdf`、`deck.evidence_map.json`、`deck.layout_map.json`、`deck.summary.json`、`deck_check.json`、`export_check.json`、`result.json`（含 `case_id` 与题面 `output_contract` 字段）。**不处理**：论文精读结论生成、科研绘图设计美化、写作润色。**硬约束**：不按段落搬运、一页一主张、证据可回溯、数值单位逐字保留、备注不重复页面、模板版式不破坏、导出与 pptx 一致可机器核对、可复跑。

## 好效果

用自备合成样例实际验证过（非平台正式案例，未编造基准分数）：

- 从 5 页结构化大纲（标题/主张/要点/图注/证据/备注）生成可编辑 PPTX：声明 5 页 = 实际 5 页、5 页均有备注、4 页带论文证据定位，`slide_count_matches`/`notes_present`/`editable` 均为 true。
- **图表等比入稿与版式适配**：4×2 英寸测试图插入右半区实测比例不变；正文占位符自动收窄至 4.6in（右缘 5.10in），图片左缘 5.20in，**文图无重叠**；缺失图源页生成占位文本并记 1 条 exception。
- **交付顺序与预算保护**：SKILL 明确「核心交付物（pptx/证据映射/result）→ PDF 预览 → 咨询性校验」的产出顺序，校验失败只记录、不阻断、不删除成品，防止检查环节挤占运行预算。
- **备注复述检测**：把某页备注改为与要点逐字相同后，构建报告 `notes_echoing_bullets: ["s1"]`、`notes_distinct_from_bullets: false`；正常大纲则通过。
- **继承与批量校验**：`layout_map.json` 逐页记录 Title Slide/Title and Content 与占位符填充；`check_deck.py` 主题字体对照与字号下限共 8 项全过；`check_export.py` 对 5 页 Type-42 字体含图 PDF 5 项全过。
- 证据映射以 JSON 单独落盘，每页可回溯到图/表/章节/页码与原文引用，数值（如 F1 0.80→0.92）随大纲原样写入、不改写。

已知限制：主线提取与页级改写的质量取决于读入论文的完整性与语言模型判断，脚本只负责忠实渲染大纲并做结构校验，不自动评判主线是否"正确"；PDF 渲染预览依赖运行环境的 office renderer，脚本本身不产 PDF（由 Skill 步骤调用渲染工具）。这些在 `SKILL.md` 的流程与异常处理中均已写明。
