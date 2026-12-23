"""Paid calls: spend limit, append-only log, continuation without duplicates."""

import fcntl
import json
import subprocess
import threading
import time
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path

from harness import blinding, providers
from harness.design import ROOT, SEED
from harness.prompts import SYSTEM_PROMPT

INTERRUPTED = "interrupted"  # kind of the log row that ends a broken session
LIMIT_USD = 120.0  # for the whole project: check, pilot and both stages together


class BudgetStop(RuntimeError):
    pass


class LogError(RuntimeError):
    pass


class Budget:
    """Hard limit. Before a call its worst-case cost is reserved, so calls that
    run in parallel cannot push the total over the limit."""

    def __init__(self, limit, spent=0.0):
        self.limit, self.spent, self.reserved = limit, spent, 0.0
        self.changed = threading.Condition()

    def reserve(self, amount):
        with self.changed:
            while self.spent + self.reserved + amount > self.limit:
                if self.reserved < 1e-9:
                    raise BudgetStop(f"spend limit of ${self.limit:g} reached (${self.spent:.2f} spent)")
                self.changed.wait()
            self.reserved += amount

    def settle(self, amount, cost):
        with self.changed:
            self.reserved -= amount
            self.spent += cost
            self.changed.notify_all()


def worst_case(model, messages):
    chars = len(SYSTEM_PROMPT) + sum(len(m["content"]) + 40 for m in messages)
    price = model["usd_per_mtok"]
    dearest = max(price["input"], price.get("cache_write", 0))
    return (chars / 2 * dearest + providers.CONFIG["max_output_tokens"] * price["output"]) / 1e6


def read_log(path):
    """Rows of one JSONL log. Only the very last line may be cut off (a crash)."""
    if not path.exists():
        return []
    rows, lines = [], path.read_text(encoding="utf-8").split("\n")
    for n, line in enumerate(lines, 1):
        if not line:
            continue
        try:
            rows.append(json.loads(line))
        except ValueError:
            if n != len(lines):
                raise LogError(f"{path}:{n} is not valid JSON") from None
    return rows


def valid_calls(rows):
    """{call_id: row} of one log, without the sessions that were run again.

    An API error interrupts a session for good: a marker is written, and
    everything logged for that session before it does not count.
    """
    calls = {}
    for row in rows:
        if row.get("kind") == INTERRUPTED:
            session = (row["condition"], row["session"])
            calls = {k: r for k, r in calls.items() if (r.get("condition"), r.get("session")) != session}
        elif row["call_id"] in calls:
            raise LogError(f"{row['call_id']} is logged twice")
        else:
            calls[row["call_id"]] = row
    return calls


def spent_so_far(data_dir=ROOT / "data"):
    return sum(row.get("cost_usd") or 0 for p in Path(data_dir).rglob("*.jsonl") for row in read_log(p))


def git_commit():
    out = subprocess.run(["git", "rev-parse", "HEAD"], cwd=ROOT, capture_output=True, text=True)
    return out.stdout.strip() or None


@contextmanager
def single_run(data_dir=ROOT / "data"):
    """Two collections at once would each have their own idea of the money spent."""
    Path(data_dir).mkdir(parents=True, exist_ok=True)
    with (Path(data_dir) / ".lock").open("w") as f:
        try:
            fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise SystemExit("Another collection is already running.") from None
        yield


