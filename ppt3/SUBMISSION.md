# SUBMISSION

## 好任务

科研人员在「学术 PPT 模板与格式适配」里要稳定完成模板套用、版式约束、字体颜色、图表适配和批量一致性。现有工具常见失败是：论文原文整段粘进默认模板，母版与版式并没有真正继承；文本框溢出就靠把字号压到不可读硬塞；图表图片被拉伸变形、图号与正文引用错位；只修好封面和前三页，其余页面仍是旧模板；导出 PDF 后字体被替换、图片丢失。结果"像一份 PPT"，却进不了真实科研流程。

本 Skill 面向「模板套用与格式适配」：探查模板的母版/版式/占位符、把内容（含图表图片）写入正确版式、按字号与间距阶梯约束版心、字体对照主题、图表等比适配、整册批量一致性校验，并把导出渲染一致性作为可机器核对的横切检查。

## 好作品

交付可复用 Skill（`SKILL.md` + `scripts/inspect_template.py` + `scripts/build_deck.py` + `scripts/set_theme.py` + `scripts/check_deck.py` + `scripts/check_export.py` + `scripts/diff_decks.py`（python-pptx + 标准库）+ 模板 + 示例）：

1. **模板套用**：`inspect_template.py` 报告幻灯片尺寸、母版/版式/占位符（idx/type/name/位置/尺寸）与主题 major/minor 字体。
2. **继承关系可查**：`build_deck.py` 按每页 `layout` 指定版式填充占位符，选择真正的正文版式（OBJECT/BODY 占位符，不会把内容塞进副标题），并输出 `deck.layout_map.json`——逐页记录用了哪个母版/版式、填充了哪些占位符、插入了几张图，证明母版与版式继承真实发生。
3. **母版/主题/字体管理**：`set_theme.py` 在主题层整册调整 major/minor 拉丁字体与东亚字体（继承占位符全册跟随，不逐框改），before/after 字体名为修改记录；母版本身永不覆写。
4. **图表适配**：outline 图项带 `image` 路径时按容器**等比缩放**插入右半区（不拉伸不变形），正文占位符自动收窄至左半区，**图文不重叠**；`mode: redraw|cite` 记录在案；图源缺失时插入带标注的占位文本并记 exception，不留空洞也不伪造。
5. **版式与字体**：`min_font_pt` 字号下限（不靠压字号硬塞），层级字号阶梯；`check_deck.py` 把 deck 实际字体与主题字体对照（偏离主题字体=替换风险），并校验版式确实来自模板。
6. **批量一致性**：`check_deck.py` 校验页数、版式使用、每版式标题几何一致、字体集合、图号、溢出估计与**图文重叠**。
7. **导出一致性**：`check_export.py` 对照 pptx 与导出 PDF——页数相等、MediaBox 纵横比与版面一致、字体已嵌入（FontFile2/3）、图片 XObject 不少于 deck 内图片数、含文字的页不渲成空白；失败项逐一点名（字体替换/图片丢失/页数不符）。
8. **原稿 vs 新稿对照**：`diff_decks.py` 对起始稿与适配稿逐页对比版式/标题/正文/备注/插图数/占位符几何与字体清单，形成"适配改了什么"的可核验证据。
9. **交付顺序与预算保护**：核心交付物（pptx/继承映射/result）→ PDF 预览 → 证据与校验（纯咨询性，失败只记录、不阻断、不删成品）。

**输入**：论文/材料 + 目标模板（或旧稿 PPTX）+ 版式/字体/颜色约束。**输出**：`deck.pptx`/`deck.pdf`、`template_report.json`、`deck.layout_map.json`、`deck_check.json`、`export_check.json`、`theme_change.json`（整册改字体时）、`deck_diff.json`（有起始稿时）、`evidence_map.json`、`summary.json`、`result.json`（含 `case_id` 与题面 `output_contract` 字段）。**不处理**：论文精读综述、绘图算法、写作润色、PPT 软件开发。**硬约束**：真实继承母版/版式、不压字号硬塞、图等比、图文不重叠、整册一致、导出与 pptx 一致可机器核对、可复跑。

## 好效果

用自备合成样例实际验证过（非平台正式案例，未编造基准分数）：

- **模板探查与继承记录**：探查默认模板（10×7.5in、1 母版 11 版式、Calibri 主题字体）；构建 5 页 deck 后 `layout_map.json` 显示封面用 Title Slide、内容页用 Title and Content，逐页记录占位符填充与插图数——修复了此前内容页误选 Title Slide 版式的问题。
- **图表等比插入**：4×2 英寸测试图插入 4.4×4.65 英寸容器后实测 4.4×2.2 英寸（比例不变）；缺失图源页生成占位文本并记 1 条 exception。
- **批量一致性**：`check_deck.py` 含主题字体对照、字号下限与图文重叠共 9 项检查全部通过；对未收窄旧版构建的 deck 正确判出 1 处图文重叠。
- **导出一致性**：对 5 页 Type-42 字体、含 1 图的 PDF，`check_export.py` 5 项全过；对 4 页 Type-3、无图的 PDF，正确判出页数不符、字体未嵌入、图片丢失，退出码 1。
- **主题级整册改字体**：`set_theme.py` 将主题 major 字体 Calibri→Georgia（theme1/theme2 同时改写），重开文件后探查确认生效且文件完整，before/after 记录落盘；初版 Windows 临时文件句柄缺陷已修复（同目录临时文件 + 原子替换）。
- **原稿 vs 新稿对照**：`diff_decks.py` 对仅备注不同的一对 deck 正确报出该页 `notes` 变化；对仅主题字体不同的一对 deck 正确报出结构零变化（主题级改动不出现在逐页 diff，符合语义）。
- **图文重叠修复**：插图时正文占位符收窄至 4.6in（右缘 5.10in），图片左缘 5.20in，重叠检查通过。
- **覆盖闸门（v2 新增）**：`coverage_gate.py` 在构建前的大纲层面检查四件事——题面需求逐条落页（token 重叠判定）、页面上非平凡数字必须在论文原文出现（负向注入同 ppt 包已验证编造数字唯一指名、真实数字零误伤）、每页带定位证据、**页数满足案例声明**（本地实测：案例要求 5 页而大纲仅 2 页 → hard gap 指名，rc=1）；修完大纲再构建，属内容修复而非校验仪式。
- **契约填充（v2 新增）**：`build_deck.py --case` 读取案例 `output_contract`（list/dict/JSON-Schema/string 四形态归一），声明字段以真实值落 `result.json` 根层（本地实测 8/8 字段 populated）；产不出的字段具名 `unpopulated` + `uncertainty`，与既有根键冲突的保留至 `contract_field_values`，均不编造。

已知限制：文本溢出检查为字符数启发式（明确标注）；`check_export.py` 的逐页文本核对依次尝试 pypdf/pdftotext/原始流解压三种提取方式，均标注为启发式；PDF 渲染本身依赖运行环境 office renderer。这些在 `SKILL.md` 与脚本注释中均已写明。
