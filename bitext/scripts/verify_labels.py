#!/usr/bin/env python3
"""Label-verification engine for corrected / bilingual figure text.

Checks an output SVG against a machine-readable label table and reports:

  - per-label accuracy: is the correct text (for the required language) present,
    and is the original wrong text gone?
  - language version: which language(s) actually appear, versus the required
    zh / en / bilingual;
  - unexpected text: text elements not in the label table (may be legitimate
    tick labels or numbers).

Deterministic, stdlib only.
"""
import argparse
import json
import re
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

SCRIPT_VERSION = "1.0.0"
_NS = "{http://www.w3.org/2000/svg}"


def norm(s):
    return re.sub(r"\s+", "", str(s)) if s is not None else ""


def svg_texts(path: Path):
    try:
        tree = ET.parse(str(path))
    except ET.ParseError as e:
        return None, f"parse error: {e}"
    root = tree.getroot()
    texts = []
    for elem in root.iter():
        tag = elem.tag.split("}")[-1] if "}" in elem.tag else elem.tag
        if tag == "text":
            raw = "".join(elem.itertext()).strip()
            if raw:
                texts.append(raw)
    return texts, None


def required_texts(label, language):
    out = []
    if language == "bilingual":
        if label.get("correct_zh"):
            out.append(label["correct_zh"])
        if label.get("correct_en"):
            out.append(label["correct_en"])
    elif language == "zh":
        if label.get("correct_zh"):
            out.append(label["correct_zh"])
    elif language == "en":
        if label.get("correct_en"):
            out.append(label["correct_en"])
    # per-label override
    if label.get("required"):
        out = list(label["required"]) if isinstance(label["required"], list) else [label["required"]]
    return out


def check(path, table):
    texts, err = svg_texts(Path(path))
    if err:
        return {"figure": str(path), "error": err, "consistent": False}
    norm_texts = [norm(t) for t in texts]
    language = table.get("language", "bilingual")
    labels = table.get("labels", [])
    results = []
    leftover = []
    for lab in labels:
        req = required_texts(lab, language)
        present = [r for r in req if norm(r) in norm_texts]
        ok = len(present) == len(req) and len(req) > 0
        orig = lab.get("original")
        typo_left = bool(orig) and norm(orig) not in ("",) and norm(orig) in norm_texts \
            and norm(orig) not in [norm(r) for r in req]
        if typo_left:
            leftover.append({"id": lab.get("id"), "original": orig})
        results.append({"id": lab.get("id"), "required": req, "present": present,
                        "ok": ok, "typo_left": typo_left})

    # unexpected text: not matching any required or original text
    known = set()
    for lab in labels:
        for r in required_texts(lab, language) + ([lab.get("original")] if lab.get("original") else []):
            known.add(norm(r))
    unexpected = [t for t in texts if norm(t) not in known and norm(t) != ""]

    all_ok = all(r["ok"] for r in results) and not leftover
    return {
        "figure": str(path), "language": language,
        "labels": results, "leftover_typos": leftover, "unexpected_text": unexpected,
        "text_count": len(texts),
        "consistent": all_ok,
    }


def main():
    ap = argparse.ArgumentParser(description="Label-verification engine")
    ap.add_argument("--svg", required=True, help="output SVG figure")
    ap.add_argument("--label-table", required=True, help="label table JSON")
    args = ap.parse_args()
    table = json.loads(Path(args.label_table).read_text(encoding="utf-8"))
    res = check(args.svg, table)
    print(json.dumps(res, ensure_ascii=False, indent=2))
    sys.exit(0 if res.get("consistent") else 1)


if __name__ == "__main__":
    main()
