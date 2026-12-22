import json
import tempfile
import unittest
from pathlib import Path

from fail_closed import PlanMismatch, check_plan_agreement, plan_digest, write_reviewed_plan


def plan():
    return [
        {"id": "P-01", "old": 100.0, "new": 110.0},
        {"id": "P-02", "old": 50.0, "new": 48.5},
    ]


class PlanGateTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / "reviewed_plan.json"

    def test_same_plan_passes(self):
        digest = write_reviewed_plan(plan(), self.path)
        self.assertEqual(digest, plan_digest(plan()))
        self.assertIsNone(check_plan_agreement(plan(), self.path))

    def test_digest_ignores_the_order_of_keys_only(self):
        turned = [dict(reversed(list(row.items()))) for row in plan()]
        self.assertEqual(plan_digest(turned), plan_digest(plan()))
        self.assertNotEqual(plan_digest(list(reversed(plan()))), plan_digest(plan()))
        self.assertRegex(plan_digest(plan()), r"\A[0-9a-f]{64}\Z")

    def test_changed_plan_is_refused(self):
        write_reviewed_plan(plan(), self.path)
        changed = plan()
        changed[1]["new"] = 48.51
        with self.assertRaises(PlanMismatch) as caught:
            check_plan_agreement(changed, self.path)
        self.assertEqual(str(caught.exception),
                         "the plan changed after the review: row 2: new was 48.5, now 48.51")

    def test_every_kind_of_difference_is_refused(self):
        write_reviewed_plan([{"id": "P-01", "new": 1, "tags": ("a", "b")}], self.path)
        self.assertIsNone(check_plan_agreement([{"id": "P-01", "new": 1, "tags": ["a", "b"]}], self.path))
        for row in ({"id": "P-01", "new": 1.0, "tags": ["a", "b"]}, {"id": "P-01", "new": 1},
                    {"id": "P-01", "new": 1, "tags": ["a", "b"], "note": None}, {}, None):
            with self.subTest(row=row):
                with self.assertRaisesRegex(PlanMismatch, "row 1: ."):
                    check_plan_agreement([row], self.path)

    def test_added_or_removed_row_is_refused(self):
        write_reviewed_plan(plan(), self.path)
        for other in (plan()[:1], plan() + [{"id": "P-03"}], []):
            with self.subTest(rows=len(other)):
                with self.assertRaises(PlanMismatch):
                    check_plan_agreement(other, self.path)

    def test_absent_reviewed_plan_is_refused(self):
        with self.assertRaisesRegex(PlanMismatch, "no reviewed plan"):
            check_plan_agreement(plan(), self.path)

    def test_reviewed_file_that_is_damaged_is_refused(self):
        for text in ("", "{", "[]", "null", '{"plan": []}', '{"digest": null, "plan": [NaN]}'):
            with self.subTest(text=text):
                self.path.write_text(text)
                with self.assertRaises(PlanMismatch):
                    check_plan_agreement([], self.path)

    def test_reviewed_file_with_a_repeated_key_is_refused(self):
        # A person reads the first value and JSON keeps the last one.
        write_reviewed_plan(plan(), self.path)
        text = self.path.read_text(encoding="utf-8")
        self.path.write_text(text.replace('"new": 110.0', '"new": 101.0, "new": 110.0'), encoding="utf-8")
        with self.assertRaisesRegex(PlanMismatch, "damaged"):
            check_plan_agreement(plan(), self.path)

    def test_folder_in_place_of_the_file_is_refused(self):
        self.path.mkdir()
        with self.assertRaises(PlanMismatch):
            check_plan_agreement(plan(), self.path)

    def test_reviewed_file_changed_by_hand_is_refused(self):
        write_reviewed_plan(plan(), self.path)
        stored = json.loads(self.path.read_text(encoding="utf-8"))
        stored["plan"][0]["new"] = 999.0
        self.path.write_text(json.dumps(stored), encoding="utf-8")
        changed = plan()
        changed[0]["new"] = 999.0
        with self.assertRaisesRegex(PlanMismatch, "after it was written"):
            check_plan_agreement(changed, self.path)

    def test_value_that_json_cannot_hold_is_never_a_plan(self):
        with self.assertRaises(ValueError):
            write_reviewed_plan([{"new": float("nan")}], self.path)
        with self.assertRaises(TypeError):
            write_reviewed_plan([{"new": object()}], self.path)
        self.assertFalse(self.path.exists())


if __name__ == "__main__":
    unittest.main()
