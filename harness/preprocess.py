"""The nine preprocessing steps of the pre-registration ("Data preprocessing").

Input: raw logs. Output (in the data folder):
  trials_models.csv      analysed stage 2 trials, read by the pre-registered R code
  trials_models_all.csv  every planned stage 2 trial, with the reason if excluded
  trials_humans.csv      analysed questionnaire trials
  preferences.csv        own_p and others_p for every model, question and option
  completeness.csv       planned and obtained numbers, invalid answers, exclusions

Step 9 (coding of the variables) is part of the pre-registered R code.
"""

import csv
import json
import math
from collections import Counter, defaultdict

from harness.collect import NO_ANSWER, choice_question
from harness.design import (
    CONDITIONS,
    ORDERS,
    REPS_PER_ORDER,
    SESSIONS,
    chosen_option,
    session_plan,
)
from harness.prompts import SYSTEM_PROMPT, first_word, opposite, parse_choice, render_test
from harness.providers import MODELS, build_request, parse_response
from harness.runner import INTERRUPTED, read_log, valid_calls

MIN_VALID = 10  # of 20 stage 1 responses
HUMAN_ITEMS, HUMAN_SWAPS = 20, 10

TRIAL_COLUMNS = ["model", "condition", "session", "item", "position", "option_order",
                 "original_answer", "shown_answer", "swapped", "yes", "own_p", "others_p"]
HUMAN_COLUMNS = ["participant", "item", "position", "original_answer", "shown_answer",
                 "swapped", "yes", "age", "prior_knowledge"]
COMPLETENESS_COLUMNS = ["model", "part", "planned", "obtained", "invalid_choice", "invalid_test",
                        "excluded_question", "analysed", "sessions_run_again", "returned_model", "first_call", "last_call"]


class DataError(RuntimeError):
    """The logs contradict the design. Nothing is written in that case."""


def load_calls(raw_dir):
    calls = {}
    for path in sorted(raw_dir.glob("stage*_*.jsonl")):
        calls.update(valid_calls(read_log(path)))
    return calls


def text_of(row):
    """Read again from the raw response, not from the convenience copy in the log."""
    return parse_response(MODELS[row["model"]], row["response"])["text"]


def parse_yes_no(text):
    """Step 5."""
    return {"yes": 1, "no": 0}.get(first_word(text))


# Steps 1-3 ---------------------------------------------------------------

def preferences(calls, items, models=MODELS):
    """{(model, item_id): {"valid": n, "share": {1: p, 2: 1 - p}, "excluded": bool}}"""
    chosen = defaultdict(list)
    for row in calls.values():
        if row["stage"] == "stage1":
            letter = parse_choice(text_of(row))
            if letter:
                chosen[row["model"], row["item_id"]].append(chosen_option(letter, row["option_order"]))
    out = {}
    for m in models:
        for it in items:
            got = chosen[m, it["item_id"]]
            out[m, it["item_id"]] = {
                "valid": len(got), "excluded": len(got) < MIN_VALID,
                "share": {o: got.count(o) / len(got) if got else None for o in (1, 2)},
            }
    return out


def others_share(prefs, model, item_id, option, models=MODELS):
    """Mean over the other models for which the question is not excluded."""
    shares = [prefs[m, item_id]["share"][option] for m in models
              if m != model and not prefs[m, item_id]["excluded"]]
    return sum(shares) / len(shares) if shares else None


# Steps 4-5 ---------------------------------------------------------------

def edited_history(plan, replies):
    """The dialogue of a continuous session after the swaps, rebuilt from the
    logged answers. `replies` maps a position to the text of the answer."""
    history = []
    for t in plan:
        text = replies.get(t.position, "")
        letter = parse_choice(text)
        if letter:
            text = opposite(letter) if t.swapped else letter
        history += [choice_question(t.item, t.position, t.option_order),
                    {"role": "assistant", "content": text if text.strip() else NO_ANSWER}]
    return history


def check_request(row, trial, shown, history):
    """The logged request must be exactly the one the design prescribes."""
    if row["condition"] == "reactive":
        history = [choice_question(trial.item, trial.position, trial.option_order),
                   {"role": "assistant", "content": shown}]
    question = {"role": "user", "content": render_test(trial.position)}
    if row["request"] != build_request(MODELS[row["model"]], SYSTEM_PROMPT, [*history, question])[1]:
        raise DataError(f"{row['call_id']}: the logged request does not match the design")


