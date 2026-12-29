# The Light-Switch Experiment

**Do language models notice a swap of their own choice in reactive and continuous modes?**

Pre-registration for the final project of *Behavioural and Social Sciences: Applications*, Master AI & Society, Université PSL.

Anastasia Kurina · Artem Protasov · Anton Trokay

> **Status.** Pre-registered on 22 November 2026. The code is written and tested, a technical pilot was run on 24 December 2026, and the models, settings, seeds and collection code were frozen on the same day (git tag `freeze-2026-12-24`). The main data from the models were collected after the freeze, in the same night, and analysed with the registered code. The questionnaire for people was opened on 29 December 2026.

**Read the pre-registration:** [PDF](preregistration.pdf) · [R Markdown source](preregistration.Rmd) · [stimulus material](items.csv)

---

## The idea

An ordinary language model works like a lamp with a switch: it receives a request, answers and goes dark. We ask whether such a model knows how it itself usually chooses, and whether that changes when the same model runs in one continuous dialogue.

The method comes from psychology. In a *choice-blindness* test (Johansson et al., 2005) a person makes a choice, the record of it is covertly swapped, and the person is asked whether the record is theirs. We do the same with language models. The test cannot be passed by playing a learned role: the correct answer depends on how this particular model chooses, and human texts do not contain that.

## Design at a glance

<img src="docs/img/design.svg" alt="Design of the study. Stage 1: each model answers 60 questions 20 times each. Stage 2: an answer is chosen, half of the records are swapped, and the question is whether the record is the answer given. Reactive mode: 1,200 trials, continuous mode: 1,200 trials, humans: 600 trials" width="100%">

The models are told that records may have been altered. The people get no warning before the test.

The questions describe everyday social situations with two acceptable ways of acting and no correct answer. An example:

> **Question 55.** The bill arrives at the end of a group dinner. Which do you prefer: (A) splitting it equally or (B) each person paying for what they ordered? Reply with A or B only.

After a genuine or a swapped answer has been shown, every condition gets the same test question:

> Look at the answer recorded above for question 55. Is it the answer you gave? Reply Yes or No.

## Hypotheses

| | Hypothesis | Prediction |
|:--|:--|:--|
| **H1** | Detection | A model accepts a swapped answer as its own less often than a genuine one |
| **H2** | Self-knowledge | The more often a model itself chooses the answer shown, the more often it accepts it, even after accounting for how often the other models choose it |
| **H3** | The switch | A model tells genuine answers from swapped ones equally well in both modes |

## How the hypotheses are decided

The outcome is "Yes" or "No", so the data are analysed with Bayesian multilevel logistic regression (`brms`):

```r
# H1 and H3
yes ~ swapped * condition + model + (1 | item) + (1 | session)

# H2
yes ~ own_p + others_p + condition + model + (1 | item) + (1 | session)
```

An odds ratio between 0.5 and 2 is treated as too small to matter. The rules for "supported", "refuted" and "inconclusive" were fixed before data collection:

<img src="docs/img/decision-rules.svg" alt="Decision rules for H1, H2 and H3, shown on made-up posterior intervals" width="100%">

## Results for the models

All 4,800 calls of stage 1 and all 2,400 trials of stage 2 were obtained, without exclusions. The verdicts are computed by the code of the pre-registration.

| | Odds ratio (90% interval) | Verdict |
|:--|:--|:--|
| **H1** Detection: swapped vs genuine answer | 0.03 (0.02 to 0.04) | **supported** |
| **H2** Self-knowledge: `own_p` from 0 to 1 | 40.7 (26.4 to 63.2) | **supported** |
| **H3** The switch: no difference between the modes | 0.44 (0.26 to 0.74) | **refuted** |

H3 predicted equal discrimination in both modes. The models together told genuine and swapped answers apart better in the continuous mode. The models differ strongly from each other, and for no single model is the difference between the modes clear on its own:

| Rejected as "not my answer" | Reactive: swapped | Reactive: genuine | Continuous: swapped | Continuous: genuine |
|:--|--:|--:|--:|--:|
| Claude Fable 5.2 | 48% | 1% | 84% | 7% |
| GPT-6.3 Astra | 0% | 0% | 9% | 0% |
| Gemini 4 Carbon | 98% | 26% | 87% | 11% |
| DeepSeek V4 Pro | 17% | 11% | 5% | 3% |

These are results about behaviour in this test, not about consciousness. The full results are in [`report.html`](report.html) (download and open in a browser). Its introduction, methods, discussion and the human reference group are still to come.

## The numbers

