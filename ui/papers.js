"use strict";
const byId = id => document.getElementById(id);
const storeKey = "evalagent.paper-rubric.v1";
let rubric = null;
let busy = false;
let maxPdfBytes = 4_000_000;
try { rubric = JSON.parse(localStorage.getItem(storeKey)); } catch (_) {}
if (!rubric?.criteria?.length || !rubric?.example_hashes?.length) rubric = null;

function element(tag, text, className) {
  const el = document.createElement(tag);
  if (text !== undefined) el.textContent = text;
  if (className) el.className = className;
  return el;
}
async function request(path, data, pdf = false) {
  const response = await fetch("/api/papers/" + path, {
    method: "POST", headers: {"Content-Type": pdf ? "application/pdf" : "application/json"},
    body: pdf ? data : JSON.stringify(data)
  });
  const value = await response.json();
  if (!response.ok) throw new Error(value.error || "Request failed.");
  return value;
}
function status(id, message, error = false) {
  const field = byId(id + "-status");
  field.textContent = message;
  field.classList.toggle("error", error);
}
function controls() {
  document.querySelectorAll("main button, main input, main select, main textarea").forEach(el => { el.disabled = busy; });
  byId("samples").disabled = busy || [...byId("examples").querySelectorAll("textarea")].some(t => t.value.trim());
  byId("add").disabled = busy || byId("examples").children.length >= 8;
  byId("grade").disabled = busy || !rubric || !byId("target").value.trim();
  byId("learn").disabled = busy || byId("examples").children.length < 2;
}
function fileInput(input, area, stage) {
  input.onchange = async () => {
    const file = input.files[0];
    if (!file) return;
    busy = true; controls();
    try {
      const pdf = file.name.toLowerCase().endsWith(".pdf");
      const limit = pdf ? maxPdfBytes : 160_000;
      if (file.size > limit) throw new Error(pdf ? `Choose a PDF up to ${maxPdfBytes / 1_000_000} MB.` : "Choose a text file up to 160 KB.");
      area.value = pdf ? (await request("pdf", file, true)).text : await file.text();
      area.dispatchEvent(new Event("input"));
      status(stage, "Loaded " + file.name + ".");
    } catch (err) { status(stage, err.message, true); }
    finally { input.value = ""; busy = false; controls(); }
  };
}
function renumber() {
  [...byId("examples").children].forEach((row, i) => {
    const name = "Example " + (i + 1);
    row.querySelector("strong").textContent = name;
    row.querySelector("textarea").setAttribute("aria-label", name + " text");
    row.querySelector("select").setAttribute("aria-label", name + " grade");
  });
  controls();
}
function addExample(label) {
  const row = element("div", undefined, "paper-example");
  const tools = element("div", undefined, "tools");
  const select = element("select");
  for (const value of ["good", "bad"]) {
    const option = element("option", value === "good" ? "Good" : "Bad");
    option.value = value; select.append(option);
  }
  select.value = label;
  const remove = element("button", "Remove");
  remove.onclick = () => { row.remove(); renumber(); };
  tools.append(element("strong"), select, remove);
  const area = element("textarea");
  area.oninput = controls; area.rows = 5; area.placeholder = "Paste the paper or load a file.";
  const upload = element("label", "Read from file ", "file");
  const input = element("input");
  input.type = "file"; input.accept = ".txt,.md,.pdf";
  fileInput(input, area, "learn"); upload.append(input);
  row.append(tools, area, upload); byId("examples").append(row); renumber();
}
function drawRubric() {
  const node = byId("rules"); node.replaceChildren();
  if (!rubric) {
    node.append(element("p", "The inferred pass conditions and their basis in your examples will appear here.", "muted"));
    return;
  }
  node.append(element("p", rubric.n_examples + " calibration papers · " + rubric.learned_by, "muted"));
  for (const rule of rubric.criteria) {
    const card = element("div", undefined, "rule");
    card.append(element("h3", rule.title), element("p", rule.test), element("p", rule.basis, "basis"));
    node.append(card);
  }
}
byId("samples").onclick = async () => {
  try {
    const response = await fetch("/ui/sample-papers.json");
    if (!response.ok) throw new Error("Could not load the sample abstracts.");
    const sample = await response.json();
    byId("examples").replaceChildren();
    for (const example of sample.examples) {
      addExample(example.label);
      byId("examples").lastElementChild.querySelector("textarea").value = example.text;
    }
    if (!byId("target").value.trim()) byId("target").value = sample.held_out[0].text;
    status("learn", "Four illustrative abstracts loaded. A fifth is available for grading.");
    controls();
  } catch (err) { status("learn", err.message, true); }
};
byId("add").onclick = () => addExample("good");
byId("learn").onclick = async () => {
  const examples = [...byId("examples").children].map(row => ({
    label: row.querySelector("select").value, text: row.querySelector("textarea").value
  }));
  busy = true; controls(); status("learn", "Reading the labeled examples…");
  try {
    rubric = await request("learn", {examples}); drawRubric();
    let message = "Rubric ready for new papers.";
    try { localStorage.setItem(storeKey, JSON.stringify(rubric)); message += " Saved in this browser."; } catch (_) {}
    status("learn", message); byId("assessment").replaceChildren(); status("grade", "");
  } catch (err) { status("learn", err.message, true); }
  finally { busy = false; controls(); }
};
byId("target").oninput = () => { byId("assessment").replaceChildren(); status("grade", ""); controls(); };
fileInput(byId("target-file"), byId("target"), "grade");
byId("grade").onclick = async () => {
  busy = true; controls(); status("grade", "Applying the rubric…");
  const results = byId("assessment"); results.replaceChildren();
  try {
    const result = await request("grade", {rubric, text: byId("target").value});
    results.append(element("p", result.good ? "Good" : "Bad", "verdict " + (result.good ? "pass" : "fail")));
    for (const check of result.checks) {
      const line = element("div", undefined, "rule");
      line.append(element("strong", (check.passed ? "Pass · " : "Fail · ") + check.title, check.passed ? "pass" : "fail"),
                  element("p", check.reason)); results.append(line);
    }
    status("grade", "Graded by " + result.model + (result.used_excerpt_notes ? " using evidence from each section." : "."));
  } catch (err) { status("grade", err.message, true); }
  finally { busy = false; controls(); }
};
addExample("good"); addExample("bad"); drawRubric(); controls();

fetch("/api/papers/model").then(async response => {
  if (!response.ok) return;
  const {model, grader, max_pdf_bytes} = await response.json();
  maxPdfBytes = max_pdf_bytes;
  const label = byId("paper-model");
  const names = model === grader ? model : `rubric by ${model}, grading by ${grader}`;
  const hosted = [model, grader].some(name => name.startsWith("codex/") || name.startsWith("openai/"));
  label.textContent = `Model · ${names}` +
    (hosted ? ". Paper text is sent to OpenAI for the model steps." : "");
  label.hidden = false;
}).catch(() => {});
