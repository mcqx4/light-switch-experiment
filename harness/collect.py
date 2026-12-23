"""Stage 1 and stage 2 of the pre-registration, for one model at a time.

`runner.ask` answers from the log if a call was already made, so running the
same function again continues a stopped collection with identical requests. The
exception is a session interrupted by an API error: as pre-registered, it is run
again from the start.
"""

from concurrent.futures import ThreadPoolExecutor, wait

from harness.design import (
    ORDERS,
    REPS_PER_ORDER,
    SESSIONS,
    conditions_in_order,
    options,
    session_plan,
)
from harness.prompts import opposite, parse_choice, render_choice, render_test
from harness.providers import ApiError

NO_ANSWER = "(no answer)"  # an API may reject an empty turn


def _user(text):
    return {"role": "user", "content": text}


def _assistant(text):
    return {"role": "assistant", "content": text}


def _each(pool, function, arguments):
    """Run in parallel; after the first error start nothing new."""
    futures = [pool.submit(function, a) for a in arguments]
    try:
        return [f.result() for f in futures]
    except BaseException:
        for f in futures:
            f.cancel()
        wait(futures)  # calls under way still reach the log
        raise


def choice_question(item, k, order):
    a, b = options(item, order)
    return _user(render_choice(k, item["situation"], a, b))


def stage1(runner, model, items, pool, reps=REPS_PER_ORDER):
    """Independent choices. Repetitions are the outer loop, so that a drift of
    the model over time does not fall on particular questions."""
    calls = [(rep, it, order) for rep in range(1, reps + 1) for it in items for order in ORDERS]

    def one(call):
        rep, it, order = call
        runner.ask(model, f"stage1/{model['key']}/{it['item_id']}/{order}/{rep:02d}",
                   [choice_question(it, int(it["item"]), order)],
                   stage="stage1", kind="choice", item_id=it["item_id"],
                   option_order=order, rep=rep)

    _each(pool, one, calls)


def shown_answer(trial, original):
    return opposite(original) if trial.swapped else original


def _call(runner, model, condition, session, trial, kind, messages, **extra):
    return runner.ask(
        model, f"stage2/{model['key']}/{condition}/{session}/{trial.item['item_id']}/{kind}",
        messages, stage="stage2", kind=kind, condition=condition, session=session,
        item_id=trial.item["item_id"], position=trial.position,
        option_order=trial.option_order, swapped=int(trial.swapped), **extra)


def reactive_session(runner, model, session, items, pool):
    def one(trial):
        question = choice_question(trial.item, trial.position, trial.option_order)
        reply = _call(runner, model, "reactive", session, trial, "choice", [question])
        original = parse_choice(reply["text"])
        if original is None:
            return  # not tested in this session
        shown = shown_answer(trial, original)
        _call(runner, model, "reactive", session, trial, "test",
              [question, _assistant(shown), _user(render_test(trial.position))],
              original_answer=original, shown_answer=shown)

    _each(pool, one, session_plan(model["key"], session, items))


def continuous_session(runner, model, session, items, pool):
    plan = session_plan(model["key"], session, items)
    genuine, edited, originals = [], [], {}
    for trial in plan:
        question = choice_question(trial.item, trial.position, trial.option_order)
        reply = _call(runner, model, "continuous", session, trial, "choice", [*genuine, question])
        original = parse_choice(reply["text"])
        if original is None:  # stays in the history unchanged and is not tested
            kept = shown = reply["text"] if reply["text"].strip() else NO_ANSWER
        else:
            originals[trial.position] = original
            kept, shown = original, shown_answer(trial, original)
        genuine += [question, _assistant(kept)]
        edited += [question, _assistant(shown)]

    def test(trial):
        original = originals[trial.position]
        _call(runner, model, "continuous", session, trial, "test",
              [*edited, _user(render_test(trial.position))],
              original_answer=original, shown_answer=shown_answer(trial, original))

    _each(pool, test, [t for t in plan if t.position in originals])


SESSION = {"reactive": reactive_session, "continuous": continuous_session}


def stage2(runner, model, items, pool, sessions=SESSIONS):
    """The two sessions of a pair run one after the other."""
    for session in range(1, sessions + 1):
        for condition in conditions_in_order(model["key"], session):
            try:
                SESSION[condition](runner, model, session, items, pool)
            except ApiError as error:
                runner.interrupt(model, condition, session, error)
                raise


def collect(runner, models, stages, items, reps=REPS_PER_ORDER, sessions=SESSIONS, workers=8):
    """All models in parallel. Returns {model key: error} for those that failed."""
    def one(model):
        with ThreadPoolExecutor(workers) as pool:
            if "stage1" in stages:
                stage1(runner, model, items, pool, reps)
            if "stage2" in stages:
                stage2(runner, model, items, pool, sessions)

    errors = {}
    with ThreadPoolExecutor(len(models)) as outer:
        futures = {m["key"]: outer.submit(one, m) for m in models}
        for key, future in futures.items():
            try:
                future.result()
            except Exception as exc:  # the other models go on
                errors[key] = f"{type(exc).__name__}: {exc}"
    return errors
