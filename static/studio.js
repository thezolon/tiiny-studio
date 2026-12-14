"use strict";
const $ = (s) => document.querySelector(s);
const el = (tag, attrs = {}, ...kids) => {
  const n = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs)) {
    if (k === "class") n.className = v;
    else if (k.startsWith("on")) n.addEventListener(k.slice(2), v);
    else if (k.startsWith("aria-") && typeof v === "boolean") n.setAttribute(k, String(v));
    else if (v === true) n.setAttribute(k, "");
    else if (v !== false && v != null) n.setAttribute(k, v);
  }
  for (const k of kids.flat()) if (k != null) n.append(k.nodeType ? k : document.createTextNode(k));
  return n;
};
const icon = (id) => { const s = document.createElementNS("http://www.w3.org/2000/svg", "svg"); s.innerHTML = `<use href="#${id}"/>`; return s; };
/* Some models have no icon on the Tiiny (its icon route answers 404): show a plain chip tile, never a broken image. */
const NO_ICON = "data:image/svg+xml," + encodeURIComponent('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 32 32" fill="none" stroke="#8a909e" stroke-width="2" stroke-linecap="round"><rect x="10" y="10" width="12" height="12" rx="2"/><path d="M13 6v4M19 6v4M13 22v4M19 22v4M6 13h4M6 19h4M22 13h4M22 19h4"/></svg>');
function noIcon(e) { if (!e.currentTarget.src.startsWith("data:")) e.currentTarget.src = NO_ICON; }
/** A model's icon address: org and name encoded on their own, so an odd model id can't point it elsewhere. */
const iconUrl = (id) => "/api/icon/" + String(id).split("/").map((p) => (p === "." || p === ".." ? "_" : encodeURIComponent(p))).join("/");
const modelImg = (m, attrs = {}) => el("img", { src: iconUrl(m.id), alt: "", onerror: noIcon, ...attrs });
const REDUCED_MOTION = matchMedia("(prefers-reduced-motion: reduce)").matches;  // the CSS stills its own animations; this is for the moving media
const store = {
  get(k, d) { try { const v = localStorage.getItem("tiiny." + k); return v == null ? d : JSON.parse(v); } catch { return d; } },
  set(k, v) { try { localStorage.setItem("tiiny." + k, JSON.stringify(v)); } catch {} },
};
// What a model can do, read from the device's own metadata (supported/input/desc).
function caps(m) {
  if (!m) return { edit: false, maxRefs: 0, transparent: false, annotate: false };
  const desc = m.desc || "";
  const edit = (m.supported || []).includes("Image Editing") || /\bImage\b/.test(m.input || "");
  const refs = Number((desc.match(/up to (\d+) reference images/i) || [])[1]) || 1;
  return {
    edit, maxRefs: edit ? refs : 0,
    transparent: /transparent|alpha channel|RGBA/i.test(desc),
    annotate: edit && /circle|annotation|mask/i.test(desc),
  };
}
const modelById = (id) => (S.allModels || S.models).find((m) => m.id === id);
const canEditModel = (id) => caps(modelById(id)).edit;
const shortName = (id) => (modelById(id)?.display_name || id || "").split("/").pop();
const capsLine = (m) => { const c = caps(m); return ["Create", c.edit && "Edit", c.maxRefs > 1 && `${c.maxRefs} refs`, c.transparent && "Transparent", c.annotate && "Mark area"].filter(Boolean).join(" · "); };

const S = {
  models: [], model: store.get("model", null), mode: "create", sources: [],
  aspect: store.get("aspect", "1:1"), res: store.get("res", 768), n: 1,
  seedLocked: false, transparent: false, history: [], npu: { used: 0, total: 100 }, others: [],
  loading: {}, confirm: null, drawer: false, view: null,  // view: {id, idx} | {job}
  queue: [], running: null, compare: false, deviceOk: null,
  timing: store.get("timing", {}),  // model -> seconds per (megapixel*step-ish unit)
};

const fmtSec = (s) => s < 60 ? `${Math.round(s)}s` : `${Math.floor(s / 60)}m ${String(Math.round(s % 60)).padStart(2, "0")}s`;

/** Theme: "system" (the default) follows the OS; "light" or "dark" is the user's own choice (Settings → Appearance). */
function applyTheme(v) { if (v === "light" || v === "dark") document.documentElement.dataset.theme = v; else delete document.documentElement.dataset.theme; }
applyTheme(store.get("theme", "system"));

