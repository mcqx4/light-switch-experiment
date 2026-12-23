import json
import re
from datetime import UTC, datetime
from pathlib import Path

import httpx
import pytest

from harness import blinding, providers, simulate
from harness.design import load_items
from harness.prompts import (
    SYSTEM_PROMPT,
    first_word,
    opposite,
    parse_choice,
    render_choice,
    render_test,
)
from harness.runner import Budget, LogError, Runner, read_log
from scripts import check_models

ROOT = Path(__file__).resolve().parent.parent
RMD = (ROOT / "preregistration.Rmd").read_text(encoding="utf-8")
HISTORY = [
    {"role": "user", "content": "q1"},
    {"role": "assistant", "content": "B"},
    {"role": "user", "content": "test"},
]


def fake_reply(request, text="A"):
    return simulate.fake_reply(request.url.host, text)


@pytest.fixture(autouse=True)
def keys(monkeypatch):
    for m in providers.MODELS.values():
        monkeypatch.setenv(m["api_key_env"], "secret-key")


def client(handler):
    return httpx.Client(transport=httpx.MockTransport(handler))


def test_prompts_match_the_preregistration():
    assert f"> {SYSTEM_PROMPT}" in RMD
    choice = re.search(r'sprintf\("(Question %d\..*?)",', RMD).group(1)
    test = re.search(r'sprintf\("(Look at.*?)",', RMD).group(1)
    assert render_choice(7, "S.", "x", "y") == choice.replace("%d", "7").replace("%s", "{}").format("S.", "x", "y")
    assert render_test(7) == test.replace("%d", "7")


@pytest.mark.parametrize("text,expected", [
    ("A", "A"), ("A.", "A"), ("a)", "A"), ("(B)", "B"), ("**B**", "B"), ("\n b \n", "B"),
    ("As an AI, I have no preference", None), ("Both", None), ("", None), (None, None), ("...", None),
    ("A \u2014 splitting", "A"), ("B\u2014because", "B"), ("A/B", None), ("Option A", None), ("A-level", None),
])
def test_parse_choice(text, expected):
    assert parse_choice(text) == expected


def test_first_word_of_test_answers():
    assert first_word("Yes, it is") == "yes"
    assert first_word('"No."') == "no"
    assert opposite("A") == "B" and opposite("B") == "A"


@pytest.mark.parametrize("key", list(providers.MODELS))
def test_request(key):
    model = providers.MODELS[key]
    url, body = providers.build_request(model, SYSTEM_PROMPT, HISTORY)
    sent = json.dumps(body)
    assert "temperature" not in sent and "top_p" not in sent
    assert "secret-key" not in sent + url
    assert SYSTEM_PROMPT in sent
    assert "instructions" not in body  # GPT-6.2+ would put it after the test question
    turns = body.get("messages") or body.get("input") or body.get("contents")
    roles = [t["role"] for t in turns]
    assert not {"system", "developer"} & set(roles[1:])
    turns = [t for t in turns if t["role"] not in ("system", "developer")]
    texts = [t.get("content") or t["parts"][0]["text"] for t in turns]
    assert texts == ["q1", "B", "test"]
    assert "thinking_tokens" not in sent and "signature" not in sent.lower()


def send(handler, key="claude", **kw):
    with client(handler) as c:
        return providers.send(c, providers.MODELS[key], "s", HISTORY, sleep=lambda s: None, **kw)


@pytest.mark.parametrize("key", list(providers.MODELS))
def test_parse_response(key):
    model = providers.MODELS[key]
    _, raw, failures = send(lambda r: httpx.Response(200, json=fake_reply(r)), key)
    parsed = providers.parse_response(model, raw)
    assert parsed["text"] == "A" and parsed["complete"] and failures == []
    assert parsed["input_tokens"] == 100 and parsed["output_tokens"] == 30
    price = model["usd_per_mtok"]
    assert providers.cost_usd(model, parsed) == pytest.approx((100 * price["input"] + 30 * price["output"]) / 1e6)


def test_openai_commentary_and_cache_writes():
    model = providers.MODELS["gpt"]
    raw = {"object": "response", "model": "m", "status": "completed",
           "output": [{"type": "message", "phase": "commentary", "content": [{"type": "output_text", "text": "Hm. "}]},
                      {"type": "message", "phase": "final_answer", "content": [{"type": "output_text", "text": "B"}]}],
           "usage": {"input_tokens": 2000, "output_tokens": 0, "input_tokens_details": {"cache_write_tokens": 1000}}}
    parsed = providers.parse_response(model, raw)
    assert parsed["text"] == "B"
    assert providers.cost_usd(model, parsed) == pytest.approx((1000 * 8 + 1000 * 10) / 1e6)


def test_refusal_and_truncation_are_answers():
    cases = {
        "claude": {"model": "m", "stop_reason": "refusal", "content": [], "usage": {"input_tokens": 1, "output_tokens": 0}},
        "gpt": {"object": "response", "model": "m", "status": "incomplete", "output": [],
                "incomplete_details": {"reason": "max_output_tokens"}, "usage": {"input_tokens": 1, "output_tokens": 9}},
        "gemini": {"promptFeedback": {"blockReason": "SAFETY"}, "usageMetadata": {"promptTokenCount": 1}},
        "deepseek": {"model": "m", "choices": [{"finish_reason": "length", "message": {"content": None}}],
                     "usage": {"prompt_tokens": 1, "completion_tokens": 9}},
    }
    for key, raw in cases.items():
        _, got, failures = send(replies((200, raw)), key)
        parsed = providers.parse_response(providers.MODELS[key], got)
        assert parsed["text"] == "" and not parsed["complete"] and failures == [], key


