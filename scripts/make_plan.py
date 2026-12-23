"""Write design/plan_stage2.csv: which question is asked when and which answer is swapped."""

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from harness.design import PLAN_COLUMNS, full_plan, load_items
from harness.preprocess import write_csv

if __name__ == "__main__":
    (ROOT / "design").mkdir(exist_ok=True)
    write_csv(ROOT / "design" / "plan_stage2.csv", PLAN_COLUMNS, full_plan(load_items()))
