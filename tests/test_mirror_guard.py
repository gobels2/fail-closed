import contextlib
import io
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from fail_closed import exit_if_mirror, is_mirror, mirror_guard


class MirrorGuardTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.base = Path(folder.name).resolve()
        self.main = self.base / "main"
        self.deep = self.main / "src" / "jobs"
        self.deep.mkdir(parents=True)
        (self.main / ".git" / "worktrees" / "x").mkdir(parents=True)

    def mark(self, folder, name="MIRROR"):
        (folder / name).write_text("this copy only reads\n")

    def worktree(self, gitdir, folder=None):
        folder = folder or self.base / "tree"
        folder.mkdir(parents=True, exist_ok=True)
        (folder / ".git").write_text(f"gitdir: {gitdir}\n", encoding="utf-8")
        return folder

    def test_checkout_without_a_marker_is_not_a_mirror(self):
        self.assertFalse(is_mirror(self.main))
        self.assertFalse(is_mirror(self.deep))

    def test_marker_at_checkout_root_makes_a_mirror(self):
        self.mark(self.main)
        self.assertTrue(is_mirror(self.main))
        self.assertTrue(is_mirror(self.deep))
        (self.deep / "job.py").write_text("")
        self.assertTrue(is_mirror(self.deep / "job.py"))

    def test_marker_above_the_checkout_does_not_count(self):
        self.mark(self.base)
        self.assertFalse(is_mirror(self.deep))

    def test_marker_works_in_a_plain_copy_with_no_git(self):
        copy = self.base / "copy"
        (copy / "src").mkdir(parents=True)
        self.mark(copy)
        self.assertTrue(is_mirror(copy / "src"))

    def test_marker_name_can_change(self):
        self.mark(self.main, "READ_ONLY_COPY")
        self.assertFalse(is_mirror(self.main))
        self.assertTrue(is_mirror(self.main, marker="READ_ONLY_COPY"))

    def test_linked_worktree_of_a_mirror_is_a_mirror(self):
        tree = self.worktree(f"{self.main.as_posix()}/.git/worktrees/x")
        self.assertFalse(is_mirror(tree))
        self.mark(self.main)
        self.assertTrue(is_mirror(tree))

    def test_worktree_with_a_relative_link_is_followed(self):
        tree = self.worktree("../main/.git/worktrees/x")
        self.mark(self.main)
        self.assertTrue(is_mirror(tree))

    def test_submodule_of_a_mirror_is_a_mirror(self):
        module = self.worktree("../.git/modules/lib", self.main / "lib")
        self.assertFalse(is_mirror(module))
        self.mark(self.main)
        self.assertTrue(is_mirror(module))

    def test_git_file_that_says_nothing_useful_counts_as_a_mirror(self):
        tree = self.base / "tree"
        tree.mkdir()
        for data in (b"", b"hello\n", b"gitdir:\n", b"\xff\xfe\x00", b"gitdir: ../gone/.git/worktrees/x\n"):
            with self.subTest(data=data):
                (tree / ".git").write_bytes(data)
                self.assertTrue(is_mirror(tree))

    def test_checkout_with_its_git_folder_elsewhere_uses_its_own_marker(self):
        # `git init --separate-git-dir` leaves a .git file in the main checkout.
        tree = self.worktree("../store")
        self.assertFalse(is_mirror(tree))
        self.mark(tree)
        self.assertTrue(is_mirror(tree))

    def test_folder_that_cannot_be_checked_counts_as_a_mirror(self):
        with mock.patch.object(mirror_guard.os, "listdir", side_effect=PermissionError("denied")):
            self.assertTrue(is_mirror(self.main))

    def test_start_that_does_not_exist_counts_as_a_mirror(self):
        self.assertFalse(is_mirror(self.main))
        for start in (self.base / "mian", self.main / "src" / "jbos", f"{self.base}/%USERPROFILE%/main",
                      "", " ", " \t\n", Path(" ")):
            with self.subTest(start=str(start)):
                self.assertTrue(is_mirror(start))

    def test_home_sign_is_not_expanded_and_counts_as_a_mirror(self):
        with mock.patch.dict(os.environ, {"HOME": str(self.base), "USERPROFILE": str(self.base)}):
            self.assertFalse(is_mirror(os.path.expanduser("~/main")))
            self.assertTrue(is_mirror("~/main"))

    def test_exit_if_mirror_says_that_the_start_does_not_exist(self):
        errors = io.StringIO()
        with contextlib.redirect_stderr(errors), self.assertRaises(SystemExit) as caught:
            exit_if_mirror("the price job", start=self.base / "mian")
        self.assertEqual(caught.exception.code, 3)
        self.assertIn("cannot check", errors.getvalue())
        self.assertIn("mian", errors.getvalue())

    def test_names_that_are_a_marker(self):
        # Notepad adds .txt to the name, and the Windows Explorer does not show it.
        for name in ("MIRROR", "mirror", "MIRROR.txt", "mirror.txt"):
            with self.subTest(name=name):
                self.mark(self.main, name)
                self.assertTrue(is_mirror(self.deep))
                self.assertTrue(is_mirror(self.worktree("../main/.git/worktrees/x")))
                (self.main / name).unlink()
                self.assertFalse(is_mirror(self.deep))

    def test_names_that_are_not_a_marker(self):
        for name in ("mirror.py", "mirror.md", "mirrors", "MIRROR.txt.bak"):
            with self.subTest(name=name):
                self.mark(self.main, name)
                self.assertFalse(is_mirror(self.deep))
        (self.main / "mirror-tools").mkdir()
        self.assertFalse(is_mirror(self.deep))

    def test_marker_that_is_not_a_plain_name_counts_as_a_mirror(self):
        for marker in ("", "ops/MIRROR", "ops\\MIRROR"):
            with self.subTest(marker=marker):
                self.assertTrue(is_mirror(self.main, marker=marker))

    def test_default_start_checks_the_working_folder_and_the_library_folder(self):
        before = os.getcwd()
        self.addCleanup(os.chdir, before)
        library = self.main / "fail_closed"
        library.mkdir()
        clean = self.base / "clean"
        (clean / ".git").mkdir(parents=True)
        with mock.patch.object(mirror_guard, "__file__", str(library / "mirror_guard.py")):
            os.chdir(clean)
            self.assertFalse(is_mirror())
            self.mark(self.main)
            self.assertTrue(is_mirror())     # a scheduler can start the job in another folder
        with mock.patch.object(mirror_guard, "__file__", str(clean / "mirror_guard.py")):
            self.assertFalse(is_mirror())
            os.chdir(self.deep)
            self.assertTrue(is_mirror())
        os.chdir(before)

    def test_exit_if_mirror_exits_3(self):
        self.mark(self.main)
        errors = io.StringIO()
        with contextlib.redirect_stderr(errors), self.assertRaises(SystemExit) as caught:
            exit_if_mirror("the price job", start=self.deep)
        self.assertEqual(caught.exception.code, 3)
        self.assertEqual(errors.getvalue().count("\n"), 1)
        self.assertIn("the price job", errors.getvalue())
        self.assertIn("MIRROR", errors.getvalue())

    def test_exit_if_mirror_is_silent_on_the_main_copy(self):
        errors = io.StringIO()
        with contextlib.redirect_stderr(errors):
            self.assertIsNone(exit_if_mirror("the price job", start=self.deep))
        self.assertEqual(errors.getvalue(), "")


if __name__ == "__main__":
    unittest.main()