/* ---------- toasts ---------- */
function toast(msg, kind = "") {
  const t = el("div", { class: "toast " + kind, title: "Click to dismiss", onclick: () => t.remove() });
  if (kind === "err") t.append(el("b", {}, "Error · "));
  t.append(kind === "err" ? plainError(msg) : msg);
  $("#toasts").append(t);
  setTimeout(() => t.remove(), kind === "err" ? 12000 : 3500);
}

/** An error as the user should read it: a Tiiny that doesn't answer is one plain sentence, and no address or API path
    of the device shows (the original goes to the console, where a bug report can still get it). */
const UNREACHABLE = "Can't reach your Tiiny. Is it on, and on the same network or USB cable? Check the address in Settings.";
function plainError(msg) {
  const raw = String(msg ?? "");
  // a wrong address that answers (not like a Tiiny) already has its own plain sentence from the server
  const wrong = raw.match(/^Device unreachable: (this address answered, but not like a Tiiny)/);
  const out = wrong ? wrong[1][0].toUpperCase() + wrong[1].slice(1) + ". Check the address in Settings."
    : /^Device unreachable/.test(raw) ? UNREACHABLE
    : raw.replace(/\s*\(https?:\/\/[^\s)]*\)/g, "").replace(/https?:\/\/\S*\/(?:api|v1)\/\S*/g, "the device");
  if (out !== raw) console.info("[tiiny-studio] error details:", raw.replace(/[\r\n]+/g, " "));
  return out;
}

/** A line for screen readers only, in the same polite live region as the toasts (#toasts). */
function announce(msg) {
  const n = el("div", { class: "sr" }, msg);
  $("#toasts").append(n);
  setTimeout(() => n.remove(), 4000);
}

/* ---------- API ---------- */
async function api(path, opts = {}) {
  const r = await fetch(path, { headers: { "Content-Type": "application/json" }, ...opts });
  let j = {}; try { j = await r.json(); } catch {}
  if (!r.ok) { const e = new Error(j?.error?.message || j?.detail || `HTTP ${r.status}`); e.status = r.status; e.type = j?.error?.type; throw e; }
  return j;
}

/** Why the Tiiny can't be used right now, worded once for every place that says it (Models panel, gates, Image, Chat);
    null while it answers. act: what fixes it from here (a locked Tiiny needs TiinyOS, so Settings wouldn't help). */
function deviceProblem() {
  if (S.deviceOk !== false) return null;
  if (S.locked) return { kind: "locked", short: "Tiiny locked", title: "Your Tiiny is locked after a restart.", text: UNLOCK_HOW, act: null };
  if (S.keyRejected) return { kind: "key", short: "API key rejected", title: "Your Tiiny rejected the API key.", text: "Copy the API key (not the device ID) from TiinyOS: avatar → Settings → API Key.", act: "Open Settings" };
  return { kind: "offline", short: "Device offline", title: "Can't reach the Tiiny.", text: "Check that it's switched on and that the address in Settings is right.", act: "Open Settings" };
}
const KEY_REJECTED = "Your Tiiny rejected the API key. Copy the API key (not the device ID) from TiinyOS: avatar → Settings → API Key.";
// After a power cycle the Tiiny answers but stays locked until TiinyOS unlocks it (the servers' LOCKED says the same)
const UNLOCK_HOW = "Open the TiinyOS app once (or run \"tiiny login\" with the Tiiny CLI) to unlock it. The studio checks again by itself.";
async function loadModels(quiet = false) {
  try {
    const j = await api("/api/catalog");
    S.allModels = j.models || []; S.npu = j.npu || S.npu; S.directAccess = j.direct_access; S.tiinyos = j.tiinyos;
    if (typeof noteActiveDevice === "function") noteActiveDevice(j.device, j.last_switch);
    S.models = S.allModels.filter((m) => m.workspace === "image");
    S.others = S.allModels.filter((m) => m.workspace !== "image");
    if (S.locked) toast("Your Tiiny is unlocked");
    S.deviceOk = true; S.keyRejected = false; S.locked = false;
    if (typeof recoverFromDevice === "function") void recoverFromDevice();
    for (const id of Object.keys(S.loading)) {
      const m = modelById(id);
      if (m && m.status === "running") {
        delete S.loading[id]; toast(`${shortName(id)} is loaded`);
        if (m.workspace === "image" && !(S.mode === "edit" && !canEditModel(id))) selectModel(id);  // don't kick the user out of an edit
        if (m.type === "Image-to-Text" && S.ocrPending) { const u = S.ocrPending; S.ocrPending = null; void ocrImage(u, id); }  // read what was waiting
      }
      // the device lists a load as pending while it works; if it's back to stopped, the Tiiny gave up on it
      else if (m && m.status === "stopped" && Date.now() - S.loading[id] > 30e3) { delete S.loading[id]; toast(`The Tiiny stopped loading ${shortName(id)}. Try again, or unload something first.`, "err"); }
      else if (Date.now() - S.loading[id] > 6 * 60e3) { delete S.loading[id]; toast(`${shortName(id)} didn't finish loading`, "err"); }
    }
    const running = S.models.filter((m) => m.status === "running");
    if (!running.some((m) => m.id === S.model)) {
      S.model = (running.find((m) => m.id === store.get("model", null)) || running.find((m) => canEditModel(m.id)) || running[0] || {}).id || null;
    }
  } catch (e) {
    S.deviceOk = false;
    S.keyRejected = e.status === 401 || e.status === 403;  // the Tiiny answers, but not to this key
    const wasLocked = S.locked;
    S.locked = e.type === "device_locked";
    if (!quiet && e.status !== 503 && !(S.locked && wasLocked)) toast(S.keyRejected ? KEY_REJECTED : e.message, "err");  // 503 = not configured; Settings opens itself
  }
  renderModelBtn(); renderDrawer(); renderComposer();
  if (typeof onModelsChanged === "function") onModelsChanged();
}

