# SUBMISSION

## 好任务

科研图在作图软件里预览正常，导出后却可能边缘文字被裁、特殊符号缺失甚至打不开；物理尺寸、分辨率、颜色模式、字体或线宽不符，也会影响交付。这个任务值得做，是因为「能导出」和「符合规范、可验证」是两回事：一次错误的 dpi、一个没嵌入的字体或一次被裁切的文字，会直接让图稿无法投稿或印刷。现有工具常犯的错是把导出命令的参数当结果、拿文件头 dpi 标签冒充真实分辨率、未经实测就声称某软件兼容。

本 Skill 面向「规范导出与文件检查」：读取技术要求、调用已有 `make_figure()` 作图脚本、按规范导出 TIFF/PDF/EPS，再逐项实测生成文件的属性与完整性，输出诚实的 `preflight.json`（required/measured/pass + all_pass）。

## 好作品

交付一个可复用的 Skill（`SKILL.md` + `scripts/export_artwork.py` + 模板 + 示例），运行时脚本按题面约定调用：

```bash
python3 scripts/export_artwork.py <要求.json> <作图脚本.py> <输出目录>
```

**关键流程**：

1. **读取**：解析技术要求（`file_name`/格式/尺寸/dpi/颜色模式/压缩/字体嵌入/透明度/线宽/大小上限），加载 `make_figure()`。
2. **导出**：设置图幅与线宽；TIFF 走 Pillow 可控颜色模式（RGB/L/CMYK）与压缩（LZW/deflate/none）与 dpi；PDF/EPS 设 `pdf.fonttype=42`、`ps.fonttype=42` 真正嵌入 TrueType 字体；按要求保留矢量与透明度。
3. **实测（不信任导出命令）**：读真实文件——TIFF 用 Pillow 读像素尺寸/dpi/色彩模式/压缩/透明度/可读性；PDF 解析 MediaBox（物理尺寸）、字体嵌入记录、是否含栅格图；EPS 解析 BoundingBox 与 Type42 字体块；magic bytes 判格式、文件字节数算大小。
4. **预检报告**：`preflight.json` 每项含 `required`/`measured`/`pass`，`all_pass` 汇总；任何未实测的项绝不虚报（如不在某软件中实测就不声称兼容）。
5. **输出**：`<file_name>`、`preflight.json`、`result.json`（含 `case_id` 与题面 `output_contract` 字段）。

**输入**：技术要求 JSON + 提供 `make_figure()` 的作图脚本。**输出**：规范导出的图文件、基于真实文件的预检报告。**不处理**：新增科学数据分析、重新设计科研内容。**硬约束**：实测为准、不伪造 dpi 标签/插值放大、不虚报兼容、失败如实报 `pass:false`。

## 好效果

用自备合成样例实际验证过（非平台正式案例，未编造基准分数）：

- TIFF（6×4 in、300 dpi、RGB、LZW、20 MB 上限）：实测尺寸 6.0/4.0 in、dpi 300、模式 RGB、压缩 lzw、大小 0.124 MB，`all_pass: true`。
- PDF（3.5×2.6 in、要求字体嵌入）：设 fonttype=42 后实测字体已嵌入，`all_pass: true`。
- EPS（5×3 in、要求字体嵌入）：实测含 Type42 TrueType 字体块，`all_pass: true`。
- 诚实性：把 `max_file_size_mb` 设为 0.0001 时，`preflight.json` 如实报 `pass:false`（meas=0.122），`result.json` 记 `status:partial`——说明预检值来自真实文件而非导出参数。

已知限制：EPS/PostScript 不支持透明度（脚本如实标注 not-applicable 而非假装保留）；CMYK 带透明度时只能回退 RGBA 并在报告注明；PDF/EPS 的「画面是否被裁切/文字缺失」目前主要靠尺寸与字体嵌入的实测，逐像素的画面完整性检查需外部渲染器，脚本不虚构该检查。这些在 `SKILL.md` 异常处理中均已写明。
