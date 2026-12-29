# Log of deviations

This log lists every point where the study, as carried out, differs from the pre-registration of 22 November 2026 (git tag `preregistration-2026-11-22`, file [`preregistration.pdf`](../preregistration.pdf)). The pre-registration itself has not been changed since that date.

Decisions on points that the pre-registration leaves open are not deviations. They are listed in [`implementation-notes.md`](implementation-notes.md).

Every entry says what was planned, what was done, why, when it was decided, whether anyone had seen data at that moment, and what it changes for the results. Entries are never deleted: a correction is added as a new entry.

Maintained by Anastasia Kurina. Last update: 30 December 2026.

## Overview

| # | Section of the pre-registration | Short description | Decided on | Data seen? | Effect on results |
|:--|:--|:--|:--|:--|:--|
| D1 | 6.1 Data sources | Google (Gemini) instead of Mistral | 23 Dec 2026 | No | None on the tests; `others_p` is computed from a different set of models |
| D2 | 6.1 Data sources, criterion 2 | Three of the four models have no dated version | 23 Dec 2026 | No | None observed: the returned model ID was the same in every call |
| D3 | 10 Outliers and exclusions | An empty answer in the continuous history would be written as "(no answer)" | 24 Dec 2026 | No | None: no unusable answer occurred |
| D4 | 9 Preprocessing, step 8 | Correlation of `own_p` and `others_p` on the analysed trials, not on all trials | 24 Dec 2026 | No | None: no trial was excluded |
| D5 | 6.2, 8 Conditions | Wording of the questionnaire for people | before 29 Dec 2026 | No | Format differs from the models; the human data are descriptive only |
| D6 | 6.3, 12 Sample size | Stopping rule counts completed questionnaires of adults; the sample may end above 30 | before 29 Dec 2026 | No | Number of participants may be slightly above 30 |
| D7 | 10 Outliers and exclusions | A questionnaire sent later than the day after it was started is not stored | before 29 Dec 2026 | No | Additional exclusion of people; their number is reported |
| D8 | 10 Outliers and exclusions | A test questionnaire completed by a team member was deleted from the database | 30 Dec 2026 | No (only that it was the team member's own test) | None: removed before any participant had completed the questionnaire |

## Entries

### D1. Google instead of Mistral

- **Pre-registered (section 6.1):** four models from four developers, chosen by four criteria. Anthropic, OpenAI, DeepSeek and Mistral were named as a *provisional* sample; the final models were to be fixed before data collection.
- **Done:** Google (`gemini-4-carbon`) was chosen instead of Mistral.
- **Why:** criterion 3, top tier of the developer's line-up. In the team's judgement Google's models are ahead of Mistral's on public benchmarks.
- **When:** 23 December 2026, before any model was called; fixed in the freeze of 24 December 2026 (tag `freeze-2026-12-24`).
- **Effect:** none on the procedure or on the tests. `others_p` is the mean over a different set of three models than the provisional one. Details: [`models.md`](models.md).

### D2. Versions that cannot be fully fixed

- **Pre-registered (section 6.1, criterion 2):** the version of each model can be fixed.
- **Done:** only the Anthropic model has a pinned version. OpenAI (`gpt-6.3-astra`), Google (`gemini-4-carbon`) and DeepSeek (`deepseek-v4-pro`) offer no dated snapshot, so the name could in principle start to point to a newer version.
- **Why:** no top-tier model of these developers had a dated version at the time.
- **What was done about it:** for every call the date, the model ID returned by the API and any version identifier were logged, and all data were collected in one night (23–24 December 2026, UTC).
- **Effect:** none observed. The returned model ID was the same in every call of every model (`data/completeness.csv`).

### D3. Empty answers in the continuous history

- **Pre-registered (section 10):** in the continuous mode an unusable answer stays in the dialogue history unchanged.
- **Done:** an *empty* answer would be written into the history as "(no answer)". Other unusable answers stay unchanged.
- **Why:** some APIs reject a dialogue with an empty turn, which would have broken the session.
- **When:** before the freeze (implementation note 11).
- **Effect:** none. No unusable answer to a choice question occurred in any session (`invalid_choice` = 0 for all models and modes in `data/completeness.csv`).

### D4. Trials used for the correlation of `own_p` and `others_p`

- **Pre-registered (section 9, step 8):** the correlation is computed over all trials of stage 2.
- **Done:** it is computed over the analysed trials, after the exclusions.
- **Why:** these are the trials that enter the model for H2.
- **When:** before the freeze (implementation note 14).
- **Effect:** none. No trial of stage 2 was excluded, so both sets are identical (2,400 trials).

### D5. Wording of the questionnaire for people

- **Pre-registered (sections 6.2 and 8):** people answer the same questions and the same test question as the models.
- **Done:** the instructions that only make sense for a model were left out, because people click instead of typing: "Reply with A or B only" and "Reply Yes or No". The choice question is shown as "Which do you prefer?" with the two options as buttons, and the recorded answer is shown in a list of all 20 answers with the test question under each. Texts: [`../questionnaire/texts.json`](../questionnaire/texts.json).
- **When:** before the questionnaire was opened on 29 December 2026 (implementation note Q3).
- **Effect:** the format for people is not identical to the format for the models. The human data serve as a descriptive reference, not as a matched control group (section 13), so no test depends on it.

### D6. Stopping rule for the questionnaire

- **Pre-registered (sections 6.3 and 12):** recruitment stops when 30 questionnaires have been completed or 14 days after opening, whichever comes first; 30 participants, 600 trials.
- **Done:** only completed questionnaires of adults (18 or older) count towards the 30. Someone who started before the 30th questionnaire arrived may still finish, so the sample can end slightly above 30. The page is open until 11 January 2027 (UTC) at the latest.
- **Why:** questionnaires that are excluded (people under 18) should not reduce the sample; people who have started should not lose their answers.
- **When:** before opening (implementation note Q4).
- **Effect:** the number of participants may be slightly above 30. **All** completed questionnaires of adults are analysed, not only the first 30. *(Team: confirm this before the questionnaire closes and record the date here.)*

### D7. Late questionnaires are not stored

- **Pre-registered (section 10):** people are excluded only for an incomplete questionnaire or an age under 18.
- **Done:** a questionnaire is stored only if it is sent on the day it was started or on the next day (UTC). A later one is not stored, but the person still sees the explanation.
- **Why:** protection of the data; a questionnaire left open for days could be answered after hearing about the swaps from others.
- **When:** before opening (`inTime` in [`../questionnaire/worker.js`](../questionnaire/worker.js)).
- **Effect:** an additional exclusion rule for people. Such questionnaires remain in the database with the status "started" and are reported together with the incomplete ones.

### D8. A team member's test questionnaire was deleted

- **Pre-registered (section 10):** people are excluded only for an incomplete questionnaire or an age under 18; all other completed questionnaires are analysed.
- **Done:** one completed questionnaire, filled in by a member of the team on 29 December 2026 to check that answers are recorded, was deleted from the database on 30 December 2026.
- **Why:** team members know about the swaps and the aim of the study, so they are not participants. A test run on the real questionnaire was not foreseen in the pre-registration.
- **When:** 30 December 2026, before any participant had completed the questionnaire. Only the fact that the record was the team member's test was known, not the answers of any participant.
- **Effect:** none on the participant data. Recorded in [`implementation-notes.md`](implementation-notes.md) (Q8).

## Reported, but not deviations

- **A session run again.** One reactive session of the Anthropic model was broken off by an API error and run again in full, as section 10 prescribes (`sessions_run_again` in `data/completeness.csv`).
- **Reasoning differs between models.** All models ran at the lowest available reasoning level, as registered. At that level DeepSeek cannot reason, and the Anthropic model reasoned in about half of its stage 2 calls in the pilot. This is a limitation of the comparison between models (`models.md`).
- **Order of the questions for people.** Random for each participant. The pre-registration does not fix it (implementation note Q1).

## Template for a new entry

```
### D9. <short title>

- **Pre-registered (section …):**
- **Done:**
- **Why:**
- **When:** <date>; data seen at that moment: yes / no
- **Effect:**
```
