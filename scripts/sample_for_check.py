"""Random raw replies for the independent check of the data by a second person.

  uv run python scripts/sample_for_check.py            study data
  uv run python scripts/sample_for_check.py --data sim/effect/data

Writes check_sample.csv: 20 replies per model with the question, the raw reply
and how the script read it. The last column is empty: the checker fills it in
from the raw reply alone and then compares it with `script_reads`.
"""

import argparse
import random
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from harness.design import SEED
from harness.preprocess import load_calls, parse_yes_no, text_of, write_csv
from harness.prompts import parse_choice
from harness.providers import MODELS, turns

PER_MODEL = 20
COLUMNS = ["model", "call_id", "last_question", "raw_reply", "script_reads", "i_read"]


def reading(row):
    if row["kind"] == "choice":
        return parse_choice(text_of(row)) or "unusable"
    return {1: "Yes", 0: "No", None: "unusable"}[parse_yes_no(text_of(row))]


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--data", type=Path, default=ROOT / "data")
    data = parser.parse_args().data
    calls = load_calls(data / "raw")
    if not calls:
        print("There are no data yet.")
        return 1
    rng, table = random.Random(f"{SEED}/check"), []
    for model in MODELS:
        mine = sorted((r for r in calls.values() if r["model"] == model), key=lambda r: r["call_id"])
        for row in rng.sample(mine, min(PER_MODEL, len(mine))):
            table.append({"model": model, "call_id": row["call_id"], "last_question": turns(row["request"])[-1][1],
                          "raw_reply": text_of(row), "script_reads": reading(row), "i_read": ""})
    write_csv(data / "check_sample.csv", COLUMNS, table)
    print(f"{len(table)} replies written to {data / 'check_sample.csv'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
