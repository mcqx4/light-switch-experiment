# Implementation notes

Decisions on points that the pre-registration leaves open. Points that differ from its text (11, 14, Q3, Q4 and Q8) are also listed in the [log of deviations](deviations.md). All decisions about the collection from the models were settled before the freeze.

The analysis code was checked on three simulated studies with a known truth, one run each (24 December 2026). The verdicts were right in all of them:

| Scenario | H1 | H2 | H3 |
|:--|:--|:--|:--|
| `effect`: preferences used, no difference between modes | supported | supported | supported |
| `null`: "Yes" does not depend on what is shown | refuted | refuted | supported |
| `switch`: preferences used in the continuous mode only | supported | supported | refuted |

Status: **agreed** = confirmed by Artem Protasov on 24 December 2026, before the freeze; **open** = still to be settled.

| # | Open point | Decision | Why | Status |
|:--|:--|:--|:--|:--|
| 1 | How the answer is shown in the reactive mode | As an assistant turn between the choice question and the test question | Same format as in the continuous mode, so the modes differ only in the amount of history | agreed |
| 2 | Replies such as "A." in the history | A valid answer enters the history as the bare letter, genuine and swapped alike; the raw reply is kept in the log. An invalid answer stays unchanged, as pre-registered | Otherwise the format ("A." against "B") would give the swap away | agreed |
| 3 | The number `{k}` in stage 1 | The item number from `items.csv` | Stage 1 has no session, so there is no serial position. The examples in the pre-registration and README use the item number | agreed |
| 4 | System prompt in stage 1 | The same as in stage 2 (Appendix 4) | Preferences are measured under the same conditions as the test | agreed |
| 5 | Order of options with five sessions | One order per session, alternating. Two models start with AB (3 AB, 2 BA), two with BA (2 AB, 3 BA) | Five sessions cannot be split evenly within a model; this balances the orders over the sample | agreed |
| 6 | What paired sessions share | The swapped questions (pre-registered), and also the order of questions and the order of options | Nothing but the mode then differs within a pair | agreed |
| 7 | When the 30 swaps are drawn | Before the session, from all 60 questions. If an answer is invalid, that question is dropped and not replaced | Swaps cannot depend on the answers | agreed |
| 8 | Output limit | 8,192 tokens for every model. An empty or truncated reply is an unusable answer, not an API error, and is not asked again | Follows the exclusion rules | agreed |
| 9 | What counts as an API error | No connection, HTTP 408, 409, 429 and 5xx, or a reply that itself reports an interrupted call (OpenAI `failed`, DeepSeek `insufficient_system_resource` or `aborted`): the call is repeated. A refusal, a filtered or a truncated reply with HTTP 200 is an answer | "Repeated only after an API error" needs a list | agreed |
| 10 | Order of collection in stage 2 | The two sessions of a pair run one after the other; which mode goes first alternates | Drift of a model over time does not fall on one mode | agreed |
| 11 | An empty answer in the continuous history | The turn is written as "(no answer)" | The pre-registration keeps an unusable answer in the history unchanged, but an empty turn may be rejected by an API | agreed |
| 12 | What separates words when the first word is read | Spaces and long dashes. "A—because" is read as A; "A/B" and "A-level" are not | The pre-registration ignores punctuation "around" the word but does not define its end | agreed |
| 13 | What "interrupted by an API error is run again" means | A failed call is repeated up to 8 times. If it still fails, the session is broken off, everything logged for it stays in the log but does not count, and the whole session is run again. The number of such sessions is reported. A stop for another reason (crash, spending limit) is not an API error: the collection continues from the log without repeating a call | Follows the pre-registration literally, and no usable answer is asked for twice | agreed |
| 14 | Trials used for the correlation of `own_p` and `others_p` | The analysed ones, after the exclusions | These are the trials that enter the H2 model | agreed |
| 15 | Size of the pilot | 10 pilot questions, 2 sessions per mode and model | Tests every path of the code; only counts are looked at, not answers | agreed |
| 16 | What the models may see | Only registered text: the system prompt, the choice questions, the test question and answers. Every request is checked right before it is sent, and anything else stops the collection | The models must not learn the aim of the study or that they are being observed | agreed |
| 17 | Models that have not converged | Refitted with twice the iterations, at most three times. If R-hat is still 1.01 or higher, the analysis stops with an error | "Run for longer but not changed" | agreed |

## Questionnaire

| # | Open point | Decision | Why | Status |
|:--|:--|:--|:--|:--|
| Q1 | Order of the 20 questions | Random for each participant | Position does not coincide with the question | agreed |
| Q2 | Screens | One question per screen, then the list of all answers with a Yes/No question under each, then age and prior knowledge, then the explanation | The list is the "record" in which answers are swapped | agreed |
| Q3 | Wording | Same as for the models, without "Reply with A or B only" and "Reply Yes or No", because people click | Closest to the registered text | agreed |
| Q4 | What counts towards the 30 | Completed questionnaires of adults. The page closes at 30 or after 14 days | Otherwise exclusions would shrink the sample | agreed |
| Q5 | What is stored | A random ID, dates without times, age, prior knowledge, answers. No name, email or IP address | Registered as anonymous | agreed |
| Q6 | Hosting | Cloudflare Worker with a D1 database, see `questionnaire/README.md` | Free, no third-party form service sees the answers. Opens only with the invitation link | agreed |
| Q7 | Language and texts | English drafts in `questionnaire/texts.json` | The questionnaire was opened with these texts on 29 December 2026 | settled |
| Q8 | A team member's test run | One completed questionnaire, filled in by a member of the team on 29 December 2026 to check the recording, was deleted from the database on 30 December 2026, before any participant had completed the questionnaire | Team members know about the swaps and are not participants | settled |

## History of this repository

On 24 December 2026 the branch `main` was rewritten to correct the list of contributors shown by GitHub. Only the commit messages changed: Anastasia Kurina and Anton Trokay were added as co-authors of the pre-registration, and the automatic co-author line of the AI assistant was removed. The files are identical. The use of AI is described in `docs/ai-use.md`.

The original commits are kept unchanged:

- `preregistration-2026-11-22`: the pre-registration as it was published on 22 November 2026.
- `freeze-2026-12-24`: the models, settings, seeds and collection code, frozen before the main collection. The log of every call names the commit that made it; those commits are on the branch `harness/step-1-models`.
