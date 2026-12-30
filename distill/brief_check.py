"""Brief-match check: does a layout do what its brief asked?

gate-lint only checks the game's rules. This checks the facts written down for
each eval brief in distill/eval/brief_facts.jsonl (room count, grunt count,
goal direction, path shape, ...). Compass: +x = east, -z = south (the map grows
south), so "left" = west and "right" = east, as in the teacher briefs.

Only links that really touch count as connections. The path is the shortest
chain of connected rooms from start to goal.
"""
from __future__ import annotations

import json
import re
from collections import deque
from pathlib import Path

try:
    from layout import _FACING, _box
except ImportError:  # imported as distill.brief_check
    from distill.layout import _FACING, _box

ROOT = Path(__file__).resolve().parent.parent
FACTS_PATH = ROOT / "distill" / "eval" / "brief_facts.jsonl"
TOL = 1.0  # metres before a center offset counts as a direction


def load_facts(path: Path = FACTS_PATH) -> dict[str, dict]:
    out = {}
    for line in Path(path).read_text().splitlines():
        if line.strip():
            row = json.loads(line)
            out[row["id"]] = row["facts"]
    return out


def _links_from_sides(layout: dict) -> dict:
    """Any side-labelled format (center or bounds) -> same layout plus a links list."""
    rooms = layout["rooms"]
    boxes = {str(r["id"]): _box(r, str(r["id"])) for r in rooms}
    sides = {str(r["id"]): r.get("sides", {}) or {} for r in rooms}
    ids, links = list(boxes), []
    for i, a in enumerate(ids):
        for b in ids[i + 1 :]:
            for side_a, side_b, test in _FACING:
                if test(boxes[a], boxes[b]):
                    ka, kb = sides[a].get(side_a, "wall"), sides[b].get(side_b, "wall")
                    if ka != "wall" and kb != "wall":
                        links.append([a, b, ka if ka == kb else "open"])
                    break
    return {**layout, "links": links}


class View:
    """Rooms, touching links, path and items of one layout."""

    def __init__(self, layout: dict):
        if "links" not in layout:
            layout = _links_from_sides(layout)
        self.layout = layout
        self.ids = [str(r["id"]) for r in layout["rooms"]]
        self.box = {str(r["id"]): _box(r, str(r["id"])) for r in layout["rooms"]}
        self.adj: dict[str, dict[str, str]] = {i: {} for i in self.ids}
        for link in layout.get("links", []):
            a, b = str(link[0]), str(link[1])
            kind = str(link[2]) if len(link) > 2 else "door"
            if a in self.box and b in self.box and a != b and self._touch(a, b):
                self.adj[a][b] = kind
                self.adj[b][a] = kind
        self.start, self.goal = str(layout.get("start")), str(layout.get("goal"))
        self.path = self._path()
        self.grunts = self._count(layout.get("grunts", []))
        self.health = self._count(layout.get("health", []))

    def _touch(self, a: str, b: str) -> bool:
        return any(test(self.box[a], self.box[b]) for _, _, test in _FACING)

    def _count(self, items: list) -> dict[str, int]:
        n = {i: 0 for i in self.ids}
        for it in items:
            if isinstance(it, dict) and str(it.get("room")) in n:
                n[str(it["room"])] += 1
        return n

    def _path(self) -> list[str]:
        if self.start not in self.adj or self.goal not in self.adj:
            return []
        prev, q = {self.start: None}, deque([self.start])
        while q:
            cur = q.popleft()
            for nxt in self.adj[cur]:
                if nxt not in prev:
                    prev[nxt] = cur
                    q.append(nxt)
        if self.goal not in prev:
            return []
        out, cur = [], self.goal
        while cur is not None:
            out.append(cur)
            cur = prev[cur]
        return out[::-1]

    # geometry helpers
    def center(self, r: str) -> tuple[float, float]:
        x0, x1, z0, z1 = self.box[r]
        return (x0 + x1) / 2, (z0 + z1) / 2

    def size(self, r: str) -> tuple[float, float]:
        x0, x1, z0, z1 = self.box[r]
        return x1 - x0, z1 - z0

    def area(self, r: str) -> float:
        w, d = self.size(r)
        return w * d

    def dirs(self, a: str, b: str) -> set[str]:
        """Compass directions of b's center seen from a's center."""
        (ax, az), (bx, bz) = self.center(a), self.center(b)
        out = set()
        if bx - ax > TOL:
            out.add("east")
        if ax - bx > TOL:
            out.add("west")
        if az - bz > TOL:
            out.add("south")
        if bz - az > TOL:
            out.add("north")
        return out

    def step(self, a: str, b: str) -> str:
        """One letter for a step between touching rooms: which wall of a it crosses."""
        for side_a, _, test in _FACING:
            if test(self.box[a], self.box[b]):
                return {"plus_x": "e", "minus_x": "w", "plus_z": "n", "minus_z": "s"}[side_a]
        return "?"

    def steps(self) -> str:
        return "".join(self.step(a, b) for a, b in zip(self.path, self.path[1:]))

    def degree(self, r: str) -> int:
        return len(self.adj[r])

    def dead_ends(self) -> list[str]:
        return [r for r in self.ids if r not in (self.start, self.goal) and self.degree(r) == 1]

    def has_loop(self) -> bool:
        # connected part holding the start: a cycle exists if edges >= nodes
        seen, q = {self.start}, deque([self.start])
        while q:
            for n in self.adj[q.popleft()]:
                if n not in seen:
                    seen.add(n)
                    q.append(n)
        edges = sum(len(self.adj[r]) for r in seen) // 2
        return edges >= len(seen)

    def side_of(self, room: str, other: str) -> str | None:
        """Which wall of `room` touches `other` (north/south/east/west)."""
        for side_a, _, test in _FACING:
            if test(self.box[room], self.box[other]):
                return {"plus_x": "east", "minus_x": "west", "plus_z": "north", "minus_z": "south"}[side_a]
        return None