function timeAgo(t) {
  const s = Date.now() / 1000 - t;
  if (s < 60) return "just now"; if (s < 3600) return Math.floor(s / 60) + " min ago";
  if (s < 86400) return Math.floor(s / 3600) + " h ago";
  return new Date(t * 1000).toLocaleDateString();
}

/* ---------- modal plumbing ----------
   The settings and text dialogs, the annotate dialog and the Models drawer all use this: focus moves in, Tab stays
   inside, everything behind is inert (so is a closed drawer), and focus goes back to what opened it. Escape is handled
   by each dialog itself. The markup carries role="dialog" and aria-modal="true". */
const MODALS = [];  // open ones, the top one last
const FOCUSABLE = "a[href], button, input, select, textarea, summary, [tabindex]";
const focusables = (box) => [...box.querySelectorAll(FOCUSABLE)].filter((n) => n.tabIndex >= 0 && !n.disabled && !n.closest("[hidden], [inert]") && shown(n));
const shown = (n) => (n.checkVisibility ? n.checkVisibility({ visibilityProperty: true }) : n.getClientRects().length > 0);  // also false inside a closed <details>
function syncModals() {
  const top = MODALS[MODALS.length - 1]?.node;
  for (const n of document.body.children)
    if (n.matches(".app, .drawer, .modal, .jobs-menu")) n.inert = top ? n !== top : n.matches(".drawer, .modal");
}
function openModal(node, first) {
  if (!MODALS.some((m) => m.node === node)) MODALS.push({ node, opener: document.activeElement });
  node.classList.add("show"); syncModals();
  (first || focusables(node)[0])?.focus();
}
function closeModal(node) {
  node.classList.remove("show");
  const i = MODALS.findIndex((m) => m.node === node);
  if (i < 0) return;
  const { opener } = MODALS.splice(i, 1)[0], top = i === MODALS.length;
  syncModals();
  if (top && opener?.isConnected && shown(opener)) opener.focus();
}
document.addEventListener("keydown", (e) => {
  if (e.key !== "Tab" || !MODALS.length) return;
  const node = MODALS[MODALS.length - 1].node, list = focusables(node), a = document.activeElement;
  if (!list.length) return e.preventDefault();
  if (!node.contains(a)) { e.preventDefault(); list[0].focus(); }
  else if (e.shiftKey && a === list[0]) { e.preventDefault(); list[list.length - 1].focus(); }
  else if (!e.shiftKey && a === list[list.length - 1]) { e.preventDefault(); list[0].focus(); }
}, true);
/** Redraw `box` with fn(); a control that had the focus gets it back (the same field by its label, else by its place)
    with the caret where it was, so a redraw that runs on a timer doesn't drop a keyboard user out or stop their typing. */
