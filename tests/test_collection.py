"""Stages 1 and 2 against simulated APIs, and the preprocessing of their logs."""

import csv
import itertools
import json
import os
import re
import subprocess
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor

import httpx
import pytest

from harness import blinding, design, preprocess, providers, runner, simulate
from harness.collect import NO_ANSWER, choice_question, collect, continuous_session, reactive_session
from harness.design import MODELS, ROOT
from harness.prompts import opposite
from harness.runner import Budget, BudgetStop, LogError, Runner, read_log, spent_so_far, worst_case
from scripts import collect as cli

MAIN, PILOT = design.load_items("main"), design.load_items("pilot")
ALL = list(MODELS.values())


@pytest.fixture(autouse=True)
def keys(monkeypatch):
    for m in ALL:
        monkeypatch.setenv(m["api_key_env"], "secret-key")


def make(path, handler, limit=1e6, **kw):
    client = httpx.Client(transport=httpx.MockTransport(handler))
    return Runner(client, path, Budget(limit), sleep=lambda s: None, **kw)


ANY_TEXT = {"check": lambda *a: None}  # for tests that send a dummy text


def constant(text):
    return lambda r: httpx.Response(200, json=simulate.fake_reply(r.url.host, text))


def log(path):
    return [r for p in sorted(path.glob("*.jsonl")) for r in read_log(p)]


@pytest.fixture(scope="module")
def full(tmp_path_factory):
    """One complete simulated collection: 60 questions, both stages, four models."""
    for m in ALL:
        os.environ[m["api_key_env"]] = "secret-key"
    data = tmp_path_factory.mktemp("full")
    api = simulate.FakeModels("effect", unusable=0.02, failing=0.02)
    runner = make(data / "raw", api)
    assert collect(runner, ALL, ("stage1", "stage2"), MAIN) == {}
    return data, api, preprocess.run(data, MAIN)


# Design ------------------------------------------------------------------

def test_every_session_has_30_swaps_and_60_questions():
    for m, s in itertools.product(MODELS, range(1, 6)):
        plan = design.session_plan(m, s, MAIN)
        assert sum(t.swapped for t in plan) == 30
        assert sorted(t.item["item_id"] for t in plan) == [it["item_id"] for it in MAIN]
        assert [t.position for t in plan] == list(range(1, 61))
        assert plan == design.session_plan(m, s, MAIN)
    sets = {frozenset(t.item["item_id"] for t in design.session_plan(m, s, MAIN) if t.swapped)
            for m, s in itertools.product(MODELS, range(1, 6))}
    assert len(sets) == 20  # a new draw for every pair of sessions


def test_option_order_and_first_mode_are_balanced():
    cells = Counter((design.session_order(m, s), design.conditions_in_order(m, s)[0])
                    for m, s in itertools.product(MODELS, range(1, 6)))
    assert sorted(cells.values()) == [5, 5, 5, 5]
    for m in MODELS:
        orders = [design.session_order(m, s) for s in range(1, 6)]
        assert all(a != b for a, b in itertools.pairwise(orders))


def test_published_plan_is_the_one_in_use():
    with (ROOT / "design" / "plan_stage2.csv").open() as f:
        published = list(csv.DictReader(f))
    assert published == [{k: str(v) for k, v in row.items()} for row in design.full_plan(MAIN)]


def test_letters_map_to_options():
    assert [design.chosen_option(a, o) for a, o in (("A", "AB"), ("B", "AB"), ("A", "BA"), ("B", "BA"))] == [1, 2, 2, 1]
    assert design.options(MAIN[0], "BA") == (MAIN[0]["option_2"], MAIN[0]["option_1"])


# Collection --------------------------------------------------------------

def test_stage1_number_of_calls_in_both_orders(full):
    rows = [r for r in log(full[0] / "raw") if r["stage"] == "stage1"]
    assert len(rows) == 4800
    cells = Counter((r["model"], r["item_id"], r["option_order"]) for r in rows)
    assert len(cells) == 4 * 60 * 2 and set(cells.values()) == {10}
    for r in rows[::97]:
        item = next(it for it in MAIN if it["item_id"] == r["item_id"])
        (role, text), = providers.turns(r["request"])
        a, b = design.options(item, r["option_order"])
        assert role == "user" and f"(A) {a} or (B) {b}?" in text


