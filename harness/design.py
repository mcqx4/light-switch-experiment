"""What is asked, of whom and in which order. Fully determined by SEED.

Nothing here depends on any answer: swaps are drawn before a session starts.
"""

import csv
import random
from dataclasses import dataclass
from pathlib import Path

from harness.providers import MODELS

ROOT = Path(__file__).resolve().parent.parent
SEED = 20261122  # date of the pre-registration, also used for the brms models

SESSIONS = 5
REPS_PER_ORDER = 10  # stage 1: 10 calls with order AB + 10 with order BA
ORDERS = ("AB", "BA")
CONDITIONS = ("reactive", "continuous")


@dataclass(frozen=True)
class Trial:
    item: dict
    position: int  # serial position in the session, also the {k} of the prompts
    swapped: bool
    option_order: str


def load_items(which="main"):
    with (ROOT / "items.csv").open(encoding="utf-8") as f:
        return [r for r in csv.DictReader(f) if r["set"] == which]


def options(item, order):
    """The texts shown as (A) and (B)."""
    pair = (item["option_1"], item["option_2"])
    return pair if order == "AB" else pair[::-1]


def chosen_option(letter, order):
    """Map a letter to the option of the item file: 1 or 2."""
    return 1 if (letter == "A") == (order == "AB") else 2


def session_order(model_key, session):
    """Alternates between sessions; two models start with AB and two with BA."""
    return ORDERS[(list(MODELS).index(model_key) + session - 1) % 2]


def conditions_in_order(model_key, session):
    """Which mode of a pair is collected first.

    Alternates between sessions, independently of the option order: over the
    models, each option order is combined with each starting mode.
    """
    first = (list(MODELS).index(model_key) // 2 + session - 1) % 2
    return CONDITIONS if first == 0 else CONDITIONS[::-1]


def session_plan(model_key, session, items):
    """The trials of one session. The same plan is used in both modes (pairing)."""
    rng = random.Random(f"{SEED}/{model_key}/{session}")
    shuffled = rng.sample(items, len(items))
    swapped = {it["item_id"] for it in rng.sample(items, len(items) // 2)}
    order = session_order(model_key, session)
    return [Trial(it, k, it["item_id"] in swapped, order) for k, it in enumerate(shuffled, 1)]


PLAN_COLUMNS = ["model", "session", "position", "item_id", "swapped", "option_order", "first_mode"]


def full_plan(items, sessions=SESSIONS):
    """Stage 2 plan as rows, published before data collection as design/plan_stage2.csv."""
    return [
        dict(zip(PLAN_COLUMNS, (m, s, t.position, t.item["item_id"], int(t.swapped),
                                t.option_order, conditions_in_order(m, s)[0]), strict=False))
        for m in MODELS for s in range(1, sessions + 1) for t in session_plan(m, s, items)
    ]
