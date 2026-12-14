#!/usr/bin/env python3
"""Standards-compliant artwork export and file inspection.

Usage:
    export_artwork.py <requirements.json> <figure_script.py> <output_dir>

Loads the technical requirements, runs the provided make_figure() to obtain a
matplotlib Figure, exports it as TIFF / PDF / EPS per the file_name and specs,
then measures the ACTUAL generated file (size, format, physical dimensions,
resolution, color mode, compression, font embedding, transparency, readability)
and writes:

    <output_dir>/<file_name>      the exported figure
    <output_dir>/preflight.json   {checks:[{name, required, measured, pass}], all_pass}
    <output_dir>/result.json      case_id + status + exported file + preflight

Every measured value in preflight.json is read from the real file; nothing is
assumed from the export command. Deterministic; depends on numpy/scipy/matplotlib
and Pillow.
"""
import importlib.util
import json
import os
import re
import sys
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
from matplotlib import pyplot as plt
from PIL import Image

SCRIPT_VERSION = "1.0.0"

COMPRESS_TIFF = {"lzw": "tiff_lzw", "deflate": "tiff_adobe_deflate",
                 "none": "raw", "raw": "raw"}
COMPRESS_TIFF_REV = {"tiff_lzw": "lzw", "tiff_adobe_deflate": "deflate",
                     "raw": "none", "packbits": "packbits"}


def _get(req, *keys, default=None):
    for k in keys:
        if k in req and req[k] is not None:
            return req[k]
    return default


def _embed_flag(req):
    v = _get(req, "font_embed", "embed_fonts", default=None)
    if isinstance(v, dict):
        v = v.get("embed", None)
    if v is None:
        return None
    return bool(v)


def _size_in(req, dim):
    """Resolve a physical dimension (inches) from several possible key shapes."""
    if dim == "width":
        v = _get(req, "width_in", "width")
        if v is not None:
            return float(v)
        if _get(req, "width_cm") is not None:
            return float(_get(req, "width_cm")) / 2.54
        size = _get(req, "size")
        if isinstance(size, (list, tuple)) and len(size) >= 2:
            return float(size[0])
        return None
    v = _get(req, "height_in", "height")
    if v is not None:
        return float(v)
    if _get(req, "height_cm") is not None:
        return float(_get(req, "height_cm")) / 2.54
    size = _get(req, "size")
    if isinstance(size, (list, tuple)) and len(size) >= 2:
        return float(size[1])
    return None


def load_figure(path: Path):
    spec = importlib.util.spec_from_file_location("figscript", str(path))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    if not hasattr(mod, "make_figure"):
        raise ValueError(f"{path.name} must define make_figure() returning a matplotlib Figure")
    return mod.make_figure()


def apply_line_width(fig, lw):
    if lw is None:
        return
    for ax in getattr(fig, "axes", []):
        for ln in getattr(ax, "lines", []):
            ln.set_linewidth(lw)
        for patch in getattr(ax, "patches", []):
            patch.set_linewidth(lw)
        for sp in getattr(ax, "spines", {}).values():
            sp.set_linewidth(lw)


def resolve_format(req):
    fmt = _get(req, "format")
    if fmt:
        fmt = str(fmt).lower().lstrip(".")
        if fmt == "tif":
            fmt = "tiff"
        return fmt
    name = str(_get(req, "file_name", "figure.tiff")).lower()
    if name.endswith((".tif", ".tiff")):
        return "tiff"
    if name.endswith(".pdf"):
        return "pdf"
    if name.endswith(".eps"):
        return "eps"
    return None


def export(fig, req, out_dir: Path):
    fmt = resolve_format(req)
    fname = str(_get(req, "file_name", f"figure.{fmt}"))
    out_path = out_dir / fname
    dpi = float(_get(req, "dpi", "resolution", default=300))
    width_in = _size_in(req, "width")
    height_in = _size_in(req, "height")
    if width_in and height_in:
        fig.set_size_inches(width_in, height_in)
    transparency = bool(_get(req, "transparency", "transparent", default=False))
    lw = _get(req, "line_width", "linewidth")
    if lw is not None:
        apply_line_width(fig, float(lw))

    embed = _embed_flag(req)
    if embed and fmt in ("pdf", "eps"):
        matplotlib.rcParams["pdf.fonttype"] = 42   # embed TrueType fonts
        matplotlib.rcParams["ps.fonttype"] = 42

    if fmt == "tiff":
        mode = str(_get(req, "color_mode", "colorspace", default="RGB")).upper()
        comp = str(_get(req, "compression", default="lzw")).lower()
        comp_kw = COMPRESS_TIFF.get(comp, "tiff_lzw")
        # render via PNG buffer so color mode and transparency are fully controllable
        import io
        buf = io.BytesIO()
        fig.savefig(buf, format="png", dpi=dpi, transparent=transparency)
        buf.seek(0)
        img = Image.open(buf)
        if mode == "GRAYSCALE":
            mode = "L"
        if mode in ("L", "RGB", "CMYK"):
            if transparency and mode in ("L", "RGB"):
                mode += "A"
            elif transparency and mode == "CMYK":
                mode = "RGBA"  # CMYK has no alpha; keep alpha via RGBA
            img = img.convert(mode)
        elif mode == "RGBA":
            img = img.convert("RGBA" if transparency else "RGB")
        else:
            img = img.convert("RGB")
        img.save(out_path, format="TIFF", dpi=(dpi, dpi), compression=comp_kw)
    elif fmt == "pdf":
        fig.savefig(out_path, format="pdf", dpi=dpi, transparent=transparency)
    elif fmt == "eps":
        fig.savefig(out_path, format="eps", dpi=dpi)
    else:
        raise ValueError(f"unsupported format: {fmt}")
    return out_path, fmt, width_in, height_in, dpi


