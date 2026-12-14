# SUBMISSION

## 好任务

科研人员在「学术 PPT 模板与格式适配」里要稳定完成模板套用、版式约束、字体颜色、图表适配和批量一致性。现有工具常见失败是：论文原文整段粘进默认模板，母版与版式并没有真正继承；文本框溢出就靠把字号压到不可读硬塞；图表图片被拉伸变形、图号与正文引用错位；只修好封面和前三页，其余页面仍是旧模板；导出 PDF 后字体被替换、图片丢失。结果"像一份 PPT"，却进不了真实科研流程。

本 Skill 面向「模板套用与格式适配」：探查模板的母版/版式/占位符、把内容写入正确版式、按字号与间距阶梯约束版心、统一字体颜色、图表等比适配、整册批量一致性校验，并把导出渲染作为横切关注点。

## 好作品

交付一个可复用的 Skill（`SKILL.md` + `scripts/inspect_template.py` + `scripts/build_deck.py` + `scripts/check_deck.py`（python-pptx）+ 模板 + 示例）：

1. **模板套用**：`inspect_template.py` 报告幻灯片尺寸、母版/版式/占位符（idx/type/name/位置/尺寸）与主题 major/minor 字体——母版/版式/占位符继承关系可查。
2. **版式约束**：`build_deck.py` 按每页 `layout` 指定版式，填充标题/正文占位符，`min_font_pt` 设字号下限（不靠压字号硬塞），层级字号阶梯。
3. **字体颜色**：不覆盖主题字体/主题色（deck 继承模板字体），字体使用集合被记录并对比主题字体；缺失字体如实报告。
4. **图表适配**：图按 `mode: redraw|cite` 区分重绘与引用，保留论文原始编号/图注/单位，不拉伸变形。
5. **批量一致性**：`check_deck.py` 校验页数、版式使用、每版式标题几何一致、字体集合、图号、文本溢出估计，输出 `all_pass` 与逐项明细。

**调用**：`inspect_template.py` 探查 → `build_deck.py --outline <json> --template <pptx>` 成稿 → `check_deck.py` 校验 → office renderer 导出 PDF 比对。**输入**：论文/材料 + 目标模板 + 版式/字体/颜色约束。**输出**：`deck.pptx`/`deck.pdf`、`template_report.json`、`deck_check.json`、`evidence_map.json`、`summary.json`、`result.json`（含 `case_id` 与题面 `output_contract` 字段）。**不处理**：论文精读综述、绘图算法、写作润色、PPT 软件开发。**硬约束**：真实继承母版/版式、不压字号硬塞、图等比、整册一致、导出与 pptx 一致、可复跑。

## 好效果

用自备合成样例实际验证过（非平台正式案例，未编造基准分数）：

- `inspect_template.py` 正确读出默认模板 10×7.5 in、1 母版 11 版式、主题字体 Calibri、标题/正文/日期/页脚/页码占位符的 idx/type/位置/尺寸。
- `build_deck.py` 生成 5 页可编辑 deck；`check_deck.py` 校验：页数>0、版式使用、每版式标题几何一致、字体集合、图号、溢出估计均 `pass`，`all_pass: true`。
- 修复了图号检查对"只引用 Fig. 3"的误判，改为"编号为正整数 + 信息性报告"，避免把合法引用判失败。

已知限制：文本溢出检查是基于字符数/字号/形状面积的启发式估计（明确标注为 estimate），精确溢出需渲染后目测；PDF 导出比对依赖运行环境 office renderer，脚本本身不产 PDF。这些在 `SKILL.md` 与脚本注释中均已写明。
