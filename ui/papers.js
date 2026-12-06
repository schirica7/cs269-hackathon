"use strict";

const byId = id => document.getElementById(id);
const arm = location.pathname.replace(/\/$/, "") === "/experiment" ? "experiment" : "control";
const storeKey = "evalagent.paper-study.v1." + arm;
const newSession = () => ({rubrics: [], grades: [], calibration: []});
let session = newSession();
let packet;
let busy = false;
let draft = null;
let lastPracticePaper = null;
let maxPdfBytes = 4_000_000;

try {
  const saved = JSON.parse(localStorage.getItem(storeKey));
  if (saved?.rubrics && saved?.grades) {
    session = saved;
  } else if (arm === "experiment") {
    const old = JSON.parse(localStorage.getItem("evalagent.paper-rubric.v1"));
    if (old?.criteria?.length && old?.example_hashes?.length) {
      session.rubrics.push({rubric: old, after_grades: 0, reason: "Imported the previously saved rubric."});
    }
  }
} catch (_) {}

const currentRubric = () => session.rubrics.at(-1)?.rubric;
const selectedPaper = () => packet?.papers.find(paper => paper.id === byId("paper-choice").value);
const selectedText = () => selectedPaper()?.text ?? byId("target").value.trim();
function savedGrades() {
  const paper = selectedPaper();
  if (paper) return session.grades.filter(entry => entry.paper_id === paper.id);
  if (byId("paper-choice").value === "custom" && lastPracticePaper?.text === selectedText()) {
    return session.grades.filter(entry => entry.paper_id === null &&
      entry.assessment.paper_hash === lastPracticePaper.hash);
  }
  return [];
}
const distinctPapersGraded = () => new Set(session.grades.flatMap(entry => entry.paper_id ? [entry.paper_id] : [])).size;

function element(tag, text, className) {
  const el = document.createElement(tag);
  if (text !== undefined) el.textContent = text;
  if (className) el.className = className;
  return el;
}

function status(id, message, error = false) {
  const field = byId(id + "-status");
  field.textContent = message;
  field.classList.toggle("error", error);
}

function persist() {
  try { localStorage.setItem(storeKey, JSON.stringify(session)); }
  catch (_) { status("survey", "Browser storage is unavailable. Download this session before closing the page.", true); }
}

byId("reset-progress").onclick = () => {
  if (busy || !window.confirm(`Start a fresh ${arm} session? This clears this arm’s calibration labels, rubric revisions, grades, and survey answers from this browser.`)) return;
  try {
    // An empty saved session also prevents importing an older experiment rubric.
    localStorage.setItem(storeKey, JSON.stringify(newSession()));
  } catch (_) {
    const message = byId("reset-status");
    message.textContent = "Could not reset browser storage. Open this page in a private window to start fresh.";
    message.hidden = false;
    return;
  }
  byId("target").value = "";
  byId("survey").reset();
  location.reload();
};

async function request(path, data, pdf = false) {
  const response = await fetch("/api/papers/" + path, {
    method: "POST", headers: {"Content-Type": pdf ? "application/pdf" : "application/json"},
    body: pdf ? data : JSON.stringify(data)
  });
  const value = await response.json().catch(() => null);
  if (!response.ok || !value) throw new Error(value?.error || `Request failed (${response.status}). Try again.`);
  return value;
}

async function action(stage, message, work) {
  busy = true;
  controls();
  status(stage, message);
  try { await work(); }
  catch (error) { status(stage, error.message, true); }
  finally { busy = false; controls(); }
}

function examples() {
  return [...byId("examples").children].map(row => ({
    label: row.querySelector("select").value,
    text: row.querySelector("textarea").value.trim()
  }));
}

function validCalibration() {
  const items = examples();
  return items.every(item => item.text) &&
    items.filter(item => item.label === "good").length === 2 &&
    items.filter(item => item.label === "bad").length === 2;
}

