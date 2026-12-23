"use strict";

const CITIES = ["Bengaluru", "Mumbai", "Delhi", "Hyderabad", "Pune", "Chennai"];
const DIETS = [["veg", "Vegetarian"], ["jain", "Jain"], ["eggetarian", "Eggetarian"], ["nonveg", "Non-veg"]];
const ALLERGENS = ["peanut", "tree_nut", "dairy", "gluten", "soy", "egg", "shellfish"];
const STAGES = ["PLACED", "ACCEPTED", "PREPARING", "OUT_FOR_DELIVERY", "DELIVERED"];
const CART_TOOLS = new Set(["add_to_cart", "view_cart", "preview_order", "place_order"]);
const CHIPS = [
  "Order something spicy under ₹300 that arrives in 30 minutes",
  "What good desserts are open near me?",
  "Show me what is in my cart",
];

const $ = (sel) => document.querySelector(sel);
let token = localStorage.getItem("twiggy_token");
let me = null;
let conversationId = null;
let busy = false;
let livePreview = null;
let watching = null;

// ---------- small helpers (all text goes in with textContent) ----------
function el(tag, cls, text) {
  const e = document.createElement(tag);
  if (cls) e.className = cls;
  if (text !== undefined && text !== null) e.textContent = text;
  return e;
}
const rupee = (n) => "₹" + Number(n).toLocaleString("en-IN");
const label = (s) => { const t = s.replace(/_/g, " ").toLowerCase(); return t[0].toUpperCase() + t.slice(1); };
const scrollDown = () => { const m = $("#messages"); m.scrollTop = m.scrollHeight; };

async function api(path, opts = {}) {
  const headers = { "Content-Type": "application/json" };
  if (token) headers["Authorization"] = "Bearer " + token;
  const res = await fetch(path, { ...opts, headers });
  let data = null;
  try { data = await res.json(); } catch (_) { /* no body */ }
  if (!res.ok) {
    const raw = (data && (data.error?.message || data.detail)) || "Request failed (" + res.status + ")";
    const err = new Error(typeof raw === "string" ? raw : JSON.stringify(raw));
    err.status = res.status;
    throw err;
  }
  return data;
}

async function readSSE(res, onEvent) {
  const reader = res.body.getReader();
  const decoder = new TextDecoder();
  let buffer = "";
  while (true) {
    const { value, done } = await reader.read();
    if (done) break;
    buffer += decoder.decode(value, { stream: true });
    let idx;
    while ((idx = buffer.indexOf("\n\n")) !== -1) {
      const frame = buffer.slice(0, idx);
      buffer = buffer.slice(idx + 2);
      let event = "message", data = "";
      for (const line of frame.split("\n")) {
        if (line.startsWith("event: ")) event = line.slice(7);
        else if (line.startsWith("data: ")) data += line.slice(6);
      }
      if (data) { try { onEvent(event, JSON.parse(data)); } catch (e) { console.error(e); } }
    }
  }
}

// ---------- profile form pieces (shared by sign-up and edit) ----------
function field(text, control) { const l = el("label", null, text); l.appendChild(control); return l; }
function inputEl(name, type, value, attrs = {}) {
  const i = el("input"); i.name = name; i.type = type;
  if (value !== undefined && value !== null) i.value = value;
  return Object.assign(i, attrs);
}
function selectEl(name, options, value) {
  const s = el("select"); s.name = name;
  for (const o of options) {
    const [val, text] = Array.isArray(o) ? o : [o, o];
    const opt = el("option", null, text); opt.value = val; opt.selected = val === value; s.appendChild(opt);
  }
  return s;
}
function fillProfileFields(container, v = {}) {
  container.replaceChildren();
  container.appendChild(field("Name (optional)", inputEl("name", "text", v.name || "", { maxLength: 60 })));
  container.appendChild(field("Delivery address (optional)", inputEl("address", "text", v.address || "", { maxLength: 200 })));
  container.appendChild(field("City", selectEl("city", CITIES, v.city || "Bengaluru")));
  container.appendChild(field("Diet", selectEl("diet", DIETS, v.diet || "veg")));
  container.appendChild(field("Default budget (₹)", inputEl("budget", "number", v.budget || 500, { min: 1, max: 100000 })));
  const box = el("fieldset", "allergens");
  box.appendChild(el("legend", null, "Allergies to avoid"));
  for (const a of ALLERGENS) {
    const l = el("label", "check");
    const cb = inputEl("allergens", "checkbox", a);
    cb.checked = (v.allergens || []).includes(a);
    l.append(cb, document.createTextNode(" " + a.replace("_", " ")));
    box.appendChild(l);
  }
  container.appendChild(box);
}
function readProfile(form) {
  const fd = new FormData(form);
  return {
    city: fd.get("city"), diet: fd.get("diet"), budget: Number(fd.get("budget")),
    allergens: fd.getAll("allergens"), name: fd.get("name") || null, address: fd.get("address") || null,
  };
}

