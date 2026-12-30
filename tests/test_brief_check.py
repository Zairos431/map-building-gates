import copy
import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from distill.brief_check import check, load_facts  # noqa: E402
from distill.layout import grade_text, to_links  # noqa: E402

REFS = {
    json.loads(l)["id"]: to_links(json.loads(l)["layout"])
    for l in (ROOT / "distill" / "eval" / "reference_maps.jsonl").read_text().splitlines()
    if l.strip()
}
FACTS = load_facts()


class BriefCheckTest(unittest.TestCase):
    def test_every_brief_has_facts_and_a_reference(self):
        briefs = [json.loads(l)["id"] for l in (ROOT / "distill" / "eval" / "briefs.jsonl").read_text().splitlines() if l.strip()]
        self.assertEqual(sorted(briefs), sorted(FACTS))
        self.assertEqual(sorted(briefs), sorted(REFS))

    def test_reference_maps_pass_rules_and_facts(self):
        for bid, lay in REFS.items():
            with self.subTest(bid):
                self.assertTrue(grade_text(json.dumps(lay)).ok)
                self.assertEqual(check(lay, FACTS[bid]), [])

    def test_wrong_grunt_count_is_caught(self):
        lay = copy.deepcopy(REFS["eval_013"])
        lay["grunts"].append(dict(lay["grunts"][0], id="extra"))
        self.assertTrue(any("grunts" in m for m in check(lay, FACTS["eval_013"])))

    def test_broken_loop_is_caught(self):
        lay = copy.deepcopy(REFS["eval_009"])
        lay["links"] = [l for l in lay["links"] if set(l[:2]) != {"right", "right_down"}]
        self.assertTrue(any("loop" in m for m in check(lay, FACTS["eval_009"])))

    def test_missing_final_turn_is_caught(self):
        lay = copy.deepcopy(REFS["eval_029"])  # west, south, east -> drop the east step
        lay["rooms"] = [r for r in lay["rooms"] if r["id"] != "goal"]
        lay["links"] = [l for l in lay["links"] if "goal" not in l[:2]]
        lay["goal"] = "south_room"
        self.assertTrue(any("path shape" in m for m in check(lay, FACTS["eval_029"])))

    def test_link_between_rooms_that_do_not_touch_is_not_a_connection(self):
        lay = copy.deepcopy(REFS["eval_013"])
        for r in lay["rooms"]:
            if r["id"] == "goal":
                r["z"] = [r["z"][0] - 2, r["z"][1] - 2]  # 2 m gap
        self.assertEqual(check(lay, FACTS["eval_013"]), ["no connected path from start to goal"])

    def test_no_layout(self):
        self.assertEqual(check(None, {"rooms": 2}), ["no layout"])


if __name__ == "__main__":
    unittest.main()