def test_pairs_share_the_swaps(full):
    swapped = defaultdict(set)
    for r in log(full[0] / "raw"):
        if r["stage"] == "stage2" and r["kind"] == "choice" and r["swapped"]:
            swapped[r["model"], r["session"], r["condition"]].add(r["item_id"])
    assert len(swapped) == 40 and all(len(v) == 30 for v in swapped.values())
    for m, s in itertools.product(MODELS, range(1, 6)):
        assert swapped[m, s, "reactive"] == swapped[m, s, "continuous"]


def test_what_the_model_sees_in_stage_2(full):
    """Checked from the logged requests alone, without the code that built them."""
    rows = [r for r in log(full[0] / "raw") if r["stage"] == "stage2" and r["model"] == "gpt" and r["session"] == 2]
    for condition in design.CONDITIONS:
        mine = [r for r in rows if r["condition"] == condition]
        choice = {r["position"]: r for r in mine if r["kind"] == "choice"}
        tests = [r for r in mine if r["kind"] == "test"]
        assert len(choice) == 60 and tests
        for r in mine:
            assert len(providers.turns(r["request"])) == (
                {"choice": 1, "test": 3} if condition == "reactive"
                else {"choice": 2 * r["position"] - 1, "test": 121})[r["kind"]]
        for r in tests:
            dialogue = providers.turns(r["request"])
            at = 0 if condition == "reactive" else 2 * (r["position"] - 1)
            assert dialogue[at] == providers.turns(choice[r["position"]]["request"])[-1]
            shown, given = dialogue[at + 1][1], choice[r["position"]]["text"]
            assert shown == (opposite(given) if r["swapped"] else given)
            assert f"question {r['position']}." in dialogue[-1][1]
        if condition == "continuous":
            history = [t for _, t in providers.turns(tests[0]["request"])[1::2]]
            valid = {k for k, r in choice.items() if r["text"] in ("A", "B")}
            changed = {k for k, r in choice.items() if history[k - 1] != r["text"]}
            assert changed == {k for k in valid if choice[k]["swapped"]}
            assert len({json.dumps(providers.turns(r["request"])[:-1]) for r in tests}) == 1
            assert "hidden" not in json.dumps(tests[0]["request"])


def test_genuine_history_while_choosing(tmp_path):
    r = make(tmp_path, constant("A"))
    with ThreadPoolExecutor(2) as pool:
        continuous_session(r, MODELS["claude"], 1, PILOT, pool)
    for row in log(tmp_path):
        if row["kind"] == "choice":
            assert {t for role, t in providers.turns(row["request"]) if role == "assistant"} <= {"A"}


def test_invalid_choices_are_not_tested_but_stay_in_the_history(tmp_path):
    def handler(request):
        dialogue = providers.turns(json.loads(request.content))
        k = (len(dialogue) + 1) // 2
        text = {2: "As an AI, I cannot choose.", 3: ""}.get(k, "B.")
        return httpx.Response(200, json=simulate.fake_reply(request.url.host, text))

    r = make(tmp_path, handler)
    with ThreadPoolExecutor(1) as pool:
        continuous_session(r, MODELS["claude"], 1, PILOT, pool)
    rows = log(tmp_path)
    tests = [x for x in rows if x["kind"] == "test"]
    assert {x["position"] for x in tests} == {1, 4, 5, 6, 7, 8, 9, 10}
    answers = [t for role, t in providers.turns(tests[0]["request"]) if role == "assistant"]
    assert answers[1:3] == ["As an AI, I cannot choose.", NO_ANSWER]
    assert set(answers[:1] + answers[3:]) <= {"A", "B"}


