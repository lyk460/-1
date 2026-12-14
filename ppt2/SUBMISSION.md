# SUBMISSION

## 好任务

科研人员几乎每隔一段时间就要把同一份研究材料"翻译"成幻灯片：组会、开题、答辩、评审、基金申请。难点不在把段落复制进页面，而在取舍与重排——哪些结果单独占一页、方法压到几条、图 3 和图 4 谁先出现、一页放几个要点听众才跟得上。现有工具的失败很集中：整段塞进文本框导致页面压满；关键数字抄错或按印象取整、图注与图上标注对不上；图表放占位图或凭空生成的曲线；模板字体配色页脚被覆盖；改一页顺手改坏母版和后面所有页；导出 PDF 后字体替换、文字溢出、图片裁掉；多轮迭代后回不到上一版，也说不清哪版是交付版。

本 Skill 面向「学术 PPT 生成与编辑」：页面生成与页序规划、按指令压缩/扩写/换受众/换语言的内容编辑、图表插入（重绘 vs 引用）、演示稿迭代的版本比对与回退、模板约束与导出渲染。它不负责论文精读综述、数据可视化算法、写作润色或 PPT 软件开发。

## 好作品

交付一个可复用的 Skill（`SKILL.md` + `scripts/deck_workspace.py` + `scripts/build_deck.py`（python-pptx）+ 模板 + 示例）：

1. **页面生成**：从材料提取主线，写 `deck_outline.json`（一页一主张、要点短语、证据定位、备注），`build_deck.py` 按模板占位符成稿并重开校验。
2. **内容编辑**：按 `edit_instruction_template.json` 的指令只改目标页，术语/符号/数值逐字保持与来源一致。
3. **图表插入**：每张图标注 `mode: redraw|cite`，只有有数据的图才重绘，位图/示意图只能引用原图，保留编号/图注/单位。
4. **迭代与版本**：`deck_workspace.py` 的 `init/commit/diff/rollback/log` 保存每个版本，逐页 diff 到 title/claim/bullets/notes/evidence 字段，回退任意版本，history 记录每轮改动与原因。
5. **模板约束与导出**：模板占位符填充、字号下限 `min_font_pt`、office renderer 导出 PDF 预览查溢出/字体/裁剪。

**调用**：`deck_workspace.py init/commit/diff/rollback/log` 管理版本；`build_deck.py --outline <json> --template <pptx|blank> --output deck.pptx` 渲染成稿。**输入**：论文/材料 + 模板 + 听众/时长/页数 + 编辑指令。**输出**：`deck.pptx`/`deck.pdf`、`evidence_map.json`、`summary.json`、`versions/`、`diffs/`、`history.json`、`result.json`（含 `case_id` 与题面 `output_contract` 字段）。**不处理**：论文精读综述、绘图算法、写作润色、PPT 软件开发。**硬约束**：不编造数字图表、术语一致、一页一主张、改页不坏母版、每版可 diff 可回退、可复跑。

## 好效果

用自备合成样例实际验证过（非平台正式案例，未编造基准分数）：

- `deck_workspace.py`：init v1 → commit v2（压缩 s1、改 s3/s4 标题、换受众）后，逐页 diff 精确报出 s1 要点 3→2 与备注变化、s3 标题变化、s4 标题/要点/备注变化；`rollback --to v1` 正确恢复；`log` 完整记录版本、信息、时间戳与父版本。
- `build_deck.py`：从大纲生成可编辑 PPTX 并重开校验页数/备注/证据覆盖一致（前一道题已同源验证）。
- 证据映射以 JSON 单独落盘，每页可回溯到论文图/表/章节/页码，数值原样保留。

已知限制：内容级编辑（压缩/扩写/换受众/换语言）由语言模型按 `edit_instruction` 改写，脚本负责忠实记录、逐页 diff 与回退，不自动评判改写质量；PDF 渲染依赖运行环境 office renderer，脚本本身不产 PDF。这些在 `SKILL.md` 流程与异常处理中均已写明。