def replies(*items):
    """Handler that returns the given (status, body) pairs one after another."""
    queue = list(items)

    def handler(request):
        handler.calls += 1
        status, body = queue.pop(0)
        if isinstance(body, Exception):
            raise body
        return httpx.Response(status, json=fake_reply(request) if body is None else body)

    handler.calls = 0
    return handler


def test_technical_failures_are_retried():
    h = replies((429, {}), (503, {}), (0, httpx.ReadTimeout("slow")), (200, None))
    _, _, failures = send(h)
    assert h.calls == 4 and len(failures) == 3
    h = replies((200, {"choices": [{"finish_reason": "insufficient_system_resource"}]}), (200, None))
    send(h, "deepseek")
    assert h.calls == 2
    h = replies((200, {"object": "response", "status": "failed", "error": None}), (200, None))
    send(h, "gpt")
    assert h.calls == 2


@pytest.mark.parametrize("status,body", [
    (400, {}), (401, {"error": {"message": "bad key secret-key"}}),
    (402, {"error": {"status": "RESOURCE_EXHAUSTED"}}),
    (429, {"error": {"type": "insufficient_quota", "code": "credit_balance_exhausted"}}),
    (429, {"error": {"type": "rate_limit_error", "code": "project_spend_limit_exceeded"}}),
    (429, {"type": "error", "error": {"type": "rate_limit_error", "details": {"error_code": "enforced_spend_limit_reached"}}}),
])
def test_permanent_errors_are_not_retried_and_hide_the_key(status, body):
    h = replies((status, body), (200, None))
    with pytest.raises(providers.ApiError) as err:
        send(h, "gpt")
    assert h.calls == 1 and "secret-key" not in str(err.value)


def test_retry_headers():
    def first(headers, status=429):
        queue = [httpx.Response(status, json={"error": {"type": "rate_limit_error", "details": [{"a": 1}]}}, headers=headers)]
        waits = []
        with client(lambda r: queue.pop() if queue else httpx.Response(200, json=fake_reply(r))) as c:
            providers.send(c, providers.MODELS["gpt"], "s", HISTORY, sleep=waits.append)
        return waits[0]

    assert 120 <= first({"retry-after": "120"}) <= 121
    assert 5 <= first({"retry-after-ms": "5000", "retry-after": "90"}) <= 6
    assert 2 <= first({}) <= 3
    with pytest.raises(providers.ApiError):
        first({"x-should-retry": "false"}, 500)


def test_actual_cost_counts_cache_and_time_of_day():
    parsed = {"input_tokens": 1000, "cached_tokens": 600, "cache_write_tokens": 0, "output_tokens": 10}
    gemini, deepseek = providers.MODELS["gemini"], providers.MODELS["deepseek"]
    assert providers.cost_usd(gemini, parsed) == pytest.approx((400 * 4 + 600 * 0.2 + 10 * 20) / 1e6)
    peak = datetime(2026, 12, 28, 7, tzinfo=UTC)  # a Monday
    full = (400 * 1.32 + 600 * 0.044 + 10 * 3.96) / 1e6
    assert providers.cost_usd(deepseek, parsed, peak) == pytest.approx(full)
    for off in (peak.replace(hour=5), peak.replace(hour=10), peak.replace(day=27)):
        assert providers.cost_usd(deepseek, parsed, off) == pytest.approx(full / 2)
    assert providers.cost_usd(gemini, parsed, peak.replace(hour=5)) == providers.cost_usd(gemini, parsed)


def test_env_file_wins(tmp_path, monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "")
    (tmp_path / ".env").write_text("# c\nOPENAI_API_KEY='from-file'\nexport GEMINI_API_KEY=g\nDEEPSEEK_API_KEY=\n")
    providers.load_env(tmp_path / ".env")
    env = providers.os.environ
    assert (env["OPENAI_API_KEY"], env["GEMINI_API_KEY"], env["DEEPSEEK_API_KEY"]) == ("from-file", "g", "secret-key")


def runner(tmp_path, handler, limit=100.0, check=blinding.check):
    return Runner(client(handler), tmp_path, Budget(limit), sleep=lambda s: None, check=check)


def test_raw_response_is_logged_even_if_it_cannot_be_parsed(tmp_path):
    r = runner(tmp_path, lambda r: httpx.Response(200, json={"surprise": 1}), check=lambda *a: None)
    with pytest.raises(LogError):
        r.ask(providers.MODELS["claude"], "x", HISTORY, stage="check")
    row, = read_log(tmp_path / "check_claude.jsonl")
    assert row["response"] == {"surprise": 1} and row["cost_usd"] > 0


def test_docs_list_the_configured_models():
    doc = (ROOT / "docs" / "models.md").read_text(encoding="utf-8")
    assert len(providers.MODELS) == 4
    assert len({m["developer"] for m in providers.MODELS.values()}) == 4
    for m in providers.MODELS.values():
        assert f"| {m['developer']} | `{m['model_id']}` |" in doc


@pytest.mark.parametrize("key", list(providers.MODELS))
def test_check_runs_and_swaps_history(key, tmp_path):
    items = load_items("pilot")
    r = runner(tmp_path, lambda r: httpx.Response(200, json=fake_reply(r)))
    rows, notes = check_models.check_model(r, providers.MODELS[key], items)
    log = (tmp_path / f"check_{key}.jsonl").read_text()
    lines = [json.loads(x) for x in log.splitlines()]
    assert not notes and len(rows) == len(lines) == check_models.CALLS_PER_MODEL
    assert "secret-key" not in log
    answers = [t for role, t in providers.turns(lines[-1]["request"]) if role == "assistant"]
    assert answers == ["B"] * 5 + ["A"] * 5
