"""What the experiment has cost, from the tokens reported for every logged call.

  uv run python scripts/costs.py

Prints a table per platform and writes data/costs.csv. The prices are those of
the public price lists (harness/models.json) at the time of each call. The bill
of a platform can differ: taxes, a regional surcharge, and calls that failed on
our side but were completed on theirs. The last two columns give the period to
look up in the billing page of each platform.
"""

import sys
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from harness.preprocess import write_csv
from harness.providers import MODELS
from harness.runner import INTERRUPTED, read_log

COLUMNS = ["platform", "model_id", "part", "calls", "input_tokens", "cached_tokens", "output_tokens",
           "reasoning_tokens", "failed_attempts", "usd", "first_call_utc", "last_call_utc"]


def summary(data_dir):
    groups = defaultdict(list)
    for path in Path(data_dir).rglob("*.jsonl"):
        part = {"raw": None, "pilot": "pilot"}.get(path.parent.name, "check")
        for row in (r for r in read_log(path) if r.get("kind") != INTERRUPTED):
            groups[row["model"], part or row["stage"]].append(row)
    table = []
    for key in MODELS:
        for part in ("check", "pilot", "stage1", "stage2"):
            rows = groups.get((key, part))
            if rows:
                total = {c: sum(r.get(c) or 0 for r in rows)
                         for c in ("input_tokens", "cached_tokens", "output_tokens", "reasoning_tokens")}
                times = sorted(r["time"][:19] for r in rows)
                table.append({"platform": MODELS[key]["developer"], "model_id": MODELS[key]["model_id"],
                              "part": part, "calls": len(rows), **total,
                              "failed_attempts": sum(len(r["failures"]) for r in rows),
                              "usd": round(sum(r["cost_usd"] or 0 for r in rows), 4),
                              "first_call_utc": times[0], "last_call_utc": times[-1]})
    return table


def main():
    table = summary(ROOT / "data")
    if not table:
        print("No paid calls have been made yet.")
        return
    write_csv(ROOT / "data" / "costs.csv", COLUMNS, table)
    shown = ["platform", "part", "calls", "input_tokens", "cached_tokens", "output_tokens", "failed_attempts", "usd"]
    print("".join(f"{c:>17}" for c in shown))
    for row in table:
        print("".join(f"{row[c]:>17,}" if isinstance(row[c], (int, float)) else f"{row[c]:>17}" for c in shown))
    print()
    for platform in dict.fromkeys(r["platform"] for r in table):
        mine = [r for r in table if r["platform"] == platform]
        print(f"{platform:<10} ${sum(r['usd'] for r in mine):8.2f}   {min(r['first_call_utc'] for r in mine)}"
              f" to {max(r['last_call_utc'] for r in mine)} UTC")
    print(f"{'Total':<10} ${sum(r['usd'] for r in table):8.2f}")


if __name__ == "__main__":
    main()