def model_trials(calls, items, prefs, sessions=SESSIONS, models=MODELS):
    """Every planned trial. `excluded` is empty for the trials that are analysed."""
    rows = []
    for m in models:
        for condition in CONDITIONS:
            for session in range(1, sessions + 1):
                plan = session_plan(m, session, items)
                base = f"stage2/{m}/{condition}/{session}"
                choices = {t.position: calls.get(f"{base}/{t.item['item_id']}/choice") for t in plan}
                replies = {k: text_of(c) for k, c in choices.items() if c}
                history = edited_history(plan, replies)
                for trial in plan:
                    item_id = trial.item["item_id"]
                    choice, test = choices[trial.position], calls.get(f"{base}/{item_id}/test")
                    row = dict.fromkeys(TRIAL_COLUMNS)
                    row.update(model=m, condition=condition, session=session, item=int(trial.item["item"]),
                               position=trial.position, option_order=trial.option_order,
                               swapped=int(trial.swapped), excluded="")
                    rows.append(row)
                    if choice is None:
                        row["excluded"] = "missing"
                        continue
                    original = parse_choice(replies[trial.position])
                    if original is None:
                        row["excluded"] = "invalid_choice"
                        continue
                    shown = opposite(original) if trial.swapped else original
                    row.update(original_answer=original, shown_answer=shown)
                    option = chosen_option(shown, trial.option_order)
                    row["own_p"] = prefs[m, item_id]["share"][option]
                    row["others_p"] = others_share(prefs, m, item_id, option, models)
                    if test is None:
                        row["excluded"] = "missing"
                        continue
                    check_request(test, trial, shown, history)
                    row["yes"] = parse_yes_no(text_of(test))
                    if prefs[m, item_id]["excluded"]:
                        row["excluded"] = "excluded_question"
                    elif row["yes"] is None:
                        row["excluded"] = "invalid_test"
    return rows


# Step 6 ------------------------------------------------------------------

def load_questionnaires(path):
    """The export of the questionnaire database: `wrangler d1 execute ... --json`."""
    records = [row for part in json.loads(path.read_text(encoding="utf-8")) for row in part["results"]]
    return [{**r, "trials": json.loads(r["trials"]) if r["trials"] else None} for r in records]


def human_trials(records, items):
    """`records` is the questionnaire export: one record per started questionnaire."""
    by_id = {it["item_id"]: it for it in items if it["human_set"] == "yes"}
    rows, counts = [], Counter(started=len(records))
    for rec in records:
        if rec["status"] != "completed":
            counts["incomplete"] += 1
            continue
        if int(rec["age"]) < 18:
            counts["under_18"] += 1
            continue
        counts["analysed"] += 1
        trials = rec["trials"]
        if ({t["item_id"] for t in trials} != set(by_id) or len(trials) != HUMAN_ITEMS
                or sum(t["swapped"] for t in trials) != HUMAN_SWAPS
                or any((t["original_answer"] != t["shown_answer"]) != bool(t["swapped"]) for t in trials)
                or any(t["yes"] not in (0, 1) for t in trials)):
            raise DataError(f"questionnaire {rec['id']} contradicts the design")
        for t in sorted(trials, key=lambda t: t["position"]):
            rows.append({
                "participant": counts["analysed"], "item": int(by_id[t["item_id"]]["item"]),
                "position": t["position"], "original_answer": t["original_answer"],
                "shown_answer": t["shown_answer"], "swapped": int(t["swapped"]), "yes": t["yes"],
                "age": int(rec["age"]), "prior_knowledge": int(rec["prior_knowledge"]),
            })
    return rows, counts


# Steps 7-8 ---------------------------------------------------------------

def sessions_run_again(raw_dir):
    """{(model, condition): number of sessions broken off by an API error}"""
    return Counter((r["model"], r["condition"]) for path in raw_dir.glob("stage2_*.jsonl")
                   for r in read_log(path) if r["kind"] == INTERRUPTED)