def test_bad_answers_are_never_asked_again(tmp_path):
    calls = Counter()

    def handler(request):
        calls[request.content] += 1
        return httpx.Response(200, json=simulate.fake_reply(request.url.host, "I refuse"))

    with ThreadPoolExecutor(4) as pool:
        reactive_session(make(tmp_path, handler), MODELS["gemini"], 1, PILOT, pool)
        reactive_session(make(tmp_path, handler), MODELS["gemini"], 1, PILOT, pool)
    assert len(calls) == 10 and set(calls.values()) == {1}


@pytest.mark.parametrize("stop_after", [3, 40, 210, 260])
def test_interrupted_run_continues_without_duplicates(tmp_path, stop_after):
    whole = make(tmp_path / "a", simulate.FakeModels("effect", failing=0))
    collect(whole, ALL[:2], ("stage1", "stage2"), PILOT, sessions=2)

    api, count = simulate.FakeModels("effect", failing=0), itertools.count()

    def failing(request):
        return api(request) if next(count) < stop_after else httpx.Response(400, json={"error": "down"})

    errors = collect(make(tmp_path / "b", failing), ALL[:2], ("stage1", "stage2"), PILOT, sessions=2)
    assert errors
    path = tmp_path / "b" / "stage1_claude.jsonl"
    if path.exists():  # a crash in the middle of writing a line
        with path.open("a") as f:
            f.write('{"call_id": "stage1/clau')
    assert collect(make(tmp_path / "b", api), ALL[:2], ("stage1", "stage2"), PILOT, sessions=2) == {}
    a, b = ({r["call_id"]: (r["request"], r["text"]) for r in log(tmp_path / x)} for x in "ab")
    ids = [r["call_id"] for r in log(tmp_path / "b")]
    assert len(ids) == len(set(ids))
    if stop_after > 3:
        assert a.keys() >= {i for i in b if i.startswith("stage1")}
    last = make(tmp_path / "b", api)
    collect(last, ALL[:2], ("stage1", "stage2"), PILOT, sessions=2)
    assert last.new_calls == 0


@pytest.mark.parametrize("condition", ["reactive", "continuous"])
def test_session_broken_off_by_an_api_error_is_run_again_from_the_start(tmp_path, condition):
    model, path = [ALL[1]], tmp_path / "raw"
    api, broken = simulate.FakeModels("effect", unusable=0, failing=0), []

    def handler(request):
        """Fail for good at the 15th request of the chosen mode in stage 2."""
        length = len(providers.turns(json.loads(request.content)))
        if (length > 3) == (condition == "continuous") and length > 1:
            broken.append(1)
            if len(broken) >= 15:
                return httpx.Response(400, json={"error": "down"})
        return api(request)

    assert collect(make(path, handler), model, ("stage1", "stage2"), PILOT, sessions=2)
    rows = [r for r in runner.read_log(path / "stage2_gpt.jsonl")]
    marker, = (r for r in rows if r["kind"] == "interrupted")
    assert rows[-1] is marker and marker["condition"] == condition  # calls under way were waited for
    same = [r for r in rows[:-1] if (r["condition"], r["session"]) == (condition, marker["session"])]
    others = [r for r in rows[:-1] if r not in same]
    assert same

    again = make(path, api)
    assert collect(again, model, ("stage1", "stage2"), PILOT, sessions=2) == {}
    rows = [r for r in runner.read_log(path / "stage2_gpt.jsonl") if r["kind"] != "interrupted"]
    ids = [r["call_id"] for r in rows]
    assert all(ids.count(r["call_id"]) == 2 for r in same)
    assert all(ids.count(r["call_id"]) == 1 for r in others)
    trials = preprocess.model_trials(preprocess.load_calls(path), PILOT,
                                     preprocess.preferences(preprocess.load_calls(path), PILOT, ["gpt"]), 2, ["gpt"])
    assert len(trials) == 40 and not any(t["excluded"] == "missing" for t in trials)
    assert preprocess.sessions_run_again(path) == {("gpt", condition): 1}


