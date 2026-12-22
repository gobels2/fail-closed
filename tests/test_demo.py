import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "demo"))

import reprice_agent as agent
import run_demo
from fail_closed import PlanMismatch, read_log


class DemoOutputTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        run = subprocess.run([sys.executable, str(ROOT / "demo" / "run_demo.py")],
                             capture_output=True, text=True, encoding="utf-8", timeout=60)
        cls.code, cls.errors = run.returncode, run.stderr
        cls.scenes = run.stdout.split("\nScene ")[1:]

    def test_it_ends_well_and_shows_six_scenes(self):
        self.assertEqual((self.code, self.errors), (0, ""))
        self.assertEqual([scene[0] for scene in self.scenes], list("123456"))

    def test_scene_1_wrong_cost_trips_the_breaker(self):
        self.assertIn("STOPPED by the circuit breaker", self.scenes[0])
        self.assertIn("a move of 900.0%, over the limit of 30%", self.scenes[0])
        self.assertIn("prices changed in the shop: 0", self.scenes[0])

    def test_scene_2_no_switch_is_a_simulation(self):
        self.assertIn("SIMULATION: no switch file", self.scenes[1])
        self.assertIn("prices changed in the shop: 0", self.scenes[1])

    def test_scene_3_cap_of_three(self):
        self.assertIn("STOPPED by the switch: the cap is 3", self.scenes[2])
        self.assertIn("prices left: 1. They need a new plan and a new review", self.scenes[2])
        self.assertIn("prices changed in the shop: 3", self.scenes[2])
        order = [line.split()[1] for line in self.scenes[2].splitlines() if line.startswith("  log ")]
        self.assertEqual(order, ["intent", "outcome"] * 3)

    def test_scene_4_changed_plan_is_refused(self):
        self.assertIn("STOPPED by the plan gate", self.scenes[3])
        self.assertIn("prices changed in the shop: 0", self.scenes[3])

    def test_scene_5_crash_leaves_one_pending_intent(self):
        self.assertIn("STOPPED by the audit log: 1 pending intent", self.scenes[4])
        self.assertIn("prices changed in the shop: 0", self.scenes[4])

    def test_scene_6_mirror_does_not_run(self):
        self.assertIn("STOPPED by the mirror guard: exit code 3", self.scenes[5])
        self.assertIn("prices changed in the shop: 0", self.scenes[5])


class AgentTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)
        run_demo.new_shop(self.folder)

    def prices(self):
        return [p["price"] for p in json.loads((self.folder / "shop.json").read_text(encoding="utf-8"))]

    def test_the_sample_has_ten_products_and_four_new_prices(self):
        self.assertEqual(len(self.prices()), 10)
        plan = agent.make_plan(self.folder)
        self.assertEqual(sum(row["old"] != row["new"] for row in plan), 4)

    def test_live_run_changes_every_price_of_the_plan(self):
        plan = agent.make_plan(self.folder)
        (self.folder / "SWITCH").write_text("live")
        self.assertEqual(agent.apply_plan(self.folder, say=lambda line: None), 4)
        self.assertEqual(self.prices(), [row["new"] for row in plan])

    def test_the_rest_after_a_cap_needs_a_new_plan(self):
        agent.make_plan(self.folder)
        (self.folder / "SWITCH").write_text("3")
        self.assertEqual(agent.apply_plan(self.folder, say=lambda line: None), 3)
        with self.assertRaises(PlanMismatch):
            agent.apply_plan(self.folder, say=lambda line: None)
        agent.make_plan(self.folder)
        self.assertEqual(agent.apply_plan(self.folder, say=lambda line: None), 1)

    def test_an_unfinished_log_stops_the_next_run_and_says_what_is_open(self):
        agent.make_plan(self.folder)
        (self.folder / "SWITCH").write_text("live")
        intent = b'{"type": "intent", "id": "%d", "action": "set_price"}\n'
        cut = b'{"type": "intent", "id": "ab'
        for log, found in ((intent % 1, "1 pending intent."), (intent % 1 + intent % 2, "2 pending intents."),
                           (cut, "1 cut log line."), (intent % 1 + cut, "1 pending intent and 1 cut log line.")):
            with self.subTest(found=found):
                (self.folder / "audit.jsonl").write_bytes(log)
                with self.assertRaises(agent.Stopped) as caught:
                    agent.apply_plan(self.folder, say=lambda line: None)
                self.assertTrue(str(caught.exception).startswith(found), str(caught.exception))

    def test_switch_removed_during_the_run_stops_the_next_change(self):
        agent.make_plan(self.folder)
        switch = self.folder / "SWITCH"
        switch.write_text("live")

        def write_and_switch_off(folder, product, price):
            agent.write_price(folder, product, price)
            switch.unlink()

        done = agent.apply_plan(self.folder, write=write_and_switch_off, say=lambda line: None)
        self.assertEqual(done, 1)
        self.assertEqual(len(read_log(self.folder / "audit.jsonl")), 2)

    def test_price_that_did_not_land_is_logged_as_failed_and_stops_the_run(self):
        agent.make_plan(self.folder)
        (self.folder / "SWITCH").write_text("live")
        with self.assertRaises(agent.Stopped):
            agent.apply_plan(self.folder, write=lambda *change: None, say=lambda line: None)
        records = read_log(self.folder / "audit.jsonl")
        self.assertEqual([r["type"] for r in records], ["intent", "outcome"])
        self.assertFalse(records[1]["ok"])

    def test_product_missing_from_the_sheet_stops_the_plan(self):
        sheet = self.folder / "price_sheet.csv"
        sheet.write_text("\n".join(sheet.read_text(encoding="utf-8").splitlines()[:-1]), encoding="utf-8")
        with self.assertRaises(agent.Stopped):
            agent.make_plan(self.folder)


if __name__ == "__main__":
    unittest.main()
