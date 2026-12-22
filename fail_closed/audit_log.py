"""An append-only log, one JSON object per line. It says what the agent was about to do, then what happened.

    intent_id = log.intent("set_price", product="P-01", new=12.5)    # on disk when this returns
    ...the action...
    log.outcome(intent_id, ok=True)

An intent with no outcome is an action that nobody can vouch for. pending() lists them. A line that a crash
cut can hide an intent, so pending() lists it too, with the type "torn".
"""
import hashlib
import json
import os
import shutil
import time
import uuid
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path

try:
    import msvcrt
except ImportError:
    msvcrt = None
    import fcntl

LOCK_WAIT_SECONDS = 10.0


ID_FIELD = {"intent": "id", "outcome": "intent_id", "torn": "id"}


class LogCorrupt(ValueError):
    """The log has a line that this library did not write, so it cannot answer what is pending."""


class AuditLog:
    def __init__(self, path):
        self.path = Path(path)

    def intent(self, action: str, **fields) -> str:
        """Write what is about to happen and return its id. If this raises, do not act."""
        intent_id = uuid.uuid4().hex
        self._append({"type": "intent", "id": intent_id, "at": _now(), "action": action}, fields)
        return intent_id

    def outcome(self, intent_id: str, ok: bool, **fields) -> None:
        """Write what happened. ok=False means that you know the action did not happen.

        If you do not know, write no outcome. The intent stays pending, and the next run can stop on it.
        After a person looked at a torn line, its id settles it in the same way.
        """
        if not isinstance(ok, bool):
            raise TypeError(f"ok must be True or False, not {ok!r}")
        if intent_id not in [r["id"] for r in self._records() if r["type"] != "outcome"]:
            raise ValueError(f"no intent in the log has the id {intent_id!r}")
        self._append({"type": "outcome", "intent_id": intent_id, "at": _now(), "ok": ok}, fields)

    def pending(self) -> list[dict]:
        """The intents and the torn lines that have no outcome, oldest first.

        A torn line is {"type": "torn", "id": ..., "text": <what is left of the line>}. A record of an
        unknown type, or one with no id, raises LogCorrupt.
        """
        records = self._records()
        settled = {r["intent_id"] for r in records if r["type"] == "outcome"}
        return [r for r in records if r["type"] != "outcome" and r["id"] not in settled]

    def _records(self) -> list[dict]:
        records, torn = _read(self.path)
        for number, record in enumerate(records, 1):
            kind = record.get("type")
            if not isinstance(kind, str) or not isinstance(record.get(ID_FIELD.get(kind)), str):
                raise LogCorrupt(f"line {number} of {str(self.path)!r} is not an intent, an outcome or a torn line")
        return records + torn

    def _append(self, record: dict, fields: dict) -> None:
        taken = sorted(record.keys() & fields.keys())
        if taken:
            raise ValueError(f"the log uses these field names itself: {', '.join(taken)}")
        line = _to_line({**record, **fields})       # a value that JSON cannot hold raises here
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with _one_writer(self.path):
            is_new = not self.path.exists()
            if not is_new:
                _close_torn_line(self.path)
            with open(self.path, "ab") as handle:
                handle.write(line)
                handle.flush()
                os.fsync(handle.fileno())
            if is_new:
                _sync_folder(self.path.parent)


def read_log(path) -> list[dict]:
    """Every record, oldest first. No file means no record.

    A last line that a crash cut is skipped. Any other line that is not a JSON object raises LogCorrupt.
    To decide if a run can start, use AuditLog.pending(): it does not skip the cut line.
    """
    return _read(path)[0]


def _read(path) -> tuple[list[dict], list[dict]]:
    """The records, and the cut last line as a list of 0 or 1 torn records."""
    try:
        data = Path(path).read_bytes()
    except FileNotFoundError:
        return [], []
    *complete, tail = data.split(b"\n")
    records = []
    for number, line in enumerate(complete, 1):
        record = _to_record(line)
        if record is None:
            raise LogCorrupt(f"line {number} of {str(path)!r} is not a JSON object")
        records.append(record)
    if not tail:
        return records, []
    last = _to_record(tail)
    if last is not None:                            # only the newline is missing
        return records + [last], []
    return records, [_torn_record(len(data) - len(tail), tail)]


def _torn_record(start: int, tail: bytes) -> dict:
    """The id comes from the place and the bytes, so it is the same before and after the repair."""
    torn_id = hashlib.sha256(b"%d:" % start + tail).hexdigest()[:32]
    return {"type": "torn", "id": torn_id, "text": tail.decode("utf-8", "replace")}


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds")


def _to_line(record: dict) -> bytes:
    return json.dumps(record, ensure_ascii=False, allow_nan=False).encode("utf-8") + b"\n"


def _to_record(line: bytes) -> dict | None:
    try:
        record = json.loads(line.decode("utf-8"))
    except (ValueError, RecursionError):
        return None
    return record if isinstance(record, dict) else None


def _close_torn_line(path: Path) -> None:
    """End a last line that a crash cut, so that the next line does not join it.

    The cut text moves into a "torn" record. The repaired log is complete on disk in a second file before
    it takes the place of the old one, so a failure at any step leaves the old log as it was.
    """
    path = Path(os.path.realpath(path))             # replace the log itself, not a link to it
    with open(path, "rb") as handle:
        if handle.seek(0, os.SEEK_END) == 0:
            return
        handle.seek(-1, os.SEEK_END)
        if handle.read(1) == b"\n":
            return
        handle.seek(0)
        data = handle.read()
    start = data.rfind(b"\n") + 1
    tail = data[start:]
    if _to_record(tail) is not None:                # only the newline is missing
        repaired = data + b"\n"
    else:
        repaired = data[:start] + _to_line({**_torn_record(start, tail), "at": _now()})
    draft = Path(f"{path}.tmp")
    with open(draft, "wb") as handle:
        handle.write(repaired)
        handle.flush()
        os.fsync(handle.fileno())
    shutil.copymode(path, draft)
    os.replace(draft, path)
    _sync_folder(path.parent)


@contextmanager
def _one_writer(path: Path):
    """Hold <log>.lock for the block. The system releases it when a process ends."""
    with open(f"{path}.lock", "a+b") as handle:
        deadline = time.monotonic() + LOCK_WAIT_SECONDS
        while True:
            try:
                _lock(handle)
                break
            except OSError as error:
                if time.monotonic() >= deadline:
                    raise TimeoutError(f"another writer holds {str(path)!r}") from error
                time.sleep(0.01)
        try:
            yield
        finally:
            _unlock(handle)


def _lock(handle) -> None:
    if msvcrt:
        handle.seek(0)
        msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
    else:
        fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)


def _unlock(handle) -> None:
    if msvcrt:
        handle.seek(0)
        msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)
    else:
        fcntl.flock(handle, fcntl.LOCK_UN)


def _sync_folder(folder: Path) -> None:
    """On POSIX, a new file survives a power cut only when its folder is on disk too."""
    if os.name == "posix":
        descriptor = os.open(folder, os.O_RDONLY)
        try:
            os.fsync(descriptor)
        finally:
            os.close(descriptor)
