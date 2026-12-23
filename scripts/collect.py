"""Data collection. Without --live nothing is sent.

  uv run python scripts/collect.py pilot   --live   10 pilot questions, both stages
  uv run python scripts/collect.py stage1  --live   4,800 calls
  uv run python scripts/collect.py stage2  --live   2,400 trials
  uv run python scripts/collect.py simulate --scenario effect    offline, no cost

Repeat the same command to continue after an interruption: logged calls are not
made again. Stage 1 and stage 2 refuse to start unless the collection code
is identical to the latest git tag freeze-*.
"""

import argparse
import json
import os
import subprocess
import sys
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from harness import design, forecast, providers
from harness.collect import collect
from harness.runner import LIMIT_USD, Budget, Runner, single_run, spent_so_far

FROZEN = ["harness", "scripts/collect.py", "scripts/preprocess.py", "items.csv", "design", "pyproject.toml", "uv.lock"]
PILOT_SESSIONS = 2  # one per option order


def freeze_problem(root=ROOT):
    """Why the main collection may not start, or None."""
    def git(*args):
        return subprocess.run(["git", *args], cwd=root, capture_output=True, text=True).stdout.strip()

    tag = git("describe", "--tags", "--abbrev=0", "--match", "freeze-*")
    if not tag:
        return "there is no git tag freeze-* yet"
    changed = git("diff", "--name-only", tag, "--", *FROZEN) or git(
        "ls-files", "--others", "--exclude-standard", "--", *FROZEN)
    return f"these files differ from {tag}: {changed}" if changed else None


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("what", choices=["pilot", "stage1", "stage2", "simulate"])
    parser.add_argument("--live", action="store_true", help="send paid requests")
    parser.add_argument("--models", nargs="+", choices=list(providers.MODELS), default=list(providers.MODELS))
    parser.add_argument("--workers", type=int, default=4,
                        help="parallel calls per model; low, because the limits are shared with other projects")
    parser.add_argument("--scenario", choices=["effect", "null", "switch"], default="effect")
    args = parser.parse_args()
    models = [providers.MODELS[k] for k in args.models]

    if args.what == "simulate":
        from harness.simulate import fake_client, fake_questionnaires
        for m in models:
            os.environ[m["api_key_env"]] = "not-a-key"
        out = ROOT / "sim" / args.scenario / "data" / "raw"
        runner = Runner(fake_client(args.scenario), out, Budget(1e9), sleep=lambda s: None)
        errors = collect(runner, models, ("stage1", "stage2"), design.load_items(), workers=args.workers)
        (out / "humans.json").write_text(json.dumps(fake_questionnaires(args.scenario)))
        print(f"{runner.new_calls} simulated calls written to {out.relative_to(ROOT)}")
        return report(errors)

    pilot = args.what == "pilot"
    stages = ("stage1", "stage2") if pilot else (args.what,)
    items = design.load_items("pilot" if pilot else "main")
    sessions = PILOT_SESSIONS if pilot else design.SESSIONS
    out = ROOT / "data" / ("pilot" if pilot else "raw")
    spent = spent_so_far()
    print(forecast.table(models, stages, items, sessions, out))
    print(f"\nSpent so far ${spent:.2f}, hard stop at ${LIMIT_USD:g} for the whole project.")
    if not args.live:
        print("Dry run: nothing was sent. Add --live to send paid requests.")
        return 0
    problem = None if pilot else freeze_problem()
    if problem:
        print(f"Not started: {problem}.")
        return 1
    if args.what == "stage2" and (missing := forecast.remaining(models, ("stage1",), items, sessions, out)):
        print(f"Not started: stage 1 comes first, {missing} of its calls are missing.")
        return 1

    providers.load_env(ROOT / ".env")
    with single_run(), httpx.Client(timeout=300, limits=httpx.Limits(max_connections=None)) as client:
        budget = Budget(LIMIT_USD, spent_so_far())
        runner = Runner(client, out, budget)
        errors = collect(runner, models, stages, items, sessions=sessions, workers=args.workers)
        print(f"\n{runner.new_calls} new calls, ${budget.spent:.2f} spent in total. Log: {out.relative_to(ROOT)}")
    return report(errors)


def report(errors):
    for key, error in errors.items():
        print(f"{key}: STOPPED. {error}")
    if errors:
        print("Run the same command again to continue.")
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