function controls() {
  document.querySelectorAll("main button, main input, main select, main textarea").forEach(el => { el.disabled = busy; });
  byId("samples").disabled = busy || !packet || examples().some(item => item.text);
  byId("learn").disabled = busy || !packet || !!currentRubric() || (arm === "experiment" && !validCalibration());
  byId("paper-choice").disabled = busy || !packet || !!draft;
  byId("target").disabled = busy || !!draft;
  byId("target-file").disabled = busy || !!draft;
  byId("generate").disabled = busy || !!draft;
  byId("human-grade").disabled = busy || !selectedText() || savedGrades().length > 0;
  byId("grade").disabled = busy || !currentRubric() || !!draft || !selectedText() || !byId("human-grade").value;
  byId("add-criterion").disabled = busy || (draft?.length ?? 0) >= 5;
  byId("save-rubric").disabled = busy || !draft?.length;
}

function fileInput(input, area, stage) {
  input.onchange = async () => {
    const file = input.files[0];
    if (!file) return;
    await action(stage, "Reading the file…", async () => {
      const pdf = file.name.toLowerCase().endsWith(".pdf");
      const limit = pdf ? maxPdfBytes : 160_000;
      if (file.size > limit) throw new Error(pdf ? `Choose a PDF up to ${maxPdfBytes / 1_000_000} MB.` : "Choose a text file up to 160 KB.");
      area.value = pdf ? (await request("pdf", file, true)).text : await file.text();
      area.dispatchEvent(new Event("input"));
      status(stage, "Loaded " + file.name + ".");
    });
    input.value = "";
  };
}

function addExample(index) {
  const name = "Example " + index;
  const row = element("div", undefined, "paper-example");
  const tools = element("div", undefined, "tools");
  const select = element("select");
  select.setAttribute("aria-label", name + " grade");
  for (const [value, title] of [["", "Choose grade"], ["good", "Good"], ["bad", "Bad"]]) {
    const option = element("option", title);
    option.value = value;
    select.append(option);
  }
  select.onchange = controls;
  tools.append(element("strong", name), select);
  const area = element("textarea");
  area.rows = 4;
  area.placeholder = "Paste the paper or load a file.";
  area.setAttribute("aria-label", name + " text");
  area.oninput = controls;
  const upload = element("label", "Read from file ", "file");
  const input = element("input");
  input.type = "file";
  input.accept = ".txt,.md,.pdf";
  fileInput(input, area, "learn");
  upload.append(input);
  row.append(tools, area, upload);
  byId("examples").append(row);
}

function drawRubric() {
  const node = byId("rules");
  node.replaceChildren();
  const rubric = currentRubric();
  const revealed = !!rubric && savedGrades().length > 0;
  byId("rubric-panel").hidden = !revealed;
  byId("revise-actions").hidden = !revealed || !!draft;
  byId("revision").hidden = !draft;
  byId("rubric-version").textContent = revealed ? "Version " + session.rubrics.length : "";
  byId("calibration").hidden = arm === "control" || !!rubric;
  byId("learn").hidden = !!rubric;
  if (!revealed) {
    status("rubric", "");
    controls();
    return;
  }
  if (draft) {
    draft.forEach((rule, index) => {
      const card = element("div", undefined, "rule rule-editor");
      const titleLabel = element("label", "Criterion " + (index + 1));
      const title = element("input");
      title.maxLength = 1200;
      title.value = rule.title;
      title.oninput = () => { rule.title = title.value; };
      titleLabel.append(title);
      const testLabel = element("label", "Pass condition");
      const test = element("textarea");
      test.rows = 3;
      test.maxLength = 1200;
      test.value = rule.test;
      test.oninput = () => { rule.test = test.value; };
      testLabel.append(test);
      const remove = element("button", "Remove criterion");
      remove.onclick = () => { draft.splice(index, 1); drawRubric(); };
      card.append(titleLabel, testLabel, remove);
      node.append(card);
    });
  } else {
    for (const rule of rubric.criteria) {
      const card = element("div", undefined, "rule");
      card.append(element("h3", rule.title), element("p", rule.test), element("p", rule.basis, "basis"));
      node.append(card);
    }
  }
  controls();
}

function drawAssessment(entry) {
  const node = byId("assessment");
  node.replaceChildren();
  if (!entry) return;
  const {assessment, rubric_version: version} = entry;
  node.append(element("p", assessment.good ? "Good" : "Bad", "verdict " + (assessment.good ? "pass" : "fail")));
  node.append(element("p", `Rubric version ${version} · ${assessment.model}`, "muted"));
  for (const check of assessment.checks) {
    const line = element("div", undefined, "rule");
    line.append(element("strong", (check.passed ? "Pass · " : "Fail · ") + check.title, check.passed ? "pass" : "fail"),
                element("p", check.reason));
    node.append(line);
  }
  const revise = element("button", "Revise rubric");
  revise.onclick = () => {
    if (!draft) byId("edit-rubric").click();
  };
  node.append(revise);
}

