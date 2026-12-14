# SUBMISSION

## 好任务

一篇论文或一套研究汇报常含多张科研插图，同类对象画法不一、配色字体不统一；新增或替换一张图又要重调视觉细节，难以让整套图保持一致。本题要求做一个可复用 Skill，指导 AI 在系列图中复用素材、统一对象画法/图标/配色/字体，并让新增或替换的图继续沿用已确认的素材与样式规则。

本 Skill 面向「系列图的素材与风格统一」：从参考图或明确规则抽出一份样式规格，建立对象→素材映射，按输入情况选择「生图模型生成」或「确定性就地重排」，交付统一系列图与可复用配置。不处理：自创科学内容、数据可视化算法、写作润色、去 AI 味。

## 好作品

交付可复用 Skill（`SKILL.md` + `scripts/validate_style.py` + `scripts/restyle_figure.py` + 模板 + 示例）：

1. **路径先决策**：已有 SVG 且只需改风格 → 就地重排（确定性）；图稿缺失或输入为位图/文字描述 → 生图模型生成，再对生成的 SVG 跑同一重排器把颜色/字体/线宽锁进规格。不为非 SVG 输入强行走重排路径。
2. **样式规格一次定义**：`style_config.json` 声明调色板、字体、线宽、对象画法与布局；`--extract` 可从参考图播种。
3. **对象→素材映射**：`asset_mapping.json` 记录对象类型、素材、数量与可选 `selector`；无可靠 selector 时内容校验记为 `not_checked`，不阻断交付。
4. **确定性就地重排**：`restyle_figure.py` 按 `color_map.json` 换色、归一字体/线宽，节点/位置/数量/方向逐字节不动，`structure_preserved` 可核；渐变 `url(...)` 等 paint server 引用原样保留。
5. **咨询性校验**：风格校验与内容校验各跑一次；便宜的问题（漏映射的颜色）顺手修，修不起的如实写进 `result.json` 的 `exceptions`/`uncertainty`，绝不因校验不过而删除已完成图稿或空转修复循环。

**输入**：`/input/case.json` + `task.md` + 图稿/素材/参考图/样式规则。**输出**：`/app/output/` 下 `figures/*.svg|png`、`style_config.json`、`asset_mapping.json`、`color_map.json`、`reports/`、`result.json`（`case_id` + `status` + `figures`/`style_config`/`asset_mapping` + `uncertainty`/`exceptions`）。**硬约束**：不改科学内容、一套规格全系列共用、素材缺失如实报告、交付物随时先落盘、校验不阻断交付。

## 好效果

用自备合成样例实际验证过（非平台正式案例，未编造基准分数）：

- **就地重排**：对含红/绿图元与 Comic Sans 文本的 SVG 重排，`nodes_before == nodes_after`、`structure_preserved: true`，2 处填充换色、字体/线宽归一；含 `stroke="url(#grad1)"` 渐变引用的 SVG 重排后 paint server 引用原样保留，不误报为未映射颜色。
- **系列风格校验**：两张重排后图稿的颜色/字体/线宽全部在规格内，`consistent: true`。
- **内容保留校验**：按 `selector` 核对对象数量（fig1 2=2、fig2 1=1 通过）；无 selector 的对象记 `not_checked`，`content_preserved: true`，退出码 0。

已知限制：缺失图稿的生成质量取决于生图模型，本 Skill 用共享样式提示词 + 生成后确定性归一 + 双重校验来控制一致性，但无法保证模型首图即完全一致；PNG 预览依赖运行环境渲染器。这些在 `SKILL.md` 流程与异常处理中均已写明。
