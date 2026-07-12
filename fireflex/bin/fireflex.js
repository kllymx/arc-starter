#!/usr/bin/env node
// FireFlex Live Compare — one input, two lanes run live in parallel, then a
// big verdict + side-by-side evidence cards. Firecrawl is always primary.
import fs from "node:fs";
import path from "node:path";
import process from "node:process";
import blessed from "blessed";
import {
  createModel,
  runComparison,
  buildReport,
  EXPORT_PATH,
  EXAMPLES,
} from "../lib/model.js";
import {
  renderStatusBar,
  renderTagline,
  inputBoxLabel,
  renderInputLine,
  renderHint,
  renderVerdict,
  renderEvidence,
  FOOTER,
} from "../lib/render.js";

const model = createModel();

const screen = blessed.screen({
  smartCSR: true,
  fullUnicode: true,
  title: "FireFlex Live Compare",
  autoPadding: true,
});

// ---- layout -------------------------------------------------------------
const statusBar = blessed.box({
  top: 0,
  left: 0,
  width: "100%",
  height: 1,
  tags: true,
  style: { bg: "black" },
});

const tagline = blessed.box({
  top: 1,
  left: 0,
  width: "100%",
  height: 1,
  tags: true,
  style: { bg: "black" },
});

const inputBox = blessed.box({
  top: 2,
  left: 1,
  right: 1,
  height: 3,
  tags: true,
  border: { type: "line" },
  padding: { left: 1, right: 1 },
  style: { bg: "black", border: { fg: "#ff7a18" }, label: { fg: "white" } },
});

const inputEdit = blessed.textbox({
  top: 3,
  left: 3,
  right: 3,
  height: 1,
  hidden: true,
  inputOnFocus: true,
  keys: true,
  style: { bg: "#1c1c1c", fg: "white" },
});

const hint = blessed.box({
  top: 5,
  left: 1,
  right: 1,
  height: 1,
  tags: true,
  style: { bg: "black" },
});

const verdict = blessed.box({
  top: 7,
  left: 1,
  right: 1,
  height: 4,
  tags: true,
  style: { bg: "black" },
});

const evidence = blessed.box({
  top: 11,
  left: 1,
  right: 1,
  bottom: 1,
  tags: true,
  scrollable: true,
  alwaysScroll: true,
  keys: true,
  mouse: true,
  style: { bg: "black" },
});

const footer = blessed.box({
  bottom: 0,
  left: 0,
  width: "100%",
  height: 1,
  tags: true,
  content: FOOTER,
  style: { bg: "#101010", fg: "gray" },
});

const keyEdit = blessed.textbox({
  bottom: 1,
  left: 1,
  right: 1,
  height: 1,
  hidden: true,
  inputOnFocus: true,
  censor: true,
  keys: true,
  style: { bg: "#1c1c1c", fg: "white" },
});

for (const el of [statusBar, tagline, inputBox, inputEdit, hint, verdict, evidence, footer, keyEdit]) {
  screen.append(el);
}

function contentWidth() {
  // evidence box inner width (screen minus the left/right margins).
  return Math.max(48, (Number(screen.width) || 100) - 4);
}

function draw() {
  const w = contentWidth();
  statusBar.setContent(renderStatusBar(model));
  tagline.setContent(renderTagline());
  inputBox.setLabel(inputBoxLabel(model));
  inputBox.setContent(renderInputLine(model));
  hint.setContent(renderHint());
  verdict.setContent(renderVerdict(model, w));
  evidence.setContent(renderEvidence(model, w));
  screen.render();
}

function flash(message, color = "green") {
  footer.setContent(` {${color}-fg}${message}{/} `);
  screen.render();
  setTimeout(() => {
    footer.setContent(FOOTER);
    screen.render();
  }, 1900);
}

// ---- input editing ------------------------------------------------------
function editInput() {
  if (running) return;
  inputBox.setContent("");
  inputEdit.hidden = false;
  inputEdit.setValue(model.input);
  inputEdit.focus();
  inputEdit.readInput();
  screen.render();
}

inputEdit.on("submit", () => {
  model.input = inputEdit.getValue().trim();
  closeInputEdit();
});
inputEdit.on("cancel", closeInputEdit);

function closeInputEdit() {
  inputEdit.hidden = true;
  screen.focusPop && screen.focusPop();
  draw();
}

// ---- api key ------------------------------------------------------------
function editKey() {
  if (running) return;
  keyEdit.hidden = false;
  keyEdit.setValue("");
  footer.setContent(" {cyan-fg}Paste Firecrawl API key (hidden) — enter: save · esc: cancel{/} ");
  keyEdit.focus();
  keyEdit.readInput();
  screen.render();
}

keyEdit.on("submit", () => {
  const v = keyEdit.getValue().trim();
  keyEdit.hidden = true;
  footer.setContent(FOOTER);
  if (v) {
    model.apiKey = v;
    model.keyFromEnv = false;
    draw();
    flash("Firecrawl key set (kept in memory only)");
  } else {
    draw();
  }
});
keyEdit.on("cancel", () => {
  keyEdit.hidden = true;
  footer.setContent(FOOTER);
  draw();
});

// ---- run ----------------------------------------------------------------
let running = false;
async function run() {
  if (running) return;
  if (!model.input.trim()) {
    flash("Enter a URL or query first (press /)", "yellow");
    return;
  }
  running = true;
  model.status = "running";
  model.lanes = [];
  model.verdicts = [];
  evidence.setScroll(0);
  draw();
  try {
    await runComparison(model);
  } catch (err) {
    // runComparison swallows per-lane errors; this is only for unexpected ones.
    model.status = "done";
    flash(err?.message || String(err), "red");
  } finally {
    running = false;
    evidence.setScroll(0);
    draw();
  }
}

// ---- export -------------------------------------------------------------
function exportReport() {
  if (!model.lanes.length) {
    flash("Nothing to export yet — run a comparison first", "yellow");
    return;
  }
  const out = path.resolve(process.cwd(), EXPORT_PATH);
  fs.writeFileSync(out, buildReport(model));
  flash(`Exported ${out}`);
}

// ---- keys ---------------------------------------------------------------
function editingActive() {
  return !inputEdit.hidden || !keyEdit.hidden;
}

screen.key(["q", "C-c"], () => process.exit(0));
screen.key("/", () => editInput());
screen.key("k", () => editKey());

// Number keys load a curated example, then run it immediately.
for (const ex of EXAMPLES) {
  screen.key(ex.key, () => {
    if (editingActive() || running) return;
    model.input = ex.input;
    draw();
    run();
  });
}
screen.key(["enter", "r"], () => {
  if (editingActive()) return;
  run();
});
screen.key("e", () => {
  if (editingActive()) return;
  exportReport();
});
screen.on("resize", draw);

draw();
