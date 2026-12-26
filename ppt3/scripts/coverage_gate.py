#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Coverage gate: is everything that was asked for actually on the slides,
with a source? Complements check_deck.py ("is what is on the slides true?").

Four checks, all read-only:

1. requirements_coverage — every requirement stated in case.json
   (requirements / must_cover / checklist keys) or as a bullet/numbered line
   in task.md must be answered by at least one slide (token overlap between
   the requirement and the slide's title+claim+bullets).
2. number_provenance — every non-trivial numeric token on the slides
   (decimals, percentages, integers >= 20; years and 0-19 excluded as
   structural) must appear in the paper text. An unmatched number is a
   potential fabrication, typo, or memory-rounding.
3. evidence_closure — every slide carries at least one evidence entry with a
   locator (kind + ref/location); a slide asserting content without a source
   is named.
4. figure_evidence_match — every figure placed on a slide is covered by an
   evidence entry referencing it.

Exit codes: 0 ok (soft gaps allowed), 1 hard gap, 2 inputs unreadable.
Missing paper text degrades number_provenance to unknown/soft, never a guess.

Usage:
    coverage_gate.py --outline deck_outline.json --paper paper.txt \
        [--case /input/case.json] [--task-md /input/task.md] \
        --out coverage_report.json
"""
import argparse
import json
import re
import sys
from pathlib import Path

SCRIPT_VERSION = "1.0.0"

_ASCII_RE = re.compile(r"[A-Za-z][A-Za-z0-9]*|\d+(?:\.\d+)?%?")
_CJK_RE = re.compile(r"[一-鿿]+")
_NUM_RE = re.compile(r"\d+\.\d+%?|\d+%|\d{2,}")
_YEAR_RE = re.compile(r"^(19|20)\d{2}$")
_REQ_KEYS = ("requirements", "must_cover", "checklist", "task_requirements",
             "required_claims", "coverage_requirements")
_CONSTRAINT_RE = re.compile(r"分钟|页|时长|受众|audience|minutes|slides|min\b|时间|语言|language",
                            re.IGNORECASE)


def tokens(text):
    """ASCII words/numbers + CJK bigrams, deterministic."""
    out = set()
    for m in _ASCII_RE.finditer(text or ""):
        t = m.group(0).lower()
        if len(t) >= 2 or t.isdigit():
            out.add(t)
    for m in _CJK_RE.finditer(text or ""):
        run = m.group(0)
        if len(run) == 1:
            out.add(run)
        for i in range(len(run) - 1):
            out.add(run[i:i + 2])
    return out


def slide_text(slide):
    parts = [slide.get("title", ""), slide.get("claim", "")]
    for b in slide.get("bullets") or []:
        parts.append(b.get("text", "") if isinstance(b, dict) else str(b))
    for f in slide.get("figures") or []:
        parts.append(f.get("caption", "") if isinstance(f, dict) else str(f))
    return " ".join(p for p in parts if p)


def extract_requirements(case, task_text):
    """Requirements from case.json keys, else task.md bullet/numbered lines."""
    reqs = []
    for k in _REQ_KEYS:
        v = (case or {}).get(k)
        if isinstance(v, list):
            for item in v:
                s = item if isinstance(item, str) else json.dumps(item, ensure_ascii=False)
                if s.strip():
                    reqs.append({"source": f"case.{k}", "text": s.strip()})
        elif isinstance(v, str) and v.strip():
            reqs.append({"source": f"case.{k}", "text": v.strip()})
    if not reqs and task_text:
        for line in task_text.splitlines():
            s = line.strip().lstrip("-*•").strip()
            s = re.sub(r"^\d+[.、)]\s*", "", s)
            if len(s) >= 8 and not _CONSTRAINT_RE.search(s):
                reqs.append({"source": "task.md", "text": s})
    return reqs


def check_requirements(reqs, slides):
    slide_toks = [(s.get("id", f"s{i + 1}"), tokens(slide_text(s)))
                  for i, s in enumerate(slides)]
    results, gaps = [], []
    for r in reqs:
        rt = tokens(r["text"])
        if len(rt) < 3:
            results.append({"requirement": r["text"][:80], "source": r["source"],
                            "status": "unknown", "note": "too few tokens"})
            continue
        best, best_cov = None, 0.0
        for sid, st in slide_toks:
            cov = len(rt & st) / len(rt)
            if cov > best_cov:
                best, best_cov = sid, cov
        status = "covered" if best_cov >= 0.5 else ("weak" if best_cov >= 0.3 else "gap")
        entry = {"requirement": r["text"][:80], "source": r["source"],
                 "status": status, "best_slide": best,
                 "token_coverage": round(best_cov, 2)}
        results.append(entry)
        if status == "gap":
            gaps.append(entry)
    return results, gaps


def check_numbers(slides, paper_text):
    if not paper_text:
        return {"status": "unknown", "reason": "paper text not provided",
                "violations": []}, []
    norm_paper = re.sub(r"[\s,]", "", paper_text)
    violations = []
    for s in slides:
        sid = s.get("id", "?")
        text = slide_text(s)
        for m in _NUM_RE.finditer(text):
            tok = m.group(0)
            core = tok.rstrip("%")
            if _YEAR_RE.match(core):
                continue
            if "." not in core and not tok.endswith("%") and int(core) < 20:
                continue
            if core not in norm_paper:
                violations.append({"slide": sid, "token": tok,
                                   "context": text[max(0, m.start() - 25):m.end() + 25][:70]})
    status = "fail" if violations else "pass"
    return {"status": status, "violations": violations}, violations


def check_evidence(slides):
    missing, fig_mismatch = [], []
    for s in slides:
        sid = s.get("id", "?")
        ev = s.get("evidence") or []
        located = [e for e in ev
                   if isinstance(e, dict) and (e.get("ref") or e.get("location"))]
        if not located:
            missing.append(sid)
        fig_refs = {str(f.get("ref", "")) for f in (s.get("figures") or [])
                    if isinstance(f, dict) and f.get("ref")}
        if fig_refs:
            ev_text = " ".join(str(e.get("ref", "")) + str(e.get("location", ""))
                               for e in ev if isinstance(e, dict))
            for fr in fig_refs:
                num = re.sub(r"\D", "", fr)
                if num and num not in re.sub(r"\D", "", ev_text):
                    fig_mismatch.append({"slide": sid, "figure": fr})
    return missing, fig_mismatch


def main():
    ap = argparse.ArgumentParser(description="Coverage gate for deck outlines")
    ap.add_argument("--outline", required=True)
    ap.add_argument("--paper", default="", help="paper full text (pdftotext output)")
    ap.add_argument("--case", default="")
    ap.add_argument("--task-md", default="")
    ap.add_argument("--out", default="")
    args = ap.parse_args()
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:  # noqa: BLE001
        pass

    try:
        outline = json.loads(Path(args.outline).read_text(encoding="utf-8"))
    except Exception as e:  # noqa: BLE001
        print(json.dumps({"status": "error", "reason": f"outline unreadable: {e}"},
                         ensure_ascii=False))
        sys.exit(2)
    slides = outline.get("slides") or []
    case = {}
    if args.case:
        try:
            case = json.loads(Path(args.case).read_text(encoding="utf-8"))
        except Exception:  # noqa: BLE001
            pass
    task_text = ""
    if args.task_md:
        try:
            task_text = Path(args.task_md).read_text(encoding="utf-8", errors="replace")
        except Exception:  # noqa: BLE001
            pass
    paper_text = ""
    if args.paper:
        try:
            paper_text = Path(args.paper).read_text(encoding="utf-8", errors="replace")
        except Exception:  # noqa: BLE001
            pass

    reqs = extract_requirements(case, task_text)
    req_results, req_gaps = check_requirements(reqs, slides)
    num_result, num_violations = check_numbers(slides, paper_text)
    ev_missing, fig_mismatch = check_evidence(slides)

    # slide-count coverage: a case-declared count is a stated requirement too
    slide_count_gap = None
    declared = None
    for k in ("slide_count", "max_slides", "slides", "page_count", "n_slides"):
        v = (case or {}).get(k)
        if isinstance(v, int) and v > 0:
            declared = v
            break
    max_declared = None
    cons = outline.get("constraints") or {}
    if isinstance(cons.get("slide_count_max"), int):
        max_declared = cons["slide_count_max"]
    if declared and len(slides) < declared:
        slide_count_gap = {"required": declared, "actual": len(slides),
                           "note": "outline has fewer slides than the case requires"}
    elif max_declared and len(slides) > max_declared:
        slide_count_gap = {"max": max_declared, "actual": len(slides),
                           "note": "outline exceeds the declared slide limit"}

    hard = []
    hard += [{"check": "requirements_coverage", **g} for g in req_gaps]
    hard += [{"check": "number_provenance", **v} for v in num_violations]
    hard += [{"check": "evidence_closure", "slide": s} for s in ev_missing]
    hard += [{"check": "figure_evidence_match", **f} for f in fig_mismatch]
    if slide_count_gap and "fewer" in slide_count_gap["note"]:
        hard.append({"check": "slide_count", **slide_count_gap})

    report = {
        "script_version": SCRIPT_VERSION,
        "status": "fail" if hard else ("warn" if num_result["status"] == "unknown"
                                       or any(r["status"] in ("weak", "unknown")
                                              for r in req_results) else "ok"),
        "n_slides": len(slides),
        "requirements": {"n": len(reqs), "results": req_results},
        "number_provenance": num_result,
        "evidence_closure": {"slides_without_located_evidence": ev_missing},
        "figure_evidence_match": {"mismatches": fig_mismatch},
        "slide_count": slide_count_gap or {"status": "ok", "actual": len(slides)},
        "hard_gaps": hard,
    }
    if args.out:
        Path(args.out).parent.mkdir(parents=True, exist_ok=True)
        Path(args.out).write_text(json.dumps(report, ensure_ascii=False, indent=2),
                                  encoding="utf-8")
    print(json.dumps(report, ensure_ascii=False, indent=2))
    sys.exit(1 if hard else 0)


if __name__ == "__main__":
    main()
