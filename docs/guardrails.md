# The method: how an agent acts with no click

This is the method behind the library, in the order of a run. It works for prices, stock, e-mail, ads or any
other action that is hard to take back.

> The AI does not decide. The rule decides. Nothing goes live without a limit, a log and an off switch.

The word for all of it is "fail closed". When a guard cannot tell, it stops the run. A file that cannot
be read, a value that is missing and a state that nobody expected each stop it.

## 1. Check the place

A project often has a second copy: a laptop, a backup, a worktree. The copy has old data and working keys.
An agent that starts there does the live work twice, or does it with yesterday's numbers.

Put a marker file named `MIRROR` in each second copy. The agent looks for it first.
Make it with `echo mirror > MIRROR` and check it with `python -c "import fail_closed; print(fail_closed.is_mirror())"`.
The marker is `MIRROR` or `MIRROR.txt`, in capitals or not, and no other name: Notepad can add `.txt`, and Windows hides it.

Guard: `exit_if_mirror()`

## 2. Plan

Compute every change before you make one. A plan is a list of rows, and each row has the old value and the
new value. A plan changes nothing, so you can run it as often as you want.

Keep the rows that do not change. They show how much of the whole will move.

## 3. Stop on a plan that looks like bad data

A wrong input makes a plan that is perfectly correct and completely wrong. Two limits find most of it:

- **One row moves too far.** Somebody lost a decimal point.
- **Too many rows move at once.** An import broke.

Stop the whole run. Do not drop the bad row and apply the rest. The rest came from the same input.

A value that could not be read is a missing value. It is never a zero. A zero looks like a number, and the
next step computes with it.

Guard: `check_moves()`

## 4. Review gate

Write the plan to a file. A person reads it. Rules for this step:

- The person reads the same rows that the agent will apply, not a summary of them.
- The approval is for this plan. It is not for "the prices of today".

## 5. Apply the same plan

Time goes by between the review and the live run, and the data can change. There are two easy mistakes.
One is to apply the old plan, with old data. The other is to compute a new plan and apply it with the old approval.

Compute the plan again from fresh data. Compare it with the reviewed plan. If they are equal, apply it. If they
are different, stop and go back to the review.

Guards: `write_reviewed_plan()` and `check_plan_agreement()`

## 6. Read the switch before each action

The off switch is a file, because everybody knows how to delete a file. A person owns it. No code writes it.

| The file | The run |
|---|---|
| is absent | is a simulation |
| says `3` | is live, with 3 actions at most |
| says `live` | is live, with no cap |
| says anything else | does not start |

Start with a small cap. Look at the result. Then raise the number. The prices that the cap left for later need a new
plan and a new review, because the old values are no longer the reviewed ones.

Read the switch again before each action. A person who deletes the file then stops a run that is in progress.

Guard: `read_switch()`

## 7. Write the intent before the action

Write one line that says what is about to happen. Wait until it is on disk. Then act. If the line cannot be
written, do not act.

A log that is written after the action has a hole in the worst place. When the program stops between the action
and the log, the action happened and nothing says so.

Guard: `AuditLog.intent()`

## 8. Read back to verify

"Accepted" is not "done". After the action, read the value again from the place where it lives. Write the outcome
from what you read, not from the answer to your request.

- The value is there: `outcome(intent_id, ok=True)`.
- The value is not there: `outcome(intent_id, ok=False)`, and stop.
- You could not read it: write no outcome. The intent stays pending.

Guard: `AuditLog.outcome()`

## 9. No blind retry

A timeout does not mean that the action failed. It means that you do not know. A retry can do the action twice.

At the start of each run, ask the log for the intents with no outcome. If there is one, stop. Look at the real
state, write the outcome that you found, and start again.

```python
from fail_closed import AuditLog

log = AuditLog("audit.jsonl")
for record in log.pending():
    print(record)

# after a person looked at the real state:
log.outcome("the id of the intent", ok=True, note="checked by hand")
```

A line that a crash cut is in the list too, with the type `torn` and the text that is left of it. It may be an intent,
so treat it as one: look at the real state, then settle its id with an outcome.

Guard: `AuditLog.pending()`

## What stays with a person

- The rule that computes the new value.
- The limits: how far one row can move, and how many rows can change.
- The review of the plan.
- The switch file.

Do not give the agent the right to write the switch file. Do not let a live run write the plan that it is checked
against. A guard that the agent can edit is a suggestion.
