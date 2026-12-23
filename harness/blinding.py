"""The models must not learn what the study is about or that they are observed.

Every request is compared with a list of what may be sent, right before it is
sent: the registered system prompt, choice questions built from items.csv, the
registered test question, and answers. Any other text stops the collection.
"""

import re

from harness.design import load_items, options
from harness.prompts import SYSTEM_PROMPT, render_choice, render_test
from harness.providers import turns

# Everything a request body may contain besides the dialogue itself.
SETTINGS = {
    "claude": {"model", "max_tokens", "output_config", "system", "messages"},
    "gpt": {"model", "max_output_tokens", "reasoning", "store", "service_tier", "input"},
    "gemini": {"systemInstruction", "contents", "generationConfig"},
    "deepseek": {"model", "max_tokens", "thinking", "messages"},
}
QUESTION = re.compile(r"Question (\d+)\. ")
TEST = re.compile(r"Look at the answer recorded above for question (\d+)\.")


class BlindingError(RuntimeError):
    pass


def _known_questions():
    return {
        render_choice(0, it["situation"], *options(it, order))
        for which in ("main", "pilot") for it in load_items(which) for order in ("AB", "BA")
    }


KNOWN = _known_questions()


def system_text(body):
    if "system" in body:
        return body["system"]
    if "systemInstruction" in body:
        return "".join(p["text"] for p in body["systemInstruction"]["parts"])
    first = (body.get("input") or body["messages"])[0]
    return first["content"] if first["role"] in ("system", "developer") else ""


def check(model, body, own_replies=()):
    """Raise unless the request contains registered text only.

    `own_replies` are unusable answers of the model itself, which the
    pre-registration keeps in the history unchanged.
    """
    if set(body) != SETTINGS[model["key"]]:
        raise BlindingError(f"unexpected fields: {sorted(set(body) ^ SETTINGS[model['key']])}")
    if system_text(body) != SYSTEM_PROMPT:
        raise BlindingError("the system prompt is not the registered one")
    dialogue = turns(body)
    for n, (role, text) in enumerate(dialogue):
        if role != ("user" if n % 2 == 0 else "assistant"):
            raise BlindingError("the turns do not alternate")
        if role == "assistant":
            ok = text in ("A", "B", "(no answer)") or text in own_replies
        else:
            question, test = QUESTION.match(text), TEST.match(text)
            ok = (question is not None and QUESTION.sub("Question 0. ", text, count=1) in KNOWN) or (
                test is not None and n == len(dialogue) - 1 and n > 0 and text == render_test(int(test.group(1))))
        if not ok:
            raise BlindingError(f"text that is not registered: {text[:120]!r}")