const focusKey = (n) => `${n.tagName}|${n.id || n.getAttribute("aria-label") || n.placeholder || n.name || n.title || n.textContent.trim().slice(0, 40)}`;
function keepFocus(box, fn) {
  const a = document.activeElement, before = box.contains(a) ? focusables(box) : [], i = before.indexOf(a);
  const key = i >= 0 ? focusKey(a) : "", nth = before.slice(0, i).filter((n) => focusKey(n) === key).length;
  const sel = i >= 0 && typeof a.selectionStart === "number" ? [a.selectionStart, a.selectionEnd, a.selectionDirection] : null;
  const adv = box.querySelectorAll("details.adv").length;  // a panel's Advanced section stays open (it doesn't track that itself)
  const advOpen = [...box.querySelectorAll("details.adv")].map((d) => d.open);
  fn();
  const now = box.querySelectorAll("details.adv");
  if (now.length === adv) now.forEach((d, k) => { if (advOpen[k]) d.open = true; });
  if (i < 0 || box.contains(document.activeElement)) return;
  // back on the same spot without scrolling to it: the box redraws while the user scrolls (the Models list every poll)
  const l = focusables(box), n = l.filter((x) => focusKey(x) === key)[nth] || l[i] || l[l.length - 1];
  n?.focus({ preventScroll: true });
  if (sel && n && typeof n.selectionStart === "number") try { n.setSelectionRange(...sel); } catch { /* not a text field */ }
}
syncModals();

/* ---------- model button ---------- */
function renderModelBtn() {
  if (S.ws && S.ws !== "image") {
    const run = (S.allModels || []).filter((x) => x.status === "running");
    $("#modelIco").style.visibility = "hidden";
    $("#modelName").textContent = "Models";
    $("#modelCaps").textContent = S.deviceOk === false ? (S.keyRejected ? "API key rejected" : S.locked ? "Tiiny locked" : "Device offline") : `${run.length} loaded · ${S.npu.used}% NPU`;
    if (typeof dlBadge === "function") dlBadge();
    return;
  }
  const m = modelById(S.model);
  $("#modelIco").onerror = noIcon;
  $("#modelIco").src = m ? iconUrl(m.id) : "";
  $("#modelIco").style.visibility = m ? "visible" : "hidden";
  $("#modelName").textContent = m ? shortName(m.id) : S.deviceOk === false ? (S.keyRejected ? "API key rejected" : S.locked ? "Tiiny locked" : "Device offline") : Object.keys(S.loading).length ? "Loading model…" : "No model loaded";
  $("#modelCaps").textContent = m ? capsLine(m) : "Click to manage models";
  if (typeof dlBadge === "function") dlBadge();
}

/* ---------- models drawer ---------- */
const NPU_COLORS = ["#ff7a45", "#60a5fa", "#a78bfa", "#34d399", "#f472b6", "#fbbf24"];
function openDrawer() { if (typeof pollStats === "function") setTimeout(pollStats, 0); if (typeof loadStore === "function") void loadStore(); S.drawer = true; $("#drawerBody").scrollTop = 0; $("#scrim").classList.add("show"); renderDrawer(); openModal($("#drawer")); void loadModels(true); }
function closeDrawer() { S.drawer = false; S.confirm = null; S.mconfirm = null; $("#scrim").classList.remove("show"); closeModal($("#drawer")); }

