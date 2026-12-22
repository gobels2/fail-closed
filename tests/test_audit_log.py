import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from fail_closed import AuditLog, LogCorrupt, audit_log, read_log

ROOT = Path(__file__).resolve().parent.parent

WRITER = """
import sys
from fail_closed import AuditLog
log = AuditLog(sys.argv[1])
for n in range(25):
    log.outcome(log.intent("move", worker=sys.argv[2], n=n), ok=True)
"""


class AuditLogTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)
        self.path = self.folder / "audit.jsonl"
        self.log = AuditLog(self.path)

    def add_raw(self, data):
        with open(self.path, "ab") as handle:
            handle.write(data)

    # the intent

    def test_intent_is_on_disk_before_it_returns(self):
        synced = []
        real_fsync = os.fsync

        def fsync(descriptor):
            real_fsync(descriptor)
            synced.append(self.path.read_bytes())

        with mock.patch.object(audit_log.os, "fsync", fsync):
            intent_id = self.log.intent("set_price", product="P-01", new=12.5)

        with open(self.path, encoding="utf-8") as second_handle:
            line = second_handle.readline()
        self.assertTrue(line.endswith("\n"))
        record = json.loads(line)
        self.assertEqual(record["id"], intent_id)
        self.assertEqual(record["type"], "intent")
        self.assertEqual(record["action"], "set_price")
        self.assertEqual((record["product"], record["new"]), ("P-01", 12.5))
        self.assertIn(line.encode("utf-8"), synced[0])

    def test_intent_raises_when_the_log_cannot_be_written(self):
        self.path.mkdir()
        with self.assertRaises(OSError):
            self.log.intent("set_price")

    def test_intent_raises_when_the_folder_cannot_be_made(self):
        (self.folder / "file").write_text("x")
        with self.assertRaises(OSError):
            AuditLog(self.folder / "file" / "audit.jsonl").intent("set_price")

    def test_intent_raises_when_the_disk_does_not_confirm(self):
        with mock.patch.object(audit_log.os, "fsync", side_effect=OSError("disk full")):
            with self.assertRaises(OSError):
                self.log.intent("set_price")

    def test_value_that_json_cannot_hold_raises_and_writes_nothing(self):
        for value in (object(), float("nan"), "\ud800"):
            with self.subTest(value=repr(value)):
                with self.assertRaises((TypeError, ValueError)):
                    self.log.intent("set_price", value=value)
        self.assertEqual(read_log(self.path), [])

    def test_a_field_cannot_replace_a_field_of_the_log(self):
        for name in ("type", "id", "at"):
            with self.subTest(name=name):
                with self.assertRaises(ValueError):
                    self.log.intent("set_price", **{name: "x"})
        with self.assertRaises(ValueError):
            self.log.outcome(self.log.intent("set_price"), ok=True, type="intent")

    def test_missing_folder_is_created(self):
        log = AuditLog(self.folder / "a" / "b" / "audit.jsonl")
        log.intent("set_price")
        self.assertEqual(len(log.pending()), 1)

    # the outcome

    def test_pending_lists_an_intent_with_no_outcome(self):
        done = self.log.intent("set_price", product="P-01")
        failed = self.log.intent("set_price", product="P-02")
        self.log.intent("set_price", product="P-03")
        self.log.outcome(done, ok=True, read_back=12.5)
        self.log.outcome(failed, ok=False, error="refused by the shop")
        self.assertEqual(len(self.log.pending()), 1)
        self.assertEqual(self.log.pending()[0]["product"], "P-03")

    def test_pending_survives_a_new_process(self):
        self.log.intent("set_price", product="P-01")
        self.assertEqual(len(AuditLog(self.path).pending()), 1)

    def test_no_log_yet_means_nothing_pending(self):
        self.assertEqual(self.log.pending(), [])

    def test_outcome_needs_true_or_false(self):
        intent_id = self.log.intent("set_price")
        for unclear in (None, "false", 1):
            with self.subTest(ok=unclear):
                with self.assertRaises(TypeError):
                    self.log.outcome(intent_id, ok=unclear)
        self.assertEqual(len(self.log.pending()), 1)

    def test_outcome_for_an_id_that_no_intent_has_raises(self):
        with self.assertRaises(ValueError):
            self.log.outcome("no such id", ok=True)
        self.log.intent("set_price")
        size = self.path.stat().st_size
        for unknown in ("no such id", "", None):
            with self.subTest(intent_id=unknown):
                with self.assertRaises(ValueError):
                    self.log.outcome(unknown, ok=True)
        self.assertEqual(self.path.stat().st_size, size)
        self.assertEqual(len(self.log.pending()), 1)

    # reading a damaged file

    def test_torn_last_line_is_skipped_and_corrupt_middle_line_raises(self):
        self.log.intent("set_price", product="P-01")
        self.add_raw(b'{"type": "intent", "id": "ab')
        self.assertEqual([r["product"] for r in read_log(self.path)], ["P-01"])

        self.add_raw(b'\n{"type": "outcome"}\n')
        with self.assertRaisesRegex(LogCorrupt, "line 2"):
            read_log(self.path)
        with self.assertRaises(LogCorrupt):
            self.log.pending()

    def test_complete_last_line_that_is_corrupt_raises(self):
        # The newline is the last byte of a write. A line that has it was not cut by a crash.
        for line in (b"not json\n", b"[1]\n", b"\xff\xfe\n"):
            with self.subTest(line=line):
                self.path.write_bytes(line)
                with self.assertRaises(LogCorrupt):
                    read_log(self.path)

    def test_last_line_that_only_lacks_its_newline_still_counts(self):
        self.log.intent("set_price", product="P-01")
        self.path.write_bytes(self.path.read_bytes().rstrip(b"\n"))
        self.assertEqual(len(self.log.pending()), 1)
        self.log.intent("set_price", product="P-02")
        self.assertEqual(len(self.log.pending()), 2)

    def test_next_write_after_a_torn_line_keeps_the_log_readable(self):
        first = self.log.intent("set_price", product="P-01")
        self.add_raw(b'{"type": "outcome", "intent_id": "' + first[:5].encode())
        self.log.intent("set_price", product="P-02")

        records = read_log(self.path)
        self.assertEqual([r["type"] for r in records], ["intent", "torn", "intent"])
        self.assertIn(first[:5], records[1]["text"])
        self.assertEqual([r["type"] for r in self.log.pending()], ["intent", "torn", "intent"])

    def test_intent_that_lost_its_end_is_still_pending(self):
        self.log.intent("set_price", product="P-01")
        self.path.write_bytes(self.path.read_bytes()[:-2])      # the last "}" and the newline
        self.assertEqual(read_log(self.path), [])
        before = self.log.pending()
        self.assertEqual([r["type"] for r in before], ["torn"])
        self.assertIn("P-01", before[0]["text"])

        second = self.log.intent("set_price", product="P-02")   # this write closes the cut line
        self.log.outcome(second, ok=True)
        after = self.log.pending()
        self.assertEqual([(r["type"], r["id"]) for r in after], [("torn", before[0]["id"])])

    def test_a_failure_while_a_cut_line_is_closed_loses_nothing(self):
        self.log.intent("set_price", product="P-01")
        self.path.write_bytes(self.path.read_bytes()[:-2])
        damaged, before = self.path.read_bytes(), self.log.pending()
        real_to_line = audit_log._to_line

        def to_line(record):
            if record["type"] == "torn":
                raise OSError("power cut")
            return real_to_line(record)

        for name, failure in (("_to_line", mock.patch.object(audit_log, "_to_line", to_line)),
                              ("fsync", mock.patch.object(audit_log.os, "fsync", side_effect=OSError("full"))),
                              ("replace", mock.patch.object(audit_log.os, "replace", side_effect=OSError("held")))):
            with self.subTest(failure=name):
                with failure, self.assertRaises(OSError):
                    self.log.intent("set_price", product="P-02")
                self.assertEqual(self.log.pending(), before)
                self.assertEqual(self.path.read_bytes(), damaged)

        self.log.intent("set_price", product="P-03")        # the next write repairs the log
        self.assertEqual([r["type"] for r in self.log.pending()], ["torn", "intent"])

    def test_a_person_can_settle_a_cut_line(self):
        self.add_raw(b'{"type": "intent", "id": "ab')
        cut = self.log.pending()[0]
        self.log.outcome(cut["id"], ok=False, note="checked by hand")
        self.assertEqual(self.log.pending(), [])
        self.assertEqual([r["type"] for r in read_log(self.path)], ["torn", "outcome"])

    def test_record_of_an_unknown_kind_makes_pending_raise(self):
        intent = b'{"type": "intent", "id": "a", "action": "x"}'
        for line in (b"{}", b'{"type": "Intent", "id": "a"}', b'{"type": null}', b'{"type": ["intent"]}',
                     b'{"type": "intent"}', b'{"type": "intent", "id": 7}', b'{"type": "torn"}',
                     b'{"type": "outcome"}'):
            for data in (line + b"\n" + intent + b"\n", intent + b"\n" + line):
                with self.subTest(data=data):
                    self.path.write_bytes(data)
                    with self.assertRaises(LogCorrupt):
                        self.log.pending()

    def test_log_that_cannot_be_read_raises(self):
        self.path.mkdir()
        with self.assertRaises(OSError):
            read_log(self.path)

    # one writer at a time

    def test_two_processes_do_not_mix_their_lines(self):
        env = {**os.environ, "PYTHONPATH": str(ROOT)}
        workers = [subprocess.Popen([sys.executable, "-c", WRITER, str(self.path), name], env=env)
                   for name in ("a", "b")]
        self.assertEqual([worker.wait(60) for worker in workers], [0, 0])
        self.assertEqual(len(read_log(self.path)), 100)
        self.assertEqual(self.log.pending(), [])

    def test_a_lock_that_stays_held_raises_and_writes_nothing(self):
        with audit_log._one_writer(self.path):
            with mock.patch.object(audit_log, "LOCK_WAIT_SECONDS", 0.05):
                with self.assertRaises(TimeoutError):
                    self.log.intent("set_price")
        self.assertEqual(read_log(self.path), [])


if __name__ == "__main__":
    unittest.main()