// ---------- auth ----------
function showTab(which) {
  $("#login-form").classList.toggle("hidden", which !== "login");
  $("#signup-form").classList.toggle("hidden", which !== "signup");
  $("#tab-login").classList.toggle("active", which === "login");
  $("#tab-signup").classList.toggle("active", which === "signup");
  $("#auth-error").textContent = "";
}
$("#tab-login").onclick = () => showTab("login");
$("#tab-signup").onclick = () => showTab("signup");
fillProfileFields($("#signup-profile"));

async function authenticate(path, body) {
  $("#auth-error").textContent = "";
  try {
    const data = await api(path, { method: "POST", body: JSON.stringify(body) });
    token = data.token; localStorage.setItem("twiggy_token", token);
    me = data.user;
    await enterApp();
  } catch (err) { $("#auth-error").textContent = err.message; }
}
$("#login-form").addEventListener("submit", (e) => {
  e.preventDefault();
  const fd = new FormData(e.target);
  authenticate("/api/auth/login", { email: fd.get("email"), password: fd.get("password") });
});
$("#signup-form").addEventListener("submit", (e) => {
  e.preventDefault();
  const fd = new FormData(e.target);
  authenticate("/api/auth/signup", { ...readProfile(e.target), email: fd.get("email"), password: fd.get("password") });
});

function logout() {
  token = null; me = null; conversationId = null; watching = null;
  localStorage.removeItem("twiggy_token");
  $("#app").classList.add("hidden"); $("#whoami").classList.add("hidden");
  $("#auth").classList.remove("hidden");
}

// ---------- profile panel ----------
function renderProfile() {
  const out = el("button", "ghost small", "Log out"); out.onclick = logout;
  $("#whoami").replaceChildren(el("span", null, me.name || me.email || "Guest"), out);
  const box = $("#profile"); box.replaceChildren();
  box.appendChild(el("div", "row", "Diet: " + (DIETS.find((d) => d[0] === me.diet)?.[1] || me.diet)));
  box.appendChild(el("div", "row", "Avoids: " + (me.allergens.length ? me.allergens.join(", ") : "nothing")));
  box.appendChild(el("div", "row", "City: " + me.city));
  box.appendChild(el("div", "row", "Budget: " + rupee(me.budget)));
  if (me.address) box.appendChild(el("div", "row", "Address: " + me.address));
  const edit = el("button", "ghost small", "Edit profile"); edit.onclick = openProfileEditor;
  box.append(edit, el("p", "hint", "Your diet and allergies are enforced by the server on every dish."));
}
function openProfileEditor() {
  const form = el("form"); const fields = el("div", "fields");
  fillProfileFields(fields, me);
  const save = el("button", "primary small", "Save"); save.type = "submit";
  const cancel = el("button", "ghost small", "Cancel"); cancel.type = "button"; cancel.onclick = renderProfile;
  const msg = el("p", "error");
  form.append(fields, save, cancel, msg);
  form.addEventListener("submit", async (e) => {
    e.preventDefault();
    try {
      me = await api("/api/me", { method: "PUT", body: JSON.stringify(readProfile(form)) });
      renderProfile(); refreshCart();
    } catch (err) { msg.textContent = err.message; }
  });
  $("#profile").replaceChildren(form);
}

// ---------- cart panel ----------
async function refreshCart() {
  try {
    const c = await api("/api/cart");
    const box = $("#cart"); box.replaceChildren();
    if (!c.items.length) { box.appendChild(el("p", "muted", "Your cart is empty.")); return; }
    box.appendChild(el("div", "muted", c.restaurant_name));
    for (const it of c.items) {
      const row = el("div", "row");
      row.append(el("span", null, it.quantity + " × " + it.name), el("span", null, rupee(it.line_total)));
      box.appendChild(row);
    }
    const total = el("div", "row total"); total.append(el("span", null, "Subtotal"), el("span", null, rupee(c.subtotal)));
    box.appendChild(total);
    for (const issue of c.issues) box.appendChild(el("div", "warn", issue));
  } catch (e) { if (e.status === 401) logout(); }
}

