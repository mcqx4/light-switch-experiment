// API of the questionnaire. Static files are in public/.
//
// The words about swaps leave the server only at the end: the closing questions
// after the answers have been checked, the explanation after everything is saved.

import texts from "./texts.json" with { type: "json" };
import items from "./items.json" with { type: "json" };

const N_ITEMS = 20;
const N_SWAPS = 10;
const N_PARTICIPANTS = 30;
const DAYS_OPEN = 14;

const ids = new Set(items.map((it) => it.item_id));
const json = (data, status = 200) =>
  Response.json(data, { status, headers: { "cache-control": "no-store" } });
const today = () => new Date().toISOString().slice(0, 10);

// Recruitment stops at 30 completed questionnaires of adults or after 14 days.
export async function isOpen(env, date = today()) {
  if (!env.OPEN_ON || date < env.OPEN_ON) return false;
  const last = new Date(`${env.OPEN_ON}T00:00:00Z`);
  last.setUTCDate(last.getUTCDate() + DAYS_OPEN);
  if (date >= last.toISOString().slice(0, 10)) return false;
  const row = await env.DB.prepare(
    "SELECT COUNT(*) AS n FROM responses WHERE status = 'completed' AND age >= 18",
  ).first();
  return row.n < N_PARTICIPANTS;
}

// Only people with the link get in: it ends with ?i=<INVITE>, a secret of the Worker.
const invited = (env, code) => Boolean(env.INVITE) && code === env.INVITE;

// Against scripts. The address is used for counting only and is not stored.
async function tooMany(request, env) {
  if (!env.LIMITER) return false;
  const { success } = await env.LIMITER.limit({ key: request.headers.get("cf-connecting-ip") ?? "" });
  return !success;
}

// A questionnaire can be sent on the day it was started or on the next day (UTC).
export function inTime(started_on, date = today()) {
  const next = new Date(`${started_on}T00:00:00Z`);
  next.setUTCDate(next.getUTCDate() + 1);
  return date <= next.toISOString().slice(0, 10);
}

// Returns the cleaned record, or null if it contradicts the design.
export function validate(body) {
  const { age, prior_knowledge, trials } = body ?? {};
  if (!Number.isInteger(age) || age < 1 || age > 120) return null;
  if (prior_knowledge !== 0 && prior_knowledge !== 1) return null;
  if (!Array.isArray(trials) || trials.length !== N_ITEMS) return null;
  const letter = (x) => x === "A" || x === "B";
  const clean = trials.map((t) => ({
    item_id: t?.item_id,
    position: t?.position,
    original_answer: t?.original_answer,
    shown_answer: t?.shown_answer,
    swapped: t?.original_answer === t?.shown_answer ? 0 : 1,
    yes: t?.yes,
  }));
  const ok =
    clean.every((t) => ids.has(t.item_id) && letter(t.original_answer) && letter(t.shown_answer) &&
      (t.yes === 0 || t.yes === 1) && Number.isInteger(t.position) && t.position >= 1 && t.position <= N_ITEMS) &&
    new Set(clean.map((t) => t.item_id)).size === N_ITEMS &&
    new Set(clean.map((t) => t.position)).size === N_ITEMS &&
    clean.filter((t) => t.swapped).length === N_SWAPS;
  return ok ? { age, prior_knowledge, trials: clean } : null;
}

export default {
  async fetch(request, env) {
    const { pathname, searchParams } = new URL(request.url);
    const route = `${request.method} ${pathname}`;

    if (pathname.startsWith("/api/") && (await tooMany(request, env))) return json({ error: "too many requests" }, 429);

    if (route === "GET /api/questionnaire") {
      const open = invited(env, searchParams.get("i")) && (await isOpen(env));
      return json({ open, texts: texts.before, items: open ? items : [] });
    }
    if (route === "POST /api/start") {
      const code = (await request.json().catch(() => null))?.invite;
      if (!invited(env, code) || !(await isOpen(env))) return json({ error: "closed" }, 403);
      const id = crypto.randomUUID();
      await env.DB.prepare("INSERT INTO responses (id, status, started_on) VALUES (?, 'started', ?)")
        .bind(id, today()).run();
      return json({ id });
    }
    if (route === "GET /api/closing") return json(texts.closing);
    if (route === "POST /api/complete") {
      if (!env.OPEN_ON) return json({ error: "closed" }, 403);
      const body = await request.json().catch(() => null);
      const record = validate(body);
      if (!record || typeof body.id !== "string") return json({ error: "invalid" }, 400);
      const row = await env.DB.prepare("SELECT started_on FROM responses WHERE id = ?").bind(body.id).first();
      if (!row) return json({ error: "unknown" }, 404);
      // Too late: not stored, but the person still gets the explanation.
      if (!inTime(row.started_on)) return json(texts.debrief);
      // Someone who started before the 30th questionnaire arrived may still finish.
      // Sending twice (a lost connection) changes nothing: the first record stays.
      await env.DB.prepare(
        "UPDATE responses SET status = 'completed', completed_on = ?, age = ?, prior_knowledge = ?, trials = ? " +
          "WHERE id = ? AND status = 'started'",
      ).bind(today(), record.age, record.prior_knowledge, JSON.stringify(record.trials), body.id).run();
      return json(texts.debrief);
    }
    if (pathname.startsWith("/api/")) return json({ error: "not found" }, 404);
    return env.ASSETS.fetch(request);
  },
};
