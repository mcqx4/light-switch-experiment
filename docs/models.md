# Models

Selected on 23 December 2026, before any data collection.
**Status: checked against the official documentation and, on 24 December 2026, live on the pilot questions.**
The list is final since the freeze (git tag `freeze-2026-12-24`). The machine-readable copy used by the code is [`harness/models.json`](../harness/models.json).

| Developer | Model ID | Reasoning setting | Is it the lowest available? | USD per 1M tokens, input / output |
|:--|:--|:--|:--|:--|
| Anthropic | `claude-fable-5-2` | `output_config.effort = "low"` | Yes. Thinking cannot be switched off (`disabled` returns an error) | 8 / 40 |
| OpenAI | `gpt-6.3-astra` | `reasoning.effort = "low"` | Yes. The model page lists `low` to `max` only | 8 / 40 |
| Google | `gemini-4-carbon` | `thinkingConfig.thinkingLevel = "low"` | Yes. `minimal` is not offered for this model | 4 / 20 |
| DeepSeek | `deepseek-v4-pro` | `thinking.type = "disabled"` | Yes. Thinking is fully off | 1.32 / 3.96 peak, half off-peak |

Temperature and other sampling parameters are never sent, so every model runs at its default. The output limit is 8,192 tokens per call for all models; it has to hold the reasoning and the one-word answer.

## Selection criteria from the pre-registration

| Criterion | Anthropic | OpenAI | Google | DeepSeek |
|:--|:--|:--|:--|:--|
| 1. Available through the developer's own API | Messages API | Responses API | `generateContent` | Chat Completions |
| 2. Version can be fixed | Yes. The ID is a pinned snapshot | Partly. No dated snapshot is listed | Partly. A "stable" ID, which "usually" does not change | Partly. The name now serves `DeepSeek-V4-Pro-0813` and may move to a newer version |
| 2. Generation parameters can be fixed | Yes | Yes | Yes | Yes |
| 3. Top tier of the developer's line-up | "For demanding reasoning and long-horizon agentic work" | "Our flagship model" | "Our most capable reasoning model" | The Pro model of the two offered |
| 4. Accepts an edited dialogue history (documentation) | Yes, if all thinking blocks are left out | Yes, manual history is documented | Yes, with `generateContent` | Yes, stateless history; earlier reasoning is ignored |
| 4. Accepts an edited dialogue history (live check) | Yes, 5 of 5 | Yes, 5 of 5 | Yes, 5 of 5 | Yes, 5 of 5 |

Because three of the four names could in principle start to point to another version, the date, the model ID returned by the API and any version identifier are logged for every call, and data collection is done on consecutive days.

## Notes on the edited history

- **Anthropic.** Thinking blocks are bound to the text before them, and sending one back after an earlier turn was changed gives an error. Leaving out all thinking blocks is allowed. This is what the design requires anyway: reasoning never enters the history.
- **Google.** The newer Interactions API says that thought blocks must always be sent back unchanged, which contradicts the design. The `generateContent` API is therefore used. Its documentation says that signatures outside function calls are not strictly validated, that omitting them gives no blocking error, and that performance may degrade. Google calls this API legacy but supported.
- **OpenAI.** `store` is `false` and no `previous_response_id` is used, so no hidden reasoning is carried between calls.

## Where the system prompt goes

It has to come first for every model. Anthropic, Google and DeepSeek have a system field or a system message for this. For OpenAI it is sent as a `developer` message at the start of the input, not in the top-level `instructions` field: from GPT-6.2 on, `instructions` are placed *after* the input, so the system prompt would have followed the test question.

## Google instead of Mistral

The pre-registration named Anthropic, OpenAI, DeepSeek and Mistral as a *provisional* sample and left the final choice open until data collection. Google's model was chosen in place of Mistral's on 23 December 2026, before any model had been called.

Reason: the study takes top-tier models, and in the team's judgement Google's models are ahead of Mistral's on public benchmarks.

## What the models can know about the study

A request contains the registered system prompt, the everyday question, an answer and the test question, and nothing else. `harness/blinding.py` compares every request with this list right before it is sent and stops the collection if it finds other text or an unexpected field. The HTTP headers and URLs do not name the study either. The models have no tools and no web access.

Two limits remain. The registered system prompt itself says that records of earlier answers may have been altered. And a model may guess by itself that such questions are a test; this cannot be excluded, only reported.

## How the APIs behave

- **Retries.** `Retry-After` and `x-should-retry` are followed. Used-up credit and spending limits are not retried, because waiting does not lift them.
- **Shared limits.** Rate limits apply to the whole organisation or project, not to a key. The collection makes at most 4 parallel calls per model.
- **OpenAI service tier.** `service_tier` is fixed to `default`. Otherwise the project settings decide, and the price with them.
- **Prompt caching.** OpenAI, Google and DeepSeek cache long repeated beginnings of a request automatically. This changes the price, not the text the model receives. Anthropic caches only on request, and we do not request it.
- **Temperature.** Never sent. Gemini 4 ignores it, and DeepSeek uses 1.0.
- **Refusals.** They arrive with HTTP 200 and count as unusable answers.

