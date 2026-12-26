// SPDX-License-Identifier: Apache-2.0
// Companion phone app: Capture (offline outbox), Review, Ask and Report.
// Talks only to the Base that served it. The token lives in this app's localStorage.
"use strict";

const $ = (id) => document.getElementById(id);
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c]);
const icon = (name) => `<svg aria-hidden="true"><use href="#i-${name}"/></svg>`;
const TOKEN_KEY = "companionToken";
const SENT_KEY = "companionSentToday";
const HEALTH_EVERY_MS = 30000;
const TTS_KEY = "companionTtsSource";
const TTS_VOICE_KEY = "companionTtsVoice";
const TTS_VOICES_KEY = "companionTtsVoices";
const PROVISIONS_KEY = "companionProvisions";
const TYPES = [["fact", "Fact"], ["preference", "Preference"], ["decision", "Decision"], ["idea", "Idea"], ["todo", "To-do"]];
const TYPE_LABEL = Object.fromEntries(TYPES);

const state = { tab: "capture", lastTab: "capture", reachable: null, spaces: [], pendingTab: null, calendarContext: null };

function isStandalone() {
  return window.navigator.standalone === true || window.matchMedia("(display-mode: standalone)").matches;
}

async function claimPairingCode(rawCode) {
  const code = String(rawCode || "").replace(/[^a-z0-9]/gi, "").toUpperCase();
  if (!code) return { ok: false, error: "Enter the pairing code from Companion on the Mac." };
  try {
    const r = await fetch("/api/pair/claim", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ code, platform: navigator.platform || "", standalone: isStandalone() }),
    });
    const data = await r.json().catch(() => ({}));
    if (!r.ok) return { ok: false, error: data.error || "Pairing code is invalid or expired." };
    localStorage.setItem(TOKEN_KEY, data.token);
    localStorage.setItem("companionDevice", JSON.stringify(data.device || null));
    return { ok: true, device: data.device || null };
  } catch (e) {
    return { ok: false, error: "Could not reach your Mac to pair. Check your connection." };
  }
}

let helloAt = 0;
let helloInFlight = false;
async function clientHello(force = false) {
  if (!localStorage.getItem(TOKEN_KEY)) return;
  if (helloInFlight) return;
  if (!force && Date.now() - helloAt < 60000) return;
  helloInFlight = true;
  try {
    const data = await api("/api/client/hello", {
      method: "POST",
      json: { standalone: isStandalone(), platform: navigator.platform || "" },
      timeout: 8000,
    });
    helloAt = Date.now();
    if (data && data.device) localStorage.setItem("companionDevice", JSON.stringify(data.device));
  } catch (e) { /* offline; health checks handle the connection state */ }
  finally { helloInFlight = false; }
}

