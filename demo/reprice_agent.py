"""A small agent that changes prices, with the five guards in place. The shop is a JSON file.

make_plan()   computes the new prices and writes them for a person to review
apply_plan()  computes them again, checks each guard, and changes one price at a time
"""
import csv
import json
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from fail_closed import (AuditLog, check_moves, check_plan_agreement, exit_if_mirror, read_switch,
                         write_reviewed_plan)

PRICE_PER_COST = 2          # the rule of this demo: the price is two times the cost
MAX_MOVE_PCT = 30
MAX_CHANGED_SHARE = 0.5


class Stopped(Exception):
    """The agent found something that it must not decide."""


def make_plan(folder) -> list[dict]:
    exit_if_mirror("The price agent", start=folder)
    plan = compute_plan(folder)
    write_reviewed_plan(plan, Path(folder) / "reviewed_plan.json")
    return plan


def apply_plan(folder, write=None, say=print) -> int:
    """Return how many prices changed. `write` is the one step that touches the shop."""
    write = write or write_price
    folder = Path(folder)
    exit_if_mirror("The price agent", start=folder)

    log = AuditLog(folder / "audit.jsonl")
    if waiting := log.pending():
        cut = sum(record["type"] == "torn" for record in waiting)
        found = " and ".join(f"{count} {name}{'s' if count > 1 else ''}" for count, name in
                             ((len(waiting) - cut, "pending intent"), (cut, "cut log line")) if count)
        raise Stopped(f"{found}. The last run did not say how it ended")

    plan = compute_plan(folder)
    check_plan_agreement(plan, folder / "reviewed_plan.json")
    moves = [row for row in plan if row["old"] != row["new"]]

    if not read_switch(folder / "SWITCH").live:
        for row in moves:
            say(f"would change {row['id']}: {row['old']:.2f} to {row['new']:.2f}")
        say("SIMULATION: no switch file")
        return 0

    for done, row in enumerate(moves):
        switch = read_switch(folder / "SWITCH")     # read again: a person can stop the run at any time
        if not switch.live:
            say("STOPPED by the switch: a person removed it")
            return done
        if switch.cap is not None and done >= switch.cap:
            say(f"STOPPED by the switch: the cap is {switch.cap}")
            say(f"prices left: {len(moves) - done}. They need a new plan and a new review")
            return done
        change_price(folder, log, row, write)
        say(f"changed {row['id']}: {row['old']:.2f} to {row['new']:.2f}")
    return len(moves)


def change_price(folder, log, row, write) -> None:
    """Intent, action, read back, outcome. An error in the action leaves the intent pending."""
    intent_id = log.intent("set_price", product=row["id"], old=row["old"], new=row["new"])
    write(folder, row["id"], row["new"])
    found = {p["id"]: p["price"] for p in read_shop(folder)}[row["id"]]
    log.outcome(intent_id, ok=found == row["new"], read_back=found)
    if found != row["new"]:
        raise Stopped(f"{row['id']} shows {found} after the change, not {row['new']}")


def compute_plan(folder) -> list[dict]:
    """One row per product, the products that keep their price too. The breaker sees it before anyone else."""
    with open(Path(folder) / "price_sheet.csv", encoding="utf-8-sig", newline="") as handle:
        costs = {row["id"]: float(row["cost"]) for row in csv.DictReader(handle)}
    plan = []
    for product in read_shop(folder):
        if product["id"] not in costs:
            raise Stopped(f"{product['id']} has no cost in the sheet")
        new = round(costs[product["id"]] * PRICE_PER_COST, 2)
        plan.append({"id": product["id"], "old": product["price"], "new": new})
    check_moves(plan, max_move_pct=MAX_MOVE_PCT, max_changed_share=MAX_CHANGED_SHARE)
    return plan


def read_shop(folder) -> list[dict]:
    return json.loads((Path(folder) / "shop.json").read_text(encoding="utf-8"))


def write_price(folder, product_id, price) -> None:
    products = read_shop(folder)
    for product in products:
        if product["id"] == product_id:
            product["price"] = price
    draft = Path(folder) / "shop.json.tmp"
    draft.write_text(json.dumps(products, indent=2), encoding="utf-8")
    os.replace(draft, Path(folder) / "shop.json")
