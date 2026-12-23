"""Raw logs -> trials_models.csv and trials_humans.csv.

  uv run python scripts/preprocess.py                 data/
  uv run python scripts/preprocess.py --pilot         data/pilot (technical check only)
  uv run python scripts/preprocess.py --data sim/effect/data
"""

import argparse
import shutil
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from harness import design, preprocess
from scripts.collect import PILOT_SESSIONS

SHOWN = ["model", "part", "planned", "obtained", "invalid_choice", "invalid_test", "excluded_question", "analysed"]


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--data", type=Path, default=ROOT / "data")
    parser.add_argument("--pilot", action="store_true")
    args = parser.parse_args()

    if args.pilot:
        # Pilot answers are not analysed: only the counts are shown, no files are kept.
        with tempfile.TemporaryDirectory() as tmp:
            shutil.copytree(ROOT / "data" / "pilot", Path(tmp) / "raw")
            table, _, counts = preprocess.run(Path(tmp), design.load_items("pilot"), PILOT_SESSIONS)
        correlation = None
    else:
        table, correlation, counts = preprocess.run(args.data, design.load_items())

    print("".join(f"{c:>18}" for c in SHOWN))
    for row in table:
        print("".join(f"{row[c]:>18}" for c in SHOWN))
    if counts is not None:
        print("Questionnaires:", dict(counts))
    if correlation is not None:
        verdict = "above 0.9, so H2 is inconclusive" if correlation > 0.9 else "H2 can be tested"
        print(f"Correlation of own_p and others_p: {correlation:.3f} ({verdict})")
    complete = all(r["planned"] == r["obtained"] for r in table)
    print("All planned calls and trials are there." if complete else "INCOMPLETE: some planned calls are missing.")
    return 0 if complete else 1


if __name__ == "__main__":
    sys.exit(main())
