// Test driver: runs _theme.js and/or app.js against a fake DOM and prints the
// outcome as JSON. Usage: node run_scripts.mjs <templates/_theme.js> <static/js/app.js>
// Scenario JSON on stdin; see test_ui_scripts.py for the shapes.
import fs from "node:fs";
import vm from "node:vm";
import { FakeDocument, FakeElement, makeStorage } from "./fake_dom.mjs";

const [themePath, appPath] = process.argv.slice(2);
const scenario = JSON.parse(fs.readFileSync(0, "utf8"));

const root = new FakeElement("html", scenario.html || {});
const storage = makeStorage(scenario.storage || {}, { throws: !!scenario.storageThrows });
const document = new FakeDocument(root);
const window = { localStorage: storage };
if (scenario.storageThrows) {
  // Some browsers throw on the property access itself.
  Object.defineProperty(window, "localStorage", { get() { throw new Error("denied"); } });
}
const context = vm.createContext({ document, window, console });
const out = { errors: [] };

function run(path) {
  try {
    vm.runInContext(fs.readFileSync(path, "utf8"), context, { filename: path });
  } catch (e) {
    out.errors.push(`${path}: ${e.message}`);
  }
}

if (scenario.theme !== false) run(themePath);
out.afterTheme = { attrs: { ...root.attrs }, classes: [...root.classes] };

// --- the display form for app.js ---
const form = new FakeElement("form", { class: "display-form" });
const radios = [];
for (const [name, values] of Object.entries(scenario.radios || {})) {
  for (const value of values) {
    const r = new FakeElement("input", { type: "radio", name, value });
    r.form = form;
    form.append(r);
    radios.push(r);
  }
}
const other = new FakeElement("form", { class: "other-form" });
const stray = new FakeElement("input", { type: "radio", name: "theme", value: "dark" });
stray.form = other;
document.queries['form.display-form input[type="radio"]'] = radios;

const menus = (scenario.menus || []).map((m) => {
  const d = new FakeElement("details", { class: "menu" });
  const s = new FakeElement("summary");
  d.append(s);
  d.summary = s;
  d.queries = { summary: [s] };
  d.open = !!m.open;
  d.name = m.name;
  return d;
});
document.queries["details.menu"] = menus;

const bankAnswers = new FakeElement("input", { type: "file", value: "" });
const bankPassphrase = new FakeElement("div");
const passphraseInput = new FakeElement("input", { type: "password", value: "" });
bankPassphrase.queries = { input: [passphraseInput] };
if (scenario.bankUpload) {
  document.queries["[data-bank-answers]"] = [bankAnswers];
  document.queries["[data-bank-passphrase]"] = [bankPassphrase];
}
const bankState = () => ({
  hidden: bankPassphrase.hidden,
  required: passphraseInput.required,
  value: passphraseInput.value,
});

if (scenario.app !== false) run(appPath);
out.afterLoad = { checked: radios.filter((r) => r.checked).map((r) => `${r.name}=${r.value}`) };
if (scenario.bankUpload) out.bankStates = [bankState()];

const find = (name, value) => radios.find((r) => r.name === name && r.value === value);
for (const step of scenario.steps || []) {
  if (step.pick) {
    const [name, value] = step.pick;
    for (const r of radios.filter((x) => x.name === name)) r.checked = r.value === value;
    document.dispatch("change", { target: find(name, value) });
  } else if (step.stray) {
    stray.checked = true;
    document.dispatch("change", { target: stray });
  } else if (step.forge) {
    // A DOM tampered with in dev tools: a value the scripts must not accept.
    const [name, value] = step.forge;
    const r = new FakeElement("input", { type: "radio", name, value });
    r.form = form;
    r.checked = true;
    document.dispatch("change", { target: r });
  } else if (step.toggle !== undefined) {
    const m = menus[step.toggle];
    m.open = true;
    document.dispatch("toggle", { target: m });
  } else if (step.key) {
    document.dispatch("keydown", { key: step.key });
  } else if (step.click !== undefined) {
    const target = step.click === "outside" ? new FakeElement("p")
      : step.click === "summary" ? menus[0].summary
      : menus[step.click];
    document.dispatch("click", { target });
  } else if (step.answerFile !== undefined) {
    bankAnswers.value = step.answerFile;
    bankAnswers.dispatch("change");
    out.bankStates.push(bankState());
  } else if (step.passphrase !== undefined) {
    passphraseInput.value = step.passphrase;
  }
}

out.final = {
  attrs: { ...root.attrs },
  classes: [...root.classes],
  checked: radios.filter((r) => r.checked).map((r) => `${r.name}=${r.value}`),
  open: menus.map((m) => m.open),
  focused: menus.map((m) => m.summary.focused),
  writes: storage.writes,
  stored: storage.data,
};
console.log(JSON.stringify(out));