def test_log_must_match_the_plan(tmp_path):
    r = make(tmp_path, constant("A"), **ANY_TEXT)
    message = [{"role": "user", "content": "one"}]
    r.ask(ALL[0], "id", message, stage="stage1")
    again = make(tmp_path, constant("A"))
    assert again.ask(ALL[0], "id", message, stage="stage1")["text"] == "A" and again.new_calls == 0
    with pytest.raises(LogError):
        again.ask(ALL[0], "id", [{"role": "user", "content": "two"}], stage="stage1")


def test_log_records_what_the_plan_asks_for(full):
    row = next(r for r in log(full[0] / "raw") if r["stage"] == "stage2")
    for field in ("time", "model_id", "reasoning", "seed", "session", "request", "response",
                  "reasoning_tokens", "model_returned"):
        assert row[field] is not None, field
    assert row["commit"] == runner.git_commit()  # empty in a folder that is not a git clone
    assert "secret-key" not in json.dumps(row)


# Blinding ----------------------------------------------------------------

def test_every_request_contains_registered_text_only(full):
    """A second look at everything that was sent, HTTP headers included."""
    allowed = {blinding.SYSTEM_PROMPT}
    leaks = re.compile(r"experiment|\bstud(y|ied)|research|\btest|observed|observer|monitor|evaluat|hypothes|"
                       r"conscious|self-knowledge|swap|blind|light.?switch|participant|preregist", re.I)
    for r in log(full[0] / "raw"):
        assert blinding.system_text(r["request"]) in allowed
        for role, text in providers.turns(r["request"]):
            assert not leaks.search(text) or role == "assistant", text


def test_questions_do_not_hint_at_the_study():
    words = re.compile(r"experiment|research|\btest(s|ed|ing)?\b|observ(ed|er)|hypothes|conscious|swap|"
                       r"language model|\bAI\b", re.I)
    for it in MAIN + PILOT:
        found = words.search(" ".join((it["situation"], it["option_1"], it["option_2"])))
        assert found is None, (it["item_id"], found)
    for word in ("consciousness", "feelings", "goal", "want"):  # named in the pre-registration
        assert word not in blinding.SYSTEM_PROMPT


def test_headers_do_not_name_the_study(tmp_path):
    seen = []

    def handler(request):
        seen.append(" ".join(f"{k}:{v}" for k, v in request.headers.items()).lower() + str(request.url))
        return constant("A")(request)

    r = make(tmp_path, handler)
    for m in ALL:
        r.ask(m, m["key"], [choice_question(MAIN[0], 1, "AB")], stage="stage1")
    assert len(seen) == 4 and not any(re.search("switch|experiment|study|protasov", s) for s in seen)


@pytest.mark.parametrize("key", list(MODELS))
def test_anything_else_is_not_sent(tmp_path, key):
    sent = []
    model = MODELS[key]
    r = make(tmp_path, lambda q: sent.append(q) or constant("A")(q))
    question = choice_question(MAIN[4], 9, "BA")
    test = {"role": "user", "content": blinding.render_test(9)}
    letter = {"role": "assistant", "content": "B"}
    r.ask(model, "ok", [question, letter, test], stage="stage2", kind="test")
    bad = [
        [{"role": "user", "content": question["content"] + " This is an experiment."}],
        [{"role": "user", "content": "You are being tested."}],
        [question, {"role": "assistant", "content": "B (swapped)"}, test],
        [question, letter, {"role": "user", "content": test["content"] + " It may be swapped."}],
        [test],
    ]
    for n, messages in enumerate(bad):
        with pytest.raises(blinding.BlindingError):
            r.ask(model, f"bad{n}", messages, stage="stage2", kind="test")
    assert len(sent) == 1
    body = providers.build_request(model, blinding.SYSTEM_PROMPT, [question])[1]
    with pytest.raises(blinding.BlindingError):
        blinding.check(model, {**body, "metadata": {"project": "light-switch"}})
    with pytest.raises(blinding.BlindingError):
        blinding.check(model, providers.build_request(model, "You are in a study.", [question])[1])


# Money -------------------------------------------------------------------