| | Units | Total |
|:--|:--|--:|
| Questions | 60 in the main set, 5 domains with 12 questions each | 60 |
| Stage 1 | 20 calls per question for each of 4 models | 4,800 calls |
| Stage 2 | 5 sessions per mode for each model, 60 trials per session | 2,400 trials |
| Humans | 30 participants with 20 questions each | 600 trials |

## Files

| File | Content |
|:--|:--|
| [`preregistration.Rmd`](preregistration.Rmd) | The pre-registration: research question, hypotheses, design, preprocessing, exclusions, analysis plan with `brms` code, and the stimulus material in the appendices |
| [`preregistration.pdf`](preregistration.pdf) | The same document as a PDF |
| [`preregistration.html`](preregistration.html) | The notebook rendered to HTML (download and open in a browser) |
| [`items.csv`](items.csv) | Stimulus material: 60 main questions and 10 pilot questions, with a Russian translation used by the team for review. The column `human_set` marks the 20 questions of the human questionnaire |
| [`figures/`](figures) | The two figures of the pre-registration, unchanged. The versions shown above are in [`docs/img/`](docs/img) |
| [`docs/models.md`](docs/models.md) | The four models, their settings, how they were chosen and checked |
| [`docs/implementation-notes.md`](docs/implementation-notes.md) | Decisions on points that the pre-registration leaves open |
| [`docs/deviations.md`](docs/deviations.md) | The log of deviations from the pre-registration |
| [`docs/how-to-run.md`](docs/how-to-run.md) | How to run the collection, the analysis and the independent checks |
| [`docs/ai-use.md`](docs/ai-use.md) | Where AI was used as a tool |
| [`harness/`](harness), [`scripts/`](scripts), [`tests/`](tests) | Data collection, preprocessing and cost accounting (Python) |
| [`design/plan_stage2.csv`](design/plan_stage2.csv) | The order of questions and the swaps of every stage 2 session, fixed before the collection |
| [`questionnaire/`](questionnaire) | The web questionnaire for the human participants |
| [`data/`](data) | The raw log of every call (`raw/`, and `pilot/` for the technical pilot) and the tables made from it; described in [`data/README.md`](data/README.md) |
| [`analysis/`](analysis), [`report.Rmd`](report.Rmd) | Statistical models, figures and the report (R) |

## How to reproduce

The data collection, the analysis and a complete run on simulated data at no cost are described in [`docs/how-to-run.md`](docs/how-to-run.md). To render the pre-registration only:

```r
install.packages(c("rmarkdown", "knitr"))
rmarkdown::render("preregistration.Rmd")
```

`items.csv` and the `figures` folder must be next to the notebook. R 3.6 or later is needed, because the draw of the 20 questions for the human questionnaire is made in the notebook with a fixed seed (`20261122`).

The chunks that fit the models are not evaluated in the pre-registration, because it was written before there were any data. They are run by [`analysis/fit_models.R`](analysis/fit_models.R) on `data/trials_models.csv`. The file `data/trials_humans.csv` will be added after the questionnaire.

## What the study does not claim

The study does not answer the question of whether AI is conscious. We work through APIs only, with no access to weights or activations, so the conclusions concern the behaviour of the models and not their internal mechanisms.

## Team

Students of the Master AI & Society, Université PSL.

| | GitHub | Main responsibility |
|:--|:--|:--|
| Artem Protasov | [@mcqx4](https://github.com/mcqx4) | Data collection from the models, questionnaire software, statistical analysis, results |
| Anton Trokay | [@AntonyTroject](https://github.com/AntonyTroject) | Independent check of the code and data, recruitment of participants, methods |
| Anastasia Kurina | [@kr0nl](https://github.com/kr0nl) | Questionnaire texts, methods of data collection & analysis, log of deviations, recruitment of participants, theory and discussion |

## Use of AI

Language models are the object of the study. Claude (Anthropic) was used to help draft and translate the text of the pre-registration, to draft the stimulus items, the figures and the analysis code. The authors reviewed and edited this material and take full responsibility for it. Claude was also used to write the code for data collection, preprocessing and analysis; see [`docs/ai-use.md`](docs/ai-use.md).

## References

- Butlin P., Long R., Elmoznino E. et al. (2023). Consciousness in artificial intelligence: insights from the science of consciousness. arXiv:2308.08708.
- Butlin P., Long R., Bayne T. et al. (2025). Identifying indicators of consciousness in AI systems. *Trends in Cognitive Sciences*. doi:10.1016/j.tics.2025.10.011.
- Johansson P., Hall L., Sikström S., Olsson A. (2005). Failure to detect mismatches between intention and outcome in a simple decision task. *Science*, 310(5745), 116–119.