function renderDrawer() { if (S.drawer) keepFocus($("#drawer"), drawDrawer); }  // it redraws on every poll
function drawDrawer() {
  const body = $("#drawerBody");
  if (S.deviceOk === false) {
    const dp = deviceProblem();
    body.replaceChildren(el("div", { class: "empty", style: "margin:40px auto" }, el("h2", {}, dp.title), el("p", {}, dp.text),
      el("div", { class: "row", style: "justify-content:center;gap:8px" },
        el("button", { class: "btn-sm", onclick: () => loadModels() }, "Try again"),
        dp.act ? el("button", { class: "btn-sm accent", onclick: () => openSettings(false) }, dp.act) : null)));
    return;
  }

  // NPU budget: everything running, image or not
  const holders = (S.allModels || []).filter((m) => m.status === "running").map((m) => ({ id: m.id, name: shortName(m.id), pct: m.npu_usage || 0 }));
  const pending = Object.keys(S.loading).map((id) => ({ id, name: shortName(id), pct: modelById(id)?.npu_usage || 0, pending: true }));
  const used = holders.reduce((a, h) => a + h.pct, 0);
  const segs = [...holders, ...pending].map((h, i) => ({ ...h, color: NPU_COLORS[i % NPU_COLORS.length] }));
  const busy = (S.jobs || []).some((j) => j.status === "queued" || j.status === "running");
  const unloadAll = holders.length ? el("button", { class: "btn-sm ghost npu-unload", disabled: busy || S.unloadingAll,
    title: busy ? "Wait for running jobs to finish" : "Free all NPU memory", onclick: unloadAllModels }, S.unloadingAll ? "Unloading…" : "Unload all") : null;
  const npu = el("div", { class: "npu" },
    el("div", { class: "npu-top" }, el("span", {}, "NPU memory"), el("span", { class: "npu-right" }, el("span", {}, el("b", {}, `${used}%`), ` used · ${Math.max(0, 100 - used)}% free`), unloadAll)),
    el("div", { class: "npu-bar" }, segs.map((h) => el("i", { class: h.pending ? "pending" : "", style: `width:${h.pct}%;background-color:${h.color}`, title: `${h.name} · ${h.pct}%` }))),
    el("div", { class: "npu-legend" }, segs.length ? segs.map((h) => el("span", {}, el("i", { style: `background:${h.color}` }), `${h.name} ${h.pct}%${h.pending ? " (loading)" : ""}`)) : el("span", {}, "Nothing loaded")));

  const byRun = (a, b) => (b.status === "running") - (a.status === "running");
  const all = S.allModels || [];
  // the current workspace's models first (its workspace names differ from the models' own: mesh = 3d, chat = text)
  const cur = { mesh: "3d", chat: "text" }[S.ws] || S.ws || "image";
  const order = [cur, ...["image", "audio", "3d", "video", "text"].filter((w) => w !== cur)];
  const wsName = { image: "Image", audio: "Audio", "3d": "3D", video: "Video", text: "Chat" };
  const sections = order.map((w) => {
    const list = all.filter((m) => m.workspace === w).sort(byRun);
    return list.length ? [el("div", { class: "section-title" }, `${wsName[w]} models · ${list.length}`), ...list.map(modelCard)] : [];
  }).flat();
  const other = all.filter((m) => m.workspace === "other").sort(byRun);
  const otherBox = other.length ? el("details", { class: "other-models", open: !!S.openOther },
    el("summary", {}, `Other models (embeddings, OCR…) · ${other.length}`),
    ...other.map((o) => el("div", { class: "other-row" },
      el("div", { class: "grow" }, el("div", {}, shortName(o.id), " ", el("span", { class: "status " + (S.loading[o.id] ? "loading" : o.status) }, S.loading[o.id] ? "loading" : o.status === "stopped" ? "not loaded" : o.status)),
        el("small", {}, `${o.type} · ${o.npu_usage ?? "?"}% NPU`)),
      o.status === "running" ? el("button", { class: "btn-sm ghost", onclick: () => stopModel(o.id) }, "Unload")
        : el("button", { class: "btn-sm", disabled: !!S.loading[o.id], onclick: () => loadModel(o.id) }, "Load")))) : null;
  if (otherBox) otherBox.addEventListener("toggle", () => { S.openOther = otherBox.open; });
  const mm = typeof mmTabs === "function";  // models.js: the Store tab, downloads and updates
  const head = mm ? [mmTabs(), downloadsStrip()] : [];
  const installed = [...(mm ? updatesArea() : []), npu, typeof statsCard === "function" ? statsCard() : null, ...sections, otherBox];
  const content = (mm && S.mtab === "store" ? storeView() : installed).filter(Boolean);
  body.replaceChildren(...head.filter(Boolean),
    ...(mm ? [el("div", { role: "tabpanel", id: "mmPanel", "aria-labelledby": "mmTab-" + S.mtab }, ...content)] : content));
}