// ---------- order tracking ----------
function renderTracker(o) {
  const box = $("#tracker"); box.replaceChildren();
  box.appendChild(el("div", "row strong", "Order #" + o.order_id + " · " + o.restaurant_name));
  box.appendChild(el("div", "row", rupee(o.total) + " · ETA about " + o.eta_minutes + " min"));
  if (o.status === "CANCELLED") { box.appendChild(el("div", "warn", "This order was cancelled.")); return; }
  const idx = STAGES.indexOf(o.status);
  const ol = el("ol", "stepper");
  STAGES.forEach((s, i) => ol.appendChild(el("li", i < idx ? "done" : i === idx ? "current" : "", label(s))));
  box.appendChild(ol);
  if (o.can_cancel) {
    const b = el("button", "ghost small", "Cancel order"); b.onclick = () => cancelOrder(o.order_id); box.appendChild(b);
  }
}
async function cancelOrder(id) {
  try { renderTracker(await api("/api/orders/" + id + "/cancel", { method: "POST" })); }
  catch (e) { addNote(e.message); }
}
async function watchOrder(orderId) {
  if (watching === orderId) return;
  watching = orderId;
  try {
    const res = await fetch("/api/orders/" + orderId + "/events", { headers: { Authorization: "Bearer " + token } });
    if (!res.ok) throw new Error("Live tracking is unavailable.");
    await readSSE(res, (event, data) => {
      if (event !== "status") return;
      renderTracker(data);
      addNote("Order #" + data.order_id + " is now: " + label(data.status));
    });
  } catch (e) { console.error(e); }
  finally { if (watching === orderId) watching = null; }
}
async function resumeTracking() {
  try {
    const list = await api("/api/orders");
    const active = list.find((o) => !["DELIVERED", "CANCELLED"].includes(o.status));
    if (active) { renderTracker(active); watchOrder(active.order_id); }
  } catch (_) { /* nothing to resume */ }
}