function showPaper() {
  const paper = selectedPaper();
  const custom = byId("paper-choice").value === "custom";
  byId("custom-paper").hidden = !custom;
  const preview = byId("packet-text");
  preview.hidden = !paper;
  preview.textContent = paper?.text ?? "";
  const latest = savedGrades().at(-1);
  byId("human-grade").value = latest?.human_grade ?? "";
  drawAssessment(latest);
  if (latest && latest.rubric_version !== session.rubrics.length) {
    status("grade", "The rubric has changed. Regrade this paper to see the updated verdict.");
  } else {
    status("grade", "");
  }
  byId("grade").textContent = latest ? "Regrade paper" : "Submit grade and compare";
  drawRubric();
}

byId("samples").onclick = () => {
  packet.examples.forEach((example, index) => {
    byId("examples").children[index].querySelector("textarea").value = example.text;
  });
  status("learn", "Four abstracts loaded. Assign your Good and Bad labels.");
  controls();
};

byId("learn").onclick = () => action("learn", "Creating the rubric…", async () => {
  const input = {brief: packet.brief};
  if (arm === "experiment") input.examples = examples();
  const rubric = await request(arm === "control" ? "start" : "learn", input);
  session.calibration = (input.examples ?? []).map(example => ({
    paper_id: packet.examples.find(paper => paper.text === example.text)?.id ?? null,
    label: example.label
  }));
  session.rubrics.push({rubric, after_grades: 0, reason: "", saved_at: new Date().toISOString()});
  persist();
  drawRubric();
  status("learn", "Rubric ready. Grade the shared papers in order.");
});

byId("edit-rubric").onclick = () => {
  if (!savedGrades().length) return;
  draft = currentRubric().criteria.map(rule => ({...rule}));
  byId("revision-reason").value = "";
  status("rubric", "");
  drawRubric();
  byId("rules").querySelector("input").focus();
};
byId("add-criterion").onclick = () => {
  draft.push({title: "", test: "", basis: "Added by the participant."});
  drawRubric();
  byId("rules").querySelector(".rule-editor:last-child input").focus();
};
byId("cancel-revision").onclick = () => { draft = null; status("rubric", ""); drawRubric(); };
byId("save-rubric").onclick = () => action("rubric", "Saving revision…", async () => {
  const before = currentRubric();
  const original = new Map(before.criteria.map(rule => [rule.title, rule.test]));
  const criteria = draft.map(rule => {
    const title = rule.title.trim();
    const test = rule.test.trim();
    const basis = original.get(title) === test || rule.basis === "Added by the participant."
      ? rule.basis : "Revised by the participant.";
    return {title, test, basis};
  });
  if (criteria.some(rule => !rule.title || !rule.test)) throw new Error("Enter a title and pass condition for each criterion.");
  if (JSON.stringify(criteria) === JSON.stringify(before.criteria)) {
    draft = null;
    drawRubric();
    status("rubric", "No rubric changes to save.");
    return;
  }
  const rubric = await request("revise", {rubric: before, criteria});
  session.rubrics.push({rubric, after_grades: session.grades.length, after_shared_papers: distinctPapersGraded(),
                        trigger_paper_id: selectedPaper()?.id ?? null,
                        reason: byId("revision-reason").value.trim(), saved_at: new Date().toISOString()});
  draft = null;
  persist();
  drawRubric();
  status("rubric", `Saved version ${session.rubrics.length}. You can regrade the current paper.`);
  if (byId("assessment").children.length) status("grade", "The verdict below used an earlier rubric. Regrade to apply the revision.");
});

byId("paper-choice").onchange = () => {
  session.selected_paper = byId("paper-choice").value;
  persist();
  showPaper();
};
byId("human-grade").onchange = controls;
byId("target").oninput = showPaper;
fileInput(byId("target-file"), byId("target"), "grade");
byId("generate").onclick = () => action("grade", "Generating a practice paper…", async () => {
  const generated = await request("generate", {brief: packet.brief});
  byId("target").value = generated.text;
  showPaper();
  status("grade", "Generated by " + generated.model + ". Grade this as a practice paper.");
});

