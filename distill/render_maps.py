#!/usr/bin/env python3
"""Draw teacher (or student) layouts as a top-down contact sheet (HTML + SVG).

Rooms are filled with their palette color, doors are white gaps, open sides
are dashed, green dot = start, red = grunt, white cross = health pack.
A red border means the layout failed gate-lint.
"""

from __future__ import annotations

import argparse
import html
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from distill.layout import grade_text  # noqa: E402
from phase2.schema import DOOR_W_X, DOOR_W_Z  # noqa: E402

SCALE = 9.0
PAD = 2.0


def _rgb(v) -> str:
    try:
        r, g, b = (max(0, min(255, int(float(c) * 255))) for c in v)
        return f"rgb({r},{g},{b})"
    except Exception:
        return "#888"


def _as_center(layout: dict) -> dict:
    """Bounds-format rooms (x:[min,max], z:[min,max]) -> center/size, for drawing."""
    rooms = []
    for r in layout.get("rooms", []):
        if "x" in r and "z" in r and "center" not in r:
            (x0, x1), (z0, z1) = r["x"], r["z"]
            r = {**r, "center": [(x0 + x1) / 2, (z0 + z1) / 2], "size": [x1 - x0, z1 - z0]}
        rooms.append(r)
    if isinstance(layout.get("links"), list):
        try:
            from layout import _sides_from_links
        except ImportError:
            from distill.layout import _sides_from_links
        try:
            sides, _ = _sides_from_links(rooms, layout["links"])
            rooms = [r if r.get("sides") else {**r, "sides": sides.get(r.get("id"), {})} for r in rooms]
        except Exception:
            pass
    return {**layout, "rooms": rooms}


def svg_for(layout: dict) -> str:
    layout = _as_center(layout)
    rooms = layout.get("rooms", [])
    xs, zs = [], []
    for r in rooms:
        (cx, cz), (w, d) = r["center"], r["size"]
        xs += [cx - w / 2, cx + w / 2]
        zs += [cz - d / 2, cz + d / 2]
    x0, x1, z0, z1 = min(xs) - PAD, max(xs) + PAD, min(zs) - PAD, max(zs) + PAD
    W, H = (x1 - x0) * SCALE, (z1 - z0) * SCALE

    def px(x: float, z: float) -> tuple[float, float]:
        return (x - x0) * SCALE, (z1 - z) * SCALE  # +z up the page, map grows down

    out = [f'<svg viewBox="0 0 {W:.0f} {H:.0f}" width="{W:.0f}" height="{H:.0f}">']
    pal = layout.get("palette", {})
    for r in rooms:
        (cx, cz), (w, d) = r["center"], r["size"]
        a, b = px(cx - w / 2, cz + d / 2)
        out.append(f'<rect x="{a:.1f}" y="{b:.1f}" width="{w*SCALE:.1f}" height="{d*SCALE:.1f}" '
                   f'fill="{_rgb(pal.get(r.get("color"), (0.5, 0.5, 0.5)))}" stroke="#111" stroke-width="2"/>')
        for side, kind in r.get("sides", {}).items():
            if kind == "wall":
                continue
            if side in ("plus_z", "minus_z"):
                z = cz + d / 2 if side == "plus_z" else cz - d / 2
                half = w / 2 if kind == "open" else DOOR_W_Z / 2
                p, q = px(max(cx - half, cx - w / 2), z), px(min(cx + half, cx + w / 2), z)
            else:
                x = cx + w / 2 if side == "plus_x" else cx - w / 2
                half = d / 2 if kind == "open" else DOOR_W_X / 2
                p, q = px(x, max(cz - half, cz - d / 2)), px(x, min(cz + half, cz + d / 2))
            dash = ' stroke-dasharray="4 3"' if kind == "open" else ""
            out.append(f'<line x1="{p[0]:.1f}" y1="{p[1]:.1f}" x2="{q[0]:.1f}" y2="{q[1]:.1f}" '
                       f'stroke="#fff" stroke-width="4"{dash}/>')
        lx, ly = px(cx, cz + d / 2)
        out.append(f'<text x="{lx:.1f}" y="{ly+12:.1f}" font-size="9" text-anchor="middle" fill="#fff">'
                   f'{html.escape(r["id"])}</text>')
    for g in layout.get("grunts", []):
        a, b = px(*g["pos"])
        out.append(f'<circle cx="{a:.1f}" cy="{b:.1f}" r="5" fill="#ff3b30" stroke="#000"/>')
    for h in layout.get("health", []):
        a, b = px(*h["pos"])
        out.append(f'<path d="M{a-5:.1f} {b:.1f}H{a+5:.1f}M{a:.1f} {b-5:.1f}V{b+5:.1f}" stroke="#fff" stroke-width="3"/>')
    a, b = px(*layout["start_pos"])
    out.append(f'<circle cx="{a:.1f}" cy="{b:.1f}" r="5" fill="#34c759" stroke="#000"/>')
    out.append("</svg>")
    return "".join(out)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("inputs", nargs="+", help="jsonl files with {id, brief, layout}")
    parser.add_argument("--out", required=True)
    parser.add_argument("--title", default="Teacher maps")
    args = parser.parse_args(argv)
    cards = []
    for path in args.inputs:
        for line in Path(path).read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            row = json.loads(line)
            layout = row["layout"]
            ok = grade_text(json.dumps(layout)).ok
            try:
                pic = svg_for(layout)
            except Exception as exc:  # unreadable student output
                pic = f"<pre>{html.escape(str(exc))}</pre>"
            cards.append(
                f'<div class="card {"ok" if ok else "bad"}"><div class="hd">{html.escape(row["id"])} · '
                f'{"PASS" if ok else "FAIL"}</div><div class="brief">{html.escape(row["brief"])}</div>{pic}</div>'
            )
    page = (
        "<!DOCTYPE html><html><head><meta charset='utf-8'><title>"+html.escape(args.title)+"</title><style>"
        "body{background:#1b1d21;color:#ddd;font:12px system-ui;margin:16px}"
        ".grid{display:flex;flex-wrap:wrap;gap:12px;align-items:flex-start}"
        ".card{background:#262930;border:2px solid #3a3f48;border-radius:8px;padding:8px;width:250px}"
        ".card.bad{border-color:#ff3b30}.hd{font-weight:600;margin-bottom:2px}.brief{color:#9aa;margin-bottom:6px;min-height:42px}"
        "svg{max-width:234px;height:auto;display:block;margin:auto}"
        "</style></head><body><h2>"+html.escape(args.title)+" (top-down; start at top, map grows down = -Z)</h2>"
        "<p>green = start · red = grunt · white cross = health · white gap = door · dashed = open side</p>"
        f"<div class='grid'>{''.join(cards)}</div></body></html>"
    )
    Path(args.out).write_text(page, encoding="utf-8")
    print(f"wrote {len(cards)} maps -> {args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