def _compress(s: str) -> str:
    return re.sub(r"(.)\1+", r"\1", s)


def check(layout: dict | None, facts: dict) -> list[str]:
    """Return the facts the layout misses (empty list = matches the brief)."""
    if not isinstance(layout, dict):
        return ["no layout"]
    try:
        v = View(layout)
    except Exception as e:  # malformed layout
        return [f"unreadable layout: {e}"]
    miss: list[str] = []
    if not v.path:
        return ["no connected path from start to goal"]
    p, steps = v.path, v.steps()
    mids = p[1:-1]
    total_g, total_h = sum(v.grunts.values()), sum(v.health.values())

    def need(ok: bool, msg: str) -> None:
        if not ok:
            miss.append(msg)

    for key, want in facts.items():
        if key.startswith("_"):  # notes
            continue
        if key == "rooms":
            need(len(v.ids) == want, f"rooms: want {want}, got {len(v.ids)}")
        elif key == "rooms_max":
            need(len(v.ids) <= want, f"rooms: want at most {want}, got {len(v.ids)}")
        elif key == "grunts":
            need(total_g == want, f"grunts: want {want}, got {total_g}")
        elif key == "health":
            need(total_h == want, f"health: want {want}, got {total_h}")
        elif key == "goal_grunts":
            need(v.grunts[v.goal] == want, f"grunts in goal: want {want}, got {v.grunts[v.goal]}")
        elif key == "goal_dir":  # goal center seen from start center
            got = v.dirs(v.start, v.goal)
            need(set(want) <= got, f"goal direction: want {'+'.join(want)}, got {'+'.join(sorted(got)) or 'none'}")
        elif key == "goal_dir_one_of":
            got = v.dirs(v.start, v.goal)
            need(bool(set(want) & got), f"goal direction: want one of {want}, got {sorted(got)}")
        elif key == "steps_regex":  # compressed step letters along the path, e.g. "wse"
            need(re.search(want, _compress(steps)) is not None, f"path shape: want /{want}/, got {_compress(steps)!r}")
        elif key == "step_count_min":  # {"w": 3}: at least 3 westward steps
            for letter, n in want.items():
                need(steps.count(letter) >= n, f"path: want {n}+ '{letter}' steps, got {steps.count(letter)} in {steps!r}")
        elif key == "loop":
            need(v.has_loop() == want, f"loop: want {want}, got {v.has_loop()}")
        elif key == "dead_ends_min":
            need(len(v.dead_ends()) >= want, f"dead ends: want {want}+, got {len(v.dead_ends())}")
        elif key == "all_open":
            kinds = {k for r in v.ids for k in v.adj[r].values()}
            need(kinds == {"open"}, f"links: want all open, got {sorted(kinds)}")
        elif key == "grunts_in":  # {"mid": 1}: each middle room has exactly this many
            for where, n in want.items():
                rooms = {"mid": mids, "all": v.ids}[where]
                bad = [r for r in rooms if v.grunts[r] != n]
                need(not bad and rooms != [], f"grunts: want {n} in each {where} room, off in {bad or 'none'}")
        elif key == "only_last_n_have_grunts":
            last = set(p[-want:])
            ok = all((v.grunts[r] > 0) == (r in last) for r in p) and all(v.grunts[r] == 0 for r in v.ids if r not in p)
            need(ok, f"grunts: want them only in the last {want} rooms, got {[v.grunts[r] for r in p]}")
        elif key == "straight":
            need(len(_compress(steps)) <= 1, f"straight line: path turns ({steps!r})")
        elif key == "start_neighbor":  # {"dir": "east", "item": "health", "dead_end": true}
            ok = False
            for n in v.adj[v.start]:
                if v.side_of(v.start, n) != want["dir"]:
                    continue
                if want.get("item") == "health" and v.health[n] < 1:
                    continue
                if want.get("dead_end") and n in p:
                    continue
                ok = True
            need(ok, f"start: want a room off its {want['dir']} wall" + (f" with {want['item']}" if want.get("item") else ""))
        elif key == "start_off_path_with":  # a room off the start, not on the path, holding item
            ok = any(n not in p and (v.health[n] if want == "health" else v.grunts[n]) > 0 for n in v.adj[v.start])
            need(ok, f"start: want a side room (off the path) with {want}")
        elif key == "narrow_before_goal":  # room right before goal is narrow (short side <= n)
            r = p[-2] if len(p) >= 2 else None
            ok = r is not None and r != v.start and min(v.size(r)) <= want and max(v.size(r)) >= 2 * min(v.size(r))
            need(ok, f"corridor: want a narrow room (<= {want} m wide, long) right before the goal")
        elif key == "corridor_between":  # some middle room is a corridor
            ok = any(min(v.size(r)) <= want and max(v.size(r)) >= 1.5 * min(v.size(r)) for r in mids)
            need(ok, f"corridor: want a middle room <= {want} m wide and long")
        elif key == "goal_width_min":  # east-west size
            need(v.size(v.goal)[0] >= want - 0.01, f"goal width: want {want}+ m, got {v.size(v.goal)[0]:g}")
        elif key == "goal_long_x":
            w, d = v.size(v.goal)
            need(w >= 1.5 * d, f"goal shape: want long east-west (w >= 1.5 d), got {w:g} x {d:g}")
        elif key == "goal_corner_grunts":
            x0, x1, z0, z1 = v.box[v.goal]
            cx, cz = (x0 + x1) / 2, (z0 + z1) / 2
            quads = set()
            for g in v.layout.get("grunts", []):
                if isinstance(g, dict) and str(g.get("room")) == v.goal and isinstance(g.get("pos"), list):
                    gx, gz = g["pos"][:2]
                    if abs(gx - cx) >= (x1 - x0) / 6 and abs(gz - cz) >= (z1 - z0) / 6:
                        quads.add((gx > cx, gz > cz))
            need(len(quads) == 4, f"goal corners: want a grunt near each of 4 corners, got {len(quads)}")
        elif key == "goal_entry":  # wall of the goal the path comes in through
            side = v.side_of(v.goal, p[-2]) if len(p) >= 2 else None
            ok = side in want if isinstance(want, list) else side == want
            need(ok, f"goal entry: want its {want} wall, got {side}")
        elif key == "middle_room_size":  # [w, d] either way round
            ok = any(sorted(v.size(r)) == sorted(want) for r in mids)
            need(ok, f"middle room: want one {want[0]:g} x {want[1]:g}")
        elif key == "start_goal_area_min":
            a, b = v.area(v.start), v.area(v.goal)
            need(a >= want and b >= want, f"big rooms: want start and goal area >= {want}, got {a:g} and {b:g}")
        elif key == "start_area_max":
            need(v.area(v.start) <= want, f"start: want a small room (area <= {want}), got {v.area(v.start):g}")
        elif key == "start_smallest_then_bigger":
            ok = len(p) >= 3 and v.area(p[1]) > v.area(v.start)
            need(ok, "sizes: want the room after the start bigger than the start")
        elif key == "shrinking":
            areas = [v.area(r) for r in p]
            ok = all(a >= b for a, b in zip(areas, areas[1:])) and areas[0] > areas[-1]
            need(ok, f"sizes: want rooms to get smaller toward the goal, got {[round(a) for a in areas]}")
        elif key == "x_increasing":  # each room's center further east than the last
            xs = [v.center(r)[0] for r in p]
            need(all(b > a + 0.01 for a, b in zip(xs, xs[1:])), f"drift: want each room further east, got x {xs}")
        elif key == "start_width_min":
            need(v.size(v.start)[0] >= want, f"start width: want {want}+ m, got {v.size(v.start)[0]:g}")
        elif key == "start_degree_min":
            need(v.degree(v.start) >= want, f"start exits: want {want}+, got {v.degree(v.start)}")
        elif key == "max_degree_min":
            m = max(v.degree(r) for r in v.ids)
            need(m >= want, f"hub: want a room with {want}+ exits, got at most {m}")
        elif key == "hub_goal_dir":  # goal is off the room with 4 exits, in this direction
            hubs = [r for r in v.ids if v.degree(r) >= 4]
            ok = any(v.goal in v.adj[h] and v.side_of(h, v.goal) == want for h in hubs)
            need(ok, f"hub: want the goal off the {want} wall of a 4-exit room")
        elif key == "goal_is_side_room":
            need(v.degree(v.goal) == 1 and len(p) >= 3 and v.degree(p[-2]) >= 3,
                 "goal: want it to be a side room off a room with 3+ exits")
        elif key == "start_open_neighbor_then_door":
            opens = [n for n, k in v.adj[v.start].items() if k == "open"]
            into_goal = v.adj[p[-2]].get(v.goal) if len(p) >= 2 else None
            need(bool(opens) and into_goal == "door", "start pair: want an open wall to a second start room, then a door to the goal")
        elif key == "t_junction":
            ok = False
            for i in range(1, len(p) - 1):
                j = p[i]
                side = [n for n in v.adj[j] if n not in p]
                straight = v.step(p[i - 1], j) == v.step(j, p[i + 1])
                if v.degree(j) == 4 and len(side) == 2 and straight:  # in, out and two arms
                    if all(v.degree(n) == 1 and v.health[n] >= 1 for n in side):
                        ok = True
            need(ok, "T-junction: want a room with two dead-end arms (health in each) and the path going straight on")
        elif key == "dead_end_with":  # a dead-end room holding every listed item kind
            ok = any(all((v.health[r] if k == "health" else v.grunts[r]) >= 1 for k in want) for r in v.dead_ends())
            need(ok, f"dead end: want one holding {' and '.join(want)}")
        elif key == "zigzag":
            c = _compress(steps)
            need("e" in c and "w" in c and len(c) >= 4, f"zigzag: want the path to swing east and west, got {c!r}")
        else:
            miss.append(f"unknown fact {key!r}")
    return miss