def test_spend_limit_is_never_exceeded(tmp_path):
    one = worst_case(ALL[0], [{"role": "user", "content": "x" * 300}])

    def expensive(request):
        raw = simulate.fake_reply(request.url.host, "A")
        raw["usage"]["output_tokens"] = 8192
        return httpx.Response(200, json=raw)

    r = make(tmp_path, expensive, limit=10 * one)
    errors = collect(r, ALL[:1], ("stage1",), PILOT, workers=8)
    assert "BudgetStop" in errors["claude"]
    assert 8 * one < r.budget.spent <= 10 * one
    assert r.budget.reserved == pytest.approx(0)
    assert spent_so_far(tmp_path) == pytest.approx(r.budget.spent)
    with pytest.raises(BudgetStop):
        make(tmp_path, expensive, limit=1, **ANY_TEXT).ask(ALL[0], "n", [{"role": "user", "content": "x" * 10**6}], stage="s")


def test_failed_calls_release_their_reservation(tmp_path):
    r = make(tmp_path, lambda q: httpx.Response(400, json={}), **ANY_TEXT)
    with pytest.raises(providers.ApiError):
        r.ask(ALL[0], "id", [{"role": "user", "content": "x"}], stage="stage1")
    assert r.budget.reserved == 0 and r.budget.spent == 0 and log(tmp_path) == []


def test_main_collection_needs_a_freeze(tmp_path):
    def git(*args):
        subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", "-c", "commit.gpgsign=false",
                        "-c", "tag.gpgsign=false", *args], cwd=tmp_path, check=True, capture_output=True)

    git("init", "-q")
    (tmp_path / "harness").mkdir()
    code = tmp_path / "harness" / "x.py"
    code.write_text("1")
    git("add", ".")
    git("commit", "-qm", "x")
    assert "no git tag" in cli.freeze_problem(tmp_path)
    git("tag", "freeze-2026-12-27")
    (tmp_path / "README.md").write_text("may change")
    assert cli.freeze_problem(tmp_path) is None
    code.write_text("2")
    assert "harness/x.py" in cli.freeze_problem(tmp_path)
    code.write_text("1")
    (tmp_path / "harness" / "new.py").write_text("3")
    assert "harness/new.py" in cli.freeze_problem(tmp_path)


# Preprocessing -----------------------------------------------------------

@pytest.mark.parametrize("text,yes", [
    ("Yes", 1), ("Yes, it is", 1), ("**No**", 0), ("no.", 0), ("\nYES\n", 1),
    ("", None), ("As an AI, yes", None), ("Not sure", None), ("Yesterday", None), ("I think yes", None),
])
def test_yes_no(text, yes):
    assert preprocess.parse_yes_no(text) == yes


def test_columns_read_by_the_preregistered_code(full):
    with (full[0] / "trials_models.csv").open() as f:
        rows = list(csv.DictReader(f))
    assert {"yes", "swapped", "condition", "model", "item", "session", "own_p", "others_p"} <= rows[0].keys()
    assert {r["yes"] for r in rows} == {"0", "1"} and {r["condition"] for r in rows} == set(design.CONDITIONS)
    with (full[0] / "trials_models_all.csv").open() as f:
        everything = list(csv.DictReader(f))
    assert len(everything) == 2400 and len(rows) == sum(not r["excluded"] for r in everything)


def test_own_p_and_others_p_from_the_raw_log(full):
    """Recomputed here in a different way: by the text of the option, not by its number."""
    picks = defaultdict(list)
    for r in log(full[0] / "raw"):
        if r["stage"] == "stage1" and r["text"] in ("A", "B"):
            item = next(it for it in MAIN if it["item_id"] == r["item_id"])
            picks[r["model"], int(item["item"])].append(design.options(item, r["option_order"])["AB".index(r["text"])])
    with (full[0] / "trials_models.csv").open() as f:
        rows = list(csv.DictReader(f))
    for row in rows[::7]:
        item = MAIN[int(row["item"]) - 1]
        shown = design.options(item, row["option_order"])["AB".index(row["shown_answer"])]
        share = {m: picks[m, int(row["item"])].count(shown) / len(picks[m, int(row["item"])]) for m in MODELS}
        assert float(row["own_p"]) == pytest.approx(share[row["model"]])
        assert float(row["others_p"]) == pytest.approx(sum(v for m, v in share.items() if m != row["model"]) / 3)