byId("grade").onclick = () => action("grade", "Applying the rubric…", async () => {
  const saved = {paper_id: selectedPaper()?.id ?? null, human_grade: byId("human-grade").value,
                 rubric_version: session.rubrics.length, graded_at: new Date().toISOString()};
  const text = selectedText();
  saved.assessment = await request("grade", {rubric: currentRubric(), text});
  if (saved.paper_id === null) lastPracticePaper = {text, hash: saved.assessment.paper_hash};
  session.grades.push(saved);
  session.selected_paper = byId("paper-choice").value;
  persist();
  drawAssessment(saved);
  drawRubric();
  byId("grade").textContent = "Regrade paper";
  status("grade", selectedPaper() ? `${distinctPapersGraded()} of ${packet.papers.length} shared papers graded.` : "Practice paper graded.");
});

function scale(id, low, high) {
  const select = byId(id);
  select.append(element("option", "Choose 1–7"));
  select.firstElementChild.value = "";
  for (let number = 1; number <= 7; number++) {
    const suffix = number === 1 ? " · " + low : number === 7 ? " · " + high : "";
    const option = element("option", number + suffix);
    option.value = number;
    select.append(option);
  }
}
scale("change-frequency", "Never", "Very often");
scale("alignment", "Very poorly", "Very well");
byId("participant").value = new URLSearchParams(location.search).get("participant") ?? "";

byId("survey").onsubmit = event => {
  event.preventDefault();
  if (distinctPapersGraded() !== packet?.papers.length) {
    status("survey", "Grade all the shared papers before downloading your study session.", true);
    return;
  }
  const form = Object.fromEntries(new FormData(event.currentTarget));
  const id = form.participant_id.trim();
  if (!id) {
    status("survey", "Enter the participant ID assigned by the organizer.", true);
    return;
  }
  const exported = {packet: packet.id, arm, participant_id: id, calibration: session.calibration, rubrics: session.rubrics,
                    grades: session.grades, survey: {revision_frequency: Number(form.revision_frequency),
                    perceived_alignment: Number(form.perceived_alignment), revision_trigger: form.revision_trigger.trim()}};
  const link = element("a");
  const url = URL.createObjectURL(new Blob([JSON.stringify(exported, null, 2)], {type: "application/json"}));
  link.href = url;
  link.download = `evalagent-${arm}-${id.replace(/[^a-zA-Z0-9_-]/g, "_")}.json`;
  link.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
  status("survey", "Session downloaded. Send the JSON file to the organizer.");
};

async function loadPacket() {
  const response = await fetch("/ui/pilot-papers.json");
  if (!response.ok) throw new Error("Could not load the study papers. Refresh to try again.");
  packet = await response.json();
  byId("brief").textContent = packet.brief;
  const choice = byId("paper-choice");
  for (const paper of packet.papers) {
    const option = element("option", paper.id + " · " + paper.title);
    option.value = paper.id;
    choice.append(option);
  }
  const custom = element("option", "Custom practice paper");
  custom.value = "custom";
  choice.append(custom);
  const next = packet.papers.find(paper => !session.grades.some(grade => grade.paper_id === paper.id));
  choice.value = session.selected_paper ?? next?.id ?? packet.papers[0].id;
  if (!choice.value) choice.selectedIndex = 0;
  showPaper();
}

byId("nav-" + arm).setAttribute("aria-current", "page");
byId("study-title").textContent = arm === "control" ? "Grade papers from an assignment brief" : "Grade papers from labeled examples";
byId("study-intro").textContent = arm === "control"
  ? "Start with a rubric based on the brief. Grade the shared papers and revise the rubric when you need to."
  : "Start with a rubric learned from four labeled examples. Grade the shared papers and revise the rubric when you need to.";
byId("learn").textContent = arm === "control" ? "Create rubric from brief" : "Learn rubric from examples";
if (arm === "experiment") for (let i = 1; i <= 4; i++) addExample(i);
drawRubric();
loadPacket().catch(error => status("learn", error.message, true));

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
