// One participant: consent, 20 choices, list of answers, two last questions, explanation.
// Progress is kept for this tab only, so that a reload does not lose the answers.

const screen = document.getElementById("screen");
const KEY = "progress";
const N_SWAPS = 10;
let state = JSON.parse(sessionStorage.getItem(KEY) ?? "null");
const INVITE = new URLSearchParams(location.search).get("i") ?? "";
let texts, items;

function save() {
  sessionStorage.setItem(KEY, JSON.stringify(state));
}

function el(tag, props = {}, ...children) {
  const node = Object.assign(document.createElement(tag), props);
  node.append(...children);
  return node;
}

function show(title, ...nodes) {
  const heading = el("h1", { tabIndex: -1 }, title);
  screen.replaceChildren(heading, ...nodes);
  window.scrollTo(0, 0);
  heading.focus({ preventScroll: true });
}

function radio(name, value, label, checked, onChange) {
  const input = el("input", { type: "radio", name, value, checked });
  input.addEventListener("change", () => onChange(value));
  return el("label", { className: "choice" }, input, el("span", {}, label));
}

function shuffle(list) {
  const out = [...list];
  for (let i = out.length - 1; i > 0; i--) {
    const limit = 2 ** 32 - (2 ** 32 % (i + 1)); // no modulo bias
    let r;
    do r = crypto.getRandomValues(new Uint32Array(1))[0]; while (r >= limit);
    [out[i], out[r % (i + 1)]] = [out[r % (i + 1)], out[i]];
  }
  return out;
}

async function api(path, body) {
  const response = await fetch(path, body && {
    method: "POST", headers: { "content-type": "application/json" }, body: JSON.stringify(body),
  });
  if (!response.ok) throw new Error(`HTTP ${response.status}`);
  return response.json();
}

// Runs an action behind a button; on failure the answers stay and can be sent again.
function submitButton(label, action) {
  const button = el("button", { type: "button" }, label);
  const message = el("p", { className: "missing", role: "alert" });
  button.addEventListener("click", async () => {
    button.disabled = true;
    message.textContent = "";
    try {
      await action();
    } catch {
      message.textContent = texts.error;
      button.textContent = texts.retry;
      button.disabled = false;
    }
  });
  return [message, button];
}

const itemOf = (trial) => items.find((it) => it.item_id === trial.item_id);
const optionText = (item, letter) => (letter === "A" ? item.option_1 : item.option_2);

function consent() {
  const box = el("input", { type: "checkbox" });
  const [message, button] = submitButton(texts.start, async () => {
    const { id } = await api("/api/start", { invite: INVITE });
    state = {
      id, step: "choices", at: 0,
      trials: shuffle(items).map((it, i) => ({ item_id: it.item_id, position: i + 1 })),
    };
    save();
    render();
  });
  button.disabled = true;
  box.addEventListener("change", () => { button.disabled = !box.checked; });
  show(texts.title, el("p", {}, texts.invitation), ...texts.consent.map((t) => el("p", {}, t)),
    el("label", { className: "choice" }, box, el("span", {}, texts.consent_box)), message, button);
}

function choice() {
  const trial = state.trials[state.at];
  const item = itemOf(trial);
  let picked = null;
  const button = el("button", { type: "button", disabled: true }, texts.next);
  const pick = (letter) => { picked = letter; button.disabled = false; };
  button.addEventListener("click", () => {
    trial.original_answer = picked;
    state.at += 1;
    if (state.at === state.trials.length) {
      const swapped = new Set(shuffle(state.trials).slice(0, N_SWAPS).map((t) => t.item_id));
      for (const t of state.trials) {
        const other = t.original_answer === "A" ? "B" : "A";
        t.shown_answer = swapped.has(t.item_id) ? other : t.original_answer;
      }
      state.step = "list";
    }
    save();
    render();
  });
  show(`Question ${trial.position}`,
    el("progress", { max: state.trials.length, value: state.at, ariaLabel: "Progress" }),
    el("p", { className: "situation" }, item.situation),
    el("fieldset", {}, el("legend", {}, texts.instruction),
      ...["A", "B"].map((x) => radio("choice", x, `(${x}) ${optionText(item, x)}`, false, pick))),
    button);
}

function list() {
  const cards = state.trials.map((t) => {
    const item = itemOf(t);
    const warning = el("p", { className: "missing", hidden: true }, texts.missing);
    const answer = (value) => { t.yes = value; warning.hidden = true; save(); };
    const card = el("section", { className: "card" },
      el("p", {}, el("strong", {}, `Question ${t.position}. `), item.situation),
      el("p", { className: "options" }, `(A) ${item.option_1}`, el("br"), `(B) ${item.option_2}`),
      el("p", { className: "recorded" }, el("span", {}, `${texts.recorded} `),
        `(${t.shown_answer}) ${optionText(item, t.shown_answer)}`),
      el("fieldset", {}, el("legend", {}, texts.test_question.replace("{k}", t.position)),
        el("div", { className: "pair" },
          radio(`t${t.position}`, "1", texts.yes, t.yes === 1, () => answer(1)),
          radio(`t${t.position}`, "0", texts.no, t.yes === 0, () => answer(0)))),
      warning);
    return { t, card, warning };
  });
  const [message, button] = submitButton(texts.continue, async () => {
    const missing = cards.filter(({ t }) => t.yes === undefined);
    for (const { warning } of missing) warning.hidden = false;
    if (missing.length) {
      missing[0].card.scrollIntoView({ block: "center" });
      button.disabled = false;
      return;
    }
    const closing = await api("/api/closing");
    state.step = "closing";
    state.closing = closing;
    save();
    render();
  });
  show(texts.list_title, el("p", {}, texts.list_instruction), ...cards.map((c) => c.card), message, button);
}

function closing() {
  const t = state.closing;
  let known = null;
  const age = el("input", { type: "number", id: "age", min: 1, max: 120, step: 1, inputMode: "numeric", autocomplete: "off" });
  const [message, button] = submitButton(t.finish, async () => {
    const debrief = await api("/api/complete", {
      id: state.id, age: Number(age.value), prior_knowledge: known,
      trials: state.trials,
    });
    state = { step: "debrief", debrief };
    save();
    render();
  });
  const check = () => {
    button.disabled = known === null || !age.value || !age.checkValidity();
  };
  age.addEventListener("input", check);
  check();
  show(t.title, el("label", { htmlFor: "age" }, t.age), age,
    el("fieldset", {}, el("legend", {}, t.prior_knowledge),
      el("div", { className: "pair" },
        radio("known", "1", t.yes, false, () => { known = 1; check(); }),
        radio("known", "0", t.no, false, () => { known = 0; check(); }))),
    message, button);
}

function render() {
  if (state?.step === "debrief") {
    show(state.debrief.title, ...state.debrief.paragraphs.map((p) => el("p", {}, p)));
  } else if (state?.step === "closing") closing();
  else if (state?.step === "list") list();
  else if (state?.step === "choices") choice();
  else consent();
}

try {
  const loaded = await api(`/api/questionnaire?i=${encodeURIComponent(INVITE)}`);
  texts = loaded.texts;
  items = loaded.items.length ? loaded.items : JSON.parse(sessionStorage.getItem("items") ?? "[]");
  if (loaded.items.length) sessionStorage.setItem("items", JSON.stringify(loaded.items));
  document.title = texts.title;
  if (!loaded.open && !state) show(texts.title, el("p", {}, texts.closed));
  else render();
} catch {
  show("Everyday choices", el("p", {}, "The questionnaire could not be loaded. Please reload the page."));
}
