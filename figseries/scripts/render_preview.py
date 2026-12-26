#!/usr/bin/env python3
"""Render PNG previews from FINAL SVGs with a real SVG renderer.

Probe order: rsvg-convert -> inkscape -> chromium/chrome headless. If none is
available, no PNG is fabricated: the limitation is recorded and the exit code
is 3 (renderer missing) so the agent can mark the preview as unavailable
instead of faking one with an image library.

Every render records: renderer executable + version, the full command, exit
code, SHA-256 of the SVG before rendering and of the produced PNG, and the
PNG dimensions. Usage:

    render_preview.py --figures a.svg b.svg --out-dir /app/output/figures \
        --report /app/output/reports/previews.json

Dependencies: stdlib only; renderers are probed, never installed.
"""
import argparse
import hashlib
import json
import shutil
import subprocess
import sys
from pathlib import Path

SCRIPT_VERSION = "1.0.0"

_CHROME_NAMES = ["chromium", "chromium-browser", "google-chrome", "chrome",
                 "google-chrome-stable", "msedge", "msedge.exe"]
_CHROME_PATHS = [
    r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
    r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
    r"C:\Program Files\Google\Chrome\Application\chrome.exe",
    r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
    "/usr/bin/chromium", "/usr/bin/chromium-browser",
    "/usr/bin/google-chrome", "/opt/google/chrome/chrome",
]


def sha256_file(path: Path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(8192), b""):
            h.update(chunk)
    return h.hexdigest()


def probe_renderers():
    """Return list of (kind, executable) in preference order."""
    found = []
    for exe in ("rsvg-convert", "inkscape"):
        p = shutil.which(exe)
        if p:
            found.append(("rsvg" if exe == "rsvg-convert" else "inkscape", p))
            break
    for exe in _CHROME_NAMES:
        p = shutil.which(exe)
        if p:
            found.append(("chrome", p))
            break
    if not found:
        for cand in _CHROME_PATHS:
            if Path(cand).exists():
                found.append(("chrome", cand))
                break
    return found


def build_command(kind, exe, svg: Path, png: Path, width=None):
    if kind == "rsvg":
        cmd = [exe, str(svg), "-o", str(png)]
        if width:
            cmd += ["-w", str(width)]
        return cmd
    if kind == "inkscape":
        cmd = [exe, str(svg), "--export-type=png", f"--export-filename={png}"]
        if width:
            cmd.append(f"--export-width={width}")
        return cmd
    # chrome headless screenshot of the raw SVG
    size = f"--window-size={width},800" if width else "--window-size=800,600"
    return [exe, "--headless", "--disable-gpu", "--no-sandbox",
            f"--screenshot={png}", size, Path(svg).resolve().as_uri()]


def png_size(png: Path):
    """Read width/height from the PNG IHDR without any image library."""
    try:
        with open(png, "rb") as f:
            head = f.read(26)
        if head[:8] != b"\x89PNG\r\n\x1a\n" or head[12:16] != b"IHDR":
            return None
        w = int.from_bytes(head[16:20], "big")
        h = int.from_bytes(head[20:24], "big")
        return {"width": w, "height": h}
    except Exception:  # noqa: BLE001
        return None


def render_one(kind, exe, svg: Path, out_dir: Path, width=None):
    png = out_dir / (svg.stem + ".png")
    cmd = build_command(kind, exe, svg, png, width)
    svg_hash = sha256_file(svg)
    proc = subprocess.run(cmd, capture_output=True, text=True, timeout=120)
    ok = proc.returncode == 0 and png.exists() and png.stat().st_size > 0
    rec = {"figure": svg.name, "renderer": kind, "executable": exe,
           "command": cmd, "exit_code": proc.returncode,
           "svg_sha256": svg_hash,
           "png": str(png) if ok else None,
           "png_sha256": sha256_file(png) if ok else None,
           "png_size": png_size(png) if ok else None}
    if not ok:
        rec["error"] = (proc.stderr or proc.stdout or "render failed").strip()[:300]
    return rec


def main():
    ap = argparse.ArgumentParser(description="Render PNG previews from final SVGs")
    ap.add_argument("--figures", nargs="+", required=True)
    ap.add_argument("--out-dir", required=True)
    ap.add_argument("--report", default="")
    ap.add_argument("--width", type=int, default=None,
                    help="optional output pixel width")
    args = ap.parse_args()

    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    renderers = probe_renderers()
    report = {"script_version": SCRIPT_VERSION,
              "renderers_available": [k for k, _ in renderers], "previews": []}

    if not renderers:
        report["status"] = "no_renderer"
        report["limitation"] = ("no SVG renderer found (probed rsvg-convert, "
                                "inkscape, chromium/chrome); PNG previews not "
                                "produced — NOT fabricated with an image library")
    else:
        kind, exe = renderers[0]
        for f in args.figures:
            report["previews"].append(render_one(kind, exe, Path(f), out_dir,
                                                 args.width))
        n_ok = sum(1 for p in report["previews"] if p.get("png"))
        report["status"] = "ok" if n_ok == len(args.figures) else "partial"

    if args.report:
        Path(args.report).parent.mkdir(parents=True, exist_ok=True)
        Path(args.report).write_text(json.dumps(report, ensure_ascii=False, indent=2),
                                     encoding="utf-8")
    print(json.dumps(report, ensure_ascii=False, indent=2))
    sys.exit({"ok": 0, "partial": 2, "no_renderer": 3}[report["status"]])


if __name__ == "__main__":
    main()
