"""Apply only the plan that a person reviewed.

The planning run writes its plan with write_reviewed_plan(). A person reads that file. The live run
computes the plan again from fresh data and calls check_plan_agreement() before the first action.
"""
import hashlib
import json
import os
from itertools import zip_longest
from pathlib import Path

SHOWN_ROWS = 5


class PlanMismatch(Exception):
    """The plan of this run is not the plan that was reviewed."""


def plan_digest(plan: list[dict]) -> str:
    """The same rows in the same order give the same digest. The order of the keys does not matter."""
    text = json.dumps(plan, sort_keys=True, allow_nan=False)
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def write_reviewed_plan(plan: list[dict], path) -> str:
    """Write the plan for the review and return its digest. The file is complete or it is not there."""
    digest = plan_digest(plan)
    text = json.dumps({"digest": digest, "plan": plan}, ensure_ascii=False, indent=2) + "\n"
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    draft = Path(f"{path}.tmp")
    draft.write_text(text, encoding="utf-8")
    os.replace(draft, path)
    return digest


def check_plan_agreement(plan: list[dict], path) -> None:
    """Return when `plan` is the reviewed plan. In every other case, raise PlanMismatch."""
    try:
        text = Path(path).read_text(encoding="utf-8")
    except FileNotFoundError:
        raise PlanMismatch(f"there is no reviewed plan at {str(path)!r}") from None
    except (OSError, ValueError) as error:
        raise PlanMismatch(f"cannot read the reviewed plan {str(path)!r}: {error}") from error
    try:
        stored = json.loads(text, object_pairs_hook=_no_repeated_key)
        reviewed, digest = stored["plan"], stored["digest"]
        intact = isinstance(reviewed, list) and plan_digest(reviewed) == digest
    except (ValueError, TypeError, KeyError, RecursionError) as error:
        raise PlanMismatch(f"the reviewed plan {str(path)!r} is damaged") from error
    if not intact:
        raise PlanMismatch(f"the reviewed plan {str(path)!r} changed after it was written")
    if plan_digest(plan) != digest:
        raise PlanMismatch("the plan changed after the review: " + _differences(reviewed, plan))


def _no_repeated_key(pairs: list[tuple]) -> dict:
    """JSON keeps the last of two equal keys. The person who read the file may have seen the first."""
    if len(dict(pairs)) != len(pairs):
        raise ValueError("a key is there two times")
    return dict(pairs)


def _differences(reviewed: list, plan: list) -> str:
    plan = json.loads(json.dumps(plan))             # compare what JSON keeps: a tuple becomes a list
    found = []
    for number, (before, now) in enumerate(zip_longest(reviewed, plan), 1):
        if json.dumps(before, sort_keys=True) == json.dumps(now, sort_keys=True):
            continue
        if isinstance(before, dict) and isinstance(now, dict):
            keys = [key for key in sorted(before.keys() | now.keys())
                    if repr(before.get(key)) != repr(now.get(key)) or (key in before) != (key in now)]
            parts = [f"{key} was {before.get(key)!r}, now {now.get(key)!r}" for key in keys]
            found.append(f"row {number}: {', '.join(parts)}")
        else:
            found.append(f"row {number}: {'not in this run' if now is None else 'not in the reviewed plan'}")
    more = len(found) - SHOWN_ROWS
    return "; ".join(found[:SHOWN_ROWS]) + (f"; and {more} more" if more > 0 else "")