## Costs

Every logged call has its tokens (cached ones separately), its time and its price by the public price list. `uv run python scripts/costs.py` adds them up by platform and part of the study. The whole project stops at $120.

This is our own calculation. The final amount has to be compared with the billing pages, for three reasons: taxes and surcharges, calls that failed on our side but were completed on theirs, and Chinese public holidays, on which DeepSeek is cheaper than we assume. If other projects use the same keys, the billing pages show the sum of all of them.

## Reserves

A model may be replaced only before the freeze and only for technical reasons, never because of what it answers. There are always four models from four developers.

| Reserve | Used if |
|:--|:--|
| `qwen4-max`, thinking off | one of the four models fails the live check |
| `gemini-4-neon` | Carbon rejects the edited history and Neon accepts it |
| `claude-opus-5-6` | Fable exceeds the budget |

The reserves have not been checked against the documentation yet.

## Limitations to report

- DeepSeek cannot reason with its setting. The other three may reason at a minimal level, but how often they do differs: see the live check.
- While thinking is active, Anthropic adds its own short system prompt that supports it. Its text is not under our control.

## Live check

`uv run python scripts/check_models.py --live` sends 17 calls per model on pilot questions only. It reports technical facts (history accepted, answers non-empty and complete, tokens, returned ID, cost) and does not report what the models answered to the test questions.

Result of 24 December 2026 (22:11 UTC on 23 December): **all four models passed**. No call failed, and all 68 replies were complete and in the requested format.

| | Anthropic | OpenAI | Google | DeepSeek |
|:--|--:|--:|--:|--:|
| Calls answered | 17 of 17 | 17 of 17 | 17 of 17 | 17 of 17 |
| Output tokens per call, mean (max) | 58 (213) | 5 (5) | 2 (2) | 1 (1) |
| of them reasoning, mean (max) | 55 (208) | 0 (0) | 0 (0) | 0 (0) |
| Cost, USD | 0.107 | 0.058 | 0.030 | 0.002 |

At the lowest setting only the Anthropic model reported any reasoning tokens on these questions. The OpenAI and Google models may reason but did not. In the pilot of the same day (1,120 calls, no errors, no unusable answers) the Anthropic model reasoned in 40 of its 80 stage 2 calls, the OpenAI model in 5, the Google model in none, and nobody in stage 1. This has to be reported as a limitation when models are compared.

The request bodies for OpenAI and Anthropic also match the types of the official SDKs (openai 3.76.1, anthropic 2.25.0).

## Sources (read on 23 and 24 December 2026)

- Anthropic: [Claude Fable 5.2](https://platform.claude.com/docs/en/models/fable-5-2/overview), [thinking configuration](https://platform.claude.com/docs/en/build-with-claude/thinking/reference/configuration), [prefix checks](https://platform.claude.com/docs/en/build-with-claude/preserved-thinking/prefix-checks), [model IDs and versioning](https://platform.claude.com/docs/en/about-claude/models/model-ids-and-versions), [thinking pricing](https://platform.claude.com/docs/en/build-with-claude/thinking/pricing), [using the Messages API](https://platform.claude.com/docs/en/build-with-claude/working-with-messages) (assistant turns may be written by the user), [errors](https://platform.claude.com/docs/en/api/errors), [rate limits](https://platform.claude.com/docs/en/api/rate-limits), [refusals](https://platform.claude.com/docs/en/build-with-claude/refusals-and-fallback), [pricing](https://platform.claude.com/docs/en/about-claude/pricing)
- OpenAI: [GPT-6.3 Astra](https://developers.openai.com/api/docs/models/gpt-6.3-astra), [reasoning](https://developers.openai.com/api/docs/guides/reasoning), [conversation state](https://developers.openai.com/api/docs/guides/conversation-state), [prompt caching](https://developers.openai.com/api/docs/guides/prompt-caching) (placement of `instructions`, cache-write price), [error codes](https://developers.openai.com/api/docs/guides/error-codes), [rate limits](https://developers.openai.com/api/docs/guides/rate-limits), [data controls](https://developers.openai.com/api/docs/guides/your-data)
- Google: [Gemini Carbon](https://ai.google.dev/gemini-api/docs/models/gemini-4-carbon), [thinking](https://ai.google.dev/gemini-api/docs/thinking), [thought signatures in `generateContent`](https://ai.google.dev/gemini-api/docs/thought-signatures?generate-content=true), [model versions](https://ai.google.dev/gemini-api/docs/models), [caching](https://ai.google.dev/gemini-api/docs/caching), [billing](https://ai.google.dev/gemini-api/docs/billing), [troubleshooting](https://ai.google.dev/gemini-api/docs/troubleshooting)
- DeepSeek: [models and pricing](https://api-docs.deepseek.com/quick_start/pricing), [thinking mode](https://api-docs.deepseek.com/guides/thinking_mode), [chat completion](https://api-docs.deepseek.com/api/create-chat-completion)
