// Explainer Buddy Studio: Live Tutor, Video Studio, Library, Settings, Help in one window.
const $ = (id) => document.getElementById(id);
const el = (tag, cls, text) => { const e = document.createElement(tag); if (cls) e.className = cls; if (text != null) e.textContent = text; return e; };
const params = new URLSearchParams(location.search);
let base = "";

async function api(path, { method = "GET", body, form } = {}) {
  const opts = { method };
  if (form) opts.body = form;
  else if (body !== undefined) { opts.body = JSON.stringify(body); opts.headers = { "Content-Type": "application/json" }; }
  const r = await fetch(base + path, opts);
  if (!r.ok) {
    let msg = r.statusText;
    try { const j = await r.json(); msg = typeof j.detail === "string" ? j.detail : JSON.stringify(j.detail); } catch {}
    throw new Error(msg);
  }
  return r.json();
}

let toastTimer;
function toast(text, err = false) {
  const t = $("toast"); t.textContent = text; t.className = "toast on" + (err ? " err" : "");
  clearTimeout(toastTimer); toastTimer = setTimeout(() => t.className = "toast", err ? 6000 : 2600);
}

// Small dialog. Returns the typed text (or true for a confirm), or null if cancelled.
function modal({ title, value, text, ok = "OK", danger = false }) {
  return new Promise((resolve) => {
    $("mTitle").textContent = title;
    $("mText").textContent = text || "";
    const input = $("mInput");
    input.classList.toggle("hidden", value === undefined);
    input.value = value ?? "";
    $("mOk").textContent = ok;
    $("mOk").className = danger ? "danger" : "primary";
    $("modal").classList.remove("hidden");
    if (value !== undefined) setTimeout(() => { input.focus(); input.select(); }, 30);
    const done = (v) => { $("modal").classList.add("hidden"); $("mOk").onclick = $("mCancel").onclick = input.onkeydown = null; resolve(v); };
    $("mOk").onclick = () => done(value === undefined ? true : input.value.trim() || null);
    $("mCancel").onclick = () => done(null);
    input.onkeydown = (e) => { if (e.key === "Enter") $("mOk").click(); if (e.key === "Escape") done(null); };
  });
}

