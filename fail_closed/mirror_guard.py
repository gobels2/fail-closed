"""Keep a second copy of a project from doing live work.

One machine runs the agent. Each other copy has a file named MIRROR at the root of the checkout. Keep
that file out of git, with one line in .gitignore. A linked git worktree has no copy of the marker, so
the guard follows the worktree to its main checkout.
"""
import os
import sys
from pathlib import Path

EXIT_CODE = 3


def is_mirror(start=None, marker: str = "MIRROR") -> bool:
    """True when `start` is in a marked copy, and also when the guard cannot tell.

    Without `start`, it checks the working folder and the folder of this library. A scheduler can start
    a job in any folder, so the working folder alone is not enough.
    """
    return _why_mirror(start, marker) is not None


def exit_if_mirror(what: str, start=None, marker: str = "MIRROR") -> None:
    """In a mirror, print one line on stderr and exit with code 3. Call it first in the program."""
    why = _why_mirror(start, marker)
    if why:
        print(f"{what} does not run in this copy: {why}", file=sys.stderr)
        raise SystemExit(EXIT_CODE)


def _why_mirror(start, marker: str) -> str | None:
    starts = [os.getcwd(), os.path.dirname(os.path.abspath(__file__))] if start is None else [start]
    for place in starts:
        try:
            why = _check(Path(place).resolve(), marker)
        except (OSError, ValueError) as error:
            why = f"the guard cannot check it ({error})"
        if why:
            return why
    return None


def _check(start: Path, marker: str) -> str | None:
    """Go up from `start` to the root of its checkout, and look for the marker on the way."""
    for folder in (start, *start.parents):
        if _exists(folder / marker):
            return f"{marker} is in {folder}"
        link = folder / ".git"
        if link.is_dir():
            return None
        if _exists(link):
            main = _main_checkout(link)
            if main is not None:
                return f"{marker} is in {main}" if _exists(main / marker) else None
    return None


def _main_checkout(link: Path) -> Path | None:
    """The main checkout that a .git file points into, or None when its git folder is somewhere else.

    A linked worktree has "gitdir: <main>/.git/worktrees/x". A submodule has "<main>/.git/modules/x".
    """
    first_line = (link.read_text(encoding="utf-8-sig").splitlines() or [""])[0]
    key, _, target = first_line.partition(":")
    if key != "gitdir" or not target.strip():
        raise ValueError(f"{link} does not name a git folder")
    folder = Path(os.path.normpath(link.parent / target.strip()))
    for part in (folder, *folder.parents):
        if part.name == ".git":
            if not part.is_dir():
                raise ValueError(f"{link} points to {part}, which is not there")
            return part.parent
    return None


def _exists(path: Path) -> bool:
    """Unlike Path.exists(), an error that is not "no such file" is never a "no"."""
    try:
        os.lstat(path)
    except (FileNotFoundError, NotADirectoryError):
        return False
    return True
