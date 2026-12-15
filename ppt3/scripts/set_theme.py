#!/usr/bin/env python3
"""Deck-wide font management via the slide master theme.

Adjusting the whole deck's style should happen at the master/theme level, not
by editing text boxes one by one. This script patches the theme XML inside a
.pptx: the major (heading) and minor (body) Latin fonts, optionally also the
East-Asian typeface. Because every placeholder that does not override its font
inherits from the theme, one change re-styles the whole deck.

Usage:
    set_theme.py deck.pptx [--major-font "Georgia"] [--minor-font "Calibri"]
        [--ea-font "Microsoft YaHei"] [-o theme_change.json]

The file is edited in place; the reported before/after font names serve as the
change record. Dependencies: stdlib only.
"""
import argparse
import json
import os
import re
import sys
import zipfile
from pathlib import Path

SCRIPT_VERSION = "1.0.0"

_MAJOR = re.compile(r'(<a:majorFont>.*?<a:latin\s+typeface=")([^"]*)(")', re.S)
_MINOR = re.compile(r'(<a:minorFont>.*?<a:latin\s+typeface=")([^"]*)(")', re.S)
_MAJOR_EA = re.compile(r'(<a:majorFont>.*?<a:ea\s+typeface=")([^"]*)(")', re.S)
_MINOR_EA = re.compile(r'(<a:minorFont>.*?<a:ea\s+typeface=")([^"]*)(")', re.S)


def _patch(xml, rx, new):
    m = rx.search(xml)
    if not m:
        return xml, None, None
    before = m.group(2)
    if new is None or new == before:
        return xml, before, before
    return rx.sub(lambda mm: mm.group(1) + new + mm.group(3), xml, count=1), before, new


def set_theme(path: Path, major=None, minor=None, ea=None):
    changes = []
    tmp = path.with_name(path.stem + ".tmp.pptx")  # same volume for os.replace
    try:
        with zipfile.ZipFile(path) as zin:
            names = zin.namelist()
            contents = {n: zin.read(n) for n in names}
        themes = [n for n in names if re.match(r"ppt/theme/theme\d+\.xml$", n)]
        for name in sorted(themes):
            xml = contents[name].decode("utf-8")
            ch = {"theme": name}
            xml, ch["major_before"], ch["major_after"] = _patch(xml, _MAJOR, major)
            xml, ch["minor_before"], ch["minor_after"] = _patch(xml, _MINOR, minor)
            if ea is not None:
                xml, ch["ea_major_before"], ch["ea_major_after"] = _patch(xml, _MAJOR_EA, ea)
                xml, ch["ea_minor_before"], ch["ea_minor_after"] = _patch(xml, _MINOR_EA, ea)
            contents[name] = xml.encode("utf-8")
            changes.append(ch)
        with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as zout:
            for n in names:
                zout.writestr(n, contents[n])
        os.replace(tmp, path)
    except BaseException:
        tmp.unlink(missing_ok=True)
        raise
    return {"script_version": SCRIPT_VERSION, "deck": str(path),
            "requested": {"major_font": major, "minor_font": minor, "ea_font": ea},
            "changes": changes,
            "changed": any(c.get("major_before") != c.get("major_after")
                           or c.get("minor_before") != c.get("minor_after")
                           or c.get("ea_major_before") != c.get("ea_major_after")
                           or c.get("ea_minor_before") != c.get("ea_minor_after")
                           for c in changes)}


def main():
    ap = argparse.ArgumentParser(description="Deck-wide theme font management")
    ap.add_argument("deck")
    ap.add_argument("--major-font", default=None, help="heading (major) Latin font")
    ap.add_argument("--minor-font", default=None, help="body (minor) Latin font")
    ap.add_argument("--ea-font", default=None, help="East-Asian typeface for both major/minor")
    ap.add_argument("-o", "--out", default=None)
    args = ap.parse_args()
    if not any([args.major_font, args.minor_font, args.ea_font]):
        print("nothing to change: pass at least one of --major-font/--minor-font/--ea-font",
              file=sys.stderr)
        sys.exit(2)
    rep = set_theme(Path(args.deck), args.major_font, args.minor_font, args.ea_font)
    if args.out:
        Path(args.out).write_text(json.dumps(rep, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(rep, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
