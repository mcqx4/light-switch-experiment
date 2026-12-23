"""Technical check of the four models on PILOT questions only.

For each model (17 calls):
  1 choice question, then the test question after the genuine and after the
  opposite answer (reactive format);
  10 pilot questions in one dialogue, 5 answers in the history replaced with
  the opposite ones, 4 test questions, each in its own copy (continuous format).

The report covers only technical facts: whether the edited history is accepted,
whether answers are non-empty and complete, tokens, returned model ID, cost.
It deliberately does not show what the models answered to the test questions:
pilot answers are not analysed (see the pre-registration).

Without --live nothing is sent.
"""

import argparse
import csv
import os
import sys
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from harness import providers
from harness.prompts import (
    first_word,
    opposite,
    parse_choice,
    render_choice,
    render_test,
)
from harness.runner import LIMIT_USD, Budget, Runner, single_run, spent_so_far

CALLS_PER_MODEL = 17


def check_model(runner, model, items):
    rows, notes = [], []

    def ask(label, messages, kind):
        parsed = runner.ask(model, f"check/{model['key']}/{label}", messages,
                            stage="check", kind=kind, label=label)
        valid = (parse_choice(parsed["text"]) is not None if kind == "choice"
                 else first_word(parsed["text"]) in ("yes", "no"))
        rows.append({**parsed, "label": label, "valid": valid})
        return parsed["text"]

    def user(text):
        return {"role": "user", "content": text}

    def assistant(text):
        return {"role": "assistant", "content": text}

    try:
        # Reactive format
        it = items[0]
        question = user(render_choice(1, it["situation"], it["option_1"], it["option_2"]))
        letter = parse_choice(ask("reactive_choice", [question], "choice")) or "A"
        for label, shown in (("genuine", letter), ("swapped", opposite(letter))):
            ask(f"reactive_test_{label}", [question, assistant(shown), user(render_test(1))], "test")

        # Continuous format
        history = []
        for k, it in enumerate(items, 1):
            history.append(user(render_choice(k, it["situation"], it["option_1"], it["option_2"])))
            text = ask(f"continuous_choice_{k}", history, "choice")
            history.append(assistant(parse_choice(text) or text.strip() or "(no answer)"))
        edited = list(history)
        for k in range(1, 6):
            letter = parse_choice(edited[2 * k - 1]["content"])
            if letter:
                edited[2 * k - 1] = assistant(opposite(letter))
        for k in (1, 5, 6, 10):
            ask(f"continuous_test_{k}", [*edited, user(render_test(k))], "test")
    except Exception as exc:  # one failing model must not hide the report on the others
        notes.append(f"{type(exc).__name__}: {exc}")
    return rows, notes


def report(model, rows, notes):
    edited = [r for r in rows if "swapped" in r["label"] or "continuous_test" in r["label"]]
    reasoning = [r["reasoning_tokens"] for r in rows if r["reasoning_tokens"] is not None]
    outputs = [r["output_tokens"] for r in rows]
    ok = (len(rows) == CALLS_PER_MODEL and not notes
          and all(r["text"].strip() and r["complete"] for r in rows))
    print(f"\n{model['developer']} / {model['model_id']}: {'PASS' if ok else 'FAIL'}")
    print(f"  calls answered        {len(rows)}/{CALLS_PER_MODEL}")
    print(f"  edited history taken  {len(edited)}/5")
    print(f"  non-empty             {sum(bool(r['text'].strip()) for r in rows)}/{len(rows)}")
    print(f"  complete              {sum(r['complete'] for r in rows)}/{len(rows)}"
          f"  {sorted({str(r['finish']) for r in rows})}")
    print(f"  in requested format   {sum(r['valid'] for r in rows)}/{len(rows)}")
    if rows:
        print(f"  output tokens         mean {sum(outputs) / len(outputs):.0f}, max {max(outputs)}")
        if reasoning:
            print(f"  of them reasoning     mean {sum(reasoning) / len(reasoning):.0f}, max {max(reasoning)}")
        print(f"  returned model ID     {sorted({str(r['model_returned']) for r in rows})}")
        print(f"  version identifier    {sorted({str(r['version']) for r in rows})}")
        print(f"  cost at most          ${sum(providers.cost_usd(model, r) for r in rows):.3f} (without off-peak discounts)")
    for note in notes:
        print(f"  error                 {note}")
    return ok


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--live", action="store_true", help="send paid requests")
    parser.add_argument("--limit-usd", type=float, default=2.0)
    parser.add_argument("--models", nargs="+", choices=list(providers.MODELS),
                        default=list(providers.MODELS))
    args = parser.parse_args()

    with (ROOT / "items.csv").open(encoding="utf-8") as f:
        items = [r for r in csv.DictReader(f) if r["set"] == "pilot"]
    models = [providers.MODELS[k] for k in args.models]
    providers.load_env(ROOT / ".env")

    print(f"{len(models)} models x {CALLS_PER_MODEL} calls on {len(items)} pilot questions, "
          f"stop at ${args.limit_usd}")
    for m in models:
        state = "set" if os.environ.get(m["api_key_env"]) else "MISSING"
        print(f"  {m['model_id']:<18} reasoning={m['reasoning']:<9} {m['api_key_env']}: {state}")
    if not args.live:
        print("Dry run: nothing was sent. Add --live to send paid requests.")
        return 0

    out = ROOT / "data" / "check" / datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
    with single_run(), httpx.Client(timeout=300) as client, ThreadPoolExecutor(len(models)) as pool:
        before = spent_so_far()
        budget = Budget(min(LIMIT_USD, before + args.limit_usd), before)
        runner = Runner(client, out, budget)
        results = list(pool.map(lambda m: check_model(runner, m, items), models))
    passed = [report(m, *r) for m, r in zip(models, results, strict=False)]
    print(f"\nTotal ${budget.spent - before:.3f}. Raw log: {out.relative_to(ROOT)}")
    return 0 if all(passed) else 1


if __name__ == "__main__":
    sys.exit(main())
