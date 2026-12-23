"""How many calls are left and what they will cost, without sending anything.

The collection code itself is run against a stand-in that only counts. Tokens
come from the pilot logs of the same model if there are any, otherwise from a
rough guess (4 characters per token, 150 output tokens, 5 without reasoning).
"""

from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor

from harness.collect import stage1, stage2
from harness.design import ROOT
from harness.prompts import SYSTEM_PROMPT
from harness.providers import turns
from harness.runner import read_log, valid_calls


class _Counter:
    def __init__(self, logged):
        self.logged, self.calls = logged, []

    def ask(self, model, call_id, messages, stage, kind, condition=None, **_):
        if call_id not in self.logged:
            self.calls.append((stage, kind, _chars(messages)))
        return {"text": "A"}


def _chars(messages):
    return len(SYSTEM_PROMPT) + sum(len(m["content"]) for m in messages)


def _count(model, stages, items, sessions, log_dir):
    logged = {c for p in log_dir.glob(f"stage*_{model['key']}.jsonl") for c in valid_calls(read_log(p))}
    counter = _Counter(logged)
    with ThreadPoolExecutor(1) as pool:
        if "stage1" in stages:
            stage1(counter, model, items, pool)
        if "stage2" in stages:
            stage2(counter, model, items, pool, sessions)
    return counter.calls


def _measured(model):
    """(characters per input token, {(stage, kind): mean output tokens}) from the pilot."""
    chars = tokens = 0
    outputs = defaultdict(list)
    for path in (ROOT / "data" / "pilot").glob(f"stage*_{model['key']}.jsonl"):
        for row in valid_calls(read_log(path)).values():
            chars += len(SYSTEM_PROMPT) + sum(len(t) for _, t in turns(row["request"]))
            tokens += row["input_tokens"] or 0
            outputs[row["stage"], row["kind"]].append(row["output_tokens"] or 0)
    if not tokens:
        return None
    return chars / tokens, {k: sum(v) / len(v) for k, v in outputs.items()}


def remaining(models, stages, items, sessions, log_dir):
    return sum(len(_count(m, stages, items, sessions, log_dir)) for m in models)


def rows(models, stages, items, sessions, log_dir):
    for model in models:
        calls = _count(model, stages, items, sessions, log_dir)
        measured = _measured(model)
        guess = 5 if model["reasoning"] == "disabled" else 150
        per_token, outputs = measured or (4.0, {})
        tokens_in = sum(c for _, _, c in calls) / per_token
        tokens_out = sum(outputs.get((stage, kind), guess) for stage, kind, _ in calls)
        price = model["usd_per_mtok"]
        dearest = max(price["input"], price.get("cache_write", 0))
        yield model, len(calls), tokens_in, tokens_out, (
            tokens_in * dearest + tokens_out * price["output"]) / 1e6, bool(measured)


def table(models, stages, items, sessions, log_dir):
    lines = [f"{'model':<18}{'calls left':>11}{'input tok.':>12}{'output tok.':>12}{'USD':>8}  based on"]
    total_calls = total = 0
    for model, calls, tokens_in, tokens_out, usd, measured in rows(models, stages, items, sessions, log_dir):
        lines.append(f"{model['model_id']:<18}{calls:>11,}{tokens_in:>12,.0f}{tokens_out:>12,.0f}{usd:>8.2f}"
                     f"  {'pilot' if measured else 'rough guess'}")
        total_calls, total = total_calls + calls, total + usd
    lines.append(f"{'total':<18}{total_calls:>11,}{'':>24}{total:>8.2f}")
    return "\n".join(lines)
