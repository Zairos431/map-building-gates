"""Compact JSON layout <-> MASTER_GAME.md, graded by gate-lint.

A small model is asked to write only the creative/spatial part of a map:
rooms, doors, colors, grunts, health packs and the start point, as 2D [x, z]
positions. ``layout_to_master`` adds the fixed parts (frontmatter constants,
height 3.0, floor_y 0.0, y offsets) and renders a MASTER that the real
``phase2.gates`` lint reads. The converter never repairs a mistake: what the
model wrote is what gets graded.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field

from phase2.gates import lint_text
from phase2.schema import (
    BEGINNER_FLOOR_Y,
    DEFAULT_HEIGHT,
    DETERMINISTIC_GATES,
    GENERALISTIC_GATES,
    GRUNT_Y_OFFSET,
    ITEM_Y_OFFSET,
    SIDE_NAMES,
    SPAWN_Y_OFFSET,
    fmt_list,
    fmt_num,
)


class LayoutError(ValueError):
    """The text is not a usable layout (bad JSON or missing keys)."""


@dataclass
class Grade:
    ok: bool
    failed: list[str] = field(default_factory=list)  # gate ids, or "PARSE"
    detail: list[str] = field(default_factory=list)
    master: str = ""


def extract_json(text: str) -> dict:
    """Take the first {...} object out of model output (tolerates code fences)."""
    start = text.find("{")
    end = text.rfind("}")
    if start < 0 or end <= start:
        raise LayoutError("no JSON object found")
    try:
        value = json.loads(text[start : end + 1])
    except json.JSONDecodeError as exc:
        raise LayoutError(f"invalid JSON: {exc}") from exc
    if not isinstance(value, dict):
        raise LayoutError("top level must be an object")
    return value


def _pt2(raw: object, label: str) -> tuple[float, float]:
    if (
        not isinstance(raw, list)
        or len(raw) != 2
        or not all(isinstance(v, (int, float)) and not isinstance(v, bool) for v in raw)
    ):
        raise LayoutError(f"{label} must be [x, z]")
    return float(raw[0]), float(raw[1])


def _need(obj: dict, key: str, label: str) -> object:
    if key not in obj:
        raise LayoutError(f"{label} is missing {key!r}")
    return obj[key]


def layout_to_master(layout: dict) -> str:
    title = str(layout.get("title", "Untitled Slice"))
    start_id = str(_need(layout, "start", "layout"))
    goal_id = str(_need(layout, "goal", "layout"))
    sx, sz = _pt2(_need(layout, "start_pos", "layout"), "start_pos")
    rooms = _need(layout, "rooms", "layout")
    palette = _need(layout, "palette", "layout")
    grunts = layout.get("grunts", [])
    health = layout.get("health", [])
    if not isinstance(rooms, list) or not isinstance(palette, dict):
        raise LayoutError("rooms must be a list and palette an object")
    if not isinstance(grunts, list) or not isinstance(health, list):
        raise LayoutError("grunts and health must be lists")

    link_sides = _sides_from_links(rooms, layout["links"])[0] if "links" in layout else None

    lines = [
        "---",
        "schema_version: 1",
        "game_id: distill_sample",
        f"title: {title}",
        "mode: progression",
        "status: draft",
        "target: home_fps",
        "target_map: fresh_demo",
        "win: all_grunts_down",
        f"start_room_id: {start_id}",
        f"goal_room_id: {goal_id}",
        f"start_pos: {fmt_list((sx, BEGINNER_FLOOR_Y + SPAWN_Y_OFFSET, sz))}",
        "units: meters",
        "growth_axis: minus_z",
        "---",
        "",
        f"# {title}",
        "",
        "## Map layout",
        "",
    ]
    for i, room in enumerate(rooms):
        if not isinstance(room, dict):
            raise LayoutError(f"rooms[{i}] must be an object")
        rid = str(_need(room, "id", f"rooms[{i}]"))
        if "x" in room and "z" in room:  # bounds format: "x": [x0, x1], "z": [z0, z1]
            x0, x1 = _pt2(room["x"], f"{rid}.x")
            z0, z1 = _pt2(room["z"], f"{rid}.z")
            center = ((x0 + x1) / 2.0, (z0 + z1) / 2.0)
            size = (x1 - x0, z1 - z0)
        else:
            center = _pt2(_need(room, "center", rid), f"{rid}.center")
            size = _pt2(_need(room, "size", rid), f"{rid}.size")
        sides = link_sides.get(rid, {}) if link_sides is not None and "sides" not in room else _need(room, "sides", rid)
        if not isinstance(sides, dict):
            raise LayoutError(f"{rid}.sides must be an object")
        side_txt = ", ".join(f"{s}: {sides.get(s, 'wall')}" for s in SIDE_NAMES)
        lines += [
            f"### Room: {rid}",
            f"- purpose: {room.get('purpose', 'transit')}",
            f"- center: {fmt_list(center)}",
            f"- size: {fmt_list(size)}",
            f"- height: {fmt_num(DEFAULT_HEIGHT)}",
            f"- floor_y: {fmt_num(BEGINNER_FLOOR_Y)}",
            f"- color: {room.get('color', '')}",
            f"- look: {room.get('look', 'bunker')}",
            f"- sides: {{{side_txt}}}",
            "",
        ]
    lines += ["## Palette"]
    for name, rgb in palette.items():
        lines.append(f"- {name}: {json.dumps(rgb)}")
    lines += ["", "## Enemies & spawns", "| id | kind | room | pos [x,y,z] or \"auto\" | tier | notes |", "| --- | --- | --- | --- | --- | --- |"]
    for i, g in enumerate(grunts):
        if not isinstance(g, dict):
            raise LayoutError(f"grunts[{i}] must be an object")
        x, z = _pt2(_need(g, "pos", f"grunts[{i}]"), f"grunts[{i}].pos")
        pos = fmt_list((x, BEGINNER_FLOOR_Y + GRUNT_Y_OFFSET, z))
        lines.append(f"| {_need(g, 'id', f'grunts[{i}]')} | grunt | {_need(g, 'room', f'grunts[{i}]')} | {pos} | all | - |")
    lines += ["", "## Items / pickups", "| id | kind | room | pos [x,y,z] or \"auto\" | tier | notes |", "| --- | --- | --- | --- | --- | --- |"]
    for i, h in enumerate(health):
        if not isinstance(h, dict):
            raise LayoutError(f"health[{i}] must be an object")
        x, z = _pt2(_need(h, "pos", f"health[{i}]"), f"health[{i}].pos")
        pos = fmt_list((x, BEGINNER_FLOOR_Y + ITEM_Y_OFFSET, z))
        lines.append(f"| {_need(h, 'id', f'health[{i}]')} | health_pack | {_need(h, 'room', f'health[{i}]')} | {pos} | all | - |")
    lines += ["", "## Gates", "", "### Deterministic", "| Gate ID | Check | Value | Status |", "| --- | --- | --- | --- |"]
    for gid, check in DETERMINISTIC_GATES:
        lines.append(f"| {gid} | {check} | see lint | claimed |")
    lines += ["", "### Generalistic", "| Gate ID | Field | Default | human_touch |", "| --- | --- | --- | --- |"]
    for gid, fname in GENERALISTIC_GATES:
        lines.append(f"| {gid} | {fname} | from layout | optional |")
    return "\n".join(lines) + "\n"


EDGE_EPS = 0.02
_FACING = (  # (side on room a, side on room b, test)
    ("plus_x", "minus_x", lambda a, b: abs(a[1] - b[0]) <= EDGE_EPS and _span(a[2:], b[2:]) > 0),
    ("minus_x", "plus_x", lambda a, b: abs(a[0] - b[1]) <= EDGE_EPS and _span(a[2:], b[2:]) > 0),
    ("plus_z", "minus_z", lambda a, b: abs(a[3] - b[2]) <= EDGE_EPS and _span(a[:2], b[:2]) > 0),
    ("minus_z", "plus_z", lambda a, b: abs(a[2] - b[3]) <= EDGE_EPS and _span(a[:2], b[:2]) > 0),
)


def _span(a: tuple, b: tuple) -> float:
    return min(a[1], b[1]) - max(a[0], b[0])


def _box(room: dict, label: str) -> tuple[float, float, float, float]:
    """(x0, x1, z0, z1) for a room in either format."""
    if "x" in room and "z" in room:
        x0, x1 = _pt2(room["x"], f"{label}.x")
        z0, z1 = _pt2(room["z"], f"{label}.z")
    else:
        (cx, cz), (w, d) = _pt2(_need(room, "center", label), f"{label}.center"), _pt2(_need(room, "size", label), f"{label}.size")
        x0, x1, z0, z1 = cx - w / 2, cx + w / 2, cz - d / 2, cz + d / 2
    return x0, x1, z0, z1


def _sides_from_links(rooms: list, links: object) -> tuple[dict, list[str]]:
    """Work out which wall each link uses from where the rooms sit.

    Links format: "links": [[room_a, room_b, "door" | "open"], ...]. A link
    whose rooms do not share an edge sets no side (gate-lint then fails the
    exits) and is reported in the second return value. Nothing is moved.
    """
    if not isinstance(links, list):
        raise LayoutError("links must be a list")
    boxes = {}
    for i, room in enumerate(rooms):
        if isinstance(room, dict) and "id" in room:
            boxes[str(room["id"])] = _box(room, str(room["id"]))
    sides: dict[str, dict] = {rid: {} for rid in boxes}
    problems = []
    for i, link in enumerate(links):
        if not isinstance(link, list) or len(link) not in (2, 3):
            raise LayoutError(f"links[{i}] must be [room_a, room_b, kind]")
        a, b = str(link[0]), str(link[1])
        kind = str(link[2]) if len(link) == 3 else "door"
        for rid in (a, b):
            if rid not in boxes:
                raise LayoutError(f"links[{i}] names unknown room {rid!r}")
        for side_a, side_b, test in _FACING:
            if test(boxes[a], boxes[b]):
                sides[a][side_a] = kind
                sides[b][side_b] = kind
                break
        else:
            problems.append(f"LINK {a}-{b}: rooms do not share an edge")
    return sides, problems


def to_links(layout: dict) -> dict:
    """Bounds rooms without sides, plus a links list derived from the sides."""
    bounded = to_bounds(layout)
    rooms = [{k: v for k, v in r.items() if k != "sides"} for r in bounded["rooms"]]
    src = {r["id"]: r for r in layout["rooms"]}
    boxes = {r["id"]: _box(r, r["id"]) for r in layout["rooms"]}
    ids = [r["id"] for r in layout["rooms"]]
    links = []
    for i, a in enumerate(ids):
        for b in ids[i + 1 :]:
            for side_a, side_b, test in _FACING:
                if test(boxes[a], boxes[b]):
                    ka, kb = src[a]["sides"].get(side_a, "wall"), src[b]["sides"].get(side_b, "wall")
                    if ka != "wall" and kb != "wall":  # door+open -> open (a link has one kind)
                        links.append([a, b, ka if ka == kb else "open"])
                    break
    out = {}
    for key, value in bounded.items():
        out[key] = rooms if key == "rooms" else value
        if key == "rooms":
            out["links"] = links
    return out


def to_bounds(layout: dict) -> dict:
    """Rewrite center/size rooms as x/z bounds, key order kept readable."""
    out = dict(layout)
    rooms = []
    for room in layout["rooms"]:
        (cx, cz), (w, d) = room["center"], room["size"]
        new = {"id": room["id"], "purpose": room.get("purpose", "transit")}
        new["x"] = [_clean(cx - w / 2), _clean(cx + w / 2)]
        new["z"] = [_clean(cz - d / 2), _clean(cz + d / 2)]
        for key in ("color", "look", "sides"):
            if key in room:
                new[key] = room[key]
        rooms.append(new)
    out["rooms"] = rooms
    return out


def _clean(v: float) -> float | int:
    v = round(v, 3)
    return int(v) if v == int(v) else v


def grade_text(text: str) -> Grade:
    """Grade raw model output. ok only when every D-* gate passes."""
    try:
        layout = extract_json(text)
        master = layout_to_master(layout)
        link_notes = _sides_from_links(layout["rooms"], layout["links"])[1] if "links" in layout else []
    except LayoutError as exc:
        return Grade(ok=False, failed=["PARSE"], detail=[str(exc)])
    report = lint_text(master)
    failed = [r.gate_id for r in report.results if not r.ok]
    detail = link_notes + [f"HOLE {h}" for h in report.holes] + [
        f"{r.gate_id} {r.detail}" for r in report.results if not r.ok
    ]
    if report.holes:
        failed.append("HOLE")
    return Grade(ok=report.ok, failed=failed, detail=detail, master=master)