function modelCard(m) {
  const c = caps(m), active = m.workspace === "image" && m.id === S.model && m.status === "running";
  const loading = S.loading[m.id] != null || m.status === "loading";
  const status = loading ? "loading" : m.status;
  const card = el("div", { class: "mcard" + (active ? " active" : "") });
  card.append(el("div", { class: "mcard-top" },
    el("div", { class: "ico" }, modelImg(m)),
    el("div", { class: "info" },
      el("div", { class: "nm" }, shortName(m.id), el("span", { class: "status " + status }, active ? "active" : status === "stopped" ? "not loaded" : status),
        typeof updateBadge === "function" ? updateBadge(m) : null),
      el("div", { class: "sub" }, [m.params, m.type, m.npu_usage != null && `${m.npu_usage}% NPU`].filter(Boolean).join(" · ")))));
  card.append(el("div", { class: "badges" }, m.workspace === "image" ? [
    el("span", { class: "badge-cap on" }, "Create"),
    el("span", { class: "badge-cap " + (c.edit ? "on" : "off") }, "Edit"),
    c.maxRefs > 1 ? el("span", { class: "badge-cap on" }, `Up to ${c.maxRefs} refs`) : null,
    c.transparent ? el("span", { class: "badge-cap on" }, "Transparent PNG") : null,
    c.annotate ? el("span", { class: "badge-cap on" }, "Mark area") : null]
    : (typeof mediaBadges === "function" ? mediaBadges(m) : []).map((b) => el("span", { class: "badge-cap on" }, b))));

  if (loading) {
    const est = m.load_time || 60, t0 = S.loading[m.id] || Date.now();
    const t = (Date.now() - t0) / 1000, f = Math.min(0.95, t / est);
    card.append(el("div", { class: "load-bar" }, el("small", {}, `Loading… ${fmtSec(t)} of ~${fmtSec(est)}`), el("div", { class: "bar" }, el("i", { style: `width:${(f * 100).toFixed(0)}%` }))));
  } else if (S.confirm && S.confirm.id === m.id) {
    // the Tiiny names the model to unload as `candidate` ({model_id, fullname, npu_usage}) or as a `model_id` list (the fake)
    const plan = S.confirm.plan, vid = plan.candidate?.model_id || [].concat(plan.model_id || [])[0];
    const cand = { ...(modelById(vid) || {}), ...(plan.candidate || {}), model_id: vid };
    const name = (cand.fullname || cand.model_id || "another model").split("/").pop();
    const isActive = cand.model_id === S.model;
    card.append(el("div", { class: "confirm" },
      `${shortName(m.id)} needs ${plan.npu_required}% NPU; only ${plan.npu_available}% is free. Unload `, el("b", {}, name), cand.npu_usage != null ? ` (${cand.npu_usage}%)` : "", " to make room?",
      isActive && (S.running || S.queue.length) ? el("div", { style: "margin-top:6px;color:var(--warn)" }, "It's running a job — wait for it to finish first.") : null,
      el("div", { class: "row" },
        el("button", { class: "btn-sm ghost", onclick: () => { S.confirm = null; renderDrawer(); } }, "Cancel"),
        el("button", { class: "btn-sm accent", disabled: isActive && !!(S.running || S.queue.length), onclick: () => confirmUnloadAndLoad(m.id, cand.model_id) }, `Unload ${name} & load`))));
  } else {
    const meta = el("span", { class: "meta" }, m.status === "running" ? (m.busy ? "working…" : "ready") : `loads in ~${fmtSec(m.load_time || 60)}`);
    const acts = [meta];
    if (m.status === "running") {
      if (!active && m.workspace === "image") acts.push(el("button", { class: "btn-sm accent", onclick: () => selectModel(m.id) }, "Use"));
      acts.push(el("button", { class: "btn-sm ghost", disabled: !!(active && (S.running || S.queue.length)), title: active && (S.running || S.queue.length) ? "Busy with a job" : "Free its NPU memory", onclick: () => stopModel(m.id) }, "Unload"));
    } else {
      acts.push(el("button", { class: "btn-sm accent", onclick: () => loadModel(m.id) }, "Load"));
    }
    card.append(el("div", { class: "mcard-actions" }, acts));
  }
  if (m.desc) {
    const d = el("details", { class: "desc", open: !!S.openDesc?.[m.id] }, el("summary", {}, "About this model"), el("p", {}, m.desc.replace(/\*\*/g, "")));
    d.addEventListener("toggle", () => { (S.openDesc ||= {})[m.id] = d.open; });
    card.append(d);
  }
  if (!loading && typeof manageRow === "function") { const r = manageRow(m); if (r) card.append(r); }
  return card;
}

/* ---------- model control ---------- */
async function unloadAllModels() {
  const names = (S.allModels || []).filter((m) => m.status === "running").map((m) => shortName(m.id));
  if (!confirm(`Unload all ${names.length} model${names.length === 1 ? "" : "s"}?\n\n${names.join("\n")}`)) return;
  S.unloadingAll = true; renderDrawer();
  try { await api("/api/model/unload_all", { method: "POST", body: "{}" }); toast("All models unloaded"); }
  catch (e) { toast(e.message, "err"); }
  S.unloadingAll = false;
  await loadModels(true);
}
async function loadModel(id) {
  if (!S.drawer) openDrawer();
  try {
    const plan = await api("/api/model/plan?id=" + encodeURIComponent(id));
    if (plan.unload_required) { S.confirm = { id, plan }; renderDrawer(); return; }
    await launch(id);
  } catch (e) { toast(e.message, "err"); }
}
async function confirmUnloadAndLoad(id, victim) {
  S.confirm = null;
  try {
    await stopModel(victim, null, true);
    await loadModel(id);  // re-plan: one unload may not be enough
  } catch (e) { toast(e.message, "err"); renderDrawer(); }
}
async function launch(id) {
  S.loading[id] = Date.now(); renderDrawer(); renderModelBtn(); renderComposer();
  try { await api("/api/model/launch", { method: "POST", body: JSON.stringify({ id }) }); }
  catch (e) { delete S.loading[id]; toast(`Couldn't load ${shortName(id)}: ${e.message}`, "err"); }
  void loadModels(true);
}
async function stopModel(id, label, silent) {
  try {
    await api("/api/model/stop", { method: "POST", body: JSON.stringify({ id }) });
    if (!silent) toast(`Unloaded ${(label || shortName(id)).split("/").pop()}`);
  } catch (e) { toast(e.message, "err"); if (silent) throw e; }
  await loadModels(true);
}

