import unittest
from decimal import Decimal, localcontext

from fail_closed import CircuitBreakerTripped, check_moves


def rows(*pairs):
    return [{"old": old, "new": new} for old, new in pairs]


class CircuitBreakerTest(unittest.TestCase):
    def trip(self, changes, max_move_pct=30, max_changed_share=1.0, **keys):
        with self.assertRaises(CircuitBreakerTripped) as caught:
            check_moves(changes, max_move_pct=max_move_pct, max_changed_share=max_changed_share, **keys)
        return caught.exception.reasons

    def test_normal_changes_pass(self):
        changes = rows((100.0, 110.0), (50.0, 48.0), (20, 20), (Decimal("9.90"), Decimal("9.90")))
        self.assertIsNone(check_moves(changes, max_move_pct=30, max_changed_share=0.5))

    def test_one_extreme_move_trips(self):
        reasons = self.trip(rows((50.0, 51.0), (100.00, 10.00)))
        self.assertEqual(len(reasons), 1)
        self.assertIn("row 2", reasons[0])
        self.assertIn("90.0%", reasons[0])

    def test_extreme_move_up_trips(self):
        self.assertIn("900.0%", self.trip(rows((10.0, 100.0)))[0])

    def test_a_move_equal_to_the_limit_passes(self):
        # In binary floats, 0.10 to 0.13 measures a little more than 30%.
        self.assertIsNone(check_moves(rows((0.10, 0.13)), max_move_pct=30, max_changed_share=1.0))

    def test_the_decimal_settings_of_the_caller_do_not_matter(self):
        with localcontext() as context:
            context.prec = 2
            self.assertIn("30.4%", self.trip(rows((100.0, 130.4)))[0])
            changes = rows(*[(100.0, 101.0)] * 503, *[(100.0, 100.0)] * 497)
            self.assertIn("503 of 1000", self.trip(changes, max_changed_share=0.502)[0])

    def test_too_many_changes_trip(self):
        changes = rows(*[(100.0, 101.0)] * 9, (100.0, 100.0))
        reasons = self.trip(changes, max_changed_share=0.5)
        self.assertEqual(len(reasons), 1)
        self.assertIn("9 of 10", reasons[0])

    def test_share_equal_to_the_limit_passes(self):
        changes = rows((100.0, 101.0), (100.0, 100.0))
        self.assertIsNone(check_moves(changes, max_move_pct=30, max_changed_share=0.5))

    def test_missing_or_zero_old_value_trips(self):
        for old in (None, 0, 0.0, -5.0, "", "100", True, float("nan"), float("inf")):
            with self.subTest(old=old):
                self.assertIn("old", self.trip(rows((old, 100.0)))[0])
        self.assertIn("old", self.trip([{"new": 100.0}])[0])

    def test_missing_or_zero_new_value_trips(self):
        for new in (None, 0, -5.0, "100", False, float("nan"), float("inf")):
            with self.subTest(new=new):
                self.assertIn("new", self.trip(rows((100.0, new)), max_move_pct=1000)[0])

    def test_every_reason_is_listed(self):
        reasons = self.trip(rows((100.0, 10.0), (None, 5.0), (10.0, 90.0)), max_changed_share=0.5)
        self.assertEqual(len(reasons), 4)

    def test_other_key_names(self):
        changes = [{"before": 100.0, "after": 10.0}]
        self.assertEqual(len(self.trip(changes, old_key="before", new_key="after")), 1)
        self.assertIn("old", self.trip(changes)[0])

    def test_nothing_to_change_passes(self):
        self.assertIsNone(check_moves([], max_move_pct=30, max_changed_share=0.5))

    def test_limit_that_would_switch_the_guard_off_is_refused(self):
        changes = rows((100.0, 10.0))
        for pct in (None, float("nan"), float("inf"), -1, "30"):
            with self.subTest(max_move_pct=pct):
                with self.assertRaises(ValueError):
                    check_moves(changes, max_move_pct=pct, max_changed_share=1.0)
        for share in (None, float("nan"), 50, -0.1):
            with self.subTest(max_changed_share=share):
                with self.assertRaises(ValueError):
                    check_moves(changes, max_move_pct=30, max_changed_share=share)


if __name__ == "__main__":
    unittest.main()