function when(iso) {
  if (!iso) return "";
  const d = new Date(iso);
  const today = new Date();
  const sameDay = d.toDateString() === today.toDateString();
  return sameDay
    ? d.toLocaleTimeString(undefined, { hour: "2-digit", minute: "2-digit" })
    : d.toLocaleString(undefined, { weekday: "short", day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" });
}

function note(el, message, kind = "") {
  el.textContent = message || "";
  el.className = "note" + (kind ? " " + kind : "");
}

// --- API ------------------------------------------------------------------------

class ApiError extends Error {
  constructor(message, status) { super(message); this.status = status; }
}

async function api(path, { method = "GET", json, body, timeout = 15000 } = {}) {
  const headers = { "X-Companion-Token": localStorage.getItem(TOKEN_KEY) || "" };
  const init = { method, headers };
  if (json !== undefined) { init.body = JSON.stringify(json); headers["Content-Type"] = "application/json"; }
  else if (body !== undefined) init.body = body;
  const doFetch = async (ms) => {
    const ctrl = new AbortController();
    const timer = setTimeout(() => ctrl.abort(), ms);
    try { return await fetch(path, { ...init, signal: ctrl.signal }); }
    finally { clearTimeout(timer); }
  };
  let r;
  try {
    r = await doFetch(timeout);
  } catch (e) {
    // A failed request may be a transient tunnel/Wi-Fi hiccup. Check the Base's
    // health before deciding the phone is Away; retry safe GETs once.
    const up = await fetchHealth(6000);
    if (up) {
      setReachable(true);
      if (method === "GET") {
        try { r = await doFetch(Math.min(timeout, 15000)); } catch { r = null; }
      }
    } else {
      await checkHealth({ retries: 2, retryDelay: 1000, timeout: 6000 });
    }
    if (!r) throw new ApiError("Your Mac does not answer. Check your connection.", 0);
  }
  setReachable(true);
  if (r.status === 401) {
    showToken("The token does not match. Paste it again.");
    throw new ApiError("token", 401);
  }
  const type = r.headers.get("content-type") || "";
  const data = type.includes("json") ? await r.json() : await r.blob();
  if (!r.ok) throw new ApiError((data && data.error) || r.statusText, r.status);
  return data;
}

// --- At home or away -------------------------------------------------------------

function setReachable(yes) {
  if (state.reachable === yes) return;
  state.reachable = yes;
  const el = $("reach");
  el.dataset.state = yes ? "home" : "away";
  $("reach-text").textContent = yes ? "At home" : "Away";
  if (yes) { syncOutbox(); loadProvisions(); loadVoices(); clientHello(); }
  if (["review", "ask", "search", "report"].includes(state.tab) && state.reachable !== null) showTab(state.tab, { quiet: true });
}

async function fetchHealth(timeoutMs = 8000) {
  const ctrl = new AbortController();
  const timer = setTimeout(() => ctrl.abort(), timeoutMs);
  try {
    const r = await fetch("/api/health", { signal: ctrl.signal, cache: "no-store" });
    return r.ok;
  } catch {
    return false;
  } finally {
    clearTimeout(timer);
  }
}

let healthProbeInFlight = null;
async function checkHealth({ retries = 3, retryDelay = 1200, timeout = 8000 } = {}) {
  if (healthProbeInFlight) return healthProbeInFlight;
  const run = (async () => {
    for (let i = 0; i < retries; i++) {
      if (await fetchHealth(timeout)) { setReachable(true); return true; }
      if (i < retries - 1) await new Promise((resolve) => setTimeout(resolve, retryDelay));
    }
    setReachable(false);
    return false;
  })();
  healthProbeInFlight = run;
  try { return await run; } finally { if (healthProbeInFlight === run) healthProbeInFlight = null; }
}

// --- Tabs ------------------------------------------------------------------------

const loaders = {};

function showView(id) {
  document.querySelectorAll(".view").forEach((v) => { v.hidden = v.id !== id; });
  document.querySelector(".tabs").hidden = id === "view-token";
}

function showTab(tab, { quiet = false } = {}) {
  if (!localStorage.getItem(TOKEN_KEY)) { showToken(""); return; }
  state.tab = tab;
  if (tab !== "report") state.lastTab = tab;
  document.querySelectorAll(".tabs button").forEach((b) => {
    if (b.dataset.tab === tab) b.setAttribute("aria-current", "page"); else b.removeAttribute("aria-current");
  });
  if (tab !== "capture" && state.reachable === false) {
    const name = { review: "Review", ask: "Ask", search: "Search", report: "The report" }[tab];
    $("away-title").textContent = "Not at home";
    $("away-text").textContent = `${name} needs home Wi-Fi (or Tailscale) on this phone. Capture still works: it keeps everything until you are back.`;
    showView("view-away");
    return;
  }
  const already = !$("view-" + tab).hidden;
  showView("view-" + tab);
  if (loaders[tab] && !(quiet && already)) loaders[tab]();
}

document.querySelectorAll(".tabs button").forEach((b) => b.addEventListener("click", () => showTab(b.dataset.tab)));
$("away-retry").addEventListener("click", async () => {
  $("away-retry").disabled = true;
  await checkHealth();
  $("away-retry").disabled = false;
  showTab(state.tab);
});

// --- Token -----------------------------------------------------------------------

function showToken(message) {
  note($("token-msg"), message, message ? "error" : "");
  showView("view-token");
  document.querySelectorAll(".tabs button").forEach((b) => b.removeAttribute("aria-current"));
}

$("token-form").addEventListener("submit", async (e) => {
  e.preventDefault();
  const token = $("token-input").value.replace(/\s+/g, "");
  if (!token) return;
  localStorage.setItem(TOKEN_KEY, token);
  note($("token-msg"), "Checking…");
  try {
    await api("/api/spaces", { timeout: 6000 });
  } catch (err) {
    if (err.status === 401) return;
    // Away from home: keep the token; it is checked on the next send.
  }
  $("token-input").value = "";
  showTab("capture");
});

// --- Settings: Base / Tailscale links, token, TTS choice -------------------------

function currentBaseUrl() { return location.origin + "/app/"; }
function ttsSource() { return localStorage.getItem(TTS_KEY) || "base"; }
function localTtsAvailable() {
  return !!(window.CompanionAndroid && typeof CompanionAndroid.speakLocal === "function") || ("speechSynthesis" in window);
}
function normalizeBaseUrl(raw) {
  let url = String(raw || "").trim();
  if (!url) return "";
  if (!/^https?:\/\//i.test(url)) url = "https://" + url;
  try {
    const u = new URL(url);
    if (!u.pathname || u.pathname === "/") u.pathname = "/app/";
    else if (!u.pathname.endsWith("/")) u.pathname += "/";
    return u.toString();
  } catch { return ""; }
}
function switchBase(raw) {
  const url = normalizeBaseUrl(raw);
  if (!url) { note($("settings-base"), "Enter a valid https:// address.", "error"); return; }
  if (window.CompanionAndroid && typeof CompanionAndroid.setBase === "function") { CompanionAndroid.setBase(url); return; }
  location.href = url;
}
function cachedProvisions() {
  try { return JSON.parse(localStorage.getItem(PROVISIONS_KEY) || "null"); } catch { return null; }
}
function renderProvisions(data) {
  const list = $("provision-list");
  if (!list) return;
  const current = currentBaseUrl();
  const provisions = (data && data.provisions) || [];
  list.innerHTML = provisions.map((p) => {
    const isActive = p.url && normalizeBaseUrl(p.url) === current;
    const usable = p.enabled && p.url;
    return `<button type="button" class="provision-btn${isActive ? " active" : ""}" data-url="${esc(p.url || "")}" ${usable ? "" : "disabled"}>
      <span class="prov-main"><strong>${esc(p.name)}${data.default === p.id ? ' <span class="chip space" style="padding:1px 6px;font-size:9px">default</span>' : ""}</strong>
      <small>${esc(p.url || "Not enabled")}</small></span>
      <span class="prov-action">${isActive ? "Active" : usable ? "Use →" : ""}</span>
    </button>`;
  }).join("");
}
async function loadProvisions() {
  try {
    const data = await api("/api/connectivity");
    localStorage.setItem(PROVISIONS_KEY, JSON.stringify(data));
    renderProvisions(data);
  } catch (e) { /* keep cached list */ }
}
function ttsVoice() { return localStorage.getItem(TTS_VOICE_KEY) || ""; }
function cachedVoices() {
  try { return JSON.parse(localStorage.getItem(TTS_VOICES_KEY) || "null") || { voices: [], default: "" }; }
  catch { return { voices: [], default: "" }; }
}
function syncVoicePicker() {
  const picker = $("voice-picker");
  if (!picker) return;
  const voices = cachedVoices().voices || [];
  picker.hidden = !(ttsSource() === "base" && voices.length);
}
function renderVoices(data) {
  const list = $("voice-options");
  if (!list) return;
  const voices = (data && data.voices) || [];
  const saved = ttsVoice();
  let selected = saved || (data && data.default) || "";
  if (voices.length && !voices.some((v) => v.id === selected)) {
    if (saved) localStorage.removeItem(TTS_VOICE_KEY); // stale choice: follow the Base default
    selected = (data && data.default) || voices[0].id;
  }
  list.innerHTML = voices.map((v) => `<div class="voice-row">
    <label class="tts-option"><input type="radio" name="tts-voice" value="${esc(v.id)}"${v.id === selected ? " checked" : ""}>
      <span><strong>${esc(v.name)}</strong><small>British ${esc(v.gender || "")}</small></span></label>
    <button type="button" class="quiet-btn voice-try" data-try="${esc(v.id)}">Try</button>
  </div>`).join("");
  syncVoicePicker();
}
async function loadVoices() {
  try {
    const data = await api("/api/tts");
    localStorage.setItem(TTS_VOICES_KEY, JSON.stringify(data));
    renderVoices(data);
  } catch (e) { /* keep cached list */ }
}
function openSettings() {
  $("settings-base").textContent = `Current Mac: ${currentBaseUrl()}`;
  if ($("shortcut-url")) $("shortcut-url").textContent = location.origin + "/api/shortcut/capture";
  $("settings-base-input").value = currentBaseUrl();
  $("settings-token-input").value = localStorage.getItem(TOKEN_KEY) || "";
  if ($("settings-device")) {
    let dev = null;
    try { dev = JSON.parse(localStorage.getItem("companionDevice") || "null"); } catch (e) { dev = null; }
    $("settings-device").textContent = dev && dev.name ? `This device is paired as ${dev.name}.` : "Paired with your Mac.";
  }
  document.querySelectorAll('#settings input[name="tts"]').forEach((r) => { r.checked = r.value === ttsSource(); });
  $("tts-note").textContent = localTtsAvailable()
    ? "Choose either to compare. Mac voice is a natural British voice on your Mac (Kokoro); This phone uses its built-in speech engine."
    : "Local speech is not available here; Mac voice will be used.";
  const cached = cachedProvisions();
  if (cached) renderProvisions(cached); else $("provision-list").innerHTML = "";
  renderVoices(cachedVoices());
  if (!$("settings").open) $("settings").showModal();
  if (state.reachable) { loadProvisions(); loadVoices(); loadLanguageSettings(); }
}
$("open-settings").addEventListener("click", openSettings);
$("token-settings").addEventListener("click", openSettings);
$("settings-done").addEventListener("click", () => $("settings").close());
if ($("open-report")) $("open-report").addEventListener("click", () => {
  $("settings").close();
  showTab("report");
});
if ($("report-back")) $("report-back").addEventListener("click", () => showTab(state.lastTab || "capture"));
$("provision-list").addEventListener("click", (e) => {
  const b = e.target.closest("button[data-url]");
  if (b && b.dataset.url && !b.disabled) switchBase(b.dataset.url);
});
$("settings-base-open").addEventListener("click", () => switchBase($("settings-base-input").value));
$("settings-token-save").addEventListener("click", async () => {
  const token = $("settings-token-input").value.replace(/\s+/g, "");
  if (!token) return;
  localStorage.setItem(TOKEN_KEY, token);
  $("settings").close();
  await checkHealth();
  showTab(state.tab);
});
if ($("pair-code-save")) $("pair-code-save").addEventListener("click", async () => {
  note($("pair-msg"), "Pairing…");
  const result = await claimPairingCode($("pair-code-input").value);
  if (!result.ok) { note($("pair-msg"), result.error, "error"); return; }
  $("pair-code-input").value = "";
  note($("pair-msg"), "Paired.", "ok");
  $("settings").close();
  showTab("capture");
  note($("capture-msg"), result.device ? `Paired with your Mac as ${result.device.name}.` : "Paired with your Mac.", "ok");
  await checkHealth();
  clientHello(true);
});
document.querySelectorAll('#settings input[name="tts"]').forEach((r) => r.addEventListener("change", () => {
  if (r.checked) localStorage.setItem(TTS_KEY, r.value);
  syncVoicePicker();
}));
$("voice-options").addEventListener("change", (e) => {
  const radio = e.target.closest('input[name="tts-voice"]');
  if (!radio) return;
  localStorage.setItem(TTS_VOICE_KEY, radio.value);
  note($("voice-msg"), "");
});
$("voice-options").addEventListener("click", (e) => {
  const tryBtn = e.target.closest("button[data-try]");
  if (tryBtn) previewVoice(tryBtn.dataset.try);
});
async function loadLanguageSettings() {
  try {
    const data = await api("/api/settings");
    if ($("languages-input")) $("languages-input").value = (data.languages || []).join(", ");
  } catch (e) { /* keep previous */ }
}
if ($("languages-save")) $("languages-save").addEventListener("click", async () => {
  const raw = $("languages-input").value.trim();
  const languages = raw ? raw.split(",").map((x) => x.trim()).filter(Boolean) : [];
  try {
    await api("/api/settings/languages", { method: "PUT", json: { languages } });
    note($("languages-msg"), "Saved.", "ok");
  } catch (e) { note($("languages-msg"), e.message, "error"); }
});

// --- Outbox: every Capture is stored on the phone first --------------------------

const db = new Promise((resolve, reject) => {
  if (!("indexedDB" in window)) return reject(new Error("no IndexedDB"));
  const open = indexedDB.open("companion", 1);
  open.onupgradeneeded = () => open.result.createObjectStore("outbox", { keyPath: "id" });
  open.onsuccess = () => resolve(open.result);
  open.onerror = () => reject(open.error);
});

async function store(mode, fn) {
  const d = await db;
  return new Promise((resolve, reject) => {
    const tx = d.transaction("outbox", mode);
    const req = fn(tx.objectStore("outbox"));
    tx.oncomplete = () => resolve(req && req.result);
    tx.onerror = tx.onabort = () => reject(tx.error || new Error("storage error"));
  });
}
const outboxAll = () => store("readonly", (s) => s.getAll());
const outboxPut = (item) => store("readwrite", (s) => s.put(item));
const outboxDelete = (id) => store("readwrite", (s) => s.delete(id));

function newCaptureId() {
  const rand = Array.from(crypto.getRandomValues(new Uint8Array(6)), (b) => "abcdefghijklmnopqrstuvwxyz0123456789"[b % 36]).join("");
  return `p-${Date.now()}-${rand}`;
}

function isoWithOffset(d = new Date()) {
  const pad = (n) => String(Math.abs(n)).padStart(2, "0");
  const off = -d.getTimezoneOffset();
  const sign = off >= 0 ? "+" : "-";
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}T${pad(d.getHours())}:${pad(d.getMinutes())}:${pad(d.getSeconds())}${sign}${pad(Math.trunc(off / 60))}:${pad(off % 60)}`;
}

function newCaptureRecord(item) {
  return { id: newCaptureId(), captured_at: isoWithOffset(), tries: 0, error: null, ...item };
}

async function queueCapture(record) {
  try {
    await outboxPut(record);
  } catch (e) {
    note($("capture-msg"), "This device could not store this Capture. Free some storage, then try again.", "error");
    return false;
  }
  await renderOutbox();
  return true;
}

function captureFormData(item) {
  const form = new FormData();
  form.append("capture_id", item.id);
  form.append("kind", item.kind);
  form.append("captured_at", item.captured_at);
  if (item.template && item.template !== "standard") form.append("template", item.template);
  if (item.context) form.append("context", item.context);
  if (item.kind === "text") {
    form.append("text", item.text);
  } else if (item.kind === "photo") {
    form.append("image", item.image, item.filename);
    if (item.text) form.append("text", item.text);
  } else if (item.kind === "voice") {
    form.append("audio", item.audio, item.filename);
    if (item.text) form.append("text", item.text);
  } else if (item.kind === "mixed") {
    if (item.text) form.append("text", item.text);
    for (const photo of item.images || []) form.append("images", photo.blob, photo.filename);
    if (item.audio) form.append("audio", item.audio, item.audioFilename || "capture.m4a");
  }
  return form;
}

function sentToday() {
  const saved = JSON.parse(localStorage.getItem(SENT_KEY) || "{}");
  return saved.day === new Date().toDateString() ? saved.count : 0;
}
function countSent() {
  localStorage.setItem(SENT_KEY, JSON.stringify({ day: new Date().toDateString(), count: sentToday() + 1 }));
}

let syncing = false;
async function syncOutbox() {
  if (syncing || !localStorage.getItem(TOKEN_KEY)) return;
  syncing = true;
  try {
    const items = (await outboxAll()).filter((i) => !i.error).sort((a, b) => a.id.localeCompare(b.id, "en", { numeric: true }));
    for (const item of items) {
      const form = captureFormData(item);
      try {
        await api("/api/captures", { method: "POST", body: form, timeout: 60000 });
        await outboxDelete(item.id); // "stored" and "duplicate" both mean the Base has it
        countSent();
      } catch (e) {
        if (e.status === 400 || e.status === 422) {
          await outboxPut({ ...item, error: e.message });
          continue;
        }
        break; // away, or the Base is busy: try again on the next trigger
      }
    }
  } catch (e) {
    note($("capture-msg"), "The outbox could not be read: " + e.message, "error");
  } finally {
    syncing = false;
    renderOutbox();
  }
}

function outboxPreview(item) {
  if (item.kind === "text") return item.text || "Text";
  if (item.kind === "voice") return `Voice note${item.seconds ? ` · ${item.seconds} s` : ""}`;
  if (item.kind === "photo") return item.text ? `Photo · ${item.text}` : "Photo";
  const bits = [];
  if ((item.images || []).length) bits.push(`${item.images.length} photo${item.images.length === 1 ? "" : "s"}`);
  if (item.audio) bits.push("voice note");
  if (item.text) bits.push(item.text);
  return bits.join(" · ") || "Capture";
}

async function renderOutbox() {
  let items = [];
  try { items = await outboxAll(); } catch { /* shown by syncOutbox */ }
  items.sort((a, b) => b.id.localeCompare(a.id, "en", { numeric: true }));
  const waiting = items.filter((i) => !i.error).length;
  const sent = sentToday();
  $("outbox-summary").textContent = waiting
    ? `${waiting} waiting`
    : sent ? `All sent · ${sent} today` : "All sent";
  const badge = $("tab-badge-capture");
  badge.hidden = !waiting;
  badge.textContent = waiting;
  const outBadge = $("outbox-badge");
  if (outBadge) { outBadge.hidden = !waiting; outBadge.textContent = waiting; }
  $("outbox-list").innerHTML = items.length
    ? items.map((i) => {
        const time = Number(i.id.split("-")[1]);
        const preview = outboxPreview(i);
        return `<li class="${i.error ? "rejected" : ""}" data-id="${esc(i.id)}">
          <span class="kind">${icon(i.kind === "text" ? "edit" : i.kind === "voice" ? "mic" : "photo")}</span>
          <span class="what"><div class="preview">${esc(preview)}</div>
            <div class="when">${esc(when(new Date(time).toISOString()))}${i.error ? ` · Rejected: ${esc(i.error)}` : ""}</div></span>
          ${i.error
            ? `<button type="button" class="btn quiet danger" data-act="drop">Delete</button>`
            : `<span class="state">Waiting</span>`}
        </li>`;
      }).join("")
    : `<li class="outbox-empty">Nothing waiting. Captures wait here until the phone reaches your Mac at home.</li>`;
}

$("outbox-list").addEventListener("click", async (e) => {
  const b = e.target.closest('[data-act="drop"]');
  if (!b) return;
  await outboxDelete(b.closest("li").dataset.id);
  renderOutbox();
});
$("outbox-open").addEventListener("click", () => {
  renderOutbox();
  $("outbox-sheet").showModal();
});
$("outbox-close").addEventListener("click", () => $("outbox-sheet").close());
$("outbox-sheet").addEventListener("click", (e) => { if (e.target === $("outbox-sheet")) $("outbox-sheet").close(); });

// --- Capture: unified multimodal composer -----------------------------------------

function recordingType() {
  if (!window.MediaRecorder) return null;
  if (MediaRecorder.isTypeSupported("audio/mp4")) return { mime: "audio/mp4", filename: "capture.m4a" };
  if (MediaRecorder.isTypeSupported("audio/webm")) return { mime: "audio/webm", filename: "capture.webm" };
  return { mime: "", filename: "capture.m4a" };
}

async function openMic() {
  if (!navigator.mediaDevices || !navigator.mediaDevices.getUserMedia) {
    throw new Error("This page has no microphone access. Open the app over https.");
  }
  try {
    return await navigator.mediaDevices.getUserMedia({ audio: true });
  } catch (e) {
    throw new Error("No microphone access. Allow the microphone for Companion in Settings, then open the app again.");
  }
}

function makeRecorder(stream) {
  const type = recordingType();
  const rec = new MediaRecorder(stream, type.mime ? { mimeType: type.mime } : undefined);
  const chunks = [];
  rec.ondataavailable = (e) => { if (e.data.size) chunks.push(e.data); };
  const done = new Promise((resolve) => {
    rec.onstop = () => {
      stream.getTracks().forEach((t) => t.stop());
      resolve(new Blob(chunks, { type: rec.mimeType || type.mime || "audio/mp4" }));
    };
  });
  rec.start();
  return { rec, done, filename: type.filename };
}

const pending = { photos: [], audio: null, audioUrl: null, audioFilename: "capture.m4a", audioSeconds: 0 };
const capture = { recording: null, started: 0, timer: 0, state: null, pendingItem: null, controller: null };
const STATE_ICONS = {
  offline: `<svg><use href="#i-wifi-off"/></svg>`,
  saved: `<svg><use href="#i-check"/></svg>`,
  upload: `<span class="spinner"></span>`,
};

function fmtTime(seconds) {
  const s = Math.max(0, Math.round(seconds || 0));
  return `${Math.floor(s / 60)}:${String(s % 60).padStart(2, "0")}`;
}

function hasComposerContent() {
  return !!(($("text-input") && $("text-input").value.trim()) || pending.photos.length || pending.audio);
}

function syncSaveButton() {
  const ready = hasComposerContent();
  $("text-save").disabled = !ready;
  const status = $("ready-status");
  if (status) status.hidden = !ready;
}

function bindStateButtons() {
  const stateEl = $("capture-state");
  stateEl.querySelectorAll("[data-state-act]").forEach((b) => {
    b.addEventListener("click", async () => {
      const act = b.dataset.stateAct;
      if (act === "rec-stop") return stopVoiceRecording(true);
      if (act === "rec-cancel") return stopVoiceRecording(false);
      if (act === "upload-cancel") {
        if (capture.controller) capture.controller.abort();
        capture.controller = null;
        showCaptureState(null);
        return;
      }
      if (act === "offline-remove") {
        clearComposer();
        showCaptureState(null);
        return;
      }
      if (act === "offline-save") {
        const record = capture.pendingItem;
        if (record && await queueCapture(record)) {
          clearComposer();
          showCaptureState("saved", { ...record, outbox: true });
        }
        return;
      }
      if (act === "saved-view") {
        showCaptureState(null);
        if (document.documentElement.classList.contains("app-shell")) location.href = "/review";
        else showTab("review");
        return;
      }
      if (act === "saved-again") {
        showCaptureState(null);
        syncSaveButton();
      }
    });
  });
}

function showCaptureState(mode, item = null) {
  capture.state = mode;
  capture.pendingItem = item;
  const stateEl = $("capture-state");
  const form = $("text-form");
  if (!mode) {
    stateEl.hidden = true;
    stateEl.innerHTML = "";
    stateEl.removeAttribute("data-state");
    form.hidden = false;
    syncSaveButton();
    return;
  }
  form.hidden = true;
  stateEl.hidden = false;
  stateEl.dataset.state = mode;
  if (mode === "recording") {
    stateEl.innerHTML = `<div class="state-inner state-recording">
      <div class="recording-orb"><span class="recording-ring"></span>${icon("mic")}</div>
      <div id="record-timer" class="state-timer">00:00</div>
      <button type="button" class="state-btn stop-btn" data-state-act="rec-stop"><span class="stop-square"></span>Stop</button>
      <button type="button" class="state-btn soft-btn" data-state-act="rec-cancel">Cancel</button>
    </div>`;
  } else if (mode === "uploading") {
    stateEl.innerHTML = `<div class="state-inner">
      <div class="state-icon upload-icon"><span class="spinner"></span></div>
      <div class="state-title">Uploading...</div>
      <p class="state-sub">This may take a moment</p>
      <button type="button" class="state-btn soft-btn" data-state-act="upload-cancel">Cancel</button>
    </div>`;
  } else if (mode === "offline") {
    stateEl.innerHTML = `<div class="state-inner">
      <div class="state-icon offline-icon"><svg><use href="#i-wifi-off"/></svg></div>
      <div class="state-title">You're offline</div>
      <p class="state-sub">Your capture will be saved in your outbox and sent when you're back online.</p>
      <div class="state-actions">
        <button type="button" class="state-btn soft-btn" data-state-act="offline-remove">Remove</button>
        <button type="button" class="state-btn primary-btn" data-state-act="offline-save">Save to Outbox</button>
      </div>
    </div>`;
  } else if (mode === "saved") {
    stateEl.innerHTML = `<div class="state-inner">
      <div class="state-icon saved-icon"><svg><use href="#i-check"/></svg></div>
      <div class="state-title">Saved!</div>
      <p class="state-sub">${item && item.outbox ? "Saved to outbox. It will send when you're back online." : "Your capture is ready."}</p>
      <button type="button" class="state-btn soft-btn" data-state-act="saved-view">View</button>
      <button type="button" class="state-btn ghost-btn" data-state-act="saved-again">Capture another</button>
    </div>`;
  }
  bindStateButtons();
}

function updateRecordTimer() {
  const el = $("record-timer");
  if (el) el.textContent = fmtTime((Date.now() - capture.started) / 1000);
}

async function startVoiceRecording() {
  note($("capture-msg"), "");
  if (!recordingType()) { note($("capture-msg"), "This browser cannot record. Write it down instead.", "error"); return; }
  try {
    const stream = await openMic();
    capture.started = Date.now();
    capture.recording = makeRecorder(stream);
    $("record").setAttribute("aria-pressed", "true");
    showCaptureState("recording");
    clearInterval(capture.timer);
    capture.timer = setInterval(updateRecordTimer, 250);
    updateRecordTimer();
  } catch (e) {
    note($("capture-msg"), e.message, "error");
  }
}

async function stopVoiceRecording(save) {
  clearInterval(capture.timer);
  const current = capture.recording;
  capture.recording = null;
  $("record").setAttribute("aria-pressed", "false");
  if (!current) { showCaptureState(null); return; }
  current.rec.stop();
  const blob = await current.done;
  if (!save) { showCaptureState(null); return; }
  if (blob.size < 200) {
    showCaptureState(null);
    note($("capture-msg"), "The recording was empty. Try again.", "error");
    return;
  }
  setAudioPreview(blob, current.filename, Math.max(1, Math.round((Date.now() - capture.started) / 1000)));
  showCaptureState(null);
}

function renderPhotos() {
  const wrap = $("photo-preview");
  const thumbs = $("photo-thumbs");
  if (!wrap || !thumbs) return;
  wrap.hidden = !pending.photos.length;
  thumbs.innerHTML = pending.photos.map((p, idx) =>
    `<div class="photo-tile"><img src="${p.url}" alt="Photo ${idx + 1}">
      <button type="button" class="photo-tile-remove" data-remove-photo="${idx}" aria-label="Remove photo ${idx + 1}"><svg><use href="#i-x"/></svg></button>
    </div>`).join("");
}

function addPhotoFiles(fileList) {
  const accepted = Array.from(fileList || []).filter((file) =>
    file && ((file.type || "").startsWith("image/") || /\.(jpe?g|png|webp|gif|heic|heif)$/i.test(file.name || "")));
  for (const file of accepted) {
    const ext = ((file.name || "").toLowerCase().match(/\.(jpe?g|png|webp|gif|heic|heif)$/) || [""])[0]
      || (file.type === "image/png" ? ".png" : file.type === "image/webp" ? ".webp" : ".jpg");
    pending.photos.push({ file, filename: `photo-${pending.photos.length + 1}${ext}`, url: URL.createObjectURL(file) });
  }
  renderPhotos();
  syncSaveButton();
}

function removePhoto(index) {
  const [removed] = pending.photos.splice(index, 1);
  if (removed) URL.revokeObjectURL(removed.url);
  renderPhotos();
  syncSaveButton();
}

function setAudioPreview(blob, filename, seconds) {
  if (pending.audioUrl) URL.revokeObjectURL(pending.audioUrl);
  pending.audio = blob || null;
  pending.audioUrl = blob ? URL.createObjectURL(blob) : null;
  pending.audioFilename = filename || "capture.m4a";
  pending.audioSeconds = seconds || 0;
  const player = $("audio-player");
  if (blob) {
    player.src = pending.audioUrl;
    $("audio-preview").hidden = false;
    $("audio-duration").textContent = fmtTime(seconds);
    setAudioIcon(false);
  } else {
    player.pause();
    player.removeAttribute("src");
    $("audio-preview").hidden = true;
  }
  syncSaveButton();
}

function setAudioIcon(playing) {
  const use = $("audio-play")?.querySelector("use");
  if (use) use.setAttribute("href", playing ? "#i-pause" : "#i-play");
  $("audio-play")?.setAttribute("aria-label", playing ? "Pause voice clip" : "Play voice clip");
}

function clearComposer() {
  $("text-input").value = "";
  for (const p of pending.photos) URL.revokeObjectURL(p.url);
  pending.photos = [];
  renderPhotos();
  setAudioPreview(null, "capture.m4a", 0);
  $("camera-input").value = "";
  $("gallery-input").value = "";
  syncSaveButton();
}

function buildCaptureItem() {
  const text = $("text-input").value.trim();
  const photos = pending.photos;
  const audio = pending.audio;
  if (!text && !photos.length && !audio) return null;
  const template = $("template-select") ? $("template-select").value : "standard";
  const context = state.calendarContext || undefined;
  if (!photos.length && !audio) return { kind: "text", text, template, context };
  if (photos.length === 1 && !audio) return { kind: "photo", image: photos[0].file, filename: photos[0].filename, text: text || undefined, template, context };
  if (!photos.length && audio && !text) return { kind: "voice", audio, filename: pending.audioFilename, seconds: pending.audioSeconds, template, context };
  return {
    kind: "mixed",
    text: text || undefined,
    images: photos.map((p) => ({ blob: p.file, filename: p.filename })),
    audio: audio || undefined,
    audioFilename: audio ? pending.audioFilename : undefined,
    seconds: audio ? pending.audioSeconds : undefined,
    template,
    context,
  };
}

async function submitCapture() {
  const item = buildCaptureItem();
  if (!item || capture.state) return;
  const record = newCaptureRecord(item);
  if (state.reachable === false || navigator.onLine === false) {
    showCaptureState("offline", record);
    return;
  }
  note($("capture-msg"), "");
  showCaptureState("uploading", record);
  const controller = new AbortController();
  capture.controller = controller;
  try {
    const r = await fetch("/api/captures", {
      method: "POST",
      headers: { "X-Companion-Token": localStorage.getItem(TOKEN_KEY) || "" },
      body: captureFormData(record),
      signal: controller.signal,
    });
    if (r.status === 401) {
      capture.controller = null;
      showCaptureState(null);
      showToken("That access token does not match. Paste it again.");
      return;
    }
    const data = await r.json().catch(() => ({}));
    if (!r.ok) {
      if (r.status === 400 || r.status === 422) {
        capture.controller = null;
        showCaptureState(null);
        note($("capture-msg"), data.error || "Could not save this Capture.", "error");
        return;
      }
      throw new Error(data.error || "Upload failed");
    }
    capture.controller = null;
    setReachable(true);
    countSent();
    clearComposer();
    showCaptureState("saved", record);
    await renderOutbox();
    syncOutbox();
  } catch (e) {
    capture.controller = null;
    if (e.name === "AbortError") { showCaptureState(null); return; }
    const queued = await queueCapture(record);
    if (queued) {
      clearComposer();
      showCaptureState("saved", { ...record, outbox: true });
    } else {
      showCaptureState(null);
    }
  }
}

$("record").addEventListener("click", () => {
  if (!capture.state) startVoiceRecording();
});
$("take-photo").addEventListener("click", () => $("camera-input").click());
$("pick-photo").addEventListener("click", () => $("gallery-input").click());
$("add-photo-tile")?.addEventListener("click", () => $("gallery-input").click());
for (const id of ["camera-input", "gallery-input"]) {
  $(id).addEventListener("change", () => {
    addPhotoFiles($(id).files);
    $(id).value = "";
  });
}
$("photo-thumbs")?.addEventListener("click", (e) => {
  const b = e.target.closest("[data-remove-photo]");
  if (b) removePhoto(Number(b.dataset.removePhoto));
});
$("audio-play")?.addEventListener("click", () => {
  const player = $("audio-player");
  if (!pending.audioUrl) return;
  if (player.paused) player.play().catch(() => {});
  else player.pause();
});
$("audio-player")?.addEventListener("play", () => setAudioIcon(true));
$("audio-player")?.addEventListener("pause", () => setAudioIcon(false));
$("audio-player")?.addEventListener("ended", () => setAudioIcon(false));
$("audio-remove")?.addEventListener("click", () => setAudioPreview(null, "capture.m4a", 0));

$("text-input").addEventListener("input", syncSaveButton);
$("text-form").addEventListener("submit", (e) => {
  e.preventDefault();
  submitCapture();
});

const captureCard = $("capture-card");
captureCard?.addEventListener("dragover", (e) => {
  if (e.dataTransfer && Array.from(e.dataTransfer.types || []).includes("Files")) { e.preventDefault(); captureCard.classList.add("dragging"); }
});
captureCard?.addEventListener("dragleave", () => captureCard.classList.remove("dragging"));
captureCard?.addEventListener("drop", (e) => {
  if (!e.dataTransfer || !e.dataTransfer.files.length) return;
  e.preventDefault();
  captureCard.classList.remove("dragging");
  addPhotoFiles(e.dataTransfer.files);
});
captureCard?.addEventListener("paste", (e) => {
  const files = Array.from(e.clipboardData?.items || []).map((item) => item.getAsFile()).filter(Boolean);
  if (files.length) addPhotoFiles(files);
});

async function loadTemplates() {
  try {
    const data = await api("/api/templates");
    const sel = $("template-select");
    if (!sel) return;
    const current = sel.value;
    sel.innerHTML = data.templates.map((t) => `<option value="${esc(t.id)}" title="${esc(t.description || "")}">${esc(t.name)}</option>`).join("");
    if (Array.from(sel.options).some((o) => o.value === current)) sel.value = current;
  } catch (e) { /* offline: keep Standard */ }
}

async function loadCalendarContext() {
  try {
    const data = await api("/api/calendar/now");
    const pill = $("calendar-pill");
    const chip = $("calendar-chip");
    if (data && data.context) {
      state.calendarContext = data.context;
      if (pill) pill.hidden = false;
      if (chip) chip.textContent = data.event.title + (data.suggested_space ? " → " + spaceName(data.suggested_space) : "");
    } else {
      if (pill) pill.hidden = true;
      state.calendarContext = null;
    }
  } catch (e) { state.calendarContext = null; }
}

loaders.capture = () => { renderOutbox(); syncOutbox(); loadTemplates(); loadCalendarContext(); syncSaveButton(); };

// --- Spaces -------------------------------------------------------------------------

async function loadSpaces() {
  state.spaces = (await api("/api/spaces")).spaces;
  return state.spaces;
}
const spaceName = (id) => (state.spaces.find((s) => s.id === id) || { name: id }).name;

function pickSpace(current) {
  return new Promise((resolve) => {
    const sheet = $("sheet");
    $("sheet-title").textContent = "Move to";
    $("sheet-options").innerHTML = state.spaces.map((s) =>
      `<button type="button" data-space="${esc(s.id)}" aria-current="${s.id === current}">${esc(s.name)}<span class="sub">${esc(s.kind || "")}</span></button>`).join("");
    const onClick = (e) => {
      const b = e.target.closest("[data-space]");
      if (!b) return;
      sheet.close(b.dataset.space);
    };
    $("sheet-options").addEventListener("click", onClick);
    sheet.addEventListener("close", () => {
      $("sheet-options").removeEventListener("click", onClick);
      const v = sheet.returnValue;
      resolve(v && v !== "cancel" ? v : null);
    }, { once: true });
    sheet.returnValue = "";
    sheet.showModal();
  });
}

// --- Review -------------------------------------------------------------------------

function renderItem(p) {
  const unsure = p.space === "unsure";
  const type = p.kind === "todo" ? "todo" : p.type;
  return `<article class="item" data-id="${esc(p.id)}" data-space="${esc(p.space)}" data-type="${esc(type)}">
    <p class="text">${esc(p.text)}</p>
    <div class="chips">
      <span class="chip ${unsure ? "unsure" : "space"}">${unsure ? "Unsure: no Space fits" : esc(spaceName(p.space))}</span>
      <span class="chip">${esc(TYPE_LABEL[type] || type)}</span>
      ${p.people.length ? `<span class="chip">${esc(p.people.join(", "))}</span>` : ""}
      ${p.fixes.length ? `<span class="chip fixed">Fixed: ${esc(p.fixes.join(", "))}</span>` : ""}
    </div>
    <div class="actions">
      <button type="button" class="btn primary" data-act="approve">${icon("check")}Approve</button>
      <button type="button" class="btn quiet" data-act="move">${icon("move")}Move</button>
      <button type="button" class="btn quiet" data-act="edit">${icon("edit")}Edit</button>
      <button type="button" class="btn quiet danger" data-act="delete">${icon("trash")}Delete</button>
    </div>
  </article>`;
}

function renderGroup(c) {
  const failed = c.status === "failed";
  const finishLabel = failed ? "Dismiss" : c.proposals.length > 1 ? "Approve all" : c.proposals.length ? "" : "Done";
  const attachments = c.attachments || [];
  const images = attachments.filter((a) => a.kind === "image");
  const audio = attachments.find((a) => a.kind === "audio");
  const kindLabel = { voice: "Voice", photo: "Photo", text: "Typed", mixed: "Mixed" }[c.kind] || c.kind;
  return `<section class="capture-group" data-capture="${esc(c.capture_id)}">
    <div class="group-head"><strong>${esc(when(c.captured_at))}</strong><span>${kindLabel}</span></div>
    ${c.summary ? `<p class="capture-summary">${esc(c.summary)}</p>` : ""}
    ${failed ? `<div class="failed">Processing failed after ${c.attempts} tries: ${esc(c.failure_reason)}. The raw Capture is kept on your Mac.</div>` : ""}
    ${c.photo ? `<img class="capture-photo" data-src="${esc(c.photo)}" alt="Photo">` : ""}
    ${images.length ? `<div class="review-media-grid">${images.map((a) => `<img class="capture-photo" data-src="${esc(a.url)}" alt="Photo">`).join("")}</div>` : ""}
    ${audio ? `<div class="muted photo-note">Voice note attached · ${esc(audio.filename || "audio")}</div>` : ""}
    ${(c.kind === "photo" || c.kind === "mixed") && c.note ? `<p class="muted photo-note">Note: ${esc(c.note)}</p>` : ""}
    ${c.transcript ? `<details class="said"><summary>${c.kind === "photo" ? "What the photo says" : "What you said"}</summary><p>${esc(c.transcript)}</p></details>` : ""}
    ${c.proposals.map(renderItem).join("")}
    ${!failed && !c.proposals.length ? `<p class="muted">Nothing worth keeping in this Capture.</p>` : ""}
    <div class="group-foot">
      <button type="button" class="link-btn" data-act="sooner">Wanted this sooner</button>
      ${finishLabel ? `<button type="button" class="btn quiet" data-act="all">${finishLabel}</button>` : ""}
    </div>
  </section>`;
}

async function loadReviewPhotos() {
  for (const img of document.querySelectorAll("#review-list img[data-src]")) {
    if (img.dataset.loading) continue;
    img.dataset.loading = "1";
    try {
      const blob = await api(img.dataset.src);
      img.src = URL.createObjectURL(blob);
    } catch (e) {
      img.alt = "Photo could not load";
      if (e.status !== 401) note($("review-msg"), e.message, "error");
    }
  }
}

async function loadReview() {
  note($("review-msg"), "Loading…");
  try {
    await loadSpaces();
    const data = await api("/api/review");
    const items = data.captures.reduce((n, c) => n + c.proposals.length, 0);
    $("review-list").innerHTML = data.captures.length
      ? data.captures.slice().reverse().map(renderGroup).join("")
      : `<div class="done-state">${icon("check")}<p>Nothing to review.</p></div>`;
    loadReviewPhotos();
    note($("review-msg"), data.captures.length ? `${items} ${items === 1 ? "item" : "items"} from ${data.captures.length} ${data.captures.length === 1 ? "Capture" : "Captures"}` : "");
    const badge = $("tab-badge-review");
    badge.hidden = !items;
    badge.textContent = items;
  } catch (e) {
    if (e.status !== 401) note($("review-msg"), e.message, "error");
  }
}
loaders.review = loadReview;
$("review-reload").addEventListener("click", loadReview);

async function review(body) {
  return api("/api/review/actions", { method: "POST", json: body });
}

function openEditor(article, proposal) {
  const text = article.querySelector(".text").textContent;
  const box = document.createElement("div");
  box.className = "edit-box";
  box.innerHTML = `<label class="sr-only" for="edit-${esc(proposal)}">Text</label>
    <textarea id="edit-${esc(proposal)}" rows="3">${esc(text)}</textarea>
    <label class="sr-only" for="type-${esc(proposal)}">Type</label>
    <select id="type-${esc(proposal)}">${TYPES.map(([v, l]) => `<option value="${v}">${l}</option>`).join("")}</select>
    <div class="edit-row"><button type="button" class="btn quiet" data-act="cancel-edit">Cancel</button>
    <button type="button" class="btn primary" data-act="save-edit">Save and approve</button></div>`;
  box.querySelector("select").value = article.dataset.type;
  article.querySelector(".text").hidden = true;
  article.querySelector(".actions").hidden = true;
  article.querySelector(".chips").after(box);
  box.querySelector("textarea").focus();
}

$("review-list").addEventListener("click", async (e) => {
  const b = e.target.closest("button[data-act]");
  if (!b) return;
  const group = b.closest("[data-capture]");
  const article = b.closest("[data-id]");
  const id = article && article.dataset.id;
  const act = b.dataset.act;
  if (act === "edit") return openEditor(article, id);
  if (act === "cancel-edit") { article.querySelector(".edit-box").remove(); article.querySelector(".text").hidden = false; article.querySelector(".actions").hidden = false; return; }
  b.disabled = true;
  try {
    if (act === "approve") await review({ action: "approve", proposal_id: id });
    else if (act === "delete") await review({ action: "delete", proposal_id: id });
    else if (act === "all") await review({ action: "approve_all", capture_id: group.dataset.capture });
    else if (act === "move") {
      const space = await pickSpace(article.dataset.space);
      if (!space) { b.disabled = false; return; }
      if (space !== article.dataset.space) await review({ action: "move", proposal_id: id, space });
      await review({ action: "approve", proposal_id: id });
    } else if (act === "save-edit") {
      const text = article.querySelector(".edit-box textarea").value.trim();
      const type = article.querySelector(".edit-box select").value;
      if (!text) { b.disabled = false; return; }
      const before = article.querySelector(".text").textContent.trim();
      if (text !== before || type !== article.dataset.type) {
        await review({ action: "edit", proposal_id: id, text: text !== before ? text : undefined, type: type !== article.dataset.type ? type : undefined });
      }
      await review({ action: "approve", proposal_id: id });
    } else if (act === "sooner") {
      await api(`/api/captures/${encodeURIComponent(group.dataset.capture)}/wanted-sooner`, { method: "POST" });
      b.textContent = "Noted: wanted sooner";
      return;
    }
    await loadReview();
  } catch (err) {
    b.disabled = false;
    if (err.status !== 401) note($("review-msg"), err.message, "error");
  }
});

// --- Ask ----------------------------------------------------------------------------

const ask = { conversation: null, busy: false, held: null };
// One audio element, unlocked inside a tap, so iOS lets it play the answer later.
const player = new Audio();
const SILENT_WAV = "data:audio/wav;base64,UklGRiQAAABXQVZFZm10IBAAAAABAAEAQB8AAIA+AAACABAAZGF0YQAAAAA=";
function unlockAudio() {
  player.src = SILENT_WAV;
  player.play().catch(() => {});
}

function newConversation() {
  ask.conversation = crypto.randomUUID ? crypto.randomUUID() : newCaptureId();
  $("turns").innerHTML = "";
}

function setAskEnabled() {
  const ready = !!$("space").value && !ask.busy;
  $("question").disabled = !$("space").value;
  $("ask-send").disabled = !ready || !$("question").value.trim();
  $("hold-talk").disabled = !ready;
  $("new-conv").disabled = !$("space").value;
}

async function loadAsk() {
  try {
    await loadSpaces();
    const current = $("space").value;
    $("space").innerHTML = '<option value="">Pick a Space…</option>' +
      '<option value="all">All Spaces</option>' +
      state.spaces.filter((s) => s.id !== "unsure").map((s) => `<option value="${esc(s.id)}">${esc(s.name)}</option>`).join("");
    $("space").value = current;
    note($("ask-msg"), current ? "" : "Pick a Space to ask about.");
    setAskEnabled();
  } catch (e) {
    if (e.status !== 401) note($("ask-msg"), e.message, "error");
  }
}
loaders.ask = loadAsk;

async function preload() {
  newConversation();
  setAskEnabled();
  if (!$("space").value) return;
  note($("ask-msg"), "Reading this Space…");
  try {
    await api("/api/ask/preload", { method: "POST", json: { space_id: $("space").value, conversation_id: ask.conversation } });
    note($("ask-msg"), "Ready.", "ok");
  } catch (e) {
    if (e.status !== 401) note($("ask-msg"), e.message, "error");
  }
}
$("space").addEventListener("change", preload);
$("new-conv").addEventListener("click", preload);

function addBubble(cls, html) {
  const li = document.createElement("li");
  li.className = cls;
  li.innerHTML = html;
  $("turns").appendChild(li);
  li.scrollIntoView({ behavior: "smooth", block: "end" });
  return li;
}

function renderAnswer(li, result) {
  li.classList.remove("thinking");
  const used = result.memories_used.length
    ? `<details><summary>${result.memories_used.length} ${result.memories_used.length === 1 ? "Memory" : "Memories"} used</summary><ul>${
        result.memories_used.map((m) => `<li>${esc(m.text)}</li>`).join("")}</ul></details>`
    : `<span>No Memories used</span>`;
  li.innerHTML = `<div class="bubble" lang="${esc(result.language)}">${esc(result.answer)}</div>
    <div class="turn-meta"><button type="button" class="link-btn" data-helped="${esc(result.ask_id)}">This helped</button>${used}</div>`;
  if (result.truncated) {
    li.querySelector(".turn-meta").insertAdjacentHTML("beforeend",
      `<span>Only the newest ${result.memories_in_prefix} of ${result.memories_in_space} Memories fit.</span>`);
  }
  li.scrollIntoView({ behavior: "smooth", block: "end" });
}

async function sendAsk({ question = null, audio = null, filename = "question.m4a" }) {
  const mode = audio ? "spoken" : "typed";
  ask.busy = true;
  setAskEnabled();
  const qLi = question ? addBubble("turn-q", `<div class="bubble">${esc(question)}</div>`) : addBubble("turn-q", `<div class="bubble">…</div>`);
  const aLi = addBubble("turn-a thinking", `<div class="bubble"><span class="thinking-dots"><span></span><span></span><span></span></span>${mode === "spoken" ? "Listening and thinking" : "Thinking"}</div>`);
  const form = new FormData();
  form.append("space_id", $("space").value);
  form.append("conversation_id", ask.conversation);
  form.append("channel", "phone");
  form.append("mode", mode);
  if (question) form.append("question", question);
  if (audio) form.append("audio", audio, filename);
  try {
    const result = await api("/api/ask", { method: "POST", body: form, timeout: 180000 });
    qLi.querySelector(".bubble").textContent = result.question;
    renderAnswer(aLi, result);
    note($("ask-msg"), "");
    if (mode === "spoken") speak(result.answer, result.language);
    return true;
  } catch (e) {
    aLi.remove();
    if (!question) qLi.remove();
    if (e.status !== 401) note($("ask-msg"), e.message, "error");
    return false;
  } finally {
    ask.busy = false;
    setAskEnabled();
  }
}

$("question").addEventListener("input", () => {
  const q = $("question");
  q.style.height = "auto";
  q.style.height = Math.min(q.scrollHeight + 2, 140) + "px";
  setAskEnabled();
});
$("ask-form").addEventListener("submit", async (e) => {
  e.preventDefault();
  const q = $("question").value.trim();
  if (!q || ask.busy || !$("space").value) return;
  $("question").value = "";
  $("question").style.height = "auto";
  if (!(await sendAsk({ question: q }))) $("question").value = q;
});

// Hold to talk: press starts the recording, release sends it.
const talk = $("hold-talk");
talk.addEventListener("contextmenu", (e) => e.preventDefault());
talk.addEventListener("pointerdown", async (e) => {
  if (talk.disabled || ask.held) return;
  e.preventDefault();
  stopSpeaking();
  unlockAudio();
  ask.held = { pending: true, cancelled: false };
  talk.classList.add("held");
  note($("ask-msg"), "Listening… release to send.");
  try {
    const stream = await openMic();
    if (!ask.held || ask.held.cancelled) { stream.getTracks().forEach((t) => t.stop()); return; }
    ask.held = { ...makeRecorder(stream), started: Date.now() };
  } catch (err) {
    ask.held = null;
    talk.classList.remove("held");
    note($("ask-msg"), err.message, "error");
  }
});
async function release() {
  const held = ask.held;
  if (!held) return;
  ask.held = null;
  talk.classList.remove("held");
  if (held.pending) { held.cancelled = true; note($("ask-msg"), "Hold the button while you speak."); return; }
  held.rec.stop();
  const blob = await held.done;
  if (Date.now() - held.started < 600 || blob.size < 200) { note($("ask-msg"), "Hold the button while you speak."); return; }
  note($("ask-msg"), "");
  sendAsk({ audio: blob, filename: held.filename.replace("capture", "question") });
}
talk.addEventListener("pointerup", release);
talk.addEventListener("pointercancel", release);
talk.addEventListener("pointerleave", release);

// Spoken answers: one sentence at a time, the next fetched while one plays.
let speaking = 0;
function splitSentences(text) {
  return (text.match(/[^.!?…]+[.!?…]+["')\]]*|[^.!?…]+$/g) || [text]).map((s) => s.trim()).filter(Boolean);
}
function plainForSpeech(text) {
  return String(text || "")
    .replace(/!?\[([^\]]*)\]\([^)]*\)/g, "$1")
    .replace(/https?:\/\/\S+/g, "")
    .replace(/[*_`#~]+/g, "")
    .replace(/^\s*[-•]\s+/gm, "")
    .replace(/\s+/g, " ")
    .trim();
}
async function fetchSpeech(text, language) {
  const body = { text, language };
  const voice = ttsVoice();
  if (voice) body.voice = voice;
  try {
    return await api("/api/speak", { method: "POST", json: body, timeout: 30000 });
  } catch (e) {
    if (voice && e.status === 422) {
      // The Base no longer offers that voice: fall back to its default voice.
      return api("/api/speak", { method: "POST", json: { text, language }, timeout: 30000 }).catch(() => null);
    }
    return null;
  }
}
async function previewVoice(voiceId) {
  const msg = $("voice-msg");
  note(msg, "Trying voice…");
  stopSpeaking();
  unlockAudio();
  const sample = "It sounds like something is on your plate. What's the matter?";
  try {
    const blob = await api("/api/speak", { method: "POST", json: { text: sample, language: "en", voice: voiceId }, timeout: 30000 });
    const url = URL.createObjectURL(blob);
    player.onended = player.onerror = () => URL.revokeObjectURL(url);
    player.src = url;
    await player.play();
    note(msg, "");
  } catch (e) {
    if (e.status !== 401) note(msg, e.message || "Could not play a sample.", "error");
  }
}
function play(blob, run) {
  return new Promise((resolve) => {
    if (!blob || run !== speaking) return resolve();
    const url = URL.createObjectURL(blob);
    player.onended = player.onerror = () => { URL.revokeObjectURL(url); resolve(); };
    player.src = url;
    player.play().catch(() => resolve());
  });
}
function localSpeak(text, language) {
  if (window.CompanionAndroid && typeof CompanionAndroid.speakLocal === "function") {
    CompanionAndroid.speakLocal(text, language || "en");
    return true;
  }
  if ("speechSynthesis" in window) {
    speechSynthesis.cancel();
    const u = new SpeechSynthesisUtterance(text);
    u.lang = language === "de" ? "de-DE" : language === "en" ? "en-US" : (language || "en");
    speechSynthesis.speak(u);
    return true;
  }
  return false;
}
function localStop() {
  if (window.CompanionAndroid && typeof CompanionAndroid.stopLocal === "function") CompanionAndroid.stopLocal();
  if ("speechSynthesis" in window) speechSynthesis.cancel();
}
async function speak(text, language) {
  const plain = plainForSpeech(text);
  if (!plain) return;
  if (ttsSource() === "local" && localSpeak(plain, language)) { speaking++; return; }
  const run = ++speaking;
  const sentences = splitSentences(plain);
  let current = fetchSpeech(sentences[0], language);
  for (let i = 0; i < sentences.length && run === speaking; i++) {
    const next = i + 1 < sentences.length ? fetchSpeech(sentences[i + 1], language) : null;
    await play(await current, run);
    current = next;
  }
}
function stopSpeaking() {
  speaking++;
  player.pause();
  localStop();
}
$("turns").addEventListener("click", async (e) => {
  const helped = e.target.closest("[data-helped]");
  if (helped) {
    helped.disabled = true;
    try {
      await api(`/api/ask/${encodeURIComponent(helped.dataset.helped)}/helped`, { method: "POST" });
      helped.textContent = "Noted: this helped";
    } catch (err) {
      helped.disabled = false;
      if (err.status !== 401) note($("ask-msg"), err.message, "error");
    }
    return;
  }
  if (e.target.closest(".turn-a .bubble")) stopSpeaking();
});

// --- Search -------------------------------------------------------------------------

async function runSearch() {
  const q = $("search-input").value.trim();
  const box = $("search-results");
  if (!q) { box.innerHTML = ""; note($("search-msg"), ""); return; }
  note($("search-msg"), "Searching…");
  try {
    const data = await api("/api/search?q=" + encodeURIComponent(q));
    note($("search-msg"), data.results.length ? `${data.results.length} result${data.results.length === 1 ? "" : "s"}` : "Nothing found.");
    box.innerHTML = data.results.map((r) => {
      const label = r.kind === "memory" ? (TYPE_LABEL[r.type] || "Memory")
        : r.kind === "todo" ? (r.done ? "To-do done" : "To-do")
        : `${r.capture_kind === "voice" ? "Voice" : r.capture_kind === "photo" ? "Photo" : "Text"} capture`;
      const where = r.space_name ? `<span>${esc(r.space_name)}</span>` : "";
      return `<article class="search-result"><div class="text">${esc(r.text)}</div>
        <div class="meta"><span class="chip">${esc(label)}</span>${where}</div></article>`;
    }).join("");
  } catch (e) {
    if (e.status !== 401) note($("search-msg"), e.message, "error");
  }
}
$("search-form").addEventListener("submit", (e) => { e.preventDefault(); runSearch(); });
loaders.search = () => { if ($("search-input").value.trim()) runSearch(); };

// --- Report -------------------------------------------------------------------------

async function loadReport() {
  const start = $("report-start").value;
  note($("report-msg"), "Loading…");
  try {
    const r = await api("/api/report" + (start ? `?start=${start}` : ""));
    $("report-start").value = r.start;
    $("verdict").textContent = r.verdict.text;
    const cell = (label, w) => `<div class="week ${w.pass ? "pass" : "fail"}">
      <div class="label">${label}</div><div class="value">${esc(w.display)}</div><div class="target">${esc(w.threshold)}</div></div>`;
    $("checks").innerHTML = r.checks.map((c) => `<section class="check">
      <h3>${esc(c.name)}</h3><p class="q">${esc(c.question)}</p>
      <div class="weeks">${cell("Week 1", c.weeks[0])}${cell("Week 2", c.weeks[1])}${cell("Overall", c.overall)}</div>
    </section>`).join("");
    note($("report-msg"), `${r.start} to ${r.end}`);
  } catch (e) {
    if (e.status === 422) {
      $("verdict").textContent = "";
      $("checks").innerHTML = "";
      note($("report-msg"), "Pick day 1 of the 14 days to see the numbers.");
    } else if (e.status !== 401) note($("report-msg"), e.message, "error");
  }
}
loaders.report = loadReport;
$("report-form").addEventListener("submit", (e) => { e.preventDefault(); loadReport(); });

// --- Start --------------------------------------------------------------------------

if ("serviceWorker" in navigator) {
  const hadController = !!navigator.serviceWorker.controller;
  let refreshing = false;
  navigator.serviceWorker.addEventListener("controllerchange", () => {
    if (!hadController || refreshing) return;
    refreshing = true;
    if (document.visibilityState === "visible") location.reload();
  });
  navigator.serviceWorker.register("/app/sw.js", { scope: "/app/" }).catch(() => {});
}
document.addEventListener("visibilitychange", () => {
  if (document.visibilityState === "visible") { checkHealth({ retries: 2 }); syncOutbox(); clientHello(); }
});
window.addEventListener("online", () => { checkHealth({ retries: 2 }); syncOutbox(); });
let healthTimer = null;
function scheduleHealthCheck() {
  clearTimeout(healthTimer);
  const away = state.reachable === false;
  const delay = away ? 4000 : HEALTH_EVERY_MS;
  healthTimer = setTimeout(async () => {
    if (document.visibilityState === "visible") {
      await checkHealth({ retries: away ? 1 : 2, retryDelay: 1000, timeout: 7000 });
      if (state.reachable) syncOutbox();
    }
    scheduleHealthCheck();
  }, delay);
}

// --- Home Screen hint on iPhone Safari ----------------------------------------------
(function () {
  const hint = $("install-hint");
  const standalone = isStandalone();
  const ios = /iPhone|iPad|iPod/.test(navigator.userAgent || "");
  const dismissed = localStorage.getItem("companionInstallHintDismissed") === "1";
  if (hint && ios && !standalone && !dismissed) hint.hidden = false;
  if ($("install-hint-close")) {
    $("install-hint-close").addEventListener("click", () => {
      localStorage.setItem("companionInstallHintDismissed", "1");
      $("install-hint").hidden = true;
    });
  }
})();

db.catch(() => note($("capture-msg"), "This browser cannot store Captures offline. Open the app from the Home Screen over https.", "error"));
function takePairingCodeFromURL() {
  const hash = new URLSearchParams(location.hash.replace(/^#/, ""));
  const query = new URLSearchParams(location.search);
  const code = hash.get("pair") || query.get("pair");
  if (!code) return "";
  const clean = new URLSearchParams(location.search);
  clean.delete("pair");
  const qs = clean.toString();
  history.replaceState(null, "", location.pathname + (qs ? "?" + qs : ""));
  return code;
}

async function initApp() {
  const pairCode = takePairingCodeFromURL();
  let pairError = "";
  if (pairCode) {
    const result = await claimPairingCode(pairCode);
    if (result.ok) {
      showTab("capture");
      const ios = /iPhone|iPad|iPod/.test(navigator.userAgent || "");
      const pretty = pairCode.length === 8 ? `${pairCode.replace(/[^a-z0-9]/gi, "").toUpperCase().slice(0, 4)}-${pairCode.replace(/[^a-z0-9]/gi, "").toUpperCase().slice(4, 8)}` : pairCode;
      const message = ios && !isStandalone()
        ? `Paired. After Add to Home Screen, if the app asks for a code use ${pretty} in Settings → Pairing code.`
        : (result.device ? `Paired with your Mac as ${result.device.name}.` : "Paired with your Mac.");
      note($("capture-msg"), message, "ok");
      checkHealth();
      scheduleHealthCheck();
      clientHello(true);
      return;
    }
    pairError = result.error;
    if (!localStorage.getItem(TOKEN_KEY)) {
      showToken(pairError);
      checkHealth();
      scheduleHealthCheck();
      return;
    }
  }
  const query = new URLSearchParams(location.search);
  const requestedTab = query.get("tab");
  const initialTab = ["capture", "review", "ask", "search", "report"].includes(requestedTab) ? requestedTab : "capture";
  const sharedText = ["title", "text", "url"].map((k) => query.get(k)).filter(Boolean).join("\n\n").trim();
  if (localStorage.getItem(TOKEN_KEY)) {
    showTab(sharedText ? "capture" : initialTab);
    if (sharedText && $("text-input")) { $("text-input").value = sharedText; syncSaveButton(); }
    if (query.get("settings") === "1") setTimeout(openSettings, 0);
    if (query.get("outbox") === "1") setTimeout(() => $("outbox-open").click(), 0);
    if (pairError) { showTab("capture"); note($("capture-msg"), pairError, "error"); }
  } else showToken("");
  checkHealth();
  scheduleHealthCheck();
  clientHello();
}
initApp();
