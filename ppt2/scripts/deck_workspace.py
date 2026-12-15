#!/usr/bin/env python3
"""Versioned deck workspace: init / commit / diff / rollback / log.

Keeps every deck outline revision as a JSON version, produces a per-slide diff
between any two versions, and supports rollback to any earlier version — so a
multi-round deck edit never loses track of what changed, why, or how to undo it.

Workspace layout:
  <ws>/versions/v1.json ...   version snapshots (the editable source of truth)
  <ws>/current.json           the current outline (last committed version)
  <ws>/history.json           [{version, message, timestamp, parent}]
  <ws>/diffs/v<N>_v<M>.json   per-slide diff between two versions

Deterministic, stdlib only.
"""
import argparse
import datetime
import json
import sys
from pathlib import Path

SCRIPT_VERSION = "1.2.0"


def now_iso():
    return datetime.datetime.now(datetime.timezone.utc).isoformat()


def load(p):
    return json.loads(Path(p).read_text(encoding="utf-8"))


def save(p, data):
    Path(p).write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


def slide_index(outline):
    slides = outline.get("slides", [])
    return {s.get("id", f"idx{i}"): s for i, s in enumerate(slides)}


def diff_outline(a, b):
    """Per-slide diff: which slides were added/removed, and which fields changed."""
    ia, ib = slide_index(a), slide_index(b)
    added = [sid for sid in ib if sid not in ia]
    removed = [sid for sid in ia if sid not in ib]
    changed = []
    for sid in ia:
        if sid in ib:
            sa, sb = ia[sid], ib[sid]
            field_changes = []
            for key in ("title", "claim", "notes"):
                if sa.get(key) != sb.get(key):
                    field_changes.append({"field": key, "before": sa.get(key), "after": sb.get(key)})
            ba = [b.get("text", b) if isinstance(b, dict) else b for b in sa.get("bullets", [])]
            bb = [b.get("text", b) if isinstance(b, dict) else b for b in sb.get("bullets", [])]
            if ba != bb:
                field_changes.append({"field": "bullets", "before": ba, "after": bb})
            if sa.get("figures") != sb.get("figures"):
                field_changes.append({"field": "figures", "before": sa.get("figures"),
                                      "after": sb.get("figures")})
            if sa.get("evidence") != sb.get("evidence"):
                field_changes.append({"field": "evidence", "before": sa.get("evidence"),
                                      "after": sb.get("evidence")})
            if field_changes:
                changed.append({"slide": sid, "title": sb.get("title", ""), "changes": field_changes})
    return {"added_slides": added, "removed_slides": removed, "changed_slides": changed}


def ws_paths(ws):
    ws = Path(ws)
    return {"ws": ws, "versions": ws / "versions", "current": ws / "current.json",
            "history": ws / "history.json", "diffs": ws / "diffs"}


def init_cmd(ws, outline_path):
    p = ws_paths(ws)
    p["ws"].mkdir(parents=True, exist_ok=True)
    p["versions"].mkdir(exist_ok=True)
    p["diffs"].mkdir(exist_ok=True)
    out = load(outline_path)
    save(p["versions"] / "v1.json", out)
    save(p["current"], out)
    save(p["history"], [{"version": "v1", "message": "initial", "timestamp": now_iso(), "parent": None}])
    return {"status": "initialized", "version": "v1", "workspace": str(p["ws"])}


def outline_warnings(outline):
    """Advisory completeness warnings, surfaced at commit time so problems are
    caught while the change is still being versioned. Never blocks a commit."""
    warnings = []
    slides = outline.get("slides", [])
    ids = [s.get("id") for s in slides]
    dup = sorted({i for i in ids if ids.count(i) > 1})
    if dup:
        warnings.append(f"duplicate slide ids: {dup}")
    for s in slides:
        sid = s.get("id", "?")
        if not (s.get("evidence") or "").__str__().strip():
            warnings.append(f"{sid}: no evidence (paper location) attached")
        if not (s.get("notes") or "").strip():
            warnings.append(f"{sid}: no speaker notes")
        if not (s.get("bullets") or []) and not (s.get("figures") or []):
            warnings.append(f"{sid}: no bullets and no figures (empty page?)")
    return warnings


def commit_cmd(ws, outline_path, message):
    p = ws_paths(ws)
    if not p["history"].exists():
        raise SystemExit("workspace not initialized; run init first")
    history = load(p["history"])
    cur = load(p["current"])
    new = load(outline_path)
    n = len(history) + 1
    ver = f"v{n}"
    prev_ver = history[-1]["version"]
    save(p["versions"] / f"{ver}.json", new)
    d = diff_outline(cur, new)
    save(p["diffs"] / f"{prev_ver}_{ver}.json", d)
    save(p["current"], new)
    history.append({"version": ver, "message": message, "timestamp": now_iso(),
                    "parent": prev_ver})
    save(p["history"], history)
    return {"status": "committed", "version": ver, "parent": prev_ver, "diff": d,
            "warnings": outline_warnings(new)}


def diff_cmd(ws, a, b):
    p = ws_paths(ws)
    va = load(p["versions"] / f"{a}.json")
    vb = load(p["versions"] / f"{b}.json")
    return {"from": a, "to": b, "diff": diff_outline(va, vb)}


def rollback_cmd(ws, to):
    p = ws_paths(ws)
    target = load(p["versions"] / f"{to}.json")
    save(p["current"], target)
    history = load(p["history"])
    history.append({"version": f"{to}-restored", "message": f"rollback to {to}",
                    "timestamp": now_iso(), "parent": history[-1]["version"]})
    save(p["history"], history)
    return {"status": "rolled_back", "current": to}


def log_cmd(ws):
    p = ws_paths(ws)
    return {"history": load(p["history"])}


def main():
    ap = argparse.ArgumentParser(description="Versioned deck workspace")
    ap.add_argument("--workspace", "-w", required=True)
    sub = ap.add_subparsers(dest="cmd", required=True)

    si = sub.add_parser("init"); si.add_argument("--outline", required=True)
    sc = sub.add_parser("commit"); sc.add_argument("--outline", required=True)
    sc.add_argument("--message", default="")
    sd = sub.add_parser("diff"); sd.add_argument("--from", dest="frm", required=True)
    sd.add_argument("--to", required=True)
    sr = sub.add_parser("rollback"); sr.add_argument("--to", required=True)
    sub.add_parser("log")

    args = ap.parse_args()
    if args.cmd == "init":
        r = init_cmd(args.workspace, args.outline)
    elif args.cmd == "commit":
        r = commit_cmd(args.workspace, args.outline, args.message)
    elif args.cmd == "diff":
        r = diff_cmd(args.workspace, args.frm, args.to)
    elif args.cmd == "rollback":
        r = rollback_cmd(args.workspace, args.to)
    else:
        r = log_cmd(args.workspace)
    print(json.dumps(r, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