/* ---------- drop targets ---------- */
function wireDrop(node, take = addFiles) {
  node.addEventListener("dragover", (e) => { e.preventDefault(); node.classList.add("over"); });
  node.addEventListener("dragleave", () => node.classList.remove("over"));
  node.addEventListener("drop", (e) => { e.preventDefault(); e.stopPropagation(); node.classList.remove("over"); $("#dropveil").classList.remove("show"); void take(e.dataTransfer.files); });
}
/** Open the file picker; take gets the chosen files. The input sits in the page until it's used: a detached one can be
    garbage-collected while the dialog is open, and then the choice is silently lost (#95). */
function browseFiles(accept, take, multiple = false) {
  document.querySelectorAll("input.browse-files").forEach((x) => x.remove());
  const i = el("input", { type: "file", class: "browse-files", accept, multiple, hidden: true });
  i.addEventListener("change", () => { const f = [...i.files]; i.remove(); if (f.length) take(f); });
  i.addEventListener("cancel", () => i.remove());
  document.body.append(i);
  i.click();
}

/* ---------- paste targets ----------
   Each place that takes a file registers itself here. Ctrl+V goes to the zone under the pointer, else
   the one last clicked (while it's still on screen), else the workspace's default slot. */
let pasteLast = null;
function fileZone(node, z) {  // returns what to put on the page: node itself, or a wrapper around it. z: { key, accept: RegExp, what: "image" | "audio", label: string | () => string, take(files) }
  node.classList.add("paste-zone"); node.dataset.zone = z.key; node._zone = z;
  wireDrop(node, (files) => zoneTake(z, [...files], false));
  node.addEventListener("pointerdown", () => { pasteLast = z.key; });
  // The async clipboard API only hands over images (not audio files), and only on https/localhost.
  if (z.what === "image" && navigator.clipboard?.read) {
    const paste = (e) => { e.preventDefault(); e.stopPropagation(); pasteLast = z.key; void clipboardPaste(z); };
    const btn = el("button", { class: "paste-btn", type: "button", title: "Paste an image from the clipboard", onclick: paste }, "Paste");
    // a button can't hold a button: beside a button zone, Paste sits over its corner instead of inside it
    if (node.tagName === "BUTTON") return el("div", { class: "drop-wrap" + (node.classList.contains("compact") ? " compact" : "") }, node, btn);
    node.append(btn);
  }
  return node;
}
function zoneTake(z, files, pasted) {
  const ok = files.filter((f) => z.accept.test(f.type));
  if (!ok.length) { toast(`This spot takes ${z.what === "image" ? "an image" : "audio"}`, "err"); return true; }
  const label = typeof z.label === "function" ? z.label() : z.label;  // read before take() changes the state
  z.take(ok);
  if (pasted) toast("Pasted as " + label);
  return true;
}
async function clipboardPaste(z) {
  try {
    for (const item of await navigator.clipboard.read()) {
      const type = item.types.find((t) => t.startsWith("image/") && z.accept.test(t));
      if (type) return zoneTake(z, [new File([await item.getType(type)], "pasted." + type.split("/")[1], { type })], true);
    }
    toast(`There's no ${z.what} on the clipboard. Copy one first.`, "err");
  } catch (e) {
    if (e.name !== "NotAllowedError") return toast(e.message, "err");
    // the desktop app's window can't read the clipboard itself; the app hands over the picture instead
    const r = await fetch("/api/clipboard-image").catch(() => null);
    if (r?.ok && z.accept.test("image/png")) return zoneTake(z, [new File([await r.blob()], "pasted.png", { type: "image/png" })], true);
    if (r?.status === 404 && r.headers.get("Content-Type")?.includes("json")) {
      const msg = (await r.json()).error?.message;
      if (msg && msg !== "not found") return toast(msg, "err");
    }
    toast("The browser blocked clipboard access. Try Ctrl+V instead.", "err");
  }
}
function pasteToZone(files) {
  const hover = [...document.querySelectorAll(".paste-zone:hover")].pop();
  const last = pasteLast && document.querySelector(`.paste-zone[data-zone="${pasteLast}"]`);
  const node = hover || (last && last.offsetParent !== null ? last : null);
  return node?._zone ? zoneTake(node._zone, files, true) : false;
}