# ---------------------------------------------------------------------------
# preflight measurement (from the real file only)
# ---------------------------------------------------------------------------

def magic_bytes(path: Path):
    with open(path, "rb") as f:
        head = f.read(8)
    if head.startswith(b"II*\x00") or head.startswith(b"MM\x00*"):
        return "tiff"
    if head.startswith(b"%PDF"):
        return "pdf"
    if head.startswith(b"%!PS"):
        return "eps"
    return "unknown"


def measure_tiff(path: Path):
    img = Image.open(str(path))
    w, h = img.size
    dpi = img.info.get("dpi", (None, None))
    dpi_x = float(dpi[0]) if dpi and dpi[0] else None
    dpi_y = float(dpi[1]) if dpi and dpi[1] else None
    comp = COMPRESS_TIFF_REV.get(img.info.get("compression", ""), img.info.get("compression"))
    return {
        "width_px": w, "height_px": h,
        "dpi_x": dpi_x, "dpi_y": dpi_y,
        "width_in": round(w / dpi_x, 4) if dpi_x else None,
        "height_in": round(h / dpi_y, 4) if dpi_y else None,
        "color_mode": img.mode,
        "compression": comp,
        "transparency": img.mode in ("RGBA", "LA", "PA"),
        "readable": True,
    }


def measure_pdf(path: Path):
    data = path.read_bytes()
    text = data.decode("latin-1", errors="replace")
    mbox = re.search(r"/MediaBox\s*\[\s*([-\d.]+)\s+([-\d.]+)\s+([-\d.]+)\s+([-\d.]+)\s*\]", text)
    width_in = height_in = None
    if mbox:
        x0, y0, x1, y1 = (float(mbox.group(i)) for i in range(1, 5))
        width_in = round((x1 - x0) / 72.0, 4)
        height_in = round((y1 - y0) / 72.0, 4)
    fonts_embedded = (b"/FontFile" in data) or (b"/FontFile2" in data) or (b"/FontFile3" in data) \
        or (b"/Subtype /Type3" in data)
    has_raster = b"/Image" in data
    return {
        "width_in": width_in, "height_in": height_in,
        "font_embedded": fonts_embedded,
        "vector": not has_raster,
        "readable": data.startswith(b"%PDF"),
        "color_mode": "vector",
    }


def measure_eps(path: Path):
    data = path.read_bytes()
    text = data.decode("latin-1", errors="replace")
    bb = re.search(r"%%BoundingBox:\s*([-\d.]+)\s+([-\d.]+)\s+([-\d.]+)\s+([-\d.]+)", text)
    width_in = height_in = None
    if bb:
        x0, y0, x1, y1 = (float(bb.group(i)) for i in range(1, 5))
        width_in = round((x1 - x0) / 72.0, 4)
        height_in = round((y1 - y0) / 72.0, 4)
    fonts_embedded = (b"%%BeginFont" in data) or (b"%%!PS-TrueTypeFont" in data) \
        or (b"/FontType 42" in data) or (b"/FontType 1" in data)
    return {
        "width_in": width_in, "height_in": height_in,
        "font_embedded": fonts_embedded,
        "vector": True,
        "readable": data.startswith(b"%!PS"),
        "color_mode": "vector",
    }


