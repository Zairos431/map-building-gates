"""The distill grader must fail the mistakes a small model will make."""

from __future__ import annotations

import copy
import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from distill.layout import grade_text  # noqa: E402

GOOD = {
    "title": "T",
    "start": "start",
    "goal": "goal",
    "start_pos": [0, -2],
    "rooms": [
        {"id": "start", "purpose": "spawn", "center": [0, -3], "size": [6, 6], "color": "a", "look": "hall",
         "sides": {"plus_z": "wall", "minus_z": "door", "plus_x": "wall", "minus_x": "wall"}},
        {"id": "mid", "purpose": "transit", "center": [0, -10], "size": [4, 8], "color": "a", "look": "bunker",
         "sides": {"plus_z": "door", "minus_z": "door", "plus_x": "wall", "minus_x": "wall"}},
        {"id": "goal", "purpose": "fight", "center": [0, -19], "size": [10, 10], "color": "b", "look": "fight",
         "sides": {"plus_z": "door", "minus_z": "wall", "plus_x": "wall", "minus_x": "wall"}},
    ],
    "palette": {"a": [0.5, 0.5, 0.5], "b": [0.6, 0.1, 0.1]},
    "grunts": [{"id": "grunt_goal", "room": "goal", "pos": [0, -20]}],
    "health": [{"id": "health_a", "room": "start", "pos": [1, -4]}],
}


def grade(layout: dict):
    return grade_text(json.dumps(layout))


def broken(fn) -> dict:
    layout = copy.deepcopy(GOOD)
    fn(layout)
    return layout


class DistillGraderTest(unittest.TestCase):
    def test_good_passes(self) -> None:
        result = grade(GOOD)
        self.assertTrue(result.ok, result.detail)

    def test_code_fences_ok(self) -> None:
        self.assertTrue(grade_text("```json\n" + json.dumps(GOOD) + "\n```").ok)

    def test_bad_json(self) -> None:
        self.assertEqual(grade_text('{"rooms": [').failed, ["PARSE"])

    def test_missing_key(self) -> None:
        self.assertEqual(grade(broken(lambda l: l.pop("start_pos"))).failed, ["PARSE"])

    def test_gap_between_rooms(self) -> None:
        result = grade(broken(lambda l: l["rooms"][2].__setitem__("center", [0, -19.5])))
        self.assertIn("D-EXIT-02", result.failed)

    def test_overlap(self) -> None:
        result = grade(broken(lambda l: l["rooms"][1].__setitem__("size", [4, 9])))
        self.assertIn("D-ROOM-03", result.failed)

    def test_misaligned_door(self) -> None:
        result = grade(broken(lambda l: l["rooms"][1].__setitem__("center", [3, -10])))
        self.assertIn("D-EXIT-02", result.failed)

    def test_transit_needs_two_exits(self) -> None:
        def cut(l):
            l["rooms"][1]["sides"]["minus_z"] = "wall"
            l["rooms"][2]["sides"]["plus_z"] = "wall"
        result = grade(broken(cut))
        self.assertIn("D-EXIT-03", result.failed)

    def test_grunt_in_wall(self) -> None:
        result = grade(broken(lambda l: l["grunts"][0].__setitem__("pos", [4.8, -20])))
        self.assertIn("D-ENEMY-02", result.failed)

    def test_no_grunt(self) -> None:
        result = grade(broken(lambda l: l.__setitem__("grunts", [])))
        self.assertIn("D-ENEMY-01", result.failed)

    def test_start_outside(self) -> None:
        result = grade(broken(lambda l: l.__setitem__("start_pos", [0, -8])))
        self.assertIn("D-START-02", result.failed)

    def test_goal_not_toward_minus_z(self) -> None:
        result = grade(broken(lambda l: l.__setitem__("goal", "start") or l.__setitem__("start", "goal")
                              or l.__setitem__("start_pos", [0, -19])))
        self.assertIn("D-MAP-02", result.failed)

    def test_color_missing_from_palette(self) -> None:
        result = grade(broken(lambda l: l["palette"].pop("b")))
        self.assertIn("D-PAL-01", result.failed)

    def test_small_room(self) -> None:
        result = grade(broken(lambda l: l["rooms"][1].__setitem__("size", [3, 8])))
        self.assertIn("D-ROOM-02", result.failed)

    def test_duplicate_id(self) -> None:
        result = grade(broken(lambda l: l["health"][0].__setitem__("id", "grunt_goal")))
        self.assertIn("D-ID-01", result.failed)



class BoundsFormatTest(unittest.TestCase):
    def test_bounds_matches_center(self) -> None:
        from distill.layout import to_bounds

        bounded = to_bounds(GOOD)
        self.assertEqual(bounded["rooms"][0]["x"], [-3, 3])
        self.assertEqual(bounded["rooms"][0]["z"], [-6, 0])
        self.assertTrue(grade(bounded).ok)

    def test_bounds_gap_fails(self) -> None:
        from distill.layout import to_bounds

        bounded = to_bounds(GOOD)
        bounded["rooms"][2]["z"] = [-25, -15]  # 1 m gap below mid (z_min -14)
        self.assertIn("D-EXIT-02", grade(bounded).failed)


class LinksFormatTest(unittest.TestCase):
    def setUp(self) -> None:
        from distill.layout import to_links

        self.linked = to_links(GOOD)

    def test_links_match_sides(self) -> None:
        self.assertNotIn("sides", self.linked["rooms"][0])
        self.assertTrue(self.linked["links"])
        self.assertTrue(grade(self.linked).ok)

    def test_link_without_shared_edge_fails(self) -> None:
        bad = copy.deepcopy(self.linked)
        bad["rooms"][2]["z"] = [r - 1 for r in bad["rooms"][2]["z"]]  # 1 m gap
        g = grade(bad)
        self.assertFalse(g.ok)
        self.assertTrue(any(d.startswith("LINK ") for d in g.detail))

    def test_unknown_room_in_link_is_parse_error(self) -> None:
        bad = copy.deepcopy(self.linked)
        bad["links"].append(["start", "nowhere", "door"])
        self.assertEqual(grade(bad).failed, ["PARSE"])

    def test_missing_link_breaks_path(self) -> None:
        bad = copy.deepcopy(self.linked)
        bad["links"] = bad["links"][:1]
        self.assertIn("D-EXIT-03", grade(bad).failed)

    def test_side_is_worked_out_from_geometry(self) -> None:
        from distill.layout import _sides_from_links

        rooms = [{"id": "a", "x": [0, 6], "z": [-6, 0]}, {"id": "b", "x": [-8, 0], "z": [-7, 1]}]
        sides, problems = _sides_from_links(rooms, [["a", "b", "door"]])
        self.assertEqual(sides, {"a": {"minus_x": "door"}, "b": {"plus_x": "door"}})
        self.assertEqual(problems, [])


if __name__ == "__main__":
    unittest.main()