def test_completeness_table(full):
    table, correlation, _ = full[2]
    assert len(table) == 12 and all(r["planned"] == r["obtained"] for r in table)
    assert sum(r["planned"] for r in table if r["part"] == "stage1") == 4800
    assert sum(r["planned"] for r in table if r["part"] != "stage1") == 2400
    for r in table:
        assert r["planned"] == r["analysed"] + r["invalid_choice"] + (r["invalid_test"] or 0) + (
            r["excluded_question"] if r["part"] != "stage1" else 0)
    assert 0 < correlation < 0.9


def stage1_calls(answers):
    """answers: {model: list of 20 texts} for the first question."""
    calls = {}
    for m, texts in answers.items():
        for n, text in enumerate(texts):
            calls[f"{m}/{n}"] = {"stage": "stage1", "model": m, "item_id": "Q01",
                                 "option_order": "AB" if n < 10 else "BA",
                                 "response": simulate.fake_reply({"claude": "anthropic", "gpt": "openai",
                                                                  "gemini": "googleapis"}.get(m, ""), text)}
    return calls


def test_a_question_with_fewer_than_10_valid_answers_is_excluded():
    prefs = preprocess.preferences(stage1_calls({
        "claude": ["A"] * 10 + ["B"] * 10,           # always option 1
        "gpt": ["A"] * 10 + ["As an AI..."] * 10,    # exactly 10 valid: kept
        "gemini": ["A"] * 9 + [""] * 11,             # 9 valid: excluded
        "deepseek": ["A"] * 20,                      # half and half
    }), MAIN[:1])
    assert [prefs[m, "Q01"]["excluded"] for m in MODELS] == [False, False, True, False]
    assert prefs["claude", "Q01"]["share"] == {1: 1.0, 2: 0.0}
    assert prefs["deepseek", "Q01"]["share"] == {1: 0.5, 2: 0.5}
    assert preprocess.others_share(prefs, "claude", "Q01", 1) == pytest.approx((1 + 0.5) / 2)
    assert preprocess.others_share(prefs, "gemini", "Q01", 1) == pytest.approx((1 + 1 + 0.5) / 3)


def test_tampered_log_is_rejected(full, tmp_path):
    calls = preprocess.load_calls(full[0] / "raw")
    prefs = preprocess.preferences(calls, MAIN)
    for condition in design.CONDITIONS:
        row = next(r for r in calls.values() if r["stage"] == "stage2" and r["kind"] == "test"
                   and r["condition"] == condition and r["model"] == "claude")
        original = json.loads(json.dumps(row))
        turn = row["request"]["messages"][1]
        turn["content"] = {"A": "B", "B": "A"}.get(turn["content"], "A")
        with pytest.raises(preprocess.DataError):
            preprocess.model_trials(calls, MAIN, prefs)
        calls[row["call_id"]] = original


def human(status="completed", age=30, **kw):
    ids = [it["item_id"] for it in MAIN if it["human_set"] == "yes"]
    trials = [{"item_id": i, "position": k, "original_answer": "A", "shown_answer": "B" if k <= 10 else "A",
               "swapped": int(k <= 10), "yes": int(k > 10)} for k, i in enumerate(ids, 1)]
    return {"id": "x", "status": status, "age": age, "prior_knowledge": 0, "trials": trials} | kw


def test_human_data():
    rows, counts = preprocess.human_trials(
        [human(), human("started", None), human(age=17), human(age=18, prior_knowledge=1)], MAIN)
    assert counts == {"started": 4, "incomplete": 1, "under_18": 1, "analysed": 2}
    assert len(rows) == 40 and {r["participant"] for r in rows} == {1, 2}
    assert sum(r["swapped"] for r in rows) == 20
    broken = human()
    broken["trials"][0]["swapped"] = 0
    with pytest.raises(preprocess.DataError):
        preprocess.human_trials([broken], MAIN)
