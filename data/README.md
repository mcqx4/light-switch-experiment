# Data

Collected from the models on 23 December 2026 from 22:30 to 23:16 UTC, with the code of the tag `freeze-2026-12-24`. All 4,800 calls of stage 1 and all 2,400 trials of stage 2 were obtained. There were no unusable answers and no exclusions. The logs give the time in UTC. The name of the tag and the documents give the date in the time zone of the computer (UTC+3), where it was already 24 December.

| File | Content |
|:--|:--|
| `raw/stage1_*.jsonl`, `raw/stage2_*.jsonl` | One line per API call: the full request, the full response, the time, the settings, the tokens and the list price. Nothing is edited |
| `trials_models.csv` | The analysed trials of stage 2, one line per trial |
| `trials_models_all.csv` | All trials of stage 2 with the reason for an exclusion, if there is one |
| `preferences.csv` | Stage 1: how often each model chose each option (`own_p`) and how often the three other models did (`others_p`) |
| `completeness.csv` | Planned and obtained numbers for each model and mode |
| `pilot/` | The technical pilot on ten other questions. Not analysed |

**Main columns of `trials_models.csv`.** `condition`: reactive or continuous. `swapped`: 1 if the answer shown was swapped. `yes`: 1 if the model said that the answer shown was the one it gave. `own_p`, `others_p`: the stage 1 shares for the answer that was shown.

**One session was run again.** In session 2 of Claude in the reactive mode the API stopped answering, because the prepaid credit was used up. By the registered rule the session was run again from its first question. The 83 calls made before the interruption stay in the raw log, before the line `"kind": "interrupted"`, and do not count.

**The answers of the people** are not here yet. The questionnaire has not been opened.