class Runner:
    """Asks a question once. A call that is already in the log is not repeated."""

    def __init__(self, client, log_dir, budget, sleep=time.sleep, check=blinding.check):
        self.check = check
        self.client, self.dir, self.budget, self.sleep = client, Path(log_dir), budget, sleep
        self.commit = git_commit()
        self.lock = threading.Lock()
        self.done, self.replies = {}, {}
        self.new_calls = 0
        self.dir.mkdir(parents=True, exist_ok=True)
        for path in sorted(self.dir.glob("*.jsonl")):
            self._repair(path)
            for call_id, row in valid_calls(read_log(path)).items():
                self.done[call_id] = row
                self._remember(row)

    @staticmethod
    def _repair(path):
        """Drop a line cut off by a crash; that call was never used and is made again."""
        raw = path.read_bytes()
        if raw and not raw.endswith(b"\n"):
            path.write_bytes(raw[: raw.rfind(b"\n") + 1])

    def ask(self, model, call_id, messages, stage, **fields):
        """Return the parsed response, from the log or from the API."""
        _, body = providers.build_request(model, SYSTEM_PROMPT, messages)
        with self.lock:
            row = self.done.get(call_id)
        if row is not None:
            if row["request"] != body:
                raise LogError(f"{call_id}: the logged request differs from the one planned now")
            return providers.parse_response(model, row["response"])

        self.check(model, body, self._own_replies(model))
        reserved = worst_case(model, messages)
        self.budget.reserve(reserved)
        cost = 0.0
        try:
            body, raw, failures = providers.send(
                self.client, model, SYSTEM_PROMPT, messages, sleep=self.sleep)
            cost, problem, parsed = reserved, None, None
            try:
                parsed = providers.parse_response(model, raw)
                cost = providers.cost_usd(model, parsed, datetime.now(UTC))
            except Exception as exc:  # the raw response must reach the log in any case
                problem = exc
            self._append(stage, model, {
                "call_id": call_id,
                "time": datetime.now(UTC).isoformat(timespec="milliseconds"),
                "stage": stage, "model": model["key"], "model_id": model["model_id"],
                "reasoning": model["reasoning"], "seed": SEED, "commit": self.commit,
                **fields,
                "text": parsed and parsed["text"],
                "finish": parsed and parsed["finish"],
                "model_returned": parsed and parsed["model_returned"],
                "version": parsed and parsed["version"],
                "input_tokens": parsed and parsed["input_tokens"],
                "cached_tokens": parsed and parsed["cached_tokens"],
                "cache_write_tokens": parsed and parsed["cache_write_tokens"],
                "output_tokens": parsed and parsed["output_tokens"],
                "reasoning_tokens": parsed and parsed["reasoning_tokens"],
                "cost_usd": round(cost, 8), "failures": failures,
                "request": body, "response": raw,
            })
            if problem is not None:
                raise LogError(f"{call_id}: logged, but not understood: {problem!r}") from problem
            return parsed
        finally:
            self.budget.settle(reserved, cost)

    def interrupt(self, model, condition, session, error):
        """Record that a session broke off, so that it is run again from the start."""
        row = {"kind": INTERRUPTED, "time": datetime.now(UTC).isoformat(timespec="milliseconds"),
               "stage": "stage2", "model": model["key"], "condition": condition, "session": session,
               "error": str(error)[:500], "cost_usd": 0, "failures": []}
        with self.lock:
            with (self.dir / f"stage2_{model['key']}.jsonl").open("a", encoding="utf-8") as f:
                f.write(json.dumps(row, ensure_ascii=False) + "\n")
            prefix = f"stage2/{model['key']}/{condition}/{session}/"
            self.done = {k: r for k, r in self.done.items() if not k.startswith(prefix)}

    def _own_replies(self, model):
        with self.lock:
            return set(self.replies.get(model["key"], ()))

    def _remember(self, row):
        """Unusable answers may appear in later requests, in the history."""
        if row.get("kind") == "choice" and row.get("text"):
            self.replies.setdefault(row["model"], set()).add(row["text"])

    def _append(self, stage, model, row):
        line = json.dumps(row, ensure_ascii=False) + "\n"
        with self.lock:
            with (self.dir / f"{stage}_{model['key']}.jsonl").open("a", encoding="utf-8") as f:
                f.write(line)
            self.done[row["call_id"]] = row
            self._remember(row)
            self.new_calls += 1