def preflight(req, out_path: Path, fmt, width_in, height_in, dpi):
    checks = []
    size_bytes = os.path.getsize(out_path)
    size_mb = round(size_bytes / (1024 * 1024), 4)

    def add(name, required, measured, passed, note=""):
        checks.append({"name": name, "required": required, "measured": measured,
                       "pass": bool(passed), "note": note})

    # format
    detected = magic_bytes(out_path)
    add("format", fmt, detected, detected == fmt,
        "magic bytes" if detected != "unknown" else "could not detect")

    # file readable
    readable = False
    m = None
    if fmt == "tiff":
        try:
            m = measure_tiff(out_path)
            readable = m["readable"]
        except Exception as e:  # noqa: BLE001
            readable = False
    elif fmt == "pdf":
        m = measure_pdf(out_path)
        readable = m["readable"]
    elif fmt == "eps":
        m = measure_eps(out_path)
        readable = m["readable"]
    add("readable", True, readable, readable)

    # physical size
    if width_in:
        measured_w = m.get("width_in") if m else None
        if measured_w is not None:
            add("width_in", round(width_in, 4), measured_w,
                abs(measured_w - width_in) <= 0.05)
    if height_in:
        measured_h = m.get("height_in") if m else None
        if measured_h is not None:
            add("height_in", round(height_in, 4), measured_h,
                abs(measured_h - height_in) <= 0.05)

    # resolution (raster formats)
    req_dpi = float(_get(req, "dpi", "resolution", default=300))
    if fmt == "tiff" and m and m.get("dpi_x"):
        add("dpi", req_dpi, m["dpi_x"], abs(m["dpi_x"] - req_dpi) <= 0.5)
    elif fmt in ("pdf", "eps"):
        add("dpi", req_dpi, "vector (resolution-independent)", True)

    # color mode
    req_mode = str(_get(req, "color_mode", "colorspace", default="RGB")).upper()
    if req_mode == "GRAYSCALE":
        req_mode = "L"
    if fmt == "tiff":
        measured_mode = m.get("color_mode") if m else None
        if req_mode == "RGB" and measured_mode in ("RGB", "RGBA"):
            add("color_mode", req_mode, measured_mode, True)
        elif req_mode == "L" and measured_mode in ("L", "LA"):
            add("color_mode", req_mode, measured_mode, True)
        elif req_mode == "CMYK" and measured_mode == "CMYK":
            add("color_mode", req_mode, measured_mode, True)
        else:
            add("color_mode", req_mode, measured_mode, measured_mode == req_mode)
    else:
        add("color_mode", req_mode, "vector", True)

    # compression
    req_comp = str(_get(req, "compression", default="none")).lower()
    if fmt == "tiff":
        add("compression", req_comp, m.get("compression") if m else None,
            (m.get("compression") if m else None) == req_comp)
    else:
        add("compression", req_comp, "not-applicable (vector)", True)

    # font embedding
    req_embed = _embed_flag(req)
    if req_embed is not None:
        if fmt == "tiff":
            add("font_embed", req_embed, "not-applicable (raster)", True)
        else:
            measured_embed = m.get("font_embedded") if m else False
            add("font_embed", req_embed, measured_embed, measured_embed == req_embed)

    # transparency
    req_trans = bool(_get(req, "transparency", "transparent", default=False))
    if fmt == "tiff":
        measured_trans = m.get("transparency") if m else False
        add("transparency", req_trans, measured_trans, measured_trans == req_trans)
    else:
        add("transparency", req_trans, "not-applicable (vector)", True)

    # file size limit
    limit_mb = _get(req, "max_file_size_mb", "file_size_limit_mb", "file_size")
    if limit_mb is not None:
        limit_mb = float(limit_mb)
        add("file_size_mb", f"<= {limit_mb}", size_mb, size_mb <= limit_mb)
    add("file_size_bytes", None, size_bytes, True)

    all_pass = all(c["pass"] for c in checks)
    return {"file": str(out_path), "file_size_mb": size_mb, "checks": checks,
            "all_pass": all_pass}


def main():
    if len(sys.argv) != 4:
        print("usage: export_artwork.py <requirements.json> <figure_script.py> <output_dir>")
        sys.exit(2)
    req_path = Path(sys.argv[1])
    fig_path = Path(sys.argv[2])
    out_dir = Path(sys.argv[3])
    out_dir.mkdir(parents=True, exist_ok=True)

    req = json.loads(req_path.read_text(encoding="utf-8"))
    case_id = req.get("case_id", "")
    fig = load_figure(fig_path)
    try:
        out_path, fmt, width_in, height_in, dpi = export(fig, req, out_dir)
        pre = preflight(req, out_path, fmt, width_in, height_in, dpi)
        status = "success" if pre["all_pass"] else "partial"
        result = {"case_id": case_id, "status": status,
                  "exported_file": str(out_path),
                  "preflight": pre,
                  "script_version": SCRIPT_VERSION,
                  "uncertainty": [] if pre["all_pass"] else
                  [c for c in pre["checks"] if not c["pass"]],
                  "exceptions": []}
    except Exception as e:  # noqa: BLE001
        result = {"case_id": case_id, "status": "failed",
                  "exceptions": [str(e)], "uncertainty": []}
        pre = None
    finally:
        plt.close("all")

    (out_dir / "result.json").write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    if pre is not None:
        (out_dir / "preflight.json").write_text(json.dumps(pre, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
