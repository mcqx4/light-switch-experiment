# How to run the study

Needed: Python 3.11 or later with [uv](https://docs.astral.sh/uv/), R 4 with `brms`, `ggplot2`, `rmarkdown`, and pandoc. API keys go into `.env` (see `.env.example`), which is never committed.

## Without any cost

```bash
uv run pytest
```

Simulated study, from the calls to the report (the APIs are replaced by an offline stand-in):

```bash
uv run python scripts/collect.py simulate --scenario effect
```

```bash
uv run python scripts/preprocess.py --data sim/effect/data
```

```bash
Rscript analysis/fit_models.R sim/effect
```

```bash
Rscript -e 'rmarkdown::render("report.Rmd", params = list(folder = "sim/effect"), output_file = "sim/effect/report.html")'
```

There are three scenarios with a known truth: `effect`, `null` and `switch` (see `harness/simulate.py`).

## Paid steps

Without `--live` each command only shows what it would do and what it would cost.

| Step | Command |
|:--|:--|
| Check of the four models, 17 calls each | `uv run python scripts/check_models.py --live` |
| Pilot | `uv run python scripts/collect.py pilot --live` |
| Stage 1 | `uv run python scripts/collect.py stage1 --live` |
| Stage 2 | `uv run python scripts/collect.py stage2 --live` |
| What has been spent | `uv run python scripts/costs.py` |

Stages 1 and 2 start only if the code is identical to the commit tagged `freeze-…`. A stopped command can be started again: calls already in the log are not repeated. Only a session that was interrupted by an API error is run again from its first question, as pre-registered.

## After the collection

```bash
uv run python scripts/preprocess.py
```

```bash
Rscript analysis/independent_check.R
```

```bash
Rscript analysis/fit_models.R
```

```bash
Rscript -e 'rmarkdown::render("report.Rmd")'
```

`independent_check.R` reads the raw logs a second time, in another language and without any code from `harness/`, and compares the result with `data/trials_models.csv`.

The answers of the people are added later: put the export of the questionnaire into `data/raw/humans.json` (see `questionnaire/README.md`) and run the first and the last command again. Until then the report covers the models only. The models need not be fitted again, because the answers of the people do not enter them.

The models and the decision rules are not copied: `analysis/prereg.R` takes the code directly from `preregistration.Rmd` and runs it.

## Independent check before the freeze

For a team member who did not write the code:

1. Run the tests and one simulated study as above.
2. Compare `harness/prompts.py` with Appendix 4 of the pre-registration.
3. In `sim/effect/data/raw/`, take one reactive and one continuous test call. Check by hand what the model was shown: the question, the order of options, the answer, and whether it was swapped.
4. In `design/plan_stage2.csv`, check that a session has 60 questions and 30 swaps, and that the two sessions of a pair have the same swapped questions.
5. Take one question in `sim/effect/data/preferences.csv` and count `own_p` yourself from the stage 1 log.
6. Read `docs/implementation-notes.md` and agree or object to every line.

## Independent check of the data after the collection

For a team member who did not write the code.

1. Run `uv run python scripts/preprocess.py`. It prints planned and obtained numbers for each model and mode. Expected: 1,200 stage 1 calls per model and 300 trials per model and mode. The same table is in `data/completeness.csv`.
2. Run `uv run python scripts/sample_for_check.py`. It writes 20 random raw replies per model to `data/check_sample.csv`.
3. Open that file, hide the column `script_reads`, and fill in `i_read` from `raw_reply`: A, B, Yes, No or unusable. The rule: only the first word counts, without punctuation and letter case.
4. Compare the two columns. Any difference is an error to report before the analysis.
5. Look at the numbers of unusable answers and exclusions in `data/completeness.csv` and at the reasons in the last column of `data/trials_models_all.csv`.

You can practise on simulated data by adding `--data sim/effect/data` to both commands.
