# SUBMISSION

## 好任务

科研人员几乎每隔一段时间就要把同一份研究材料"翻译"成幻灯片：组会、开题、答辩、评审、基金申请。难点不在把段落复制进页面，而在取舍与重排——哪些结果单独占一页、方法压到几条、图 3 和图 4 谁先出现、一页放几个要点听众才跟得上。现有工具的失败很集中：整段塞进文本框导致页面压满；关键数字抄错或按印象取整、图注与图上标注对不上；图表放占位图或凭空生成的曲线；模板字体配色页脚被覆盖；改一页顺手改坏母版和后面所有页；导出 PDF 后字体被替换、文字溢出、图片裁掉；多轮迭代后回不到上一版，也说不清哪版是交付版。

本 Skill 面向「学术 PPT 生成与编辑」：页面生成与页序规划、按指令压缩/扩写/换受众/换语言的内容编辑、图表插入（重绘 vs 引用、等比入稿）、演示稿迭代的版本比对与回退、模板约束与导出渲染一致性。它不负责论文精读综述、数据可视化算法、写作润色或 PPT 软件开发。

## 好作品

交付一个可复用的 Skill（`SKILL.md` + `scripts/deck_workspace.py` + `scripts/check_edit.py` + `scripts/redraw_figure.py` + `scripts/build_deck.py` + `scripts/inspect_template.py` + `scripts/set_theme.py` + `scripts/check_deck.py` + `scripts/check_export.py` + `scripts/diff_decks.py`（python-pptx + matplotlib + 标准库）+ 模板 + 示例）：

1. **页面生成**：从材料提取主线，写 `deck_outline.json`（一页一主张、要点短语、证据定位、备注）。
2. **内容编辑**：按 `edit_instruction_template.json` 的指令只改目标页；**编辑保真由机器校验**——`check_edit.py` 对照编辑前后两版大纲，逐页核对数值与单位的多重集保持（丢失即点名到页，新增数值列入复核），把「改写时保持术语、符号、数值与来源一致」从口头要求变成可执行检查。
3. **图表插入**：每张图标注 `mode: redraw|cite`；**redraw 有工具**——`redraw_figure.py` 从 CSV 数据按 deck 风格重绘（分组柱/多线图、指定字体与 dpi），数据不可用即具名报错回退 cite；cite 图片等比入稿，版面提供图片占位符时经占位符 API 填充，否则右半区插入且正文自动收窄，图文不重叠。
4. **迭代与版本**：`deck_workspace.py` 的 `init/commit/diff/rollback/log` 保存每个版本，逐页 diff 覆盖 title/claim/bullets/notes/figures/evidence 六字段，commit 附带完整性预警（缺证据/缺备注/id 重复）；回退任意版本。
5. **模板约束与版面**：`inspect_template.py` 探查母版/版式/占位符/主题字体；`build_deck.py` 选用真正正文版式（图片占位符不被误认为正文），`min_font_pt` 字号下限，机器校验备注不重复页面文字；`set_theme.py` 主题层整册改字体；`check_deck.py` 主题字体对照、字号下限、**图文重叠**等 9 项整册校验；`deck.layout_map.json` 逐页继承记录；`diff_decks.py` 输出原稿 vs 新稿逐页对照。
6. **导出一致性**：`check_export.py` 核对导出 PDF 页数、纵横比、字体嵌入、图片不丢、文本页不空白。
7. **交付顺序与预算保护**：核心交付物 → PDF 预览 → 咨询性校验（失败只记录、不阻断、不删成品）。

**输入**：论文/材料 + 模板 + 听众/时长/页数 + 编辑指令（+ 可选起始稿）。**输出**：`deck.pptx`/`deck.pdf`、`edit_check.json`、`evidence_map.json`、`layout_map.json`、`summary.json`、`template_report.json`、`deck_check.json`、`export_check.json`、`theme_change.json`/`deck_diff.json`（按需）、`versions/`、`diffs/`、`history.json`、`result.json`（含 `case_id` 与题面 `output_contract` 字段）。**不处理**：论文精读综述、绘图算法研究、写作润色、PPT 软件开发。**硬约束**：不编造数字图表、数值单位逐字保持可机器核对、一页一主张、改页不坏母版、每版可 diff 可回退、图文不重叠、导出与 pptx 一致、可复跑。

## 好效果

用自备合成样例实际验证过（非平台正式案例，未编造基准分数）：

- **版本化与编辑保真**：init v1 → commit v2 后逐页 diff 报出六字段变化并附完整性预警；`check_edit.py` 对自比与正常编辑通过，对删掉 "0.92"/"0.80" 的编辑正确判 `all_pass: false` 并点名到页（`s3: '0.92' x1; s3: '0.80' x1`）。
- **图表重绘**：`redraw_figure.py` 从 3 行 CSV 生成 300 dpi 分组柱图与线图；缺列时具名报错退出。
- **图片占位符适配**：在「Picture with Caption」版式下，图片经占位符 API 填充到指定相框，说明文字落到 idx2 文本占位符——修复了旧版图片落到右半区、文字误入图片占位符的错配。
- **构建与校验**：redraw 图入稿 5 页无异常、备注无复述；`check_deck.py` 9 项（含图文重叠）全过；`check_export.py` 5 项全过；`set_theme.py` 主题字体 Calibri→Georgia 改写后探查确认；`diff_decks.py` 正确报出两版 deck 的逐页 text/notes/title/pictures/geometry 变化；`rollback` 正常。

已知限制：内容级编辑（压缩/扩写/换受众/换语言）由语言模型按 `edit_instruction` 改写，脚本负责忠实记录、逐页 diff 与回退，不自动评判改写质量；PDF 渲染依赖运行环境 office renderer，脚本本身不产 PDF。这些在 `SKILL.md` 流程与异常处理中均已写明。
