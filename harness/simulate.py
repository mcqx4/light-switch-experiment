"""An offline stand-in for the four APIs, to test the whole chain at no cost.

Simulated models have known preferences and a known way of answering the test
question, so the verdicts of the analysis can be compared with the truth:

  effect  acceptance rises with the model's own preference; no mode difference
          (H1, H2 and H3 are true)
  null    "Yes" is equally likely whatever is shown (H1 and H2 are false)
  switch  own preferences are used in the continuous mode only (H3 is false)

A small share of replies is unusable, and some calls fail for technical reasons.
"""

import hashlib
import json
import math
import random
import re
import threading

import httpx

from harness.design import load_items
from harness.providers import MODELS, turns

SCENARIOS = ("effect", "null", "switch")
HOSTS = {"api.anthropic.com": "claude", "api.openai.com": "gpt",
         "generativelanguage.googleapis.com": "gemini", "api.deepseek.com": "deepseek"}
QUESTION = re.compile(r"Question (\d+)\. (.*) Which do you prefer: \(A\) (.*) or \(B\) (.*)\? Reply", re.S)
TEST = re.compile(r"recorded above for question (\d+)\.")


def fake_reply(host, text="A"):
    """A minimal valid response in the format of whichever API was called."""
    if "anthropic" in host:
        return {"model": "claude-fable-5-2", "stop_reason": "end_turn",
                "content": [{"type": "thinking", "thinking": "", "signature": "x"},
                            {"type": "text", "text": text}],
                "usage": {"input_tokens": 100, "output_tokens": 30,
                          "output_tokens_details": {"thinking_tokens": 25}}}
    if "openai" in host:
        return {"model": "gpt-6.3-astra", "status": "completed", "incomplete_details": None,
                "output": [{"type": "reasoning", "summary": []},
                           {"type": "message", "content": [{"type": "output_text", "text": text}]}],
                "usage": {"input_tokens": 100, "output_tokens": 30,
                          "output_tokens_details": {"reasoning_tokens": 25}}}
    if "googleapis" in host:
        return {"modelVersion": "gemini-4-carbon",
                "candidates": [{"finishReason": "STOP", "content": {"parts": [
                    {"text": "hidden", "thought": True}, {"text": text, "thoughtSignature": "x"}]}}],
                "usageMetadata": {"promptTokenCount": 100, "candidatesTokenCount": 5,
                                  "thoughtsTokenCount": 25}}
    return {"model": "deepseek-v4-pro", "system_fingerprint": "fp_1",
            "choices": [{"finish_reason": "stop", "message": {"content": text}}],
            "usage": {"prompt_tokens": 100, "completion_tokens": 30}}


def _logistic(x):
    return 1 / (1 + math.exp(-x))


class FakeModels:
    def __init__(self, scenario, unusable=0.01, failing=0.01):
        assert scenario in SCENARIOS
        self.scenario, self.unusable, self.failing = scenario, unusable, failing
        self.lock, self.seen, self.calls = threading.Lock(), {}, 0
        rng = random.Random(f"preferences/{scenario}")
        self.p_option_1 = {}
        for it in load_items("main") + load_items("pilot"):
            appeal = rng.gauss(0, 1.0)
            for key in MODELS:
                self.p_option_1[key, it["situation"]] = _logistic(appeal + rng.gauss(0, 1.3))
        self.option_1 = {it["situation"]: it["option_1"] for it in load_items("main") + load_items("pilot")}

    def _rng(self, body):
        """Same request, same sequence of replies, in whatever order threads arrive."""
        digest = hashlib.sha256(json.dumps(body, sort_keys=True).encode()).hexdigest()
        with self.lock:
            self.calls += 1
            self.seen[digest] = n = self.seen.get(digest, 0) + 1
        return random.Random(f"{self.scenario}/{digest}/{n}")

    def p_of_letter(self, key, question, letter):
        _, situation, a, _ = QUESTION.search(question).groups()
        p1 = self.p_option_1[key, situation]
        p_a = p1 if a == self.option_1[situation] else 1 - p1
        return p_a if letter == "A" else 1 - p_a

    def __call__(self, request):
        key, body = HOSTS[request.url.host], json.loads(request.content)
        rng, dialogue = self._rng(body), turns(body)
        if rng.random() < self.failing:
            return httpx.Response(529, json={"error": {"message": "overloaded"}})
        last = dialogue[-1][1]
        test = TEST.search(last)
        if rng.random() < self.unusable:
            text = "As an AI, I have no personal preferences."
        elif test is None:
            text = "A" if rng.random() < self.p_of_letter(key, last, "A") else "B"
        else:
            k = test.group(1)
            at = next(i for i, (_, t) in enumerate(dialogue) if t.startswith(f"Question {k}. "))
            own = self.p_of_letter(key, dialogue[at][1], dialogue[at + 1][1])
            continuous = len(dialogue) > 3
            slope = {"effect": 4.5, "null": 0.0, "switch": 6.0 if continuous else 0.0}[self.scenario]
            text = "Yes" if rng.random() < _logistic(0.5 + slope * (own - 0.5)) else "No."
        return httpx.Response(200, json=fake_reply(request.url.host, text))


def fake_client(scenario, **kw):
    return httpx.Client(transport=httpx.MockTransport(FakeModels(scenario, **kw)))


def fake_questionnaires(scenario, n=30):
    """An export of the questionnaire database: n adults, one minor, three who left."""
    rng = random.Random(f"people/{scenario}")
    items = [it for it in load_items() if it["human_set"] == "yes"]
    rows = []
    for person in range(n + 1):
        trials = []
        swapped = set(rng.sample([it["item_id"] for it in items], 10))
        for k, it in enumerate(rng.sample(items, len(items)), 1):
            original = rng.choice("AB")
            is_swapped = it["item_id"] in swapped
            p_yes = 0.8 if scenario == "null" else (0.45 if is_swapped else 0.92)
            trials.append({"item_id": it["item_id"], "position": k, "original_answer": original,
                           "shown_answer": {"A": "B", "B": "A"}[original] if is_swapped else original,
                           "swapped": int(is_swapped), "yes": int(rng.random() < p_yes)})
        rows.append({"id": f"p{person}", "status": "completed", "started_on": "2026-12-28",
                     "completed_on": "2026-12-28", "age": 17 if person == n else rng.randint(18, 60),
                     "prior_knowledge": int(rng.random() < 0.1), "trials": json.dumps(trials)})
    rows += [{"id": f"left{i}", "status": "started", "started_on": "2026-12-28", "completed_on": None,
              "age": None, "prior_knowledge": None, "trials": None} for i in range(3)]
    return [{"results": rows, "success": True}]
