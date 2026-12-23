# Questionnaire

A page with 20 everyday questions, a small server and a database (Cloudflare, data stored in the EU). **It is installed but closed**: it gives out no questions and takes no answers. It may be opened only after the ethics question is answered, the final texts are in and the team agrees.

A separate test copy (`--env test`) serves for trying the page on a phone. Its answers go to another database and never enter the study.

| File | Content |
|:--|:--|
| `texts.json` | All texts that participants read (drafts, to be replaced by the team's) |
| `items.json` | The 20 questions, generated from `items.csv` |
| `public/` | The page |
| `worker.js` | The server: gives out the questionnaire, draws the 10 swaps, checks and stores the answers |
| `schema.sql` | The database table |
| `test.mjs` | Tests: `node --test questionnaire/test.mjs` |

The page never receives the words about swaps before the end. The server is closed until `OPEN_ON` is set to a date and the secret `INVITE` is set, and closes after 14 days or 30 completed questionnaires of adults.

## Try it on your own computer

```bash
npx wrangler@4.156.0 d1 execute everyday-choices --local --config questionnaire/wrangler.toml --file questionnaire/schema.sql
```

```bash
npx wrangler@4.156.0 dev --local --config questionnaire/wrangler.toml --var OPEN_ON:2026-12-24 --var INVITE:try
```

Then open the address that the second command prints and add `/?i=try` to it. The answers stay on your computer.

## Update and open

After a change in the texts, install both copies again:

```bash
npx wrangler@4.156.0 deploy --config questionnaire/wrangler.toml --env test
```

```bash
npx wrangler@4.156.0 deploy --config questionnaire/wrangler.toml --env=""
```

To open the real one: set the secret `INVITE`, write the first day into `OPEN_ON` in `wrangler.toml` and install it again.

## Protection

- Only the link that ends with `?i=<INVITE>` opens the questionnaire. The code is long and random (`openssl rand -hex 16`), it is set as a secret and is not in this repository. Participants may forward the link.
- At most 30 requests a minute from one address. The address is used for counting and is not stored.
- Answers are accepted until the end of the day after the start. Someone who started before the 30th questionnaire arrived may still finish, so the sample can end slightly above 30.

## Export the answers

```bash
npx wrangler@4.156.0 d1 execute everyday-choices --remote --config questionnaire/wrangler.toml --command "SELECT * FROM responses" --json > data/raw/humans.json
```

`scripts/preprocess.py` reads this file as it is.
