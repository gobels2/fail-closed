"""An append-only log, one JSON object per line. It says what the agent was about to do, then what happened.

    intent_id = log.intent("set_price", product="P-01", new=12.5)    # on disk when this returns
    ...the action...
    log.outcome(intent_id, ok=True)

An intent with no outcome is an action that nobody can vouch for. pending() lists them.
"""
import json
import os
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


class LogCorrupt(ValueError):
    """A complete line of the log is not a JSON object, so the log cannot answer what is pending."""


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
        """
        if not isinstance(ok, bool):
            raise TypeError(f"ok must be True or False, not {ok!r}")
        self._append({"type": "outcome", "intent_id": intent_id, "at": _now(), "ok": ok}, fields)

    def pending(self) -> list[dict]:
        """The intents that have no outcome, oldest first."""
        records = read_log(self.path)
        settled = {r.get("intent_id") for r in records if r.get("type") == "outcome"}
        return [r for r in records if r.get("type") == "intent" and r.get("id") not in settled]

    def _append(self, record: dict, fields: dict) -> None:
        taken = sorted(record.keys() & fields.keys())
        if taken:
            raise ValueError(f"the log uses these field names itself: {', '.join(taken)}")
        line = _to_line({**record, **fields})       # a value that JSON cannot hold raises here
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with _one_writer(self.path):
            is_new = not self.path.exists()
            with open(self.path, "a+b") as handle:
                handle.write(_close_torn_line(handle) + line)
                handle.flush()
                os.fsync(handle.fileno())
            if is_new:
                _sync_folder(self.path.parent)


def read_log(path) -> list[dict]:
    """Every record, oldest first. No file means no record.

    A last line that a crash cut is skipped. Any other line that is not a JSON object raises LogCorrupt.
    """
    try:
        data = Path(path).read_bytes()
    except FileNotFoundError:
        return []
    *complete, tail = data.split(b"\n")
    records = []
    for number, line in enumerate(complete, 1):
        record = _to_record(line)
        if record is None:
            raise LogCorrupt(f"line {number} of {str(path)!r} is not a JSON object")
        records.append(record)
    last = _to_record(tail)
    return records if last is None else records + [last]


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


def _close_torn_line(handle) -> bytes:
    """What to write before the next line, so that a line cut by a crash does not spoil the log.

    The cut text moves into a "torn" record. Nothing is lost, and each line is a JSON object again.
    """
    if handle.seek(0, os.SEEK_END) == 0:
        return b""
    handle.seek(-1, os.SEEK_END)
    if handle.read(1) == b"\n":
        return b""
    handle.seek(0)
    data = handle.read()
    start = data.rfind(b"\n") + 1
    tail = data[start:]
    if _to_record(tail) is not None:                # only the newline is missing
        return b"\n"
    handle.truncate(start)
    return _to_line({"type": "torn", "at": _now(), "text": tail.decode("utf-8", "replace")})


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
