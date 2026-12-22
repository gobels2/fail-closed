# fail-closed

Five small guards in Python for people who build agents that act with no click: an off switch, a log, a plan gate, a circuit breaker and a mirror guard.

Português: [README.pt-BR.md](README.pt-BR.md)

![A price sheet with a wrong cost goes in, and the demo prints that the circuit breaker stopped the run with 0 prices changed](assets/cover.png)

Point it at the actions of your agent and it will:

1. **Limit.** The run stops when one value moves too far, or when too many values change.
2. **Log.** Each action has a line on disk before it happens, and a second line with the result.
3. **Switch off.** You delete one file, and the next run is a simulation.

Python 3.10 or later. No dependency. No network. No account.

## Why this exists

An agent that changes prices can be wrong at any hour, and nobody is there to click "cancel". My rule is: "The AI does not decide. The rule decides. Nothing goes live without a limit, a log and an off switch."

These are the guards that I use on agents that change prices. I wrote them again as a small library. It is for people who build agents and want them to stop on doubt.

## What you need

- [Python](https://www.python.org/downloads/) 3.10 or later
- [Git](https://git-scm.com/downloads), to copy the repository
- An agent, or any script, that changes something. The demo brings its own shop, so you can start without one.

## Install

```
git clone https://github.com/gobels2/fail-closed
cd fail-closed
python demo/run_demo.py
```

It worked when the window shows six scenes, and each scene ends with the number of prices that changed. On macOS and Linux, write `python3` in place of `python`.

Then copy the folder `fail_closed` into your project. In both lines, replace `~/my-project` with the folder of your project. That folder must exist before you start.

```
cp -r fail_closed ~/my-project
cd ~/my-project
python -c "import fail_closed; print(fail_closed.__file__)"
```

It worked when the last line shows a path that ends with `fail_closed` and `__init__.py`, inside your project. If it shows `ModuleNotFoundError`, the project folder did not exist or has another name.

### Never used a terminal?

**Windows**

1. Press the Windows key, type `powershell` and press Enter.
2. Copy the first block above, right-click in the window to paste it, and press Enter.
3. Wait until the window shows a new empty line. Compare the text with the sentence below the block.

**macOS**

1. Press Command and Space, type `terminal` and press Enter.
2. Copy the first block above, press Command and V to paste it, and press Enter.
3. Wait until the window shows a new empty line. Compare the text with the sentence below the block.

## Use

![The full output of the demo: six scenes, and in each one a guard stops the price agent](assets/demo.png)

| Guard | It stops the run when |
|---|---|
| `read_switch(path)` | the switch file is empty, says `0`, or says something that it does not know. No file means a simulation. `3` means 3 actions at most. `live` means no cap. |
| `AuditLog(path)` | the line cannot be written before the action. `pending()` lists each action that has no result, and each log line that a crash cut. |
| `check_plan_agreement(plan, path)` | the plan is not the plan that you reviewed, or there is no reviewed plan. |
| `check_moves(changes, ...)` | one value moves too far, too many rows change, or a value is missing or zero. |
| `exit_if_mirror(what)` | a file named `MIRROR` marks this copy of the project, or the guard cannot check the folder. It covers linked git worktrees too. |

A person makes the two files, in the folder of the project. These commands work in PowerShell and on macOS and Linux:

| Command | What it does |
|---|---|
| `echo 3 > SWITCH` | The next run is live, with 3 actions at most. |
| `echo live > SWITCH` | The next run is live, with no cap. |
| `rm SWITCH` | The next run is a simulation. A run in progress stops before its next action. |
| `echo mirror > MIRROR` | This copy never runs the agent. Do this in each second copy. |
| `python -c "import fail_closed; print(fail_closed.is_mirror())"` | Shows `True` in a marked copy. Check each copy one time. |

Notepad can add `.txt` to a name, and Windows hides it. The marker is `MIRROR` or `MIRROR.txt`, in capitals or not, and no other name. `SWITCH.txt` is not the switch: the run stays a simulation.

After a run that stopped at its cap, the old prices are no longer the reviewed ones. The rest needs a new plan and a new review. The gate refuses it before that.

This is a complete agent. You write the three functions with "your" in the comment:

```python
from fail_closed import (AuditLog, check_moves, check_plan_agreement, exit_if_mirror, read_switch,
                         write_reviewed_plan)

def plan_run():
    exit_if_mirror("The price agent")
    plan = compute_plan()                       # your rule: [{"id": "P-01", "old": 48.0, "new": 52.0}, ...]
    check_moves(plan, max_move_pct=30, max_changed_share=0.5)
    write_reviewed_plan(plan, "reviewed_plan.json")

def live_run():
    exit_if_mirror("The price agent")
    log = AuditLog("audit.jsonl")
    if log.pending():
        raise SystemExit("An action has no result. Look at it first.")
    plan = compute_plan()
    check_moves(plan, max_move_pct=30, max_changed_share=0.5)
    check_plan_agreement(plan, "reviewed_plan.json")
    moves = [row for row in plan if row["old"] != row["new"]]
    if not read_switch("SWITCH").live:
        print(f"Simulation, no switch file. Prices that would change: {len(moves)}")
        return
    for done, row in enumerate(moves):
        switch = read_switch("SWITCH")          # read it again before each action
        if not switch.live or (switch.cap is not None and done >= switch.cap):
            break
        intent_id = log.intent("set_price", product=row["id"], new=row["new"])
        set_price(row["id"], row["new"])        # your action
        found = read_price(row["id"])           # your read back
        log.outcome(intent_id, ok=found == row["new"], read_back=found)
        if found != row["new"]:
            raise SystemExit("The price did not change. Look at it first.")
```

The log goes to `audit.jsonl` and the plan goes to `reviewed_plan.json`, in the folder where you start the agent. The method, step by step, is in [docs/guardrails.md](docs/guardrails.md).

To run the tests: `python -m unittest discover tests`. They pass on Windows with Python 3.12. An earlier version of the code also passed on Linux with Python 3.14. I have not run them on macOS, or with Python 3.10, 3.11 and 3.13.

## What it does not do

- It does not know a good price. You write the rule and you choose the limits.
- It does not hold back code that never calls it. An agent that can write the switch file can switch itself on.
- It does not prove that a person read the plan. It proves that the plan is the same one.
- It does not undo an action. It tells you which action to look at.
- It does not stop two runs that start together. The log accepts one writer at a time, but your scheduler must start one run at a time.
- It does not see that a log was deleted, was cut to 0 bytes, or lost its last complete lines. The log then looks like a shorter log. Keep a copy of it in another place.
- It does not keep the log short. Each `outcome()` reads the whole log, so the cost grows with it. Start a new log file for each run or each day, but only when `pending()` of the old log is empty. A new log does not know the open intents of the old one.
- It does not see a separate git repository inside a mirror as a mirror, or a folder that a link or a junction takes out of the mirror. Put a `MIRROR` file there too.
- It does not run in a project with no `.git` when a folder above the project cannot be listed. The mirror guard then looks at every folder up to the root, and it refuses each time.
- It does not follow a worktree when the git folder of the main checkout has another name than `.git`. Put a `MIRROR` file in that worktree too.

## How it works

Each guard fails closed: when it cannot tell, it stops. A switch file that cannot be read stops the run with an error. A price that could not be read is a missing value, not a zero. A log line is on disk before the action starts. If the program stops in the middle, the log shows an intent with no outcome, and the next run can refuse to start.

## Credits and licence

MIT. See [LICENSE](LICENSE).

The Ohna name, mark and cover art are not part of the MIT licence.

Built by [Leo Göbel](https://github.com/gobels2) with Claude Code · [ohna.net](https://ohna.net)
