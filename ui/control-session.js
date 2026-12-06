"use strict";

const hostedControl = document.body.dataset.hosted === "true";
const controlStorageKey = "evalagent.control.v1";
let controlSession = {};
let controlQueue = Promise.resolve();

if (hostedControl) {
  try {
    controlSession = JSON.parse(sessionStorage.getItem(controlStorageKey)) || {};
  } catch (_) {}
}

async function controlRequest(path, data) {
  const url = (hostedControl ? "/api/control" : "/api") + path;
  const input = hostedControl ? {session: controlSession, input: data || {}} : data;
  const response = await fetch(url, input === undefined ? {} : {
    method: "POST",
    headers: {"Content-Type": "application/json"},
    body: JSON.stringify(input)
  });
  const payload = await response.json().catch(() => ({}));
  if (!response.ok) throw new Error(payload.error || payload.data?.error || `Request failed (${response.status}).`);
  if (!hostedControl) return payload;
  controlSession = payload.session;
  try { sessionStorage.setItem(controlStorageKey, JSON.stringify(controlSession)); } catch (_) {}
  return payload.data;
}

function api(path, data) {
  if (!hostedControl) return controlRequest(path, data);
  // Commit each response before the next request reads the browser's session.
  const request = controlQueue.then(() => controlRequest(path, data));
  controlQueue = request.catch(() => {});
  return request;
}

let processing = false;

async function runHostedAssertions(onProgress) {
  if (!hostedControl || processing || controlSession.status !== "implementing") return;
  processing = true;
  try {
    while (controlSession.status === "implementing") {
      await api("/implement-step");
      onProgress(controlSession);
    }
  } catch (error) {
    controlSession = {...controlSession, status: "error", error: error.message};
    try { sessionStorage.setItem(controlStorageKey, JSON.stringify(controlSession)); } catch (_) {}
    onProgress(controlSession);
  } finally {
    processing = false;
  }
}
