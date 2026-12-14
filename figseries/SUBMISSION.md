# SUBMISSION

## 好任务

一篇论文或一套研究汇报常含多张科研插图，同类对象画法不一、配色字体不统一；新增或替换一张图又要重调视觉细节，难以让整套图保持一致。本题要求做一个可复用 Skill，指导 AI 在系列图中复用素材、统一对象画法/图标/配色/字体，并让新增或替换的图继续沿用已确认的素材与样式规则。

本 Skill 面向「系列图的素材与风格统一」：从参考图或明确规则抽出一份样式规格，建立对象→素材映射，把已有图稿**确定性就地重排**（只改配色/字体/线宽、不动结构），并对缺失图稿按模板生成；再同时校验风格一致性与内容保留，交付可复用配置。不处理：自创科学内容、数据可视化算法、写作润色、去 AI 味。

## 好作品

交付可复用 Skill（`SKILL.md` + `scripts/validate_style.py` + `scripts/restyle_figure.py` + 模板 + 示例）：

1. **样式规格一次定义**：`style_config.json` 声明调色板、字体、线宽、对象画法与布局；`--extract` 可从参考图播种调色板/字体/线宽。
2. **对象→素材映射**：`asset_mapping.json` 记录每张图的对象类型、素材文件、数量与 `selector`（在 SVG 中定位该对象的子串），供内容校验机械核对。
3. **确定性就地重排**：`restyle_figure.py` 按 `color_map.json` 把旧色映射到系列新色，归一字体族/字号/线宽，**节点、位置、数量、方向逐字节不动**——科学内容由构造保证保留，报告输出 `structure_preserved: true` 与未映射颜色。
4. **双重校验**：`validate_style.py --style-config` 校验所有颜色/字体/线宽在规格内；`validate_style.py --check-content` 按映射核对对象数量与方向，二者都通过才算完成。
5. **缺失图稿生成 + 二次归一**：只有无已有图稿时才用生图模型，生成后再跑同一重排器把颜色/字体/线宽收进规格。

**调用**：`--extract` 播种 → `restyle_figure.py` 就地重排 → `--style-config` 风格校验 → `--check-content` 内容校验 → 渲染 PNG 预览 → 输出 `figures/*.svg|png`、`style_config.json`、`asset_mapping.json`、`color_map.json`、`result.json`。**不处理**：自创科学内容、绘图算法、写作润色。**硬约束**：不改科学内容、就地重排优先于重画、一套规格全系列共用、素材缺失如实报告、校验不过不交付。

## 好效果

用自备合成样例实际验证过（非平台正式案例，未编造基准分数）：

- `restyle_figure.py`：对含红/绿圆与 Comic Sans 文本的 SVG 就地重排，报告 `nodes_before: 4 == nodes_after: 4`、`structure_preserved: true`，2 处填充换色（#ff0000→#0072b2、#00ff00→#e69f00）、字体族与字号归一、线宽 3→1.2，未映射颜色 #000000 如实列出。
- `validate_style.py --style-config`：重排后颜色/字体/线宽全部在规格内，`consistent: true`。
- `validate_style.py --check-content`：按 `selector="class=\"node\""` 核对对象数量 `expected: 2 == matched: 2`，`content_preserved: true`。

已知限制：就地重排覆盖颜色/字体/线宽三类属性的确定性统一，素材图元的「替换内联」与「缺失图稿重画」仍需语言模型按映射执行（随后由内容校验核对数量）；PNG 预览依赖运行环境渲染器，脚本本身不产 PNG。这些在 `SKILL.md` 流程与异常处理中均已写明。