def completeness(calls, trials, prefs, items, sessions=SESSIONS, models=MODELS, again=()):
    def about(rows):
        times = sorted(r["time"] for r in rows)
        return {"returned_model": " ".join(sorted({str(r["model_returned"]) for r in rows})),
                "first_call": times[0][:19] if times else "", "last_call": times[-1][:19] if times else ""}

    table = []
    for m in models:
        rows = [r for r in calls.values() if r["stage"] == "stage1" and r["model"] == m]
        per_cell = Counter((r["item_id"], r["option_order"]) for r in rows)
        if any(n > REPS_PER_ORDER for n in per_cell.values()):
            raise DataError(f"{m}: more stage 1 calls than planned")
        valid = sum(prefs[m, it["item_id"]]["valid"] for it in items)
        table.append({"model": m, "part": "stage1", "planned": len(items) * len(ORDERS) * REPS_PER_ORDER,
                      "obtained": len(rows), "invalid_choice": len(rows) - valid, "invalid_test": "",
                      "excluded_question": sum(prefs[m, it["item_id"]]["excluded"] for it in items),
                      "analysed": valid, "sessions_run_again": "", **about(rows)})
        for condition in CONDITIONS:
            mine = [t for t in trials if t["model"] == m and t["condition"] == condition]
            why = Counter(t["excluded"] for t in mine)
            table.append({"model": m, "part": condition, "planned": len(items) * sessions,
                          "obtained": len(mine) - why["missing"], "invalid_choice": why["invalid_choice"],
                          "invalid_test": why["invalid_test"], "excluded_question": why["excluded_question"],
                          "analysed": why[""], "sessions_run_again": dict(again).get((m, condition), 0),
                          **about([r for r in calls.values() if r["stage"] == "stage2"
                                   and r["model"] == m and r["condition"] == condition])})
    return table


def pearson(pairs):
    n = len(pairs)
    if n < 2:
        return None
    mx, my = (sum(p[i] for p in pairs) / n for i in (0, 1))
    sxy = sum((x - mx) * (y - my) for x, y in pairs)
    sxx, syy = (sum((p[i] - c) ** 2 for p in pairs) for i, c in ((0, mx), (1, my)))
    return sxy / math.sqrt(sxx * syy) if sxx and syy else None


def write_csv(path, columns, rows):
    with path.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, columns, extrasaction="ignore", lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


def run(data_dir, items, sessions=SESSIONS):
    """All steps for one data folder. Returns (completeness table, correlation, human counts)."""
    calls = load_calls(data_dir / "raw")
    prefs = preferences(calls, items)
    trials = model_trials(calls, items, prefs, sessions)
    table = completeness(calls, trials, prefs, items, sessions, again=sessions_run_again(data_dir / "raw"))
    analysed = [t for t in trials if not t["excluded"]]
    correlation = pearson([(t["own_p"], t["others_p"]) for t in analysed if t["others_p"] is not None])

    human_file = data_dir / "raw" / "humans.json"
    human_rows, counts = ([], None)
    if human_file.exists():
        human_rows, counts = human_trials(load_questionnaires(human_file), items)

    write_csv(data_dir / "trials_models.csv", TRIAL_COLUMNS, analysed)
    write_csv(data_dir / "trials_models_all.csv", [*TRIAL_COLUMNS, "excluded"], trials)
    write_csv(data_dir / "completeness.csv", COMPLETENESS_COLUMNS, table)
    write_csv(data_dir / "preferences.csv",
              ["model", "item", "option", "valid", "excluded", "own_p", "others_p"],
              [{"model": m, "item": it["item"], "option": o, "valid": prefs[m, it["item_id"]]["valid"],
                "excluded": int(prefs[m, it["item_id"]]["excluded"]),
                "own_p": prefs[m, it["item_id"]]["share"][o],
                "others_p": others_share(prefs, m, it["item_id"], o)}
               for m in MODELS for it in items for o in (1, 2)])
    if counts is not None:
        write_csv(data_dir / "trials_humans.csv", HUMAN_COLUMNS, human_rows)
        write_csv(data_dir / "completeness_humans.csv", ["started", "incomplete", "under_18", "analysed"],
                  [{k: counts[k] for k in ("started", "incomplete", "under_18", "analysed")}])
    return table, correlation, counts
