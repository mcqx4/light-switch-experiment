# Questionnaire

A page with 20 everyday questions, a small server and a database. **It is not online.** It may be opened only after the ethics question is answered and the team agrees.

| File | Content |
|:--|:--|
| `texts.json` | All texts that participants read (drafts, to be replaced by the team's) |
| `items.json` | The 20 questions, generated from `items.csv` |
| `public/` | The page |
| `worker.js` | The server: gives out the questionnaire, draws the 10 swaps, checks and stores the answers |
| `schema.sql` | The database table |
| `test.mjs` | Tests: `node --test questionnaire/test.mjs` |

The page never receives the words about swaps before the end. The server is closed until `OPEN_ON` is set to a date, and closes after 14 days or 30 completed questionnaires of adults.

## Try it on your own computer

```bash
npx wrangler@4.156.0 d1 execute everyday-choices --local --config questionnaire/wrangler.toml --file questionnaire/schema.sql
```

```bash
npx wrangler@4.156.0 dev --local --config questionnaire/wrangler.toml --var OPEN_ON:2026-12-24
```

Then open the address that the second command prints. The answers stay on your computer.

## Export the answers

```bash
npx wrangler@4.156.0 d1 execute everyday-choices --remote --config questionnaire/wrangler.toml --command "SELECT * FROM responses" --json > data/raw/humans.json
```

`scripts/preprocess.py` reads this file as it is.