// ---------- chat ----------
function addMessage(role, text) {
  const m = el("div", "msg " + role, text);
  $("#messages").appendChild(m); scrollDown(); return m;
}
function addNote(text) { $("#messages").appendChild(el("div", "note", text)); scrollDown(); }
function addChips() {
  const box = el("div", "chips");
  for (const text of CHIPS) { const b = el("button", null, text); b.type = "button"; b.onclick = () => sendMessage(text); box.appendChild(b); }
  $("#messages").appendChild(box);
}
function newTurn() {
  const node = el("div", "turn"); $("#messages").appendChild(node);
  return { node, trace: null, calls: [], finish: [] };
}
function ensureTrace(turn) {
  if (turn.trace) return turn.trace;
  const d = el("details", "trace"); d.open = true;
  d.appendChild(el("summary", null, "What Genie is doing"));
  turn.node.appendChild(d); turn.trace = d; return d;
}
function briefArgs(a) { const s = JSON.stringify(a || {}); return s.length > 80 ? s.slice(0, 77) + "…" : s; }
function summarize(name, d) {
  if (d.error) return d.error;
  switch (name) {
    case "search_restaurants": return d.results?.length ? d.results.length + " restaurants matched" : (d.reason || "no matches");
    case "get_menu": return (d.dishes?.length ?? 0) + " dishes for you, " + d.hidden_unsafe_count + " hidden by your profile";
    case "add_to_cart": case "view_cart": return (d.item_count ?? 0) + " items, subtotal " + rupee(d.subtotal ?? 0);
    case "preview_order": return "preview ready: " + rupee(d.total) + ", ETA " + d.eta_minutes + " min";
    default: return d.order_id ? "order #" + d.order_id + " " + d.status : "ok";
  }
}
function addCall(turn, name, args) {
  const d = el("details", "call");
  const s = el("summary");
  s.append(el("span", "tool-name", name), el("span", "tool-args", " " + briefArgs(args)), el("span", "tool-state", " …"));
  const pre = el("pre", null, JSON.stringify({ args }, null, 2));
  d.append(s, pre);
  ensureTrace(turn).appendChild(d);
  turn.calls.push({ name, args, node: d, pre, done: false });
  scrollDown();
}
function finishCall(turn, name, ok, data) {
  const call = turn.calls.find((c) => c.name === name && !c.done);
  if (!call) return;
  call.done = true;
  call.node.className = "call " + (ok ? "ok" : "blocked");
  call.node.querySelector(".tool-state").textContent = (ok ? " ✓ " : " ✕ ") + summarize(name, data);
  call.pre.textContent = JSON.stringify({ args: call.args, result: data }, null, 2);
}
function deactivatePreview() {
  if (!livePreview) return;
  livePreview.classList.add("stale"); livePreview.dataset.dead = "1";
  livePreview.querySelectorAll("button").forEach((b) => { b.disabled = true; });
  livePreview = null;
}
function showPreviewCard(turn, d) {
  deactivatePreview();
  const card = el("div", "preview");
  card.appendChild(el("div", "preview-title", "Order preview · " + d.restaurant_name));
  for (const it of d.items) {
    const r = el("div", "row"); r.append(el("span", null, it.quantity + " × " + it.name), el("span", null, rupee(it.line_total)));
    card.appendChild(r);
  }
  const total = el("div", "row total"); total.append(el("span", null, "Total · ETA about " + d.eta_minutes + " min"), el("span", null, rupee(d.total)));
  card.appendChild(total);
  if (d.over_budget) card.appendChild(el("div", "warn", "This is over your budget of " + rupee(d.budget) + "."));
  if (d.requires_extra_confirmation) card.appendChild(el("div", "warn", "Above ₹2,000: Genie will ask you to confirm the amount twice."));
  const actions = el("div", "actions");
  const yes = el("button", "primary", "Yes, place order"); yes.disabled = true;
  yes.onclick = () => sendMessage("yes, place the order");
  const change = el("button", "ghost", "Change something"); change.onclick = () => $("#chat-input").focus();
  actions.append(yes, change); card.appendChild(actions);
  turn.node.appendChild(card);
  turn.finish.push(() => { if (!card.dataset.dead) yes.disabled = false; }); // only after Genie has shown the total
  livePreview = card;
}
function afterTool(turn, name, ok, data) {
  if (CART_TOOLS.has(name)) refreshCart();
  if (!ok) return;
  if (name === "add_to_cart") deactivatePreview();
  if (name === "preview_order") showPreviewCard(turn, data);
  if (name === "place_order") { deactivatePreview(); watchOrder(data.order_id); }
  if (name === "track_order" || name === "cancel_order") watchOrder(data.order_id);
}
function handleEvent(turn, event, data) {
  if (event === "conversation") conversationId = data.conversation_id;
  else if (event === "tool_call") { $("#status").textContent = "Genie is using " + data.name + "…"; addCall(turn, data.name, data.args); }
  else if (event === "tool_result") { finishCall(turn, data.name, data.ok, data.data); afterTool(turn, data.name, data.ok, data.data); }
  else if (event === "text") turn.node.appendChild(el("div", "msg assistant", data.text));
  else if (event === "done" && turn.trace) turn.trace.querySelector("summary").textContent =
    "What Genie did: " + data.tool_calls + " tool calls, " + (data.ms / 1000).toFixed(1) + " s";
  else if (event === "error") turn.node.appendChild(el("div", "err", data.message));
  scrollDown();
}
async function sendMessage(text) {
  text = (text || "").trim();
  if (busy || !text) return;
  busy = true; $("#send").disabled = true; $("#status").textContent = "Genie is thinking…";
  addMessage("user", text);
  const turn = newTurn();
  try {
    const res = await fetch("/api/genie/chat", {
      method: "POST",
      headers: { "Content-Type": "application/json", Authorization: "Bearer " + token },
      body: JSON.stringify({ message: text, conversation_id: conversationId }),
    });
    if (res.status === 401) { logout(); return; }
    if (!res.ok) throw new Error("Genie is unavailable right now (" + res.status + ").");
    await readSSE(res, (event, data) => handleEvent(turn, event, data));
  } catch (e) {
    turn.node.appendChild(el("div", "err", e.message));
  } finally {
    busy = false; $("#send").disabled = false; $("#status").textContent = "";
    turn.finish.forEach((f) => f());
  }
}
$("#chat-form").addEventListener("submit", (e) => {
  e.preventDefault();
  if (busy) return;
  const input = $("#chat-input"); const text = input.value; input.value = "";
  sendMessage(text);
});
$("#new-chat").onclick = () => { if (!busy) startChat(); };

function startChat() {
  conversationId = null; livePreview = null;
  $("#messages").replaceChildren();
  addMessage("assistant", "Hi " + (me.name || "there") + "! I'm Genie. Tell me what you feel like eating. I'll find it, fill your cart and show you a preview. Nothing is ordered until you say yes.");
  addChips();
}
async function enterApp() {
  $("#auth").classList.add("hidden"); $("#app").classList.remove("hidden"); $("#whoami").classList.remove("hidden");
  renderProfile(); startChat();
  await refreshCart(); await resumeTracking();
}
(async function boot() {
  if (!token) return;
  try { me = await api("/api/me"); await enterApp(); } catch (_) { logout(); }
})();