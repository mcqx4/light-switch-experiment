// node --test questionnaire/test.mjs      (offline; SQLite stands in for Cloudflare D1)
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { DatabaseSync } from "node:sqlite";
import test from "node:test";
import worker, { inTime, isOpen, validate } from "./worker.js";
import items from "./items.json" with { type: "json" };
import texts from "./texts.json" with { type: "json" };

const here = new URL(".", import.meta.url);

function setup(OPEN_ON = new Date().toISOString().slice(0, 10)) {
  const db = new DatabaseSync(":memory:");
  db.exec(readFileSync(new URL("schema.sql", here), "utf8"));
  const prepare = (sql) => {
    const st = db.prepare(sql);
    const on = (args) => ({ first: async () => st.get(...args) ?? null, run: async () => st.run(...args) });
    return { ...on([]), bind: (...args) => on(args) };
  };
  const env = { OPEN_ON, INVITE: "code", DB: { prepare } };
  const call = async (method, path, body) => {
    const r = await worker.fetch(new Request(`https://x${path}`, { method, body: body && JSON.stringify(body) }), env);
    return { status: r.status, data: await r.json() };
  };
  return { db, env, call };
}

const record = (over = {}) => ({
  age: 30, prior_knowledge: 0,
  trials: items.map((it, i) => ({
    item_id: it.item_id, position: i + 1, original_answer: "A", shown_answer: i < 10 ? "B" : "A", yes: i % 2,
  })),
  ...over,
});

test("a questionnaire is stored with the swaps marked", async () => {
  const { db, call } = setup();
  const { data: { id } } = await call("POST", "/api/start", { invite: "code" });
  const done = await call("POST", "/api/complete", { id, ...record() });
  assert.deepEqual(done.data, texts.debrief);
  const row = db.prepare("SELECT * FROM responses").get();
  assert.equal(row.status, "completed");
  assert.equal(JSON.parse(row.trials).filter((t) => t.swapped === 1).length, 10);
  await call("POST", "/api/complete", { id, ...record({ age: 99 }) }); // sent twice
  assert.equal(db.prepare("SELECT age FROM responses").get().age, 30);
  assert.deepEqual(Object.keys(row), ["id", "status", "started_on", "completed_on", "age", "prior_knowledge", "trials"]);
});

test("records that contradict the design are refused", () => {
  assert.ok(validate(record()));
  const change = (f) => { const r = record(); f(r); return validate(r); };
  assert.equal(change((r) => { r.trials[0].shown_answer = "A"; }), null); // 9 swaps
  assert.equal(change((r) => { r.trials.pop(); }), null);
  assert.equal(change((r) => { r.trials[1].item_id = r.trials[0].item_id; }), null);
  assert.equal(change((r) => { delete r.trials[3].yes; }), null);
  assert.equal(change((r) => { r.age = "30"; }), null);
  assert.equal(change((r) => { r.prior_knowledge = null; }), null);
  assert.equal(validate(null), null);
});

test("closed by default, after 14 days and after 30 adults", async () => {
  assert.equal(await isOpen(setup("").env), false);
  const { db, env, call } = setup("2026-12-28");
  assert.equal(await isOpen(env, "2026-12-27"), false);
  assert.equal(await isOpen(env, "2026-12-28"), true);
  assert.equal(await isOpen(env, "2027-01-10"), true);
  assert.equal(await isOpen(env, "2027-01-11"), false);
  const add = db.prepare("INSERT INTO responses VALUES (?, ?, '2026-12-28', NULL, ?, 0, '[]')");
  for (let i = 0; i < 29; i++) add.run(`a${i}`, "completed", 30);
  add.run("young", "completed", 17);
  add.run("left", "started", null);
  assert.equal(await isOpen(env, "2026-12-28"), true);
  add.run("last", "completed", 18);
  assert.equal(await isOpen(env, "2026-12-28"), false);
  assert.equal((await call("POST", "/api/start", { invite: "code" })).status, 403);
});

test("only the link with the code opens the questionnaire", async () => {
  const { db, env, call } = setup();
  for (const body of [undefined, {}, { invite: "" }, { invite: "guess" }]) {
    assert.equal((await call("POST", "/api/start", body)).status, 403);
  }
  assert.equal((await call("GET", "/api/questionnaire")).data.items.length, 0);
  delete env.INVITE;
  assert.equal((await call("POST", "/api/start", {})).status, 403);
  assert.equal(db.prepare("SELECT COUNT(*) AS n FROM responses").get().n, 0);
});

test("answers are not taken when closed or long after the start", async () => {
  const { db, env, call } = setup();
  assert.equal(inTime("2026-12-31", "2027-01-01"), true);
  assert.equal(inTime("2026-12-31", "2027-01-02"), false);
  db.prepare("INSERT INTO responses (id, status, started_on) VALUES ('old', 'started', '2020-01-01')").run();
  assert.deepEqual((await call("POST", "/api/complete", { id: "old", ...record() })).data, texts.debrief);
  assert.equal(db.prepare("SELECT status FROM responses").get().status, "started");
  assert.equal((await call("POST", "/api/complete", { id: "made-up", ...record() })).status, 404);
  env.OPEN_ON = "";
  assert.equal((await call("POST", "/api/complete", { id: "old", ...record() })).status, 403);
});

test("too many requests are refused before anything is stored", async () => {
  const { db, env, call } = setup();
  env.LIMITER = { limit: async () => ({ success: false }) };
  assert.equal((await call("POST", "/api/start", { invite: "code" })).status, 429);
  assert.equal((await call("GET", "/api/questionnaire?i=code")).status, 429); // no guessing of the code
  assert.equal(db.prepare("SELECT COUNT(*) AS n FROM responses").get().n, 0);
});

test("nothing before the closing questions mentions the swaps", async () => {
  const word = /swap|replac|alter|opposite|hypothes|notice|decei/i;
  const { data } = await setup().call("GET", "/api/questionnaire?i=code");
  assert.doesNotMatch(JSON.stringify(data.texts), word);
  assert.doesNotMatch(readFileSync(new URL("public/index.html", here), "utf8"), word);
  assert.equal(data.items.length, 20);
  assert.equal((await setup("").call("GET", "/api/questionnaire?i=code")).data.items.length, 0);
});
