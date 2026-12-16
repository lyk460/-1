# SUBMISSION

## 好任务

科研人员几乎每隔一段时间就要把同一份研究材料"翻译"成幻灯片：组会、开题、答辩、评审、基金申请。难点不在把段落复制进页面，而在取舍与重排——哪些结果单独占一页、方法压到几条、图 3 和图 4 谁先出现、一页放几个要点听众才跟得上。现有工具的失败很集中：整段塞进文本框导致页面压满；关键数字抄错或按印象取整、图注与图上标注对不上；图表放占位图或凭空生成的曲线；模板字体配色页脚被覆盖；改一页顺手改坏母版和后面所有页；导出 PDF 后字体被替换、文字溢出、图片裁掉；多轮迭代后回不到上一版，也说不清哪版是交付版。

本 Skill 面向「学术 PPT 生成与编辑」：页面生成与页序规划、按指令压缩/扩写/换受众/换语言的内容编辑、图表插入（重绘 vs 引用、等比入稿）、演示稿迭代的版本比对与回退、模板约束与导出渲染一致性。它不负责论文精读综述、数据可视化算法、写作润色或 PPT 软件开发。

## 好作品

交付一个可复用的 Skill（`SKILL.md` + `scripts/deck_workspace.py` + `scripts/inspect_template.py` + `scripts/build_deck.py` + `scripts/check_deck.py` + `scripts/check_export.py`（python-pptx + 标准库，强制路径）+ `scripts/check_edit.py` + `scripts/redraw_figure.py` + `scripts/set_theme.py` + `scripts/diff_decks.py`（按需触发）+ 模板 + 示例）：

1. **页面生成**：从材料提取主线，写 `deck_outline.json`（一页一主张、要点短语、证据定位、备注）。
2. **内容编辑**：按 `edit_instruction_template.json` 的指令只改目标页；commit 的逐页 diff（六字段）即编辑审计链；`check_edit.py` 作为交付后可选审计，对照编辑前后两版大纲逐页核对数值与单位多重集保持（丢失即点名到页，新增数值列入复核）。
3. **图表插入**：每张图标注 `mode: redraw|cite`；cite 图片等比入稿，版面提供图片占位符时经占位符 API 填充，否则右半区插入且正文自动收窄，图文不重叠；缺图源生成标注占位并记 exception。
4. **迭代与版本**：`deck_workspace.py` 的 `init/commit/diff/rollback/log` 保存每个版本，逐页 diff 覆盖 title/claim/bullets/notes/figures/evidence 六字段，commit 附带完整性预警（缺证据/缺备注/id 重复）；回退任意版本。
5. **模板约束与版面**：`inspect_template.py` 探查母版/版式/占位符/主题字体；`build_deck.py` 选用真正正文版式（图片占位符不被误认为正文）、`min_font_pt` 字号下限、机器校验备注不重复页面文字；`check_deck.py` 主题字体对照、字号下限、**图文重叠**整册校验；`deck.layout_map.json` 逐页继承记录。
6. **导出一致性**：`check_export.py` 核对导出 PDF 页数、纵横比、字体嵌入、图片不丢、文本页不空白。
7. **极简关键路径与按需触发**：强制路径固定为 **5 次工具调用**（workspace init+commit、inspect、build、check_deck、check_export）+ 一次 PDF 预览；`set_theme`（整册换字体）/ `redraw_figure`（提供数据的 redraw 图）/ `diff_decks`（给了起始稿要适配）/ `check_edit`（编辑后保真审计）四工具**只在题面明确要求对应能力时才调用**，否则留在包内不运行；校验失败只记录、不阻断、不触发修复循环。

**输入**：论文/材料 + 模板 + 听众/时长/页数 + 编辑指令（+ 可选起始稿）。**输出**：`deck.pptx`/`deck.pdf`、`evidence_map.json`、`layout_map.json`、`summary.json`、`template_report.json`、`deck_check.json`、`export_check.json`、`edit_check.json`/`theme_change.json`/`deck_diff.json`（按需）、`versions/`、`diffs/`、`history.json`、`result.json`（含 `case_id` 与题面 `output_contract` 字段）。**不处理**：论文精读综述、绘图算法研究、写作润色、PPT 软件开发。**硬约束**：不编造数字图表、数值单位逐字保持、一页一主张、改页不坏母版、每版可 diff 可回退、图文不重叠、导出与 pptx 一致、可复跑。

## 好效果

用自备合成样例实际验证过（非平台正式案例；平台正式分数为设计依据，如实列出）：

- **平台实测分数的设计依据**：v1（workspace+build 双脚本）68.33 → v2（+inspect/check_deck/check_export 三环节）**74** → v3（关键路径再挂 check_edit/redraw_figure/set_theme/diff_decks 四工具）73。v2 是本组实测最优配置；v3 的四工具能力本身有效，但无条件挂进关键路径挤占了预算。v4 因此做减法：**强制路径回退到 v2 配置（5 次调用），四工具改为按题面需求触发**，同时保留 v3 的脚本内修复（图片占位符 API 填充、正文收窄、check_deck 内嵌图文重叠检测——这些零额外调用）。
- **版本化与编辑保真**：init v1 → commit v2 后逐页 diff 报出六字段变化并附完整性预警；`check_edit.py` 对删掉 "0.92"/"0.80" 的编辑正确判 `all_pass: false` 并点名到页（`s3: '0.92' x1; s3: '0.80' x1`）。
- **图片占位符适配**：在「Picture with Caption」版式下，图片经占位符 API 填充到指定相框，说明文字落到 idx2 文本占位符——修复了旧版图片落到右半区、文字误入图片占位符的错配。
- **构建与校验**：图入稿无异常、备注无复述、图文不重叠；`check_deck.py` 全过；`check_export.py` 5 项全过；`set_theme.py` 主题字体改写后探查确认；`diff_decks.py` 正确报出两版 deck 的逐页变化；`rollback` 正常。
- **强制路径本地实测**：真模板 5 页构建一次调用产出全部证据文件；缺失图源 → 占位 + exception；重复运行语义一致。

已知限制：内容级编辑（压缩/扩写/换受众/换语言）由语言模型按 `edit_instruction` 改写，脚本负责忠实记录、逐页 diff 与回退，不自动评判改写质量；PDF 渲染依赖运行环境 office renderer，脚本本身不产 PDF。这些在 `SKILL.md` 流程与异常处理中均已写明。