const fmtDur = (s) => s ? `${Math.floor(s / 60)}:${String(Math.round(s % 60)).padStart(2, "0")}` : "";
const fmtDate = (t) => t ? new Date(t * 1000).toLocaleDateString(undefined, { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" }) : "";

// ================================================================ navigation
let view = "";
function show(v) {
  if (v === "history") v = "library";
  if (v === "type") { v = "studio"; newVideo(); setTimeout(() => $("prompt").focus(), 50); }
  view = v;
  document.querySelectorAll(".tab").forEach(t => t.classList.toggle("on", t.dataset.view === v));
  document.querySelectorAll(".view").forEach(s => s.classList.toggle("on", s.id === "view-" + v));
  if (v === "library") loadLibrary();
  if (v === "live") loadLive();
  if (v === "settings") loadSettings();
}
document.querySelectorAll(".tab").forEach(t => t.onclick = () => show(t.dataset.view));
window.addEventListener("focus", () => { if (view === "live") loadLive(); if (view === "library") loadLibrary(); });

// ================================================================ health
async function checkHealth() {
  const h = $("health");
  try {
    const r = await api("/health");
    if (!r.api) { r.ok = false; r.problems = ["An old version of the app is still running. Quit it (right-click the bubble → Quit) and open it again."]; }
    h.className = "health " + (r.ok ? "ok" : "bad");
    h.querySelector("span").textContent = r.ok ? "Ready" : r.problems[0];
    $("problems").innerHTML = "";
    if (!r.ok) r.problems.forEach(p => $("problems").appendChild(el("div", "", "⚠ " + p)));
  } catch {
    h.className = "health bad"; h.querySelector("span").textContent = "Starting up…";
  }
}
$("health").onclick = () => show("settings");

// ================================================================ LIVE TUTOR
async function loadLive() {
  loadScreenStatus($("perm"));
  let items = [];
  try { items = await api("/live"); } catch { return; }
  $("liveCount").textContent = items.length ? `(${items.length})` : "";
  const box = $("liveList"); box.innerHTML = "";
  if (!items.length) box.appendChild(el("div", "empty", "Nothing yet. Ask me about something on your screen!"));
  for (const it of items) {
    const c = el("div", "card");
    const th = el("div", "thumb");
    if (it.screen_url) th.style.backgroundImage = `url("${base + it.screen_url}")`; else th.textContent = "🖥️";
    th.appendChild(el("span", "kind", `${it.steps} steps`));
    c.appendChild(th);
    const b = el("div", "body");
    b.appendChild(el("div", "t", it.title || it.question));
    b.appendChild(el("div", "q", `“${it.question}” · ${fmtDate(it.created)}`));
    c.appendChild(b);
    const d = el("details"); d.appendChild(el("summary", "", "What I said")); d.appendChild(el("p", "", it.transcript));
    c.appendChild(d);
    const a = el("div", "acts");
    const mk = el("button", "", "🎬 Make video");
    mk.title = "Turn this explanation into a video: the screenshot, my cursor, the marks and my voice";
    mk.disabled = !it.screen_url;
    mk.onclick = async () => {
      mk.disabled = true;
      try { const j = await api(`/live/${it.id}/video`, { method: "POST", body: {} }); show("studio"); openJob(j.id); }
      catch (e) { toast(e.message, true); mk.disabled = false; }
    };
    th.onclick = () => mk.click();
    const del = el("button", "danger", "🗑");
    del.title = "Delete";
    del.onclick = async () => {
      if (!await modal({ title: "Delete this explanation?", text: it.question, ok: "Delete", danger: true })) return;
      try { await api(`/live/${it.id}`, { method: "DELETE" }); c.remove(); } catch (e) { toast(e.message, true); }
    };
    const pr = el("button", "", "✏️ Practice");
    pr.title = "Get a similar problem to try yourself";
    pr.onclick = () => practice(it, pr);
    a.append(mk, pr, el("div", "grow"), del);
    c.appendChild(a);
    box.appendChild(c);
  }
}
$("liveAsk").onclick = () => window.buddy.liveAsk("");
const sendLive = () => { const t = $("liveText").value.trim(); if (t) { window.buddy.liveAsk(t); $("liveText").value = ""; } };
$("liveSend").onclick = sendLive;
$("liveText").addEventListener("keydown", (e) => { if (e.key === "Enter") sendLive(); });

async function practice(it, btn) {
  btn.disabled = true; btn.textContent = "Thinking…";
  try {
    const p = await api(`/live/${it.id}/practice`, { method: "POST" });
    showPractice(p);
  } catch (e) { toast(e.message, true); }
  btn.disabled = false; btn.textContent = "✏️ Practice";
}
function showPractice(p) {
  const m = $("modal");
  $("mTitle").textContent = "✏️ Try this one yourself";
  $("mInput").classList.add("hidden");
  const t = $("mText"); t.innerHTML = ""; t.className = "mtext practice";
  t.appendChild(el("div", "pp", p.problem));
  const hint = el("p", "hidden", "💡 " + p.hint);
  const sol = el("div", "hidden");
  const ol = el("ol"); (p.steps || []).forEach(x => ol.appendChild(el("li", "", x)));
  sol.append(ol, el("div", "ans", "Answer: " + p.answer));
  t.append(hint, sol);
  $("mCancel").textContent = "💡 Hint";
  $("mOk").textContent = "Show solution"; $("mOk").className = "primary";
  m.classList.remove("hidden");
  const close = () => { m.classList.add("hidden"); t.className = "mtext"; $("mCancel").textContent = "Cancel"; $("mOk").onclick = $("mCancel").onclick = null; };
  $("mCancel").onclick = () => {
    if (hint.classList.contains("hidden")) { hint.classList.remove("hidden"); $("mCancel").textContent = "Close"; }
    else close();
  };
  $("mOk").onclick = () => {
    if (sol.classList.contains("hidden")) { sol.classList.remove("hidden"); hint.classList.remove("hidden"); $("mOk").textContent = "Done"; $("mCancel").textContent = "Close"; }
    else close();
  };
}

async function loadScreenStatus(box) {
  let s;
  try { s = await window.buddy.screenStatus(); } catch { return; }
  box.innerHTML = "";
  const row = (ok, title, okText, fixText) => {
    const r = el("div", "row");
    r.appendChild(el("span", ok ? "ok" : "warn", ok ? "✓" : "⚠"));
    const t = el("div"); t.appendChild(el("b", "", title + ": "));
    t.appendChild(document.createTextNode(ok ? okText : fixText));
    r.appendChild(t); box.appendChild(r);
  };
  if (!s.wayland) { row(true, "Screen", "I can see your screen directly.", ""); return; }
  row(s.screenshot, "Silent screenshots", "allowed, no dialog when you ask.",
      "not set up, so your computer asks which screen to share. To fix, run ./enable-screen-features.sh in the app folder once.");
  row(s.follow, "Cursor follows your mouse", "on.",
      "off. The same script installs a tiny GNOME extension for this; log out and back in after running it.");
}

// ================================================================ VIDEO STUDIO
let job = null, jobId = null, edit = [], dirty = false, pollTimer = null, lastJson = "";
const autoRender = new Set();
let current = 0, playing = false, waitingFor = -1, lastReply = null, followUp = null;
const video = $("video");
const WORKING = ["listening", "planning", "drawing"];
const STATUS = {
  listening: ["Listening to your question…", "Turning your voice into words."],
  checking: ["Double-checking the facts…", "Re-checking every number and writing a quiz for the end."],
  planning: ["Planning the lesson…", "Working out what to teach and how to draw it. About 15 seconds."],
  drawing: ["Drawing the animation…", "Each scene is drawn and narrated just for you."],
};
const STATUS_LABEL = { listening: "listening", planning: "planning", planned: "plan ready", drawing: "drawing",
                       done: "done", error: "error", reply: "answer" };

function newVideo() {
  followUp = job && job.status === "done" && job.kind === "video" ? job : null;
  stopPlayer();
  jobId = null; job = null; edit = []; dirty = false; lastJson = "";
  clearTimeout(pollTimer);
  $("project").classList.add("hidden");
  $("compose").classList.remove("hidden");
  $("recentWrap").classList.remove("hidden");
  loadRecent();
  const fu = $("followUp");
  if (fu) fu.remove();
  if (followUp) {
    const l = el("label", "fu"); l.id = "followUp";
    const cb = el("input"); cb.type = "checkbox"; cb.checked = true; cb.id = "followUpCb";
    l.append(cb, document.createTextNode(` Follow up on “${followUp.title}”`));
    l.style.cssText = "flex-direction:row;align-items:center;gap:6px;color:#c9c3bf;font-size:13px";
    $("compose").querySelector(".opts").prepend(l);
  }
}
$("newBtn").onclick = () => { newVideo(); $("prompt").focus(); };

async function createVideo(auto) {
  const text = $("prompt").value.trim();
  if (!text) { $("prompt").focus(); toast("Type or say what the video should explain."); return; }
  const body = { text, level: $("optLevel").value.trim(), length: $("optLength").value, voice: $("optVoice").value };
  if (followUp && $("followUpCb")?.checked) body.previous_job_id = followUp.id;
  $("planBtn").disabled = $("makeBtn").disabled = true;
  try {
    const j = await api("/plan", { method: "POST", body });
    if (auto) autoRender.add(j.id);
    $("prompt").value = "";
    openJob(j.id);
  } catch (e) { toast(e.message, true); }
  finally { $("planBtn").disabled = $("makeBtn").disabled = false; }
}
$("planBtn").onclick = () => createVideo(false);
$("makeBtn").onclick = () => createVideo(true);
$("prompt").addEventListener("keydown", (e) => { if (e.key === "Enter" && (e.ctrlKey || e.metaKey)) createVideo(true); });

// Dictation: speak the prompt, then edit it.
const dictation = new Recorder();
$("dictate").onclick = async () => {
  const b = $("dictate");
  if (!dictation.recording) {
    try { await dictation.start(); } catch { toast("I can't reach the microphone.", true); return; }
    b.classList.add("rec"); b.textContent = "■"; b.title = "Done talking";
  } else {
    const audio = await dictation.stop();
    if (dictation.peak === 0) { b.classList.remove("rec"); b.textContent = "🎤"; b.title = "Say it instead"; toast(MUTED_MIC_TIP, true); return; }
    b.classList.remove("rec"); b.textContent = "…"; b.disabled = true;
    try {
      const fd = new FormData(); fd.append("audio", audio, "dictation.webm");
      const { text } = await api("/transcribe", { method: "POST", form: fd });
      if (text) $("prompt").value = ($("prompt").value.trim() + " " + text).trim();
      else toast("I didn't catch that. Try again closer to the mic?");
    } catch (e) { toast(e.message, true); }
    b.textContent = "🎤"; b.disabled = false; b.title = "Say it instead";
  }
};

function openJob(id) {
  if (id !== jobId) { stopPlayer(); current = 0; dirty = false; lastJson = ""; $("quiz").classList.add("hidden"); }
  jobId = id;
  $("compose").classList.add("hidden");
  $("recentWrap").classList.add("hidden");
  $("project").classList.remove("hidden");
  if (view !== "studio") show("studio");
  poll();
}

async function poll() {
  clearTimeout(pollTimer);
  if (!jobId) return;
  const id = jobId;
  let j;
  try { j = await api(`/jobs/${id}`); }
  catch (e) {
    if (id !== jobId) return;
    if (/not found/i.test(e.message)) { toast("That video was deleted."); newVideo(); return; }
    pollTimer = setTimeout(poll, 3000); return;
  }
  if (id !== jobId) return;
  const json = JSON.stringify(j);
  const working = j.busy || WORKING.includes(j.status);
  if (json !== lastJson) {
    lastJson = json; job = j;
    if (!dirty || working) edit = j.scenes.map(s => ({ ...s }));
    if (working) dirty = false;
    renderJob();
  }
  if (j.status === "planned" && !j.busy && autoRender.has(j.id)) { autoRender.delete(j.id); drawVideo(); return; }
  if (working) pollTimer = setTimeout(poll, 1500);
}

const locked = () => !job || job.busy || WORKING.includes(job.status) || job.kind === "screen";

function renderJob() {
  const j = job;
  if (document.activeElement !== $("pTitle")) $("pTitle").value = j.title || "";
  $("pTitle").disabled = !j.title;
  $("pQuestion").textContent = j.question ? `“${j.question}”` : "";
  const chip = $("pStatus");
  const st = j.busy && j.status !== "drawing" ? "drawing" : j.status;
  chip.textContent = STATUS_LABEL[st] || st; chip.className = "chip " + st;
  const hasVideo = !!j.video_url;
  $("exportBtn").disabled = !hasVideo || j.busy;
  $("quizBtn").classList.toggle("hidden", !(j.quiz?.length && j.status === "done"));
  const ready = j.scenes.filter(s => s.status === "ready");
  $("pInfo").textContent = j.scenes.length
    ? `${j.scenes.length} scene${j.scenes.length > 1 ? "s" : ""} · ${ready.length} drawn` + (ready.length ? ` · ${fmtDur(ready.reduce((a, s) => a + (s.duration || 0), 0))}` : "")
    : "";
  $("playBtn").disabled = !ready.length;
  renderPlan(); renderScenes(); renderBars(); updateCover(); updateButtons();
  if (waitingFor >= 0 && j.scenes[waitingFor] && ["ready", "failed"].includes(j.scenes[waitingFor].status)) playScene(waitingFor);
}

function renderPlan() {
  const p = job.plan || {};
  const box = $("planBody"); box.innerHTML = "";
  $("planInfo").classList.toggle("hidden", !(p.outline?.length || p.key_ideas?.length));
  if (p.level) { const x = el("p"); x.append(el("b", "", "Level: "), document.createTextNode(p.level)); box.appendChild(x); }
  for (const [k, label] of [["outline", "Outline"], ["key_ideas", "Key ideas"]]) {
    if (!p[k]?.length) continue;
    box.appendChild(el("p", "", "")).appendChild(el("b", "", label));
    const ul = el("ul"); p[k].forEach(t => ul.appendChild(el("li", "", t))); box.appendChild(ul);
  }
  for (const [k, label] of [["worked_example", "Worked example: "], ["misconception", "Common mistake: "]]) {
    if (!p[k]) continue;
    const x = el("p"); x.append(el("b", "", label), document.createTextNode(p[k])); box.appendChild(x);
  }
  if (p.corrections?.length) {
    box.appendChild(el("p", "", "")).appendChild(el("b", "", "✓ Fixed by the fact check"));
    const ul = el("ul"); p.corrections.forEach(t => ul.appendChild(el("li", "", t))); box.appendChild(ul);
  } else if (p.corrections) box.appendChild(el("p", "", "✓ Facts double-checked: no mistakes found."));
}

function serverScene(sid) { return job.scenes.find(s => s.sid === sid); }
function needsDrawing(s) {
  const o = s.sid && serverScene(s.sid);
  return !o || o.status !== "ready" || o.narration !== s.narration.trim() || o.visual !== s.visual.trim();
}

function renderScenes() {
  const list = $("scenes"); list.innerHTML = "";
  const lock = locked();
  const screen = job.kind === "screen";
  $("addScene").classList.toggle("hidden", lock);
  edit.forEach((s, i) => {
    const o = s.sid ? serverScene(s.sid) : null;
    const li = el("li", "scene" + (i === current && playing ? " cur" : ""));
    const n = el("div", "n", String(i + 1));
    if (!lock) {
      const mv = el("div", "mv");
      const up = el("button", "", "▲"), dn = el("button", "", "▼");
      up.title = "Move up"; dn.title = "Move down";
      up.disabled = i === 0; dn.disabled = i === edit.length - 1;
      up.onclick = () => { [edit[i - 1], edit[i]] = [edit[i], edit[i - 1]]; markDirty(true); };
      dn.onclick = () => { [edit[i + 1], edit[i]] = [edit[i], edit[i + 1]]; markDirty(true); };
      mv.append(up, dn); n.appendChild(mv);
    }
    const mid = el("div");
    for (const [k, label] of [["narration", "🗣 What I say"], ["visual", "🎨 What is drawn"]]) {
      if (screen && k === "visual") continue;
      const f = el("div", "f");
      f.appendChild(el("label", "", label));
      const ta = el("textarea"); ta.value = s[k] || ""; ta.disabled = lock;
      ta.rows = k === "narration" ? 3 : 2;
      ta.oninput = () => { s[k] = ta.value; markDirty(false); };
      f.appendChild(ta); mid.appendChild(f);
    }
    const side = el("div", "side2");
    const mini = el("div", "mini");
    if (o?.status === "ready" && o.url) {
      const v = el("video"); v.src = base + o.url + `#t=${((o.duration || 4) * 0.45).toFixed(1)}`; v.preload = "metadata"; v.muted = true;
      mini.append(v, el("span", "play", "▶"));
      mini.onclick = () => playScene(i);
    } else mini.textContent = o?.status === "drawing" ? "Drawing…" : o?.status === "failed" ? "Couldn't draw" : "Not drawn yet";
    const chipSt = o ? (needsDrawing(s) && o.status === "ready" ? "draft" : o.status) : "draft";
    const chip = el("span", "chip " + chipSt, o && chipSt !== "draft" ? o.status : (o ? "changed" : "new"));
    chip.style.alignSelf = "flex-start";
    side.append(mini, chip);
    if (!lock) {
      if (o && ["ready", "failed"].includes(o.status) && !needsDrawing(s) || o?.status === "failed") {
        const r = el("div", "redo");
        const inp = el("input"); inp.placeholder = "What should change?";
        const b = el("button", "", "↻ Redo"); b.title = "Draw this scene again, with your change";
        b.onclick = () => redo(s.sid, inp.value);
        inp.onkeydown = (e) => { if (e.key === "Enter") b.click(); };
        r.append(inp, b); side.appendChild(r);
      }
      const del = el("button", "danger", "✕ Remove");
      del.disabled = edit.length < 2;
      del.onclick = () => { edit.splice(i, 1); markDirty(true); };
      side.appendChild(del);
    }
    li.append(n, mid, side);
    list.appendChild(li);
  });
}

function markDirty(structural) {
  dirty = true;
  if (structural) { renderScenes(); renderBars(); }
  updateButtons();
}

function updateButtons() {
  const lock = locked();
  const todo = edit.filter(needsDrawing).length;
  const r = $("renderBtn");
  r.classList.toggle("hidden", job?.kind === "screen");
  $("saveBtn").classList.toggle("hidden", !dirty || lock);
  $("dirtyNote").textContent = dirty && !lock ? "Unsaved changes" : "";
  if (job?.busy || WORKING.includes(job?.status)) { r.disabled = true; r.textContent = job.status === "planning" || job.status === "listening" ? "Planning…" : "Drawing…"; return; }
  if (todo) { r.disabled = false; r.textContent = `🎬 Draw ${todo === edit.length ? "video" : todo + " scene" + (todo > 1 ? "s" : "")}`; }
  else if (dirty) { r.disabled = false; r.textContent = "🎬 Save & re-join"; }
  else { r.disabled = true; r.textContent = "✓ Up to date"; }
}

function planPayload() {
  return { title: $("pTitle").value.trim() || job.title,
           scenes: edit.map(s => ({ sid: s.sid, narration: s.narration, visual: s.visual })) };
}
async function savePlan() {
  if (edit.some(s => !s.narration.trim())) throw new Error("Every scene needs some words. Remove empty scenes first.");
  const j = await api(`/jobs/${jobId}/plan`, { method: "PUT", body: planPayload() });
  dirty = false; lastJson = ""; job = j; edit = j.scenes.map(s => ({ ...s }));
  renderJob();
  return j;
}
$("saveBtn").onclick = async () => { try { await savePlan(); toast("Plan saved"); poll(); } catch (e) { toast(e.message, true); } };

async function drawVideo() {
  try {
    let j = job;
    if (dirty) j = await savePlan();
    if (j.scenes.some(s => s.status !== "ready")) await api(`/jobs/${jobId}/render`, { method: "POST" });
    lastJson = ""; poll();
  } catch (e) { toast(e.message, true); poll(); }
}
$("renderBtn").onclick = drawVideo;

async function redo(sid, instruction) {
  try {
    if (dirty) await savePlan();
    await api(`/jobs/${jobId}/scenes/${sid}/redo`, { method: "POST", body: { instruction } });
    toast("Redrawing that scene…");
    lastJson = ""; poll();
  } catch (e) { toast(e.message, true); }
}

$("addScene").onclick = () => {
  edit.push({ sid: null, narration: "", visual: "" });
  markDirty(true);
  const tas = $("scenes").querySelectorAll("textarea");
  tas[tas.length - 2]?.focus();
};

async function saveTitle() {
  const t = $("pTitle").value.trim();
  if (!job || !t || t === job.title) return;
  try { job = await api(`/jobs/${jobId}`, { method: "PATCH", body: { title: t } }); toast("Renamed"); } catch (e) { toast(e.message, true); }
}
$("pTitle").addEventListener("change", saveTitle);
$("pTitle").addEventListener("keydown", (e) => { if (e.key === "Enter") e.target.blur(); });

async function exportFile(id, title, ext) {
  const r = await window.buddy.saveFile(id, title, ext);
  if (r.ok) toast("Saved to " + r.path);
  else if (!r.canceled) toast("Couldn't save: " + r.error, true);
}
$("exportBtn").onclick = (e) => { e.stopPropagation(); $("exportMenu").classList.toggle("hidden"); };
document.addEventListener("click", () => $("exportMenu").classList.add("hidden"));
$("exportMenu").querySelectorAll("button").forEach(b => b.onclick = async () => {
  $("exportMenu").classList.add("hidden");
  if (b.dataset.ext === "mp4c") toast("Adding captions to the picture… this takes a moment");
  await exportFile(jobId, job.title, b.dataset.ext);
});

// ---- player: plays the scene clips in order, so you can watch while the rest is drawn ----
function stopPlayer() {
  playing = false; waitingFor = -1;
  video.pause(); video.removeAttribute("src"); video.load();
  $("subtitle").textContent = "";
}

function cover(msg, sub = "", kind = "") {
  const c = $("cover");
  c.className = "cover " + kind;
  $("msg").textContent = msg; $("sub").textContent = sub;
}
function hideCover() { $("cover").className = "cover hidden"; }

function updateCover() {
  const j = job;
  if (playing) return hideCover();
  if (j.status === "error" && !j.scenes.some(s => s.status === "ready")) return cover("Oops, something went wrong.", j.error || "", "err still");
  if (j.status === "reply") {
    cover(j.reply || "", "That one didn't need a video. Ask something you'd like to learn!", "still");
    if (j.reply_url && lastReply !== j.id) { lastReply = j.id; new Audio(base + j.reply_url).play().catch(() => {}); }
    return;
  }
  if (!j.scenes.length) return cover(...(j.stage === "checking" ? STATUS.checking : STATUS[j.status] || STATUS.planning));
  if (waitingFor >= 0) return cover(`Drawing scene ${waitingFor + 1} of ${j.scenes.length}…`, "Almost there! It starts as soon as it's drawn.");
  const first = j.scenes.findIndex(s => s.status === "ready");
  if (first >= 0) {
    if (!video.src) { video.src = base + j.scenes[first].url + `#t=${((j.scenes[first].duration || 4) * 0.45).toFixed(1)}`; current = first; }
    return hideCover();
  }
  if (j.status === "drawing" || j.busy) return cover(...STATUS.drawing);
  cover("Your lesson plan is ready.", "Read the scenes below and change anything you like, then press 🎬 Draw video.", "still");
}

function renderBars() {
  const box = $("bars"); box.innerHTML = "";
  if (!job) return;
  edit.forEach((s, i) => {
    const o = s.sid ? serverScene(s.sid) : null;
    const st = o?.status || "draft";
    const d = el("div", "bar " + (i === current && playing ? "playing" : st));
    d.title = `Scene ${i + 1}: ${s.narration.slice(0, 80)}`;
    d.onclick = () => playScene(i);
    box.appendChild(d);
  });
}

function playScene(i) {
  if (!job) return;
  const s = edit[i];
  const o = s?.sid ? serverScene(s.sid) : null;
  if (!s) { playing = false; $("subtitle").textContent = ""; renderBars(); renderScenes(); updateCover(); return; }
  current = i;
  if (o?.status === "failed" || (!o && !locked())) return playScene(i + 1);
  if (o?.status !== "ready") {
    if (job.busy || WORKING.includes(job.status)) { playing = false; waitingFor = i; video.pause(); updateCover(); renderBars(); return; }
    return playScene(i + 1);
  }
  waitingFor = -1; playing = true;
  hideCover();
  video.src = base + o.url;
  setCaptions(o.narration);
  video.play().catch(() => {});
  $("playBtn").textContent = "⏸ Pause";
  renderBars(); renderScenes();
}
video.addEventListener("ended", () => {
  const last = current + 1 >= edit.length;
  playScene(current + 1);
  if (last && job?.quiz?.length && job.status === "done" && !job.quiz_score) startQuiz();   // check understanding
});

// ---- quiz at the end of a lesson ----
function startQuiz() {
  const qs = job.quiz, box = $("quiz");
  let i = 0, score = 0;
  box.classList.remove("hidden");
  box.scrollIntoView({ behavior: "smooth", block: "center" });
  const step = () => {
    box.innerHTML = "";
    if (i >= qs.length) {
      box.appendChild(el("h3", "", `You got ${score} of ${qs.length}! ${score === qs.length ? "🎉" : score ? "👍" : ""}`));
      box.appendChild(el("p", "why", score === qs.length ? "You've really got this."
        : "Watch the scenes again, or make a follow-up video about the part that was tricky."));
      const b = el("div", "qbtns"), again = el("button", "", "Try again"), close = el("button", "", "Close");
      again.onclick = () => { i = 0; score = 0; step(); };
      close.onclick = () => box.classList.add("hidden");
      b.append(again, close); box.appendChild(b);
      api(`/jobs/${jobId}/quiz`, { method: "POST", body: { score, total: qs.length } })
        .then(j => { job.quiz_score = j.quiz_score; }).catch(() => {});
      return;
    }
    const q = qs[i];
    box.append(el("h3", "", "📝 Quick check"), el("div", "qn", `Question ${i + 1} of ${qs.length}`), el("div", "qq", q.question));
    const ch = el("div", "choices"); box.appendChild(ch);
    const skip = el("div", "qbtns"), close = el("button", "", "Close");
    close.onclick = () => box.classList.add("hidden");
    skip.appendChild(close); box.appendChild(skip);
    q.choices.forEach((c, k) => {
      const b = el("button", "", c);
      b.onclick = () => {
        if (ch.dataset.done) return;
        ch.dataset.done = "1";
        if (k === q.answer) score++;
        b.classList.add(k === q.answer ? "right" : "wrong");
        ch.children[q.answer].classList.add("right");
        box.insertBefore(el("div", "why", (k === q.answer ? "✓ Right! " : "Not quite. ") + q.why), skip);
        const next = el("button", "primary", i + 1 < qs.length ? "Next →" : "See score");
        next.onclick = () => { i++; step(); };
        skip.appendChild(next);
      };
      ch.appendChild(b);
    });

  };
  step();
}
$("quizBtn").onclick = startQuiz;

// Captions: one sentence at a time, timed by word count (same as the exported subtitles).
let cues = [], ccOn = localStorage.getItem("cc") !== "off";
function setCaptions(text) {
  const parts = text.split(/(?<=[.!?])\s+/).filter(Boolean);
  const words = parts.map(p => p.split(/\s+/).length), total = words.reduce((a, b) => a + b, 0) || 1;
  let acc = 0;
  cues = parts.map((p, i) => { const c = { start: acc / total, text: p }; acc += words[i]; return c; });
  $("subtitle").textContent = "";
}
video.addEventListener("timeupdate", () => {
  if (!playing || !ccOn || !cues.length || !video.duration) { $("subtitle").textContent = ""; return; }
  const f = video.currentTime / video.duration;
  const c = [...cues].reverse().find(c => c.start <= f + 0.01);
  if ($("subtitle").textContent !== (c?.text || "")) $("subtitle").textContent = c?.text || "";
});
$("ccBtn").onclick = () => {
  ccOn = !ccOn; localStorage.setItem("cc", ccOn ? "on" : "off");
  $("ccBtn").classList.toggle("off", !ccOn);
  if (!ccOn) $("subtitle").textContent = "";
};
$("ccBtn").classList.toggle("off", !ccOn);
video.addEventListener("pause", () => { if (!video.ended) $("playBtn").textContent = "▶ Play"; });
video.addEventListener("play", () => { $("playBtn").textContent = "⏸ Pause"; });
$("playBtn").onclick = () => {
  if (playing && !video.paused) video.pause();
  else if (playing && video.paused) video.play();
  else playScene(current >= 0 && current < edit.length ? current : 0);
};
$("stage").onclick = (e) => { if (e.target === video) $("playBtn").click(); };

// ================================================================ LIBRARY
let libFilter = "all", libItems = [];
async function loadLibrary() {
  try { libItems = await api("/library"); } catch { libItems = []; }
  drawLibrary();
  drawProgress();
}
function drawLibrary() {
  const q = $("search").value.trim().toLowerCase();
  const box = $("libList"); box.innerHTML = "";
  const items = libItems.filter(v => (libFilter === "all" || v.kind === libFilter) &&
    (!q || (v.title + " " + v.question).toLowerCase().includes(q)));
  if (!items.length) box.appendChild(el("div", "empty", libItems.length ? "Nothing matches." : "No videos yet. Make one in the Video Studio, or turn a screen explanation into one."));
  items.forEach(v => box.appendChild(libCard(v)));
}

function drawProgress() {
  const box = $("progress"); box.innerHTML = "";
  if (!libItems.length) return;
  const stat = (n, label, cls = "") => { const d = el("div", "stat " + cls); d.append(el("b", "", n), el("span", "", label)); return d; };
  const done = libItems.filter(v => v.status === "done");
  const quizzed = libItems.filter(v => v.quiz_score);
  const right = quizzed.reduce((a, v) => a + v.quiz_score[0], 0), asked = quizzed.reduce((a, v) => a + v.quiz_score[1], 0);
  const mins = Math.round(done.reduce((a, v) => a + (v.duration || 0), 0) / 60);
  box.append(stat(String(done.length), "videos made"), stat(`${mins} min`, "of lessons"),
             stat(asked ? `${Math.round(100 * right / asked)}%` : "–", asked ? `quiz score (${quizzed.length} quizzes)` : "take a quiz after a video"));
  const weak = quizzed.filter(v => v.quiz_score[0] < v.quiz_score[1] * 0.67);
  const untried = done.filter(v => v.quiz && !v.quiz_score).slice(0, 3);
  if (weak.length || untried.length) {
    const r = stat("", "", "review");
    r.firstChild.textContent = weak.length ? "Worth reviewing" : "Quizzes waiting";
    for (const v of (weak.length ? weak : untried).slice(0, 4)) {
      const a = el("a", "", (weak.length ? `↻ ${v.title} (${v.quiz_score[0]}/${v.quiz_score[1]})` : `📝 ${v.title}`));
      a.onclick = () => openJob(v.id);
      r.appendChild(a);
    }
    box.appendChild(r);
  }
}

function libCard(v) {
    const c = el("div", "card");
    const th = el("div", "thumb");
    if (v.thumb_url) th.style.backgroundImage = `url("${base + v.thumb_url}")`;
    else th.textContent = v.status === "planned" ? "📝" : v.status === "error" ? "⚠" : "🎬";
    th.appendChild(el("span", "kind", v.kind === "screen" ? "🖥️ Screen" : "🎬 Lesson"));
    if (v.quiz_score) th.appendChild(el("span", "score", `📝 ${v.quiz_score[0]}/${v.quiz_score[1]}`));
    if (v.duration && v.status === "done") th.appendChild(el("span", "dur", fmtDur(v.duration)));
    th.onclick = () => openJob(v.id);
    c.appendChild(th);
    const b = el("div", "body");
    b.appendChild(el("div", "t", v.title));
    const status = v.status === "done" ? "" : ` · ${STATUS_LABEL[v.status] || v.status}`;
    b.appendChild(el("div", "q", fmtDate(v.created) + status));
    b.title = v.question;
    c.appendChild(b);
    const a = el("div", "acts");
    const open = el("button", "", "Open"); open.onclick = () => openJob(v.id);
    const ren = el("button", "", "✎"); ren.title = "Rename";
    ren.onclick = async () => {
      const t = await modal({ title: "Rename video", value: v.title, ok: "Rename" });
      if (!t) return;
      try { await api(`/jobs/${v.id}`, { method: "PATCH", body: { title: t } }); if (view === "library") loadLibrary(); else loadRecent(); } catch (e) { toast(e.message, true); }
    };
    const ex = el("button", "", "⬇"); ex.title = "Export MP4"; ex.disabled = !v.video_url;
    ex.onclick = () => exportFile(v.id, v.title, "mp4");
    const del = el("button", "danger", "🗑"); del.title = "Delete";
    del.onclick = async () => {
      if (!await modal({ title: "Delete this video?", text: `“${v.title}” and all its scenes will be deleted.`, ok: "Delete", danger: true })) return;
      try {
        await api(`/jobs/${v.id}`, { method: "DELETE" });
        if (jobId === v.id) newVideo();
        if (view === "library") loadLibrary(); else loadRecent();
      } catch (e) { toast(e.message, true); }
    };
    a.append(open, ren, ex, el("div", "grow"), del);
    c.appendChild(a);
    return c;
}
$("search").addEventListener("input", drawLibrary);
document.querySelectorAll("#filter button").forEach(b => b.onclick = () => {
  libFilter = b.dataset.f;
  document.querySelectorAll("#filter button").forEach(x => x.classList.toggle("on", x === b));
  drawLibrary();
});

async function loadRecent() {
  let items = [];
  try { items = (await api("/library")).slice(0, 6); } catch {}
  const box = $("recentList"); box.innerHTML = "";
  $("recentHead").classList.toggle("hidden", !items.length);
  items.forEach(v => box.appendChild(libCard(v)));
}

// ================================================================ SETTINGS
let settings = null, voiceTimer = null;
async function loadSettings() {
  checkHealth();
  loadScreenStatus($("screenStatus"));
  try { settings = await api("/settings"); } catch { return; }
  document.querySelectorAll("[data-key]").forEach(f => {
    const k = f.dataset.key, v = settings.values[k] ?? "";
    if (f.tagName === "SELECT") {
      f.innerHTML = "";
      (settings.choices[k] || [v]).forEach(c => { const o = el("option", "", c); o.value = c; f.appendChild(o); });
      f.value = v;
    } else if (f.type === "password") {
      f.value = ""; f.placeholder = v ? `saved (${v.slice(-4)}), leave empty to keep` : (f.id === "sGemini" ? "paste a key from aistudio.google.com/apikey" : "optional");
    } else f.value = v;
  });
  loadVoices();
  loadMics();
}
$("sSave").onclick = async () => {
  const body = {};
  document.querySelectorAll("[data-key]").forEach(f => {
    if (f.type === "password" && !f.value.trim()) return;
    body[f.dataset.key] = f.value.trim() || ({ STUDENT_LEVEL: "auto", LANGUAGE_NAME: "English" }[f.dataset.key] ?? f.value);
  });
  try { await api("/settings", { method: "PUT", body }); toast("Settings saved"); loadSettings(); }
  catch (e) { toast(e.message, true); }
};

async function loadVoices() {
  let vs = [];
  try { vs = await api("/voices"); } catch { return; }
  const box = $("voices"); box.innerHTML = "";
  const lang = (settings?.values.LANGUAGE_NAME || "English").toLowerCase();
  const groups = [["kokoro", "Natural voices (Kokoro): one 120 MB download for all of them"], ["piper", "Standard voices (Piper): about 60 MB each"]];
  let kokoroBtn = false;
  for (const [engine, label] of groups) {
    box.appendChild(el("div", "vgroup", label));
    for (const v of vs.filter(v => v.engine === engine)) {
      const r = el("div", "voice" + (v.current ? " cur" : ""));
      if (v.language.toLowerCase() !== lang && !v.current) r.style.opacity = ".55";
      const nm = el("div", "nm", v.label); nm.appendChild(el("small", "", v.name));
      r.append(el("span", "lang", v.language), nm);
      if (v.installed) {
        const t = el("button", "", "▶"); t.title = "Listen";
        t.onclick = () => new Audio(`${base}/speak?voice=${encodeURIComponent(v.name)}&text=${encodeURIComponent(SAMPLE[v.language] || SAMPLE.English)}`).play();
        r.appendChild(t);
        if (v.current) r.appendChild(el("span", "chip ready", "✓ default"));
        else {
          const u = el("button", "", "Make default");
          u.onclick = async () => { try { await api("/settings", { method: "PUT", body: { PIPER_VOICE: v.name } }); settings = await api("/settings"); loadVoices(); toast("Voice changed"); } catch (e) { toast(e.message, true); } };
          r.appendChild(u);
        }
      } else if (v.state === "downloading") r.appendChild(el("span", "chip drawing", "Downloading…"));
      else if (engine === "kokoro" && kokoroBtn) r.appendChild(el("span", "muted", "in the same download"));
      else {
        if (v.state) r.appendChild(el("span", "chip error", "failed"));
        const d = el("button", "", engine === "kokoro" ? "⬇ Download all (120 MB)" : "⬇ Download");
        d.onclick = async () => { await api(`/voices/${encodeURIComponent(v.name)}/download`, { method: "POST" }); loadVoices(); };
        r.appendChild(d);
        if (engine === "kokoro") kokoroBtn = true;
      }
      box.appendChild(r);
    }
  }
  fillVoiceSelect(vs);
  clearTimeout(voiceTimer);
  if (vs.some(v => v.state === "downloading")) voiceTimer = setTimeout(loadVoices, 2500);
}
const SAMPLE = {
  English: "Hi! I'm your explainer buddy. Let's figure this out together.",
  Hindi: "नमस्ते! मैं आपका दोस्त हूँ। चलो इसे साथ में समझते हैं।",
  Spanish: "¡Hola! Soy tu compañero. Vamos a entenderlo juntos.",
  French: "Salut ! Je suis ton copain. Comprenons-le ensemble.",
  German: "Hallo! Ich bin dein Lernbuddy. Lass es uns gemeinsam verstehen.",
  Italian: "Ciao! Sono il tuo amico. Capiamolo insieme.",
  Portuguese: "Olá! Eu sou seu amigo. Vamos entender isso juntos.",
};

// ---- microphone: pick one and see that it hears you ----
async function loadMics() {
  const sel = $("micSel");
  let devs = [];
  try { devs = (await navigator.mediaDevices.enumerateDevices()).filter(d => d.kind === "audioinput"); } catch {}
  sel.innerHTML = "";
  const d = el("option", "", "System default"); d.value = ""; sel.appendChild(d);
  devs.filter(x => x.deviceId && x.deviceId !== "default").forEach((x, i) => {
    const o = el("option", "", x.label || `Microphone ${i + 1}`); o.value = x.deviceId; sel.appendChild(o);
  });
  const cur = localStorage.getItem("micId") || "";
  sel.value = [...sel.options].some(o => o.value === cur) ? cur : "";
}
$("micSel").onchange = () => { localStorage.setItem("micId", $("micSel").value); toast("Microphone saved"); };
const micRec = new Recorder();
$("micTest").onclick = async () => {
  if (micRec.recording) return;
  $("micNote").textContent = "Say something…";
  try { await micRec.start(l => { $("micLevel").style.width = Math.min(100, l * 160) + "%"; }); }
  catch { $("micNote").textContent = "I can't open this microphone."; return; }
  loadMics();   // device names appear once the mic is allowed
  setTimeout(async () => {
    await micRec.stop();
    $("micLevel").style.width = "0";
    $("micNote").textContent = micRec.peak === 0 ? "🔇 Total silence: this mic is muted (mic key, or Settings → Sound)."
      : micRec.peak < 0.05 ? "Very quiet. Move closer or pick another mic." : "✓ I can hear you!";
  }, 3000);
};

function fillVoiceSelect(vs) {
  const s = $("optVoice"), keep = s.value;
  s.innerHTML = "";
  const d = el("option", "", "Default"); d.value = ""; s.appendChild(d);
  vs.filter(v => v.installed).forEach(v => { const o = el("option", "", v.label); o.value = v.name; s.appendChild(o); });
  s.value = [...s.options].some(o => o.value === keep) ? keep : "";
}

// ================================================================ start
window.buddy.onShowJob((id) => openJob(id));
window.buddy.onShowView((v) => show(v));
window.buddy.onAskText((text) => { show("studio"); newVideo(); $("prompt").value = text; createVideo(true); });

(async () => {
  base = await window.buddy.backendUrl();
  checkHealth(); setInterval(checkHealth, 15000);
  api("/voices").then(fillVoiceSelect).catch(() => {});
  const v = params.get("view") || (params.get("job") ? "studio" : "studio");
  if (!params.get("job")) newVideo();
  show(v);
  if (params.get("job")) openJob(params.get("job"));
  if (params.get("ask")) { show("studio"); $("prompt").value = params.get("ask"); createVideo(true); }
})();