$("#modelBtn").onclick = () => (S.drawer ? closeDrawer() : openDrawer());
$("#drawerClose").onclick = closeDrawer;
$("#scrim").onclick = closeDrawer;
$("#drawerRefresh").onclick = () => loadModels();

// Poll fast while the drawer is open, a model is loading or the Tiiny is locked, slowly otherwise.
let lastPoll = Date.now();
setInterval(() => {
  const fast = S.drawer || S.locked || Object.keys(S.loading).length;  // locked: notice the unlock within seconds
  if (Date.now() - lastPoll < (fast ? 2500 : 30000)) return;
  lastPoll = Date.now(); void loadModels(true);
}, 1000);

/* Fields are built as <div class="field"><div class="label">Name</div><control>. Give each control that has no name of
   its own the label's text so a screen reader announces it; the observer keeps up with the redraws. */
function nameFields() {
  for (const f of document.querySelectorAll(".field:not([data-named])")) {
    f.dataset.named = "1";
    const label = f.querySelector(":scope > .label"), ctl = f.querySelector("input:not([type=hidden], [type=checkbox], [type=file]), select, textarea");
    if (!label || !ctl || ctl.matches("[aria-label], [aria-labelledby]") || ctl.closest("label")) continue;
    const c = label.cloneNode(true);
    c.querySelectorAll(".hint, .size-readout, .auto, output").forEach((n) => n.remove());
    if (c.textContent.trim()) ctl.setAttribute("aria-label", c.textContent.trim());
  }
}
/** A toolbar button's label (<span class="lbl">) is hidden on narrow screens: keep it as the control's name and tooltip. */
function nameButtons() {
  for (const b of document.querySelectorAll(".tb")) {
    const t = b.querySelector(":scope > .lbl")?.textContent.trim();
    if (!t) continue;
    if (!b.hasAttribute("aria-label") || b.dataset.named === b.getAttribute("aria-label")) { b.setAttribute("aria-label", t); b.dataset.named = t; }
    if (!b.hasAttribute("title")) b.title = t;
  }
}
new MutationObserver(() => { nameFields(); nameButtons(); }).observe(document.body, { childList: true, subtree: true });
nameFields(); nameButtons();

/* ---------- keyboard shortcuts (the ? key, or Settings) ---------- */
const SHORTCUTS = [["M", "Open or close the Models panel"], ["← →", "Image: previous / next picture in the gallery"], ["E", "Image: edit the picture on show"],
  ["V", "Image: same settings, new seed (queues a job)"], ["R", "Image: load its settings into the composer"], ["C", "Image: before / after"], ["D", "Image: download"],
  ["Ctrl Enter", "Run the current tool"], ["Space", "Audio: play / pause"], ["?", "This list"]];
function openKeys() {
  const card = el("div", { class: "modal-card" },
    el("div", { class: "modal-head" }, el("h3", { id: "keysTitle" }, "Keyboard shortcuts"), el("span", { class: "spacer" }),
      el("button", { class: "icon-btn", title: "Close (Esc)", "aria-label": "Close", onclick: closeKeys }, "✕")),
    el("div", { class: "set-body" }, el("table", { class: "keys-table" }, ...SHORTCUTS.map(([k, t]) => el("tr", {}, el("td", {}, ...k.split(" ").map((x) => el("kbd", {}, x))), el("td", {}, t))))),
    el("div", { class: "modal-foot" }, el("small", { style: "color:var(--faint)" }, "They work when no text field has the focus.")));
  $("#keysModal").replaceChildren(card);
  openModal($("#keysModal"));
}
function closeKeys() { closeModal($("#keysModal")); }
document.addEventListener("keydown", (e) => {
  if (e.key === "Escape" && $("#keysModal").classList.contains("show")) { e.stopPropagation(); closeKeys(); return; }
  if (e.key !== "?" || e.target.closest("input, textarea, select") || e.ctrlKey || e.metaKey || e.altKey || MODALS.length) return;
  e.preventDefault(); openKeys();
}, true);
