"""Six short scenes. In each one, a guard stops the price agent. Run: python demo/run_demo.py

Each scene works on its own copy of the sample shop, in a temp folder that is deleted at the end.
"""
import contextlib
import io
import shutil
import tempfile
from pathlib import Path

import reprice_agent as agent
from fail_closed import CircuitBreakerTripped, PlanMismatch, read_log

HERE = Path(__file__).resolve().parent


def new_shop(folder) -> None:
    for name in ("shop.json", "price_sheet.csv"):
        shutil.copyfile(HERE / name, Path(folder) / name)


def edit_sheet(folder, before, after) -> None:
    sheet = Path(folder) / "price_sheet.csv"
    text = sheet.read_text(encoding="utf-8")
    assert text.count(before) == 1, f"the sample sheet has no single {before!r}"
    sheet.write_text(text.replace(before, after), encoding="utf-8")


def show(line) -> None:
    print(f"  {line}")


def wrong_cost(folder) -> None:
    edit_sheet(folder, "P-01,69.50", "P-01,695.00")
    show("the sheet says that P-01 costs 695.00. The true cost is 69.50")
    try:
        agent.make_plan(folder)
    except CircuitBreakerTripped as stop:
        show(f"STOPPED by the circuit breaker: {stop}")


def no_switch(folder) -> None:
    agent.make_plan(folder)
    agent.apply_plan(folder, say=show)


def cap_of_three(folder) -> None:
    agent.make_plan(folder)
    (folder / "SWITCH").write_text("3")
    agent.apply_plan(folder, say=show)
    for record in read_log(folder / "audit.jsonl"):
        if record["type"] == "intent":
            show(f"log intent   {record['product']} set the price to {record['new']:.2f}")
        else:
            show(f"log outcome  ok={record['ok']}, the shop shows {record['read_back']:.2f}")


def plan_changed(folder) -> None:
    agent.make_plan(folder)
    (folder / "SWITCH").write_text("live")
    edit_sheet(folder, "P-07,26.00", "P-07,27.00")
    show("a person reviewed the plan. Then the cost of P-07 changed")
    try:
        agent.apply_plan(folder, say=show)
    except PlanMismatch as stop:
        show(f"STOPPED by the plan gate: {stop}")


def crash_after_intent(folder) -> None:
    class PowerCut(Exception):
        pass

    def cut(*change):
        raise PowerCut

    agent.make_plan(folder)
    (folder / "SWITCH").write_text("live")
    try:
        agent.apply_plan(folder, write=cut, say=show)
    except PowerCut:
        show("first run: the power went out after the intent line, before the outcome line")
    try:
        agent.apply_plan(folder, say=show)
    except agent.Stopped as stop:
        show(f"next run: STOPPED by the audit log: {stop}")
        show("a person looks at the shop, writes the outcome, and starts the run again")


def mirror(folder) -> None:
    (folder / "MIRROR").touch()
    (folder / "SWITCH").write_text("live")
    message = io.StringIO()
    try:
        with contextlib.redirect_stderr(message):
            agent.apply_plan(folder, say=show)
    except SystemExit as stop:
        show(message.getvalue().strip().replace(str(folder), "the shop folder"))
        show(f"STOPPED by the mirror guard: exit code {stop.code}")


SCENES = [
    ("a cost is 10 times too high in the sheet", wrong_cost),
    ("there is no switch file", no_switch),
    ("the switch file says 3", cap_of_three),
    ("the plan changed after the review", plan_changed),
    ("a crash between the intent and the outcome", crash_after_intent),
    ("someone starts the agent in a second copy", mirror),
]


def main() -> None:
    print("fail-closed demo: 10 products, 4 new prices, 5 guards")
    for number, (title, play) in enumerate(SCENES, 1):
        with tempfile.TemporaryDirectory() as name:
            folder = Path(name).resolve()
            new_shop(folder)
            before = agent.read_shop(folder)
            print(f"\nScene {number}: {title}")
            play(folder)
            changed = sum(a != b for a, b in zip(before, agent.read_shop(folder)))
            show(f"prices changed in the shop: {changed}")


if __name__ == "__main__":
    main()
