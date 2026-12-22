import tempfile
import unittest
from pathlib import Path

from fail_closed import Switch, SwitchError, read_switch


class SwitchTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / "SWITCH"

    def file_with(self, content):
        data = content if isinstance(content, bytes) else content.encode("utf-8")
        self.path.write_bytes(data)
        return self.path

    def test_absent_switch_is_simulation(self):
        self.assertEqual(read_switch(self.path), Switch(False, None, "absent"))

    def test_live_has_no_cap(self):
        self.assertEqual(read_switch(self.file_with("live")), Switch(True, None, "live"))

    def test_integer_is_a_cap(self):
        self.assertEqual(read_switch(self.file_with("3")), Switch(True, 3, "cap"))

    def test_space_and_newline_around_the_value_are_ignored(self):
        self.assertEqual(read_switch(self.file_with(" 12\r\n")).cap, 12)
        self.assertTrue(read_switch(self.file_with("live\n")).live)

    def test_files_from_windows_editors_are_read(self):
        # Notepad can add a UTF-8 mark. `>` in Windows PowerShell 5.1 writes UTF-16.
        for data in (b"\xef\xbb\xbf3", "3\r\n".encode("utf-16")):
            with self.subTest(data=data):
                self.assertEqual(read_switch(self.file_with(data)).cap, 3)

    def test_invalid_switch_refuses(self):
        for text in ("", "0", "yes", "-1", "3.5", "+3", "1 2", "LIVE", "live 3", "off", "\u0663", "9" * 5000):
            with self.subTest(text=text[:20]):
                with self.assertRaises(SwitchError):
                    read_switch(self.file_with(text))

    def test_bytes_that_are_not_text_refuse(self):
        for data in (b"\xff\xfe3", b"\x803", b"3\x00"):
            with self.subTest(data=data):
                with self.assertRaises(SwitchError):
                    read_switch(self.file_with(data))

    def test_folder_in_place_of_the_file_refuses(self):
        self.path.mkdir()
        with self.assertRaises(SwitchError):
            read_switch(self.path)

    def test_impossible_path_refuses(self):
        with self.assertRaises(SwitchError):
            read_switch("SWITCH\0")


if __name__ == "__main__":
    unittest.main()
