"""An off switch that is a file. A person creates it, changes it and deletes it. The agent only reads it.

    no file          the run is a simulation
    live             the run is live, with no cap
    3                the run is live, with 3 actions at most
    anything else    SwitchError: no run starts
"""
import codecs
import re
from dataclasses import dataclass


class SwitchError(Exception):
    """The switch file is there, but it does not say a valid value."""


@dataclass(frozen=True)
class Switch:
    live: bool
    cap: int | None     # the most actions in this run. None: no cap
    reason: str         # "absent", "live" or "cap"


def read_switch(path) -> Switch:
    """Read the switch now. Call it again before each action, and a deleted file stops the run."""
    try:
        with open(path, "rb") as handle:
            data = handle.read()
    except FileNotFoundError:
        return Switch(False, None, "absent")
    except (OSError, ValueError) as error:
        raise SwitchError(f"cannot read the switch {str(path)!r}: {error}") from error

    # Notepad can add a UTF-8 mark, and `>` in Windows PowerShell 5.1 writes UTF-16.
    utf16 = data.startswith((codecs.BOM_UTF16_LE, codecs.BOM_UTF16_BE))
    try:
        text = data.decode("utf-16" if utf16 else "utf-8-sig").strip()
    except UnicodeDecodeError as error:
        raise SwitchError(f"the switch {str(path)!r} is not a text file") from error

    if text == "live":
        return Switch(True, None, "live")
    if re.fullmatch(r"[0-9]{1,9}", text) and int(text) >= 1:
        return Switch(True, int(text), "cap")
    raise SwitchError(f"the switch {str(path)!r} says {text[:40]!r}. "
                      'Write "live" or a whole number from 1 up, or delete the file.')
