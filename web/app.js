"use strict";
// Kiro Phone. Views this project's chats (grouped into your folders, filterable
// by All / Active / Needs you). When Approvals is on, each command is routed to
// the chat it came from; you open that chat to approve or reject it there.

var LIST_POLL = 4000;
var DETAIL_POLL = 3000;
var STATE_POLL = 2000;
var NONE = "__none__";
var LONG_CHARS = 320;

var openId = null;
var timer = null;
var filter = loadFilter();
// ---- Settings (24 Dec): on this phone, kept in this browser (Chrome and Samsung Internet each keep
// their own). No light mode: that's tabled on its own (FEATURES #54). ----
var SETTINGS_KEY = "kp_settings";
var SETTINGS_DEFAULT = { text: "default", motion: "phone", ghost: true, outfit: "seasonal", buzz: true, confirmAll: false };
var TEXT_SIZES = { "default": "", large: "112.5%", largest: "125%" };
var MOTIONS = ["phone", "on", "off"];
var settings = loadSettings();
function loadSettings() {
  var saved = {};
  try { saved = JSON.parse(localStorage.getItem(SETTINGS_KEY) || "{}") || {}; } catch (e) { saved = {}; }
  var out = {};
  Object.keys(SETTINGS_DEFAULT).forEach(function (k) { out[k] = typeof saved[k] === typeof SETTINGS_DEFAULT[k] ? saved[k] : SETTINGS_DEFAULT[k]; });
  if (!Object.prototype.hasOwnProperty.call(TEXT_SIZES, out.text)) out.text = "default";
  if (MOTIONS.indexOf(out.motion) < 0) out.motion = "phone";
  return out;
}
function saveSettings() { try { localStorage.setItem(SETTINGS_KEY, JSON.stringify(settings)); } catch (e) {} }
function phoneCalm() {
  try { return !!(window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches); } catch (e) { return false; }
}
// Animations: Match phone follows the phone's own reduce-motion setting; On and Off override it.
// html.calm holds everything still (app.css), the ghost too.
function isCalm() { return settings.motion === "off" || (settings.motion === "phone" && phoneCalm()); }
function applySettings() {
  var root = document.documentElement;
  if (root) {
    if (root.style) root.style.fontSize = TEXT_SIZES[settings.text] || "";
    if (root.classList) { if (isCalm()) root.classList.add("calm"); else root.classList.remove("calm"); }
  }
  if (typeof KPGhost !== "undefined" && KPGhost.setOutfit) KPGhost.setOutfit(settings.outfit);
}
applySettings();
// Buzz when you hold a chat, a message or the mic, unless Settings says not to.
function buzz() {
  if (!settings.buzz) return;
  try { if (typeof navigator !== "undefined" && navigator.vibrate) navigator.vibrate(15); } catch (e) {}
}
var lastData = { chats: [], folders: [] };
var collapsed = loadCollapsed();
var expandedIds = new Set();

var appr = false;      // the project on screen has its approvals on
var onKeys = [];       // every project whose approvals are on
var pending = [];
var tucked = false;
var shownId = null;
var lastPendingKey = "";
var moveChat = null;   // the chat whose "move to folder" sheet is open
var toastTimer = null;
var decidedIds = {};   // commands answered from this phone (so their leaving isn't "sent to laptop")

var promptOnKeys = [];    // projects whose Prompting switch is on
var promptableKeys = [];  // projects enabled for prompting on the Mac (not lapsed)
var promptLeftToday = null;  // messages from the phone left today (all workspaces)
var drafts = {};          // chat id -> what you've typed in its message box
var draftsOnMac = true;   // drafts are kept on the Mac; false once an older server says it can't
var draftTimer = null;    // saves the open chat's draft a second after typing stops
var draftWasSaved = false;   // the open chat had a draft waiting when it opened: the box stays violet
var attachments = [];     // screenshots waiting to go with the next message (3 at most)
var openSteps = new Set();   // folded step lines the user opened
var lastDetail = null;    // the open chat, as last shown
var pendingAt = Date.now();  // when `pending` arrived; each one's `left` counts down from then
var countdowns = [];      // the Needs you cards' timers, ticked every second
var away = { on: false, left: 0, label: "" };   // the away timer, as the Mac last said (every workspace)
var awayBusy = false;     // a change to it is on its way to the Mac
var awayKnown = false;    // the Mac's server has the timer (one not restarted since doesn't: no row)
var sending = false;      // a message is on its way to the Mac
var lastSend = null;      // the open chat's send state from the server

var projectKey = loadProjectKey();
var projectName = "";
var projects = [];

// A phone alert's link opens one chat: /?open=<chat id>.
var openLink = (function () {
  try { return new URLSearchParams((window.location && window.location.search) || "").get("open"); }
  catch (e) { return null; }
})();

var el = function (id) { return document.getElementById(id); };

function loadCollapsed() { try { return new Set(JSON.parse(localStorage.getItem("kp_collapsed") || "[]")); } catch (e) { return new Set(); } }
function saveCollapsed() { try { localStorage.setItem("kp_collapsed", JSON.stringify(Array.from(collapsed))); } catch (e) {} }
function loadFilter() { try { return localStorage.getItem("kp_filter") || "all"; } catch (e) { return "all"; } }
function saveFilter() { try { localStorage.setItem("kp_filter", filter); } catch (e) {} }
function loadProjectKey() { try { return localStorage.getItem("kp_project") || null; } catch (e) { return null; } }
function saveProjectKey() { try { if (projectKey) localStorage.setItem("kp_project", projectKey); } catch (e) {} }
function setHeading() { el("heading").textContent = projectName || "Chats"; el("hero-name").textContent = projectName || "Chats"; }

function setConn(ok, e) {
  el("conn").className = "conn " + (ok ? "ok" : "bad");
  if (ok) { lostSince = 0; if (lostShown) lostFound(); return; }
  if (!macOutOfReach(e)) return;   // a refusal (signed out, locked, not found) isn't the Mac being away
  if (!lostSince) lostSince = Date.now();
  if (!lostShown && Date.now() - lostSince >= LOST_AFTER) lostShow();
}
// ---- Kiro's ghost in the app's small moments (23 Dec): empty screens, the Mac out of reach, today's
// prompts used up, Resume all done, a chat archived, a message sent, and one hidden fly-by. The poses
// are ghost.js's own drawing (static SVG, never chat text, so innerHTML is safe here); if that file
// didn't load, every moment goes on without him. Never on Needs you or an approval: those stay plain. ----
function hasGhost() { return typeof KPGhost !== "undefined" && settings.ghost !== false; }
var GHOST_CYCLE = 12000;   // every loop in app.css divides this, so a rebuilt list picks up where it was
function ghostArt(name, cls) {
  var s = text("span", "gart" + (cls ? " " + cls : ""));
  s.setAttribute("aria-hidden", "true");
  if (hasGhost()) s.innerHTML = KPGhost.svg(name);
  if (s.style && s.style.setProperty) s.style.setProperty("--t", -(Date.now() % GHOST_CYCLE) + "ms");
  return s;
}
// An empty screen: the ghost doing something fitting, over the words. A tap on him: Boo!
function emptyState(msg, pose) {
  var box = text("div", "empty");
  if (hasGhost()) {
    var g = ghostArt(pose, "empty-ghost");
    g.addEventListener("click", function () {
      if (g.booing) return;
      g.booing = true;
      g.innerHTML = KPGhost.svg("boo", "booing");
      setTimeout(function () { g.booing = false; g.innerHTML = KPGhost.svg(pose); }, 700);
    });
    box.appendChild(g);
  }
  box.appendChild(text("div", "empty-msg", msg));
  return box;
}
// The Mac out of reach: the ghost searching with a torch, once requests have failed for LOST_AFTER.
// Back again: "Found it." for a moment. Through the tunnel a Mac that's away answers with a 5xx page.
var LOST_AFTER = 6000, lostSince = 0, lostShown = false, lostTimer = null;
function macOutOfReach(e) {
  if (!e || e.name === "TypeError") return true;
  var code = parseInt(e.message || "", 10);
  return code >= 500 && code < 600;
}
function lostPill(pose, msg) {
  el("lost-art").innerHTML = hasGhost() ? KPGhost.svg(pose) : "";
  el("lost-msg").textContent = msg;
  el("lost").className = "lost " + pose;
  el("lost").hidden = false;
}
function lostShow() {
  lostShown = true;
  if (lostTimer) { clearTimeout(lostTimer); lostTimer = null; }
  lostPill("search", "Looking for your Mac\u2026");
}
function lostFound() {
  lostShown = false;
  lostPill("found", "Found it.");
  if (lostTimer) clearTimeout(lostTimer);
  lostTimer = setTimeout(function () { lostTimer = null; el("lost").hidden = true; }, 1600);
}

function api(path) {
  return fetch(path, { credentials: "same-origin" }).then(function (r) { if (!r.ok) throw new Error(r.status); return r.json(); });
}
// What a failed request shows: the browser's own "Failed to fetch" means the Mac could not be reached.
function friendly(e, fallback) {
  var m = (e && e.message) || "";
  if ((e && e.name === "TypeError") || /failed to fetch|networkerror|load failed|network request failed/i.test(m)) return "Couldn't reach the Mac. Try again.";
  return m.length > 3 ? m : fallback;
}
function post(path, body) {
  return fetch(path, { method: "POST", credentials: "same-origin", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body || {}) })
    .then(function (r) {
      if (!r.ok) return r.json().catch(function () { return {}; }).then(function (j) { throw new Error(j.error || ("" + r.status)); });
      return r.json();
    });
}
function text(tag, cls, s) {
  var e = document.createElement(tag);
  if (cls) e.className = cls;
  if (s != null) e.textContent = s;
  return e;
}
function cap(s) { s = String(s || ""); return s.charAt(0).toUpperCase() + s.slice(1); }
function oneLine(s, n) { s = String(s || "").replace(/\s+/g, " ").trim(); return n && s.length > n ? s.slice(0, n) : s; }
function shortAgo(s) { s = String(s || ""); return s === "just now" ? "now" : s.replace(/ ago$/, ""); }
// The start of this chat's draft: kept on the Mac, or (an older server) on this phone only. Pictures waiting
// to go with no words yet count too ("1 picture"): they live in this page, so only this phone knows of them.
function picsOf(id) {
  var list = (id === openId) ? attachments : (attachmentsBy[id] || []);
  var pics = list.every(function (a) { return (a.kind || kindOf(a.name)) !== "doc"; });
  return list.length ? list.length + (pics ? (list.length === 1 ? " picture" : " pictures") : (list.length === 1 ? " file" : " files")) : null;
}
function draftOf(c) { return c.draft || (!draftsOnMac && drafts[c.id] && drafts[c.id].trim() ? oneLine(drafts[c.id], 80) : null) || picsOf(c.id) || null; }

// A chat's one status line: amber needs you, blue working, green New reply (until you open it
// on the phone), violet draft, grey otherwise. A draft on a chat whose line says something else
// gets a small "Draft" at the end.
function statusLine(c) {
  var lead = null, rest = "", cls = "idle";
  var d = draftOf(c);
  if (c.state === "waiting") { cls = "waiting"; lead = c.waiting ? cap(c.waiting) : "Approve a command"; }
  else if (c.state === "laptop") { cls = "laptop"; lead = "Sent to laptop"; rest = " \u00B7 approve it at the Mac"; }
  else if (c.state === "working") { cls = "working"; lead = c.activity ? cap(c.activity) : "Working"; }
  else if (c.interrupted) { cls = "interrupted"; lead = "Interrupted"; rest = c.preview ? " \u00B7 " + c.preview : ""; }
  else if (c.newReply) { cls = "newreply"; lead = "New reply"; rest = c.preview ? " \u00B7 " + c.preview : ""; }
  else if (d) { cls = "draft"; lead = "Draft:"; rest = " " + d; }
  else if (c.stopped) { cls = "stopped"; lead = "Stopped"; rest = c.preview ? " \u00B7 " + c.preview : ""; }
  else { rest = c.preview || ""; }
  var line = text("div", "status " + cls);
  var t = text("span", "st-text");
  if (lead) t.appendChild(text("span", "st-lead", lead));
  if (rest) t.appendChild(document.createTextNode(rest));
  line.appendChild(t);
  if (d && cls !== "draft") line.appendChild(text("span", "st-draft", "Draft"));
  if (c.canStop) line.appendChild(stopButton(c.id));   // a working chat: stop it from here
  return line;
}

function makeCard(c, dim) {
  var card = text("button", "card" + (c.state === "waiting" ? " waiting" : (c.state === "laptop" ? " laptop" : "")) + (dim ? " dim" : ""));
  attachLongPress(card, c);
  var top = text("div", "card-top");
  top.appendChild(text("span", "title", c.title));
  if (c.pinned) { var pm = text("span", "pin-mark"); pm.setAttribute("aria-label", "Pinned"); top.appendChild(pm); }   // wherever it shows
  top.appendChild(text("span", "when", shortAgo(c.ago)));
  card.appendChild(top);
  card.appendChild(statusLine(c));
  return card;
}

// ---- a waiting command on the home screen: allow or reject it there, or open its chat ----
function clock(s) {   // 2:54, or with the away timer 1:29:58
  if (s == null || isNaN(s)) return "";
  s = Math.max(0, Math.round(s));
  var h = Math.floor(s / 3600), sec = ("0" + (s % 60)).slice(-2);
  return h ? h + ":" + ("0" + Math.floor((s % 3600) / 60)).slice(-2) + ":" + sec : Math.floor(s / 60) + ":" + sec;
}
// A waiting command's clock. In its last 3 minutes the card shows a bar along its bottom edge that drains
// to the left (red in the last 30 seconds) and no number. While MORE than 3 minutes remain (the away timer
// gave it extra time) the card shows the countdown number instead, and the bar starts when 3 minutes are left.
var BAR_SECS = 180, RED_SECS = 30;
function paintClock(c) {
  var s = secsLeft(c.p);
  if (s == null) { c.el.textContent = ""; if (c.bar) c.bar.hidden = true; return; }
  if (s > BAR_SECS) { c.el.textContent = clock(s); if (c.bar) c.bar.hidden = true; return; }
  c.el.textContent = "";
  if (!c.bar) return;
  c.bar.hidden = false;
  c.fill.style.width = Math.max(0, Math.min(100, s / BAR_SECS * 100)).toFixed(1) + "%";
  c.bar.className = "wc-bar" + (s <= RED_SECS ? " low" : "");
  c.bar.setAttribute("aria-label", clock(s) + " left");
}
function secsLeft(p) { return (p && typeof p.left === "number") ? p.left - (Date.now() - pendingAt) / 1000 : null; }

// A tap answers the command whose button the finger went DOWN on. The page rebuilds its list and the
// approval sheet every few seconds, and a browser delivers the click to whatever button sits under the
// finger when it comes up, so a press on one command's tick could land on the next command's tick (the
// first one answered on the laptop, or timed out, in between). Such a click is ignored.
var pressed = { id: null, at: 0 };
document.addEventListener("pointerdown", function (e) {
  var b = e && e.target && e.target.closest ? e.target.closest("[data-pid]") : null;
  pressed = { id: b ? b.getAttribute("data-pid") : null, at: Date.now() };
}, true);
// each press is used up by the click that follows it (a click with no press before it, such as a
// screen reader's, is not held to a stale one)
document.addEventListener("click", function () { setTimeout(function () { pressed = { id: null, at: 0 }; }, 0); }, true);
function pressedElsewhere(id) { return !!pressed.id && pressed.id !== id && Date.now() - pressed.at < 10000; }

// ---- Stop and Restore from the phone (13 Dec). Stop: a round stop on a working chat in the list,
// or the round button in the chat while Kiro works. Restore: hold one of your messages, then
// Restore. The server hands either to the Kiro Phone bridge, which carries it out over Kiro's own
// agent (the same Stop and Restore the laptop has). ----
var stopping = false;      // a Stop from the chat's round button is in flight
var lastControl = null;    // {canStop, canRestore} for the open chat
// Restore from the phone (13 Dec 2026): Kiro does the same restore as the laptop's button (the same agent call,
// the same record in the chat's file), but a Kiro window already showing the chat may not redraw it until Kiro
// is quit and reopened. He accepted that. Set this to false to hide Restore again (holding a message then offers Copy only).
var RESTORE_ON = true;
var selMsg = null;         // the held message to restore to: {id, text}
var selEl = null;          // its element in the timeline (for the blue ring)

// a tap answers the Stop whose button the finger went DOWN on (the list rebuilds under the finger)
var pressedStop = { id: null, at: 0 };
document.addEventListener("pointerdown", function (e) {
  var b = e && e.target && e.target.closest ? e.target.closest("[data-stop]") : null;
  pressedStop = { id: b ? b.getAttribute("data-stop") : null, at: Date.now() };
}, true);
function stopPressedElsewhere(id) { return !!pressedStop.id && pressedStop.id !== id && Date.now() - pressedStop.at < 10000; }

function stopButton(id) {
  var b = text("span", "cardstop");
  b.setAttribute("role", "button");
  b.setAttribute("tabindex", "0");
  b.setAttribute("data-stop", id);
  b.setAttribute("aria-label", "Stop this chat");
  b.onclick = function (e) { if (e && e.stopPropagation) e.stopPropagation(); if (!stopPressedElsewhere(id)) stopChat(id, b); };
  return b;
}

function stopChat(chatId, btn) {
  var inChat = btn && btn.id === "compose-send";
  if (inChat) { stopping = true; updateSendButton(); } else if (btn) { btn.classList.add("busy"); }
  post("/api/stop", { chatId: chatId }).then(function () {
    stopping = false;
    if (openId === chatId) pollDetail();
    pollState(); pollList();
    if (inChat && openId === chatId) updateSendButton();
  }).catch(function (e) {
    stopping = false;
    if (inChat) updateSendButton(); else if (btn) btn.classList.remove("busy");
    showToast(friendly(e, "Couldn't stop it."));
  });
}

function reselect() {   // re-find and ring the held message after the timeline rebuilds
  selEl = null;
  if (!selMsg) return;
  var ns = el("timeline").getElementsByClassName ? el("timeline").getElementsByClassName("msg") : [];
  for (var i = 0; i < ns.length; i++) {
    if (ns[i].getAttribute("data-mid") === selMsg.id) { ns[i].classList.add("sel"); selEl = ns[i]; break; }
  }
}

function attachRestoreHold(elm, it) {
  // held: this press opened the bar, so the click that may follow when the finger lifts must not close it again
  var timer = null, sx = 0, sy = 0, held = false;
  function clear() { if (timer) { clearTimeout(timer); timer = null; } }
  function go() { timer = null; held = true; buzz(); enterSelect(it); }
  elm.addEventListener("pointerdown", function () { held = false; });
  elm.addEventListener("touchstart", function (e) { var t = e.touches[0]; held = false; sx = t.clientX; sy = t.clientY; timer = setTimeout(go, 500); }, { passive: true });
  elm.addEventListener("touchmove", function (e) { var t = e.touches[0]; if (Math.abs(t.clientX - sx) > 10 || Math.abs(t.clientY - sy) > 10) clear(); }, { passive: true });
  elm.addEventListener("touchend", clear, { passive: true });
  elm.addEventListener("touchcancel", clear, { passive: true });
  elm.oncontextmenu = function (e) { if (e && e.preventDefault) e.preventDefault(); held = true; enterSelect(it); };
  // a tap on a message while one is held lets it go (the held one or any other)
  elm.addEventListener("click", function () { if (held) { held = false; return; } if (selMsg) exitSelect(); });
}

function enterSelect(it) {
  // the bar always offers Copy; Restore only on your own messages (a chat goes back to one of them), where it
  // is allowed (and while RESTORE_ON)
  if (selEl) { selEl.classList.remove("sel"); selEl = null; }   // holding another message: only one blue ring
  var mine = it.who !== "kiro";
  if (el("msa-restore")) el("msa-restore").hidden = !(mine && lastControl && lastControl.canRestore);
  var parts = mine ? splitAttached(it.text || "") : null;   // your words, and the pictures they came with
  selMsg = { id: it.id, text: mine ? parts.text : String(it.text || ""), mine: mine, pics: mine ? parts.paths : [] };
  reselect();
  el("msg-actions").hidden = false;
}

function exitSelect() {
  if (selEl) { selEl.classList.remove("sel"); selEl = null; }
  selMsg = null;
  if (el("msg-actions")) el("msg-actions").hidden = true;
  closeRestore();
}

function openRestore() {
  if (!selMsg || !selMsg.mine || !lastControl || !lastControl.canRestore) return;
  var working = !!(lastDetail && lastDetail.state === "working");
  el("restore-title").textContent = working ? "Stop and restore?" : "Restore to this message?";
  el("restore-go").disabled = el("restore-cancel").disabled = false;
  el("restore-sheet").classList.add("open");
  el("restore-scrim").classList.add("open");
}

function closeRestore() {
  if (!el("restore-sheet")) return;
  el("restore-sheet").classList.remove("open");
  el("restore-scrim").classList.remove("open");
}

function doRestore() {
  if (!selMsg || openId === null) return;
  var id = openId, mid = selMsg.id, txt = selMsg.text || "", pics = selMsg.pics || [];
  el("restore-go").disabled = el("restore-cancel").disabled = true;
  post("/api/restore", { chatId: id, messageId: mid }).then(function () {
    exitSelect();   // closes the sheet and clears the selection
    if (openId === id && pics.length) {
      // its pictures go back in the box too. They're still saved on the Mac, so Send names them again
      // without sending them up a second time.
      clearAttachments();
      attachments = pics.slice(0, 3).map(function (p) { return { file: null, name: picName(p), size: 0, url: null, saved: { chat: id, path: p } }; });
      picsAt[id] = Date.now() / 1000;
      renderAttachments();
    }
    if (openId === id) {
      el("compose-text").value = txt;        // your words go back in the box, as on the laptop
      drafts[id] = txt;
      draftWasSaved = !!txt.trim();
      growBox(); updateSendButton();
      if (txt.trim()) saveDraftNow(id, txt);
      pollDetail();
    }
  }).catch(function (e) {
    el("restore-go").disabled = el("restore-cancel").disabled = false;
    showToast(friendly(e, "Couldn't restore."));
  });
}

function copyPlain(s) {
  s = String(s || "");
  try { if (navigator.clipboard && navigator.clipboard.writeText && window.isSecureContext) { navigator.clipboard.writeText(s); return; } } catch (e) {}
  try { var ta = document.createElement("textarea"); ta.value = s; ta.setAttribute("readonly", ""); ta.style.position = "fixed"; ta.style.opacity = "0"; document.body.appendChild(ta); ta.select(); document.execCommand("copy"); document.body.removeChild(ta); } catch (e) {}
}

if (el("msa-close")) {
  el("msa-close").onclick = function () { exitSelect(); };
  el("msa-copy").onclick = function () { if (selMsg) copyPlain(selMsg.text); exitSelect(); showToast("Copied."); };
  el("msa-restore").onclick = function () { openRestore(); };
  el("restore-cancel").onclick = function () { closeRestore(); };
  el("restore-scrim").onclick = function () { closeRestore(); };
  el("restore-go").onclick = function () { doRestore(); };
}

function waitCard(p) {
  var card = text("div", "wcard");
  var top = text("div", "wc-top");
  var chatBtn = text("button", "wc-chat", p.chatTitle || "a chat");
  var left = text("span", "wc-left", "");
  var bar = text("div", "wc-bar"), fill = text("i");
  bar.setAttribute("role", "img");
  bar.appendChild(fill);
  var clk = { el: left, p: p, bar: bar, fill: fill };
  countdowns.push(clk);
  paintClock(clk);
  var cmd = text("button", "wc-cmd mono", oneLine(p.command, 300));
  var allow = text("button", "wc-btn wc-allow");
  var reject = text("button", "wc-btn wc-reject");
  allow.setAttribute("aria-label", "Allow: " + oneLine(p.command, 80));
  reject.setAttribute("aria-label", "Reject: " + oneLine(p.command, 80));
  allow.setAttribute("data-pid", p.id);
  reject.setAttribute("data-pid", p.id);
  // the same size as a chat card (12 Dec): the chat's name (cut with … to make room) and
  // the time left, the command under them, and ✓ and ✕ on the right, as tall as the card allows
  var main = text("div", "wc-main");
  top.appendChild(chatBtn);
  top.appendChild(left);
  main.appendChild(top);
  main.appendChild(cmd);
  card.appendChild(main);
  card.appendChild(allow);
  card.appendChild(reject);
  card.appendChild(bar);
  var open = function () { if (p.chatId) openDetail(p.chatId); };
  chatBtn.onclick = open;
  cmd.onclick = open;
  allow.onclick = function (e) { if (e && e.stopPropagation) e.stopPropagation(); if (!pressedElsewhere(p.id)) decideFromList(p, "allow", allow, reject); };
  reject.onclick = function (e) { if (e && e.stopPropagation) e.stopPropagation(); if (!pressedElsewhere(p.id)) decideFromList(p, "deny", allow, reject); };
  return card;
}

function decideFromList(p, decision, a, r) {
  decidedIds[p.id] = true;
  a.disabled = r.disabled = true;
  post("/api/decide", { id: p.id, decision: decision }).then(function (res) {
    pending = pending.filter(function (x) { return x.id !== p.id; });
    if (res && res.ok === false) showToast("That one had already moved to the laptop.");
    if (openId === null) renderList(lastData);
    pollState();
    pollList();
  }).catch(function () { a.disabled = r.disabled = false; showToast("Couldn't reach the Mac. Try again."); });
}

// Approve all (17 Dec): on the Needs you line while 2 or more commands wait, the same size and amber as
// the Needs you chip. One tap allows the commands the list showed when the finger went down, each the way
// its own tick would; one that arrives meanwhile keeps waiting for its own tick. Like the ticks, a click
// counts only if the finger went down on this button: the list rebuilds under the finger every few
// seconds, so a press on a tick never lands here, and a press here never lands on a tick.
var ALL_PID = "approve-all";
var allPress = null;   // { ids, at }: the commands shown when the finger went down on Approve all
var allArmed = 0;      // with Settings' "Ask before Approve all": when the first tap was (the second has 3 s)
var ALL_CONFIRM_MS = 3000;
function allAsking() { return settings.confirmAll && Date.now() - allArmed < ALL_CONFIRM_MS; }
function approveAllButton(cmds) {
  var b = text("button", "chip needs has sec-all" + (allAsking() ? " asking" : ""), allAsking() ? "Tap again" : "Approve all");
  var ids = cmds.map(function (p) { return p.id; });
  b.setAttribute("data-pid", ALL_PID);
  b.setAttribute("aria-label", (allAsking() ? "Tap again to approve all " : "Approve all ") + ids.length + " commands");
  b.addEventListener("pointerdown", function () { allPress = { ids: ids, at: Date.now() }; });
  b.onclick = function (e) {
    if (e && e.stopPropagation) e.stopPropagation();
    if (b.disabled || pressedElsewhere(ALL_PID)) return;
    if (settings.confirmAll && !allAsking()) {   // the first tap only asks; the list redraws to say so, and again when it lapses
      allArmed = Date.now();
      allPress = null;
      if (openId === null) renderList(lastData);
      setTimeout(function () { if (openId === null && !allAsking()) renderList(lastData); }, ALL_CONFIRM_MS + 50);
      return;
    }
    allArmed = 0;
    var use = allPress && Date.now() - allPress.at < 10000 ? allPress.ids : ids;   // the list may have rebuilt meanwhile
    allPress = null;
    b.disabled = true;
    approveAll(use);
  };
  return b;
}
function approveAll(ids) {
  var still = {};
  pending.forEach(function (p) { still[p.id] = true; });
  var go = ids.filter(function (id) { return still[id] && !decidedIds[id]; });   // answered or gone meanwhile: left alone
  go.forEach(function (id) { decidedIds[id] = true; });
  Promise.all(go.map(function (id) {
    return post("/api/decide", { id: id, decision: "allow" })
      .then(function (res) { return !(res && res.ok === false); }, function () { delete decidedIds[id]; return null; });
  })).then(function (rs) {
    var done = {};
    go.forEach(function (id, i) { if (rs[i] !== null) done[id] = true; });
    pending = pending.filter(function (x) { return !done[x.id]; });
    if (rs.indexOf(null) >= 0) showToast("Couldn't reach the Mac. Try again.");
    else if (rs.indexOf(false) >= 0) showToast("Some had already moved to the laptop.");
    if (openId === null) renderList(lastData);
    pollState();
    pollList();
  });
}
// Resume all (21 Dec): Approve all's counterpart, in red on the Interrupted line, while Prompting is on
// here (a chat's own Resume shows only where its message box can send). One tap sends "resume" into each
// chat the line showed when the finger went down, one after another, the way each chat's own Resume
// would; the button counts them off meanwhile. A chat that runs again or stops being interrupted before
// its turn is left alone. One the Mac turns down is skipped, the rest still go, and a note at the end
// says which and why.
var RESUME_PID = "resume-all";
var resumePress = null;   // { ids, at }: the chats shown when the finger went down on Resume all
var resuming = null;      // { done, total } while Resume all is sending
function canResumeHere() {
  var k = currentKey();
  return !!k && promptOnKeys.indexOf(k) >= 0 && promptLeftToday !== 0;
}
function resumeAllButton(chats) {
  var ids = chats.map(function (c) { return c.id; });
  var label = resuming ? "Resuming " + Math.min(resuming.done + 1, resuming.total) + " of " + resuming.total : "Resume all";
  var b = text("button", "chip sec-all int-all", label);
  b.setAttribute("data-pid", RESUME_PID);
  b.setAttribute("aria-label", resuming ? label : "Resume all " + ids.length + (ids.length === 1 ? " chat" : " chats"));
  b.disabled = !!resuming;
  b.addEventListener("pointerdown", function () { resumePress = { ids: ids, at: Date.now() }; });
  b.onclick = function (e) {
    if (e && e.stopPropagation) e.stopPropagation();
    if (b.disabled || resuming || pressedElsewhere(RESUME_PID)) return;
    var use = resumePress && Date.now() - resumePress.at < 10000 ? resumePress.ids : ids;   // the list may have rebuilt meanwhile
    resumePress = null;
    resumeAll(use);
  };
  return b;
}
function resumeAll(ids) {
  var titles = {}, failed = [], went = 0;
  (lastData.chats || []).forEach(function (c) { titles[c.id] = c.title; });
  resuming = { done: 0, total: ids.length };
  if (openId === null) renderList(lastData);
  function stillCut(id) {   // by the latest list (a chat not in it, after a switch of workspace, still goes)
    var c = (lastData.chats || []).filter(function (x) { return x.id === id; })[0];
    return !c || (c.interrupted && c.state !== "working");
  }
  function next() {
    if (resuming.done >= ids.length) return finish();
    var id = ids[resuming.done];
    if (!stillCut(id)) { resuming.done++; return next(); }
    post("/api/prompt", { chatId: id, text: "resume" })
      .then(function () { went++; }, function (e) { failed.push({ id: id, why: friendly(e, "Couldn't send it.") }); })
      .then(function () {
        resuming.done++;
        if (openId === null) renderList(lastData);
        pollList();
        next();
      });
  }
  function finish() {
    resuming = null;
    if (failed.length === 1) {
      showToast("\u201C" + (titles[failed[0].id] || "A chat") + "\u201D didn't resume: " + failed[0].why);
    } else if (failed.length) {
      var same = failed.every(function (f) { return f.why === failed[0].why; });
      showToast(failed.length + " chats didn't resume" + (same ? ": " + failed[0].why : ". Open one to see why."));
    } else if (went) {
      showToast(went === 1 ? "Resumed 1 chat" : "Resumed all " + went + " chats", null, "ghost-thumbs");
    }
    if (openId === null) renderList(lastData);
    pollState();
    pollList();
  }
  next();
}

function tick() {
  countdowns.forEach(paintClock);
  if (shownId) {
    var p = pending.filter(function (x) { return x.id === shownId; })[0];
    if (p) renderSheetLeft(p, openId ? pendingFor(openId).length : 1);
  }
}

// ---- move a chat to a folder (long-press a card; right-click on desktop) ----
// A tap opens the chat; a half-second hold opens the "Move to folder" sheet.
// Moving only rewrites which folder the chat is in, via the server; it never
// touches the chat or Kiro itself.

function attachLongPress(card, c) {
  var timer = null, fired = false, sx = 0, sy = 0;
  function clear() { if (timer) { clearTimeout(timer); timer = null; } }
  card.addEventListener("touchstart", function (e) {
    fired = false;
    var t = e.touches[0]; sx = t.clientX; sy = t.clientY;
    timer = setTimeout(function () {
      fired = true;   // (without Session Folders the sheet has Pin and Archive only)
      buzz();
      openMove(c);
    }, 500);
  }, { passive: true });
  card.addEventListener("touchmove", function (e) {
    var t = e.touches[0];
    if (Math.abs(t.clientX - sx) > 10 || Math.abs(t.clientY - sy) > 10) clear();  // a scroll, not a hold
  }, { passive: true });
  card.addEventListener("touchend", clear, { passive: true });
  card.addEventListener("touchcancel", clear, { passive: true });
  card.oncontextmenu = function (e) { e.preventDefault(); fired = true; openMove(c); };
  card.onclick = function () { if (fired) { fired = false; return; } openDetail(c.id); };
}

// The Mac has the Session Folders extension (or its layout file). A server from
// before this check doesn't say, and counts as yes.
function foldersOn() { return !(lastData && lastData.foldersAvailable === false); }

function folderNameOf(id) {
  var folders = (lastData && lastData.folders) || [];
  for (var i = 0; i < folders.length; i++) { if (folders[i].id === id) return folders[i].name; }
  return null;
}

function openMove(c) {
  if (!c) return;
  if (moveChat && moveChat.id === c.id && el("move-sheet").className.indexOf("open") >= 0) return;
  moveChat = c;
  showMoveMain(c);
  el("move-scrim").className = "move-scrim open";
  el("move-sheet").className = "move-sheet open";
}
// The sheet for a held chat (21 Dec): its name, Pin Session and Archive Session (Unpin, Unarchive when it
// is), then Move to folder with the folders, where the Mac has Session Folders.
function showMoveMain(c) {
  setMoveHead(c.title, "");
  var acts = el("move-acts");
  acts.hidden = false;
  acts.innerHTML = "";
  acts.appendChild(actRow(c.pinned ? "Unpin Session" : "Pin Session", "pin", function () { setPinned(c, !c.pinned); }));
  acts.appendChild(actRow(c.archived ? "Unarchive Session" : "Archive Session", "box", function () { setArchived(c, !c.archived); }));
  if (foldersOn()) { acts.appendChild(text("div", "move-label", "Move to folder")); renderMoveList(c); }
  else el("move-list").innerHTML = "";
}
function actRow(label, icon, fn) {
  var b = text("button", "move-opt move-act");
  var i = text("span", "mo-icon " + icon); i.setAttribute("aria-hidden", "true");
  b.appendChild(i);
  b.appendChild(text("span", null, label));
  b.onclick = fn;
  return b;
}
// Pins and the archive are the phone's own: Agent Focus and Session Folders on the laptop don't change.
function markChats(test, f) { (lastData.chats || []).forEach(function (x) { if (test(x)) Object.assign(x, f); }); }
function arranged() { closeMove(); if (openId === null) renderList(lastData); pollList(); }
function setPinned(c, on) {
  post("/api/pin", { chatId: c.id, on: on }).then(function () {
    markChats(function (x) { return x.id === c.id; }, on ? { pinned: true, archived: false, archivedFolder: null } : { pinned: false });
    arranged();
  }).catch(function (e) { closeMove(); showToast(friendly(e, on ? "Couldn't pin it." : "Couldn't unpin it."), null); });
}
function setArchived(c, on) {
  post("/api/archive", { chatId: c.id, on: on }).then(function () {
    markChats(function (x) { return x.id === c.id; }, on ? { archived: true, archivedFolder: null, pinned: false } : { archived: false, archivedFolder: null });
    arranged();
    if (on) showToast("Archived", function () { setArchived(c, false); }, "ghost-box");
  }).catch(function (e) { closeMove(); showToast(friendly(e, on ? "Couldn't archive it." : "Couldn't unarchive it."), null); });
}
// Hold a folder's name for Archive Folder; in Archived, tap or hold an archived folder for Unarchive Folder.
function openFolderSheet(f) {
  moveChat = null;
  setMoveHead(f.name, f.archived ? "Archived" : "A folder, " + f.count + (f.count === 1 ? " chat" : " chats"));
  var acts = el("move-acts");
  acts.hidden = false;
  acts.innerHTML = "";
  acts.appendChild(actRow(f.archived ? "Unarchive Folder" : "Archive Folder", "box", function () { setFolderArchived(f, !f.archived); }));
  if (!f.archived) acts.appendChild(text("div", "move-note", "Its chats go to Archived, on the phone only."));
  el("move-list").innerHTML = "";
  el("move-scrim").className = "move-scrim open";
  el("move-sheet").className = "move-sheet open";
}
function setFolderArchived(f, on) {
  var mark = (currentKey() || "") + "|" + f.id;
  post("/api/archive", { project: currentKey(), folderId: f.id, on: on }).then(function () {
    if (on) markChats(function (x) { return x.folderId === f.id && !x.archived; }, { archived: true, archivedFolder: mark, pinned: false });
    else markChats(function (x) { return x.archivedFolder === mark; }, { archived: false, archivedFolder: null });
    arranged();
    if (on) showToast("Archived " + f.name, function () { setFolderArchived(f, false); }, "ghost-box");
  }).catch(function (e) { closeMove(); showToast(friendly(e, on ? "Couldn't archive it." : "Couldn't unarchive it."), null); });
}
// a half-second hold (or a right-click) on el calls onHold; held() then says whether the click that ends it
// should be ignored
function attachHold(elm, onHold) {
  var timer = null, fired = false, sx = 0, sy = 0;
  function clear() { if (timer) { clearTimeout(timer); timer = null; } }
  elm.addEventListener("touchstart", function (e) {
    fired = false;
    var t = e.touches[0]; sx = t.clientX; sy = t.clientY;
    timer = setTimeout(function () { fired = true; buzz(); onHold(); }, 500);
  }, { passive: true });
  elm.addEventListener("touchmove", function (e) {
    var t = e.touches[0];
    if (Math.abs(t.clientX - sx) > 10 || Math.abs(t.clientY - sy) > 10) clear();
  }, { passive: true });
  elm.addEventListener("touchend", clear, { passive: true });
  elm.addEventListener("touchcancel", clear, { passive: true });
  elm.oncontextmenu = function (e) { if (e && e.preventDefault) e.preventDefault(); fired = true; onHold(); };
  return function held() { var f = fired; fired = false; return f; };
}

function closeMove() {
  moveChat = null;
  var typing = document.getElementById("nf-input");
  if (typing && typing.blur) typing.blur();   // put the keyboard away
  el("move-scrim").className = "move-scrim";
  el("move-sheet").className = "move-sheet";
}

function renderMoveList(c) {
  var box = el("move-list");
  box.innerHTML = "";
  var folders = (lastData && lastData.folders) || [];
  folders.forEach(function (f) {
    var b = text("button", "move-opt" + (c.folderId === f.id ? " cur" : ""));
    b.appendChild(text("span", null, f.name));
    if (c.folderId === f.id) b.appendChild(text("span", "tick", "\u2713"));
    b.onclick = function () { doMove(c, f.id, f.name); };
    box.appendChild(b);
  });
  var none = text("button", "move-opt move-none" + (!c.folderId ? " cur" : ""));
  none.appendChild(text("span", null, "No folder"));
  if (!c.folderId) none.appendChild(text("span", "tick", "\u2713"));
  none.onclick = function () { doMove(c, null, null); };
  box.appendChild(none);
  var add = text("button", "move-opt move-new");
  add.appendChild(text("span", "plus", "+"));
  add.appendChild(text("span", null, "New folder"));
  add.onclick = function () { openNewFolder(c); };
  box.appendChild(add);
}

// ---- make a folder (the last row of the Move to folder list) ----
// The folder goes in the project on screen and the chat moves straight into it.
// A name the project already has (any capitals) moves the chat there instead.

function setMoveHead(title, sub) {
  el("move-title").textContent = title;
  el("move-sub").textContent = sub;
}

function folderNamed(name) {
  var key = String(name || "").trim().replace(/\s+/g, " ").toLowerCase();
  if (!key) return null;
  var folders = (lastData && lastData.folders) || [];
  for (var i = 0; i < folders.length; i++) { if (String(folders[i].name || "").toLowerCase() === key) return folders[i]; }
  return null;
}

function openNewFolder(c) {
  setMoveHead("New folder", "In " + (projectName || "this project"));
  el("move-acts").hidden = true;   // the name form takes the sheet
  var box = el("move-list");
  box.innerHTML = "";
  var label = text("label", "nf-label", "Folder name");
  label.setAttribute("for", "nf-input");
  var input = document.createElement("input");
  input.id = "nf-input";
  input.className = "nf-input";
  input.type = "text";
  input.maxLength = 40;
  input.placeholder = "e.g. Research";
  input.value = "";
  input.autocomplete = "off";
  input.setAttribute("enterkeyhint", "done");
  input.setAttribute("aria-describedby", "nf-msg");
  var msg = text("div", "nf-note");
  msg.id = "nf-msg";
  msg.setAttribute("aria-live", "polite");
  var actions = text("div", "nf-actions");
  var create = text("button", "btn-create", "Create and move");
  var back = text("button", "btn-back", "Back");
  actions.appendChild(create);
  actions.appendChild(back);
  [label, input, msg, actions].forEach(function (x) { box.appendChild(x); });

  function update() {
    var name = input.value.trim();
    var same = folderNamed(name);
    msg.className = "nf-note";
    msg.removeAttribute("role");
    msg.textContent = same ? ("You already have a " + same.name + " folder here, so the chat moves into that one.") : "";
    create.textContent = same ? ("Move to " + same.name) : "Create and move";
    create.disabled = !name;
  }
  function submit() {
    var name = input.value.trim();
    if (!name || create.disabled) return;
    create.disabled = back.disabled = true;
    post("/api/folder", { chatId: c.id, name: name }).then(function (r) {
      closeMove();
      var folders = lastData.folders = (lastData.folders || []);
      if (r.created && !folders.some(function (f) { return f.id === r.folderId; })) folders.push({ id: r.folderId, name: r.folderName });
      c.folderId = r.folderId;
      (lastData.chats || []).forEach(function (x) { if (x.id === c.id) x.folderId = r.folderId; });
      if (openId === null) renderList(lastData);
      pollList();
      showToast((r.created ? "Moved to new folder \u201C" + r.folderName + "\u201D" : "Moved to " + r.folderName),
        function () { undoNewFolder(c, r); });
    }).catch(function (e) {
      back.disabled = false;
      update();
      msg.className = "nf-error";
      msg.setAttribute("role", "alert");
      msg.textContent = folderError(e, "Couldn't make the folder. Try again.");
    });
  }
  input.oninput = update;
  input.onkeydown = function (e) { if (e.key === "Enter") { e.preventDefault(); submit(); } };
  create.onclick = submit;
  back.onclick = function () { showMoveMain(c); };
  update();
  try { input.focus(); } catch (e) {}
}

function undoNewFolder(c, r) {
  post("/api/folder/undo", { chatId: c.id, folderId: r.folderId, prevFolderId: r.prevFolderId || null }).then(function (u) {
    if (u.removedFolder) lastData.folders = (lastData.folders || []).filter(function (f) { return f.id !== r.folderId; });
    c.folderId = u.folderId || null;
    (lastData.chats || []).forEach(function (x) { if (x.id === c.id) x.folderId = u.folderId || null; });
    if (openId === null) renderList(lastData);
    pollList();
    showToast(u.folderId ? ("Back in " + (u.folderName || "its folder")) : "Back in No folder", null);
  }).catch(function (e) { showToast(folderError(e, "Couldn't undo it"), null); });
}

// A server from before this feature answers "not found": say what fixes it.
function folderError(e, fallback) {
  var m = e && e.message;
  if (m === "not found" || m === "404") return "The Kiro Phone server on the Mac needs a restart before it can make folders. Nothing changed.";
  return m || fallback;
}

// Keep the sheet above the on-screen keyboard while typing a folder name.
function placeMoveSheet() {
  var vv = window.visualViewport;
  if (!vv) return;
  var cover = Math.max(0, window.innerHeight - vv.height - vv.offsetTop);
  el("move-sheet").style.bottom = cover ? (cover + "px") : "";
}
if (window.visualViewport) {
  window.visualViewport.addEventListener("resize", placeMoveSheet);
  window.visualViewport.addEventListener("scroll", placeMoveSheet);
}

function doMove(c, folderId, folderName) {
  var prev = c.folderId || null;
  if ((folderId || null) === prev) { closeMove(); return; }  // already there
  post("/api/move", { chatId: c.id, folderId: folderId || null }).then(function (r) {
    closeMove();
    c.folderId = folderId || null;
    (lastData.chats || []).forEach(function (x) { if (x.id === c.id) x.folderId = folderId || null; });
    if (openId === null) renderList(lastData);
    pollList();
    showToast(folderId ? ("Moved to " + (folderName || r.folderName || "folder")) : "Removed from folder",
      function () { doMove(c, prev, folderNameOf(prev)); });
  }).catch(function (e) {
    closeMove();
    showToast(friendly(e, "Couldn't move it"), null);
  });
}

function showToast(msg, undoFn, kind) {
  el("toast").className = "toast" + (kind ? " " + kind : "");   // "laptop": a rose laptop icon before the words
  var pose = kind && kind.indexOf("ghost-") === 0 && hasGhost() ? kind.slice(6) : "";   // "ghost-thumbs": the ghost, doing that
  el("toast-art").hidden = !pose;
  el("toast-art").innerHTML = pose ? KPGhost.svg(pose) : "";
  el("toast-msg").textContent = msg;
  var u = el("toast-undo");
  u.hidden = !undoFn;
  u.onclick = undoFn ? function () { hideToast(); undoFn(); } : null;
  el("toast").hidden = false;
  if (toastTimer) clearTimeout(toastTimer);
  toastTimer = setTimeout(hideToast, 5000);
}

function hideToast() {
  if (toastTimer) { clearTimeout(toastTimer); toastTimer = null; }
  el("toast").hidden = true;
}

// Render a (small, safe) subset of Markdown: fenced code, headings, bullet and
// numbered lists, paragraphs (internal line breaks kept), inline code, bold and
// *italic*. Everything goes through textContent / createTextNode - never
// innerHTML - so chat text can never inject markup.
// `page` (a write-up opened full screen) adds tables, heading sizes and links shown as their words;
// chat messages render as before.
function renderMarkdown(container, src, page) {
  var lines = String(src || "").split("\n");
  if (page) {   // outside code blocks: [words](where) reads as its words, and a list item's
    var out = [], inCode = false;   // indented next line (a hard-wrapped file) carries it on
    lines.forEach(function (l) {
      if (/^\s*```/.test(l)) { inCode = !inCode; out.push(l); return; }
      if (inCode) { out.push(l); return; }
      l = l.replace(/\[([^\]\n]+)\]\(([^)\s]+)\)/g, "$1");
      var prev = out.length ? out[out.length - 1] : "";
      if (/^\s+\S/.test(l) && !/^\s*([-*]|\d+\.)\s+/.test(l) && /^\s*([-*]|\d+\.)\s+/.test(prev)) {
        out[out.length - 1] = prev + " " + l.trim(); return;
      }
      out.push(l);
    });
    lines = out;
  }
  var i = 0;
  while (i < lines.length) {
    var line = lines[i];
    if (/^\s*```/.test(line)) {
      var buf = []; i++;
      while (i < lines.length && !/^\s*```/.test(lines[i])) { buf.push(lines[i]); i++; }
      if (i < lines.length) i++;
      container.appendChild(codeBlock(buf.join("\n"))); continue;
    }
    if (/^\s*$/.test(line)) { i++; continue; }
    var h = line.match(/^\s*(#{1,6})\s+(.*)$/);
    if (h) { var hd = text("div", "md-h" + (page ? " md-h" + h[1].length : "")); inlineMd(hd, h[2]); container.appendChild(hd); i++; continue; }
    if (page && /^\s*\|.*\|\s*$/.test(line) && i + 1 < lines.length && /^\s*\|?(\s*:?-{3,}:?\s*\|)+\s*:?-{0,}:?\s*\|?\s*$/.test(lines[i + 1])) {
      var cells = function (l) { return l.trim().replace(/^\|/, "").replace(/\|$/, "").split("|").map(function (c) { return c.trim(); }); };
      var row = function (tag, l) {   // a short cell (a number, a date) stays on one line
        var tr = text("tr");
        cells(l).forEach(function (c) { var td = text(tag, c.length <= 10 ? "nw" : null); inlineMd(td, c); tr.appendChild(td); });
        return tr;
      };
      var tw = text("div", "md-table-wrap"), tb = text("table", "md-table"), th = text("thead"), tbd = text("tbody");
      th.appendChild(row("th", line));
      i += 2;
      while (i < lines.length && /^\s*\|/.test(lines[i])) { tbd.appendChild(row("td", lines[i])); i++; }
      tb.appendChild(th); tb.appendChild(tbd); tw.appendChild(tb); container.appendChild(tw);
      continue;
    }
    if (/^\s*[-*]\s+/.test(line)) {
      var ul = text("ul", "md-ul");
      while (i < lines.length && /^\s*[-*]\s+/.test(lines[i])) { var li = text("li"); inlineMd(li, lines[i].replace(/^\s*[-*]\s+/, "")); ul.appendChild(li); i++; }
      container.appendChild(ul); continue;
    }
    if (/^\s*\d+\.\s+/.test(line)) {
      var ol = text("ol", "md-ol");
      while (i < lines.length && /^\s*\d+\.\s+/.test(lines[i])) { var oli = text("li"); inlineMd(oli, lines[i].replace(/^\s*\d+\.\s+/, "")); ol.appendChild(oli); i++; }
      container.appendChild(ol); continue;
    }
    var para = [];
    while (i < lines.length && !/^\s*$/.test(lines[i]) && !/^\s*```/.test(lines[i]) &&
           !/^\s*#{1,6}\s+/.test(lines[i]) && !/^\s*[-*]\s+/.test(lines[i]) && !/^\s*\d+\.\s+/.test(lines[i]) &&
           !(page && para.length && /^\s*\|/.test(lines[i]))) { para.push(lines[i]); i++; }
    var p = text("div", "md-p");
    // in a chat a new line stays a new line; in a write-up file it's only where the file was wrapped
    for (var j = 0; j < para.length; j++) { if (j) p.appendChild(page ? document.createTextNode(" ") : document.createElement("br")); inlineMd(p, para[j]); }
    container.appendChild(p);
  }
}

function inlineMd(parent, str) {
  String(str).split(/(`[^`]+`)/).forEach(function (part) {
    if (!part) return;
    if (part.length >= 2 && part.charAt(0) === "`" && part.charAt(part.length - 1) === "`") {
      parent.appendChild(text("span", "md-code mono", part.slice(1, -1)));
    } else { mdBold(parent, part); }
  });
}

function mdBold(parent, str) {
  str.split(/(\*\*[^*]+\*\*)/).forEach(function (part) {
    if (!part) return;
    var m = part.match(/^\*\*([^*]+)\*\*$/);
    if (m) { var strong = text("strong"); mdItalic(strong, m[1]); parent.appendChild(strong); }
    else { mdItalic(parent, part); }
  });
}

// *italic* only (underscores are left alone so snake_case identifiers survive);
// the stars must hug non-space text, so "a * b" is not treated as emphasis.
function mdItalic(parent, str) {
  var re = /\*(\S|\S[^*]*?\S)\*/g, last = 0, m;
  while ((m = re.exec(str)) !== null) {
    if (m.index > last) parent.appendChild(document.createTextNode(str.slice(last, m.index)));
    parent.appendChild(text("em", null, m[1]));
    last = m.index + m[0].length;
  }
  if (last < str.length) parent.appendChild(document.createTextNode(str.slice(last)));
}

// A code block (12 Dec): it wraps instead of scrolling sideways, and its copy button copies all of it
// in one tap, for a prompt to paste into another chat. The clipboard API needs https (the tunnel); on
// home Wi-Fi (http) Chrome's older copy command does it. If neither can, the text is selected so the
// phone's own Copy is one tap away.
function codeBlock(s) {
  var wrap = text("div", "md-pre-wrap");
  var pre = text("pre", "md-pre mono");
  pre.textContent = s;
  var b = text("button", "md-copy");
  b.type = "button";
  b.setAttribute("aria-label", "Copy");
  b.onclick = function (e) { if (e && e.stopPropagation) e.stopPropagation(); copyText(s, b, pre); };
  wrap.appendChild(pre);
  wrap.appendChild(b);
  return wrap;
}
function copyText(s, btn, pre) {
  var done = function () {
    btn.className = "md-copy done";
    btn.setAttribute("aria-label", "Copied");
    setTimeout(function () { btn.className = "md-copy"; btn.setAttribute("aria-label", "Copy"); }, 1500);
  };
  var older = function () {
    var ok = false, ta = null;
    try {
      ta = document.createElement("textarea");
      ta.value = s;
      ta.setAttribute("readonly", "");   // no keyboard
      ta.style.position = "fixed"; ta.style.top = "0"; ta.style.left = "0"; ta.style.opacity = "0";
      document.body.appendChild(ta);
      ta.select();
      if (ta.setSelectionRange) ta.setSelectionRange(0, s.length);
      ok = !!document.execCommand("copy");
    } catch (e) { ok = false; }
    try { if (ta) document.body.removeChild(ta); } catch (e) {}
    return ok;
  };
  var fail = function () {
    try {
      var r = document.createRange(), sel = window.getSelection();
      r.selectNodeContents(pre); sel.removeAllRanges(); sel.addRange(r);
    } catch (e) {}
    showToast("Couldn't copy. The text is selected: tap Copy.");
  };
  var api = typeof navigator !== "undefined" && navigator.clipboard && navigator.clipboard.writeText && window.isSecureContext;
  if (api) navigator.clipboard.writeText(s).then(done, function () { if (older()) done(); else fail(); });
  else if (older()) done();
  else fail();
}

function messageBody(it) {
  var md = text("div", "md");
  renderMarkdown(md, it.text || "");
  if ((it.text || "").length <= LONG_CHARS) return md;
  var wrap = text("div"), btn = text("button", "more-btn");
  function apply() { var o = expandedIds.has(it.id); md.className = "md" + (o ? "" : " clamped"); btn.textContent = o ? "Read less" : "Read more"; }
  btn.onclick = function (e) { e.stopPropagation(); if (expandedIds.has(it.id)) expandedIds.delete(it.id); else expandedIds.add(it.id); apply(); };
  apply(); wrap.appendChild(md); wrap.appendChild(btn); return wrap;
}

function groupState(chats) {
  if (chats.some(function (c) { return c.state === "waiting"; })) return "waiting";
  if (chats.some(function (c) { return c.state === "laptop"; })) return "laptop";
  if (chats.some(function (c) { return c.state === "working"; })) return "working";
  if (chats.some(function (c) { return c.newReply; })) return "newreply";
  return "";
}

function section(key, name, chats) {
  var wrap = text("div", "folder");
  var isOpen = !collapsed.has(key);
  var head = text("button", "folder-head");
  var chev = text("span", "chev" + (isOpen ? "" : " closed"));   // drawn by the CSS
  head.appendChild(chev);
  head.appendChild(text("span", "folder-name", name));
  var gs = groupState(chats);
  if (gs) head.appendChild(text("span", "folder-dot " + gs));
  head.appendChild(text("span", "folder-count", String(chats.length)));
  var body = text("div", "folder-body");
  if (!isOpen) body.style.display = "none";
  chats.forEach(function (c) { body.appendChild(makeCard(c)); });
  // hold a folder's name for Archive Folder (not "No folder", which isn't one)
  var held = key === NONE ? function () { return false; }
    : attachHold(head, function () { openFolderSheet({ id: key, name: name, count: chats.length, archived: false }); });
  head.onclick = function () {
    if (held()) return;
    if (collapsed.has(key)) { collapsed.delete(key); body.style.display = ""; chev.className = "chev"; }
    else { collapsed.add(key); body.style.display = "none"; chev.className = "chev closed"; }
    saveCollapsed();
  };
  wrap.appendChild(head); wrap.appendChild(body); return wrap;
}
// Pinned (21 Dec): grey, like a folder's name, with its count
function pinnedHead(n) {
  var h = text("div", "sec-head pinned");
  h.appendChild(text("span", "pin-head", "Pinned"));
  h.appendChild(text("span", "folder-count", String(n)));
  return h;
}
// Archived (21 Dec), at the very end and shut until you open it: chats archived on their own, then each
// archived folder under its name (tap or hold the name for Unarchive Folder). A chat whose folder is gone
// shows with the others.
var ARCH_OPEN = "__archived_open__";   // kept with the folders' open and shut state
function archivedSection(list, folders) {
  var wrap = text("div", "folder archived");
  var isOpen = collapsed.has(ARCH_OPEN);
  var head = text("button", "folder-head");
  var chev = text("span", "chev" + (isOpen ? "" : " closed"));
  head.appendChild(chev);
  head.appendChild(text("span", "folder-name arch-name", "Archived"));
  head.appendChild(text("span", "folder-count", String(list.length)));
  var body = text("div", "folder-body");
  if (!isOpen) body.style.display = "none";
  var names = {};
  (folders || []).forEach(function (f) { names[f.id] = f.name; });
  var own = [], byFolder = {}, order = [];
  list.forEach(function (c) {
    var m = c.archivedFolder || "", fid = m ? m.slice(m.lastIndexOf("|") + 1) : "";
    if (fid && names[fid]) { if (!byFolder[fid]) { byFolder[fid] = []; order.push(fid); } byFolder[fid].push(c); }
    else own.push(c);
  });
  own.forEach(function (c) { body.appendChild(makeCard(c, true)); });
  order.forEach(function (fid) {
    var f = { id: fid, name: names[fid], count: byFolder[fid].length, archived: true };
    var sub = text("button", "arch-folder");
    sub.appendChild(text("span", "arch-folder-name", f.name));
    sub.appendChild(text("span", "folder-count", String(f.count)));
    sub.onclick = function () { openFolderSheet(f); };
    sub.oncontextmenu = function (e) { if (e && e.preventDefault) e.preventDefault(); openFolderSheet(f); };
    body.appendChild(sub);
    byFolder[fid].forEach(function (c) { body.appendChild(makeCard(c, true)); });
  });
  head.onclick = function () {
    if (collapsed.has(ARCH_OPEN)) { collapsed.delete(ARCH_OPEN); body.style.display = "none"; chev.className = "chev closed"; }
    else { collapsed.add(ARCH_OPEN); body.style.display = ""; chev.className = "chev"; }
    saveCollapsed();
  };
  wrap.appendChild(head); wrap.appendChild(body); return wrap;
}

function chip(key, label, count, kind) {
  var b = text("button", "chip" + (kind ? " " + kind : "") + (count ? " has" : "") + (filter === key ? " sel" : ""), label);
  // the count in its own span: the small chips in the header hide a count of 0 (FEATURES #37)
  if (count != null) b.appendChild(text("span", "chip-n" + (count ? "" : " zero"), " " + count));
  b.setAttribute("aria-pressed", filter === key ? "true" : "false");
  b.onclick = function () { filter = key; saveFilter(); renderList(lastData); };
  return b;
}

// What the Needs you section lists: each command waiting for the phone (in this workspace), then
// chats that wait for you some other way (a question, a laptop prompt).
function needsItems(chats) {
  var mine = {};
  chats.forEach(function (c) { mine[c.id] = c; });
  var key = currentKey();
  var cmds = pending.filter(function (p) { return p.chatId ? !!mine[p.chatId] : (!!key && p.project === key); });
  var withCmd = {};
  cmds.forEach(function (p) { if (p.chatId) withCmd[p.chatId] = true; });
  var others = chats.filter(function (c) { return c.state === "waiting" && !withCmd[c.id]; });
  return { cmds: cmds, others: others, withCmd: withCmd };
}

function renderChips(chats) {
  var active = chats.filter(isActive).length;
  var n = needsItems(chats);
  var box = el("chips");
  box.innerHTML = "";
  box.appendChild(chip("all", "All", null, null));
  box.appendChild(chip("active", "Active", active, "active"));
  box.appendChild(chip("needs", "Needs you", n.cmds.length + n.others.length, "needs"));
  box.appendChild(chip("drafts", "Drafts", chats.filter(function (c) { return !!draftOf(c); }).length, "drafts"));
}

// Mid-turn: working, waiting on you here, or stuck on a command that went to the laptop.
function isActive(c) { return c.state === "working" || c.state === "waiting" || c.state === "laptop"; }

// The top of the home screen: the workspace, what needs you, and a short summary.
function renderHero(chats) {
  el("hero-name").textContent = projectName || "Chats";
  var n = needsItems(chats);
  var needs = el("hero-needs");
  var c = n.cmds.length, o = n.others.length;
  needs.hidden = !(c || o);
  needs.textContent = c ? (c + (c === 1 ? " command needs you" : " commands need you"))
                        : (o ? (o + (o === 1 ? " chat needs you" : " chats need you")) : "");
  var parts = [];
  var working = chats.filter(function (x) { return x.state === "working"; }).length;
  var fresh = chats.filter(function (x) { return x.state === "idle" && x.newReply; }).length;
  var dr = chats.filter(function (x) { return !!draftOf(x); }).length;
  if (working) parts.push(working + " working");
  if (fresh) parts.push(fresh + (fresh === 1 ? " new reply" : " new replies"));
  if (dr) parts.push(dr + (dr === 1 ? " draft" : " drafts"));
  var onLaptop = chats.filter(function (x) { return x.state === "laptop"; }).length;
  var cut = chats.filter(function (x) { return x.state === "idle" && x.interrupted; }).length;
  if (!parts.length && !onLaptop && !cut) parts.push(c || o ? chats.length + (chats.length === 1 ? " chat" : " chats") : "Nothing needs you");
  var sum = el("hero-sum");
  var lead = [];   // first, in their colours: on the laptop (rose), interrupted (red)
  if (onLaptop) lead.push(["hs-laptop", onLaptop + " on the laptop"]);
  if (cut) lead.push(["hs-interrupted", cut + " interrupted"]);
  if (lead.length) {
    sum.textContent = "";
    lead.forEach(function (l, i) { if (i) sum.appendChild(document.createTextNode(" \u00B7 ")); sum.appendChild(text("span", l[0], l[1])); });
    if (parts.length) sum.appendChild(document.createTextNode(" \u00B7 " + parts.join(" \u00B7 ")));
  } else {
    sum.textContent = parts.join(" \u00B7 ");
  }
  // the small name in the header (shown once the big one scrolls away) carries the same news
  if (openId === null) {
    el("sub").className = "sub" + (needs.hidden ? "" : " waiting");
    el("sub").textContent = needs.hidden ? el("hero-sum").textContent : needs.textContent;
  }
}

// Home screen scroll (FEATURES #37, 18 Dec): the chips rise with the list, shrink as they go, and stop in
// the header's row between the menu button and the dots; the big name fades as it goes under the header.
// --cp on the chips runs from 0 (at the top) to 1 (in the header) and follows the finger both ways; the
// sizes in app.css follow it. Past half way the chips are "small" (a count of 0 hides); once they're in
// the header it gets a thin line under it.
function setVar(e, k, v) { if (e && e.style && e.style.setProperty) e.style.setProperty(k, v); }
function updateScrolled() {
  var top = el("top"), chips = el("chips"), hero = el("hero");
  if (openId !== null || hero.hidden) { chips.className = "chips"; setVar(chips, "--cp", "0"); hero.style.opacity = ""; return; }
  var p = 0;
  if (hero.getBoundingClientRect) {
    var y = window.scrollY || 0, stick = 0;
    try { stick = window.getComputedStyle ? (parseFloat(window.getComputedStyle(chips).top) || 0) : 0; } catch (e) {}
    var dist = hero.getBoundingClientRect().bottom + y - stick;   // how far the list scrolls before the chips reach the header
    p = dist > 0 ? Math.max(0, Math.min(1, y / dist)) : 0;
    var m = el("menu"), h = el("hbtn");
    if (chips.getBoundingClientRect && m.getBoundingClientRect && h.getBoundingClientRect) {
      var n = chips.getBoundingClientRect();   // where the chips stop on each side: clear of both buttons (wider while away)
      if (n.width) {
        setVar(chips, "--cl", Math.max(16, Math.round(m.getBoundingClientRect().right - n.left)) + "px");
        setVar(chips, "--cr", Math.max(16, Math.round(n.right - h.getBoundingClientRect().left)) + "px");
      }
    }
  }
  p = Math.round(p * 1000) / 1000;
  setVar(chips, "--cp", String(p));
  hero.style.opacity = p ? String(Math.max(0, Math.round((1 - p * 1.6) * 100) / 100)) : "";
  top.className = "home" + (p >= 1 ? " chips-up" : "");
  chips.className = "chips" + (p >= 0.5 ? " small" : "");
}
var scrollQueued = false;
function onScroll() {
  if (scrollQueued) return;
  scrollQueued = true;
  var run = function () { scrollQueued = false; updateScrolled(); };
  if (window.requestAnimationFrame) window.requestAnimationFrame(run); else setTimeout(run, 16);
}

function secHead(name, cls) { return text("div", "sec-head" + (cls ? " " + cls : ""), name); }

// All: what needs you first, then what's working, then your folders with the rest.
function renderHome(data) {
  var chats = data.chats || [];
  var frag = document.createDocumentFragment();
  var n = needsItems(chats);
  var used = {};
  if (n.cmds.length || n.others.length) {
    var needsHead = secHead("Needs you", "needs");
    if (n.cmds.length >= 2) { needsHead.className += " has-all"; needsHead.appendChild(approveAllButton(n.cmds)); }
    frag.appendChild(needsHead);
    n.cmds.forEach(function (p) { frag.appendChild(waitCard(p)); });
    n.others.forEach(function (c) { frag.appendChild(makeCard(c)); });
    chats.forEach(function (c) { if (n.withCmd[c.id] || c.state === "waiting") used[c.id] = true; });
  }
  // commands that went to the laptop: you approve them at the Mac, so they're not under Needs you
  var onLaptop = chats.filter(function (c) { return !used[c.id] && c.state === "laptop"; });
  if (onLaptop.length) {
    frag.appendChild(secHead("On the laptop", "laptop"));
    onLaptop.forEach(function (c) { frag.appendChild(makeCard(c)); used[c.id] = true; });
  }
  // a chat Kiro gave up on mid-turn (its red dot on the laptop), until you open it on the phone or it runs again
  var cut = chats.filter(function (c) { return !used[c.id] && c.state !== "working" && c.interrupted && !c.archived; });
  if (cut.length) {
    var cutHead = secHead("Interrupted", "interrupted");
    if (resuming || canResumeHere()) { cutHead.className += " has-all"; cutHead.appendChild(resumeAllButton(cut)); }
    frag.appendChild(cutHead);
    cut.forEach(function (c) { frag.appendChild(makeCard(c)); used[c.id] = true; });
  }
  // a chat that just answered, until you open it on the phone: right under Needs you, so it isn't down in a folder
  var fresh = chats.filter(function (c) { return !used[c.id] && c.state !== "working" && c.newReply && !c.archived; });
  if (fresh.length) {
    frag.appendChild(secHead("New reply", "fresh"));
    fresh.forEach(function (c) { frag.appendChild(makeCard(c)); used[c.id] = true; });
  }
  var working = chats.filter(function (c) { return !used[c.id] && c.state === "working"; });
  if (working.length) {
    frag.appendChild(secHead("Working", "working"));
    working.forEach(function (c) { frag.appendChild(makeCard(c)); used[c.id] = true; });
  }
  // pinned on the phone (21 Dec): above the folders. One that's waiting, working or new shows up there
  // instead, with its small pin.
  var pinned = chats.filter(function (c) { return !used[c.id] && c.pinned && !c.archived; });
  if (pinned.length) {
    frag.appendChild(pinnedHead(pinned.length));
    pinned.forEach(function (c) { frag.appendChild(makeCard(c)); used[c.id] = true; });
  }
  var archived = chats.filter(function (c) { return !used[c.id] && c.archived; });   // at the very end
  archived.forEach(function (c) { used[c.id] = true; });
  var rest = chats.filter(function (c) { return !used[c.id]; });
  if (!foldersOn()) {   // no Session Folders on the Mac: one plain list, no folder headings
    if (rest.length && frag.children && frag.children.length) frag.appendChild(secHead("Chats"));
    rest.forEach(function (c) { frag.appendChild(makeCard(c)); });
  } else {
    var byFolder = {};
    rest.forEach(function (c) { var k = c.folderId || NONE; (byFolder[k] = byFolder[k] || []).push(c); });
    (data.folders || []).forEach(function (f) { if (byFolder[f.id] && byFolder[f.id].length) frag.appendChild(section(f.id, f.name, byFolder[f.id])); });
    if (byFolder[NONE] && byFolder[NONE].length) frag.appendChild(section(NONE, "No folder", byFolder[NONE]));
  }
  if (archived.length) frag.appendChild(archivedSection(archived, data.folders));
  el("list").innerHTML = "";
  el("list").appendChild(frag);
}

function renderFlat(sel, emptyMsg, pose) {
  var list = el("list");
  list.innerHTML = "";
  if (!sel.length) list.appendChild(emptyState(emptyMsg, pose || "tea"));
  else sel.forEach(function (c) { list.appendChild(makeCard(c)); });
}

function renderNeeds(chats) {
  var n = needsItems(chats);
  var list = el("list");
  list.innerHTML = "";
  if (!n.cmds.length && !n.others.length) { list.appendChild(emptyState("Nothing needs you right now.", "tea")); return; }
  n.cmds.forEach(function (p) { list.appendChild(waitCard(p)); });
  n.others.forEach(function (c) { list.appendChild(makeCard(c)); });
}

function renderList(data) {
  var chats = data.chats || [];
  countdowns = [];
  renderNewChatButton();
  renderChips(chats);
  renderHero(chats);
  if (!chats.length) {
    el("list").innerHTML = "";
    el("list").appendChild(emptyState("No chats for this project yet.", "wave"));
    return;
  }
  // waiting is rank 0, so a plain "|| 9" would send it to the end
  var rank = { waiting: 0, laptop: 1, working: 2, idle: 3 };
  var rankOf = function (c) { return c.state in rank ? rank[c.state] : 9; };
  if (filter === "active") {
    renderFlat(chats.filter(isActive)
      .sort(function (a, b) { return rankOf(a) - rankOf(b); }), "Nothing is working or waiting right now.", "read");
  } else if (filter === "needs") renderNeeds(chats);
  else if (filter === "drafts") {
    renderFlat(chats.filter(function (c) { return !!draftOf(c); })
      .sort(function (a, b) { return Math.max(b.draftAt || 0, picsAt[b.id] || 0) - Math.max(a.draftAt || 0, picsAt[a.id] || 0); }), "No drafts right now.", "draft");
  } else renderHome(data);
}

function pollList() {
  api("/api/chats?project=" + encodeURIComponent(projectKey || "")).then(function (d) {
    setConn(true);
    lastData = d;
    if (d.state) applyState(d.state, true);
    if (openId === null) renderList(d);
  }).catch(function (e) { setConn(false, e); });
}

// ---- a new chat from the phone (FEATURES #6): the round button at the bottom right of the home list opens an
// empty chat in this workspace; the first Send starts it in that workspace's Kiro window on the Mac, 10 a day ----
var NEW_CHAT = "new";   // openId while you write a new chat's first message
var justMade = null;    // the chat just started from here: the Mac may take a moment to show it
function newChatState() { return (lastData && lastData.newChat) || { show: false }; }
function renderNewChatButton() {
  var b = el("newchat"), s = newChatState(), show = !!s.show && openId === null;
  b.hidden = !show;
  b.className = "newchat" + (s.can ? "" : " off");
  b.setAttribute("aria-label", s.can ? "New chat" : "New chat: " + (s.note || "not now"));
  if (el("list").classList) el("list").classList.toggle("has-new", show);
}
function openNewChat() {
  var s = newChatState();
  if (!s.show) return;
  if (!s.can) { showToast(s.note || "Can't start a chat here now."); return; }
  openDetail(NEW_CHAT);
}
function renderNewChat() {
  var s = newChatState();
  el("heading").textContent = "New chat";
  el("sub").className = "sub";
  el("sub").textContent = (projectName || "") + (s.show && s.daily ? " \u00B7 " + s.left + " of " + s.daily + " left today" : "");
  lastControl = { canStop: false, canRestore: false };
  if (renderDetail.curId !== NEW_CHAT) { el("timeline").innerHTML = ""; renderDetail.curId = NEW_CHAT; renderDetail.sig = ""; }
  if (sending) return;
  renderComposer(s.can ? { show: "box", can: true, hint: "" } : { show: "note", note: s.note || "Prompting is off here.", sub: "" });
}
function pollNewChat() {
  renderNewChat();
  api("/api/chats?project=" + encodeURIComponent(currentKey() || "")).then(function (d) {
    setConn(true);
    lastData = d;
    if (d.state) applyState(d.state, true);
    if (openId === NEW_CHAT) renderNewChat();
  }).catch(function (e) { setConn(false, e); });
}

// ---- detail ----

function pendingFor(id) { return pending.filter(function (p) { return p.chatId && p.chatId === id; }); }

// The chat bar's time, in words: the server's "5s ago" / "4m ago" / "2h ago" / "3d ago" read as
// "<verb> just now" for the first minute, then "<verb> 4 min ago", "2 hours ago", "3 days ago".
function agoLabel(verb, ago) {
  var m = /^(\d+)([smhd]) ago$/.exec(String(ago || ""));
  if (!m) return ago ? verb + " " + ago : verb;
  var n = +m[1], unit = { m: " min", h: n === 1 ? " hour" : " hours", d: n === 1 ? " day" : " days" }[m[2]];
  return m[2] === "s" ? verb + " just now" : verb + " " + n + unit + " ago";
}
function finishedAgo(ago) { return agoLabel("Finished", ago); }

function detailStatus(d) {
  var mine = pendingFor(d.id).length;
  if (mine) return { cls: "waiting", text: mine > 1 ? mine + " commands to approve" : "Approve a command" };
  if (d.state === "working") return { cls: "working", text: d.activity ? cap(d.activity) : "Working" };
  if (d.state === "laptop") return { cls: "laptop", text: "Sent to laptop \u00B7 approve it at the Mac" };
  if (d.state === "waiting") return { cls: "waiting", text: cap(d.waiting || "approve a command") };
  if (d.interrupted) return { cls: "interrupted", text: agoLabel("Interrupted", d.ago) };
  if (d.stopped) return { cls: "", text: agoLabel("Stopped", d.ago) };
  return { cls: "", text: finishedAgo(d.ago) };
}

// ---- the message box (Prompting): grey when empty, blue while typing, violet while a draft
// you left waits; no lines under it. Problems show as a toast. ----

function setComposing(on) {
  if (document.body) document.body.className = on ? "composing" : "";
}

function renderComposer(s) {
  var box = el("composer");
  if (openId === null || !s || s.show === "none" || !s.show) {
    box.hidden = true; setComposing(false); talkEnd(); closeAttachSheet(); return;
  }
  lastSend = s;
  box.hidden = false; setComposing(true);
  var note = s.show === "note";
  el("compose-note").hidden = !note;
  el("compose-box").hidden = note;
  el("attach-chips").hidden = note || !attachments.length;
  if (note) {
    talkEnd(); closeAttachSheet();
    // all of today's prompts used: the server's own words for it, and the ghost out of breath beside them
    var tired = hasGhost() && typeof s.daily === "number" && s.note === s.daily + " of " + s.daily + " used today.";
    el("compose-note").className = "compose-note" + (tired ? " with-art" : "");
    el("compose-note-art").hidden = !tired;
    el("compose-note-art").innerHTML = tired ? KPGhost.svg("tired") : "";
    el("compose-note-main").textContent = s.note || "";
    el("compose-note-sub").textContent = s.sub || "";
    el("compose-note-cmd").hidden = !s.cmd;
    el("compose-note-cmd").textContent = s.cmd || "";
    return;
  }
  updateSendButton();
  growBox();
}

// The Mac took the message: a blue arrow lifts off the send button (half a second). It's its own
// element over the button, so the button itself stays exactly as it would.
function liftOff() {
  var a = text("span", "lift");
  a.setAttribute("aria-hidden", "true");
  el("compose-box").appendChild(a);
  setTimeout(function () { if (a.parentNode) a.parentNode.removeChild(a); }, 600);
}
function updateSendButton() {
  var b = el("compose-send");
  var t = el("compose-text");
  if (talk) return;   // while you talk it's the big blue button, until you let go
  // While Kiro is working (and Stop is possible), the round button is a grey Stop; a tap stops the chat.
  if (lastControl && lastControl.canStop) {
    b.className = "compose-send cstop";
    b.setAttribute("data-mode", "stop");
    b.setAttribute("aria-label", "Stop");
    b.textContent = "";
    b.disabled = stopping;
    boxEdge(t, false);
    return;
  }
  var typed = (t.value || "").trim().length > 0;
  // Otherwise one round button, as in WhatsApp: the mic while there's nothing to send (a greyed arrow where the
  // phone won't let a page listen: the home address is http), an arrow (send) once there is.
  var ready = typed || attachments.length > 0;
  var mode = sending ? "busy" : ready ? "ready" : canTalk() ? "mic" : "idle";
  b.disabled = sending || (ready ? (!lastSend || !lastSend.can) : mode !== "mic");
  b.className = "compose-send " + mode;
  b.setAttribute("data-mode", mode);
  b.textContent = sending ? "\u2026" : "";
  b.setAttribute("aria-label", mode === "mic" ? "Hold to talk" : "Send");
  boxEdge(t, typed);
}
// The box's edge: violet for a draft you left, blue for words you said, until the box is emptied. It keeps
// "tall" (set by growBox), which used to be dropped here.
function boxEdge(t, typed) {
  var draft = draftWasSaved && typed, heard = !draft && typed && heardIn != null && heardIn === openId;
  var tall = !!(t.classList && t.classList.contains("tall"));
  t.className = "compose-text" + (tall ? " tall" : "") + (draft ? " draft" : heard ? " heard" : "");
}
// Chrome lets a page listen only on a secure address (the tunnel's https; the home address is plain http)
function canTalk() { return !!(window.SpeechRecognition || window.webkitSpeechRecognition) && window.isSecureContext === true; }

// Documents (FEATURES #2): PDF, Word and text files go up like pictures; the Mac keeps a text copy Kiro can read.
var DOC_EXT = ["pdf", "docx", "doc", "rtf", "txt", "md", "markdown", "csv", "tsv", "json", "log", "xml", "yaml", "yml", "html", "htm"];
var PIC_MAX = 10 * 1024 * 1024, DOC_MAX = 20 * 1024 * 1024;
function extOf(name) { var m = /\.([A-Za-z0-9]+)$/.exec(String(name || "")); return m ? m[1].toLowerCase() : ""; }
// "picture", "doc", or null (it can't be sent): from the file's type, or from a name alone (a sent message)
function kindOf(name, type) {
  if (/^image\/(png|jpeg|webp)$/.test(type || "")) return "picture";
  var x = extOf(name);
  if (!type && /^(png|jpe?g|webp)$/.test(x)) return "picture";
  return DOC_EXT.indexOf(x) >= 0 ? "doc" : null;
}
function docIcon(name) {   // a page with the file's kind on it (PDF, DOCX, TXT)
  var s = text("span", "adoc-ic");
  s.setAttribute("aria-hidden", "true");
  s.setAttribute("data-ext", extOf(name).toUpperCase().slice(0, 4));
  return s;
}
function pagesLabel(a) { return a.pages ? a.pages + (a.pages === 1 ? " page \u00B7 " : " pages \u00B7 ") : ""; }
// A PDF's pages, counted from its page objects; 0 when they're packed away where this can't see them
function countPages(buf) {
  try {
    if (typeof TextDecoder === "undefined") return 0;
    var m = new TextDecoder("latin1").decode(new Uint8Array(buf)).match(/\/Type\s*\/Page(?![A-Za-z])/g);
    return m ? m.length : 0;
  } catch (e) { return 0; }
}
function sizeLabel(n) { return n >= 1048576 ? (n / 1048576).toFixed(1) + " MB" : Math.max(1, Math.round(n / 1024)) + " KB"; }
function dropUrl(a) { try { if (a.url && window.URL && window.URL.revokeObjectURL) window.URL.revokeObjectURL(a.url); } catch (e) {} }

function renderAttachments() {
  var box = el("attach-chips");
  box.innerHTML = "";
  attachments.forEach(function (a, i) {
    var doc = (a.kind || kindOf(a.name)) === "doc";
    var c = text("div", "achip" + (doc ? " adoc" : ""));
    if (doc) c.appendChild(docIcon(a.name));
    else if (a.url) { var img = document.createElement("img"); img.src = a.url; img.alt = ""; c.appendChild(img); }
    else c.appendChild(text("span", "athumb"));
    var t = text("div", "achip-text");
    t.appendChild(text("span", "achip-name", a.name));
    if (a.size) t.appendChild(text("span", "achip-size", pagesLabel(a) + sizeLabel(a.size)));   // a restored one: its size isn't known here
    c.appendChild(t);
    var x = text("button", "achip-x");
    x.setAttribute("aria-label", "Remove " + a.name);
    x.onclick = function () { dropUrl(a); attachments.splice(i, 1); renderAttachments(); updateSendButton(); };
    c.appendChild(x);
    box.appendChild(c);
  });
  box.hidden = !attachments.length || el("compose-box").hidden;
  syncComposerHeight();
}

function clearAttachments() { attachments.forEach(dropUrl); attachments = []; renderAttachments(); }

// Pictures waiting to go belong to a chat: leaving it puts them aside, opening it brings them back
// (kept in this page's memory, so a full reload of the page still empties them).
var attachmentsBy = {};
var picsAt = {};   // when each chat's pictures were added, for the Drafts list's newest-first order
function stashAttachments(id) {
  if (id !== null) { if (attachments.length) attachmentsBy[id] = attachments; else delete attachmentsBy[id]; }
  attachments = [];
  renderAttachments();
}
function restoreAttachments(id) {
  attachments = attachmentsBy[id] || [];
  renderAttachments();
}

// The message box starts one line tall and grows to four lines, then scrolls inside.
function growBox() {
  var t = el("compose-text");
  if (!t) return;
  t.style.height = "auto";
  if (!t.scrollHeight) return;   // hidden: sized again when it shows
  t.style.height = (t.scrollHeight + t.offsetHeight - t.clientHeight) + "px";
  if (t.classList) t.classList.toggle("tall", t.scrollHeight > t.clientHeight + 4 || t.offsetHeight > 60);
  syncComposerHeight();
}

// The chat ends where the message box starts, and moves up with it: when the box grows (more lines, a
// picture row) or the keyboard opens, a chat that was at the bottom stays at the bottom, like WhatsApp.
function syncComposerHeight() {
  var c = el("composer");
  if (!c || c.hidden || !c.offsetHeight) return;
  var atBottom = (window.innerHeight + window.scrollY) >= (document.body.scrollHeight - 160);
  document.documentElement.style.setProperty("--composer-h", c.offsetHeight + "px");
  if (atBottom && openId !== null) window.scrollTo(0, document.body.scrollHeight);
}

function addAttachments(files) {
  (files || []).forEach(function (f) {
    if (attachments.length >= 3) { showToast("3 files at most in one message."); return; }
    var kind = kindOf(f.name, f.type);
    if (!kind) { showToast("Only pictures, PDFs, Word and text files."); return; }
    if (kind === "picture" && f.size > PIC_MAX) { showToast("That picture is over 10 MB."); return; }
    if (kind === "doc" && f.size > DOC_MAX) { showToast("That file is over 20 MB."); return; }
    var url = null;   // a picture's preview; a document shows its kind instead
    if (kind === "picture") { try { url = window.URL && window.URL.createObjectURL ? window.URL.createObjectURL(f) : null; } catch (e) {} }
    var a = { file: f, kind: kind, name: f.name || (kind === "doc" ? "document" : "screenshot"), size: f.size || 0, url: url };
    attachments.push(a);
    if (openId !== null) picsAt[openId] = Date.now() / 1000;
    // A copy in the page straight away, so sending doesn't need the phone to read the file again later
    // (a screenshot still being saved, or the picker's access lapsing, makes that fail before anything
    // reaches the Mac). A picture that can't be read even now comes off with a note.
    if (f.arrayBuffer && typeof Blob !== "undefined") {
      a.reading = f.arrayBuffer().then(function (buf) {
        a.copy = new Blob([buf], { type: f.type });
        if (kind === "doc" && extOf(a.name) === "pdf" && (a.pages = countPages(buf))) renderAttachments();
      }, function () {
        dropUrl(a);
        attachments = attachments.filter(function (x) { return x !== a; });
        renderAttachments(); updateSendButton();
        showToast(kind === "doc" ? "Couldn't read that file. Attach it again." : "Couldn't read that picture. Attach it again.");
      });
    }
  });
  renderAttachments();
  updateSendButton();
}

// Each picture goes to the Mac first (into the chat's workspace); the message then names them.
// A picture that already went up (a Send that failed after it, tried again) is not sent twice:
// it remembers where it was saved, for that chat.
function uploadAll(id) {
  var paths = [];
  var chain = Promise.resolve();
  attachments.forEach(function (a) {
    chain = chain.then(function () {
      if (a.saved && a.saved.chat === id) { paths.push(a.saved.path); return; }
      // the connection dropping mid-upload gets one more try, a moment later
      var up = function (tries) {
        return Promise.resolve(a.reading).then(function () {
          // a new chat's first message has no chat yet: its files go to the workspace
          return fetch(id === NEW_CHAT ? "/api/upload?project=" + encodeURIComponent(currentKey() || "") : "/api/upload?chat=" + encodeURIComponent(id), {
            method: "POST", credentials: "same-origin", body: a.copy || a.file,
            // a document goes as plain bytes: text/plain is a type the Mac turns away (any page could send it)
            headers: { "Content-Type": (a.kind === "doc" ? "" : a.file.type) || "application/octet-stream", "X-File-Name": encodeURIComponent(a.name) },
          });
        }).catch(function (e) {
          if (tries < 1 || !e || e.name !== "TypeError") throw e;
          return new Promise(function (r) { setTimeout(r, UPLOAD_RETRY_MS); }).then(function () { return up(tries - 1); });
        });
      };
      return up(1).then(function (r) {
        if (r.status === 404) throw new Error("The Kiro Phone server on the Mac needs a restart before it can take pictures. Nothing was sent.");
        return r.json().catch(function () { return {}; }).then(function (j) {
          if (!r.ok) throw new Error(j.error || ("" + r.status));
          a.saved = { chat: id, path: j.path };
          paths.push(j.path);
        });
      });
    });
  });
  return chain.then(function () { return paths; });
}

var UPLOAD_RETRY_MS = 1500;

// Drafts: saved on the Mac a second after typing stops, and when you leave the chat.
function saveDraftNow(id, val) {
  drafts[id] = val;
  if (id === NEW_CHAT) return;   // a new chat's words stay on the phone until it starts
  (lastData.chats || []).forEach(function (c) { if (c.id === id) { c.draft = val.trim() ? oneLine(val, 80) : null; c.draftAt = Date.now() / 1000; } });
  if (!draftsOnMac) return;
  post("/api/draft", { chatId: id, text: val }).catch(function (e) {
    if (e && (e.message === "not found" || e.message === "404")) draftsOnMac = false;   // an older server: keep it on the phone
  });
}
function flushDraft() {
  if (!draftTimer || openId === null) return;
  clearTimeout(draftTimer);
  draftTimer = null;
  saveDraftNow(openId, el("compose-text").value || "");
}

function sendMessage() {
  if (openId === null || sending || !lastSend || !lastSend.can) return;
  var id = openId;
  var msg = (el("compose-text").value || "").trim();
  if (!msg && !attachments.length) return;
  sending = true;
  updateSendButton();
  uploadAll(id).then(function (paths) {
    var body = id === NEW_CHAT ? { project: currentKey() || "", text: msg } : { chatId: id, text: msg };
    if (paths.length) body.files = paths;
    return post(id === NEW_CHAT ? "/api/newchat" : "/api/prompt", body);
  }).then(function (r) {
    sending = false;
    if (draftTimer) { clearTimeout(draftTimer); draftTimer = null; }
    drafts[id] = "";
    draftWasSaved = false;
    (lastData.chats || []).forEach(function (c) { if (c.id === id) c.draft = null; });
    clearAttachments();
    delete attachmentsBy[id];
    if (openId === id) { el("compose-text").value = ""; heardIn = null; el("skill-pop").hidden = true; growBox(); }
    liftOff();
    if (id === NEW_CHAT) {   // it started on the Mac: open it, as the laptop does
      if (r && r.chatId) { justMade = r.chatId; if (openId === NEW_CHAT) openDetail(r.chatId); }
      pollState();
      return;
    }
    if (openId === id) { lastSend = Object.assign({}, lastSend, { can: false }); renderComposer(lastSend); }
    pollDetail(); pollState();
  }).catch(function (e) {
    sending = false;
    // The Mac says a picture it was sent is gone ("Attach it again"): send them all up afresh next time.
    // A restored picture has no copy on the phone to send, so it comes off the box.
    if (e && /Attach/.test(e.message || "")) {
      if (openId === id) {
        attachments = attachments.filter(function (a) { return !!(a.file || a.copy); });
        renderAttachments(); updateSendButton();
      }
      attachments.forEach(function (a) { a.saved = null; });
    }
    showToast(friendly(e, "Couldn't send it. Try again."));
    if (openId === id) renderComposer(lastSend);
    pollDetail();
  });
}

// ---- the chat's messages: a turn's steps fold into one line; approvals stay in view ----

var ATTACHED = "Attached from my phone (in this workspace; open them with your file reader):";
// files: the pictures' names as the chat shows them; paths: where the Mac saved them (".kiro-phone-uploads/…")
function picName(p) { return p.replace(/^\.kiro-phone-uploads\//, "").replace(/^\d{4}-\d{2}-\d{2} \d{6} /, ""); }
function splitAttached(s) {
  var i = s.indexOf(ATTACHED);
  if (i < 0) return { text: s, files: [], paths: [] };
  var lines = s.slice(i + ATTACHED.length).split("\n")
    .map(function (l) { return l.replace(/^\s*-\s*/, "").replace(/\s*\(read its text copy: [^)]*\)\s*$/, "").trim(); }).filter(Boolean);
  return { text: s.slice(0, i).replace(/\s+$/, ""), files: lines.map(picName),
           paths: lines.filter(function (p) { return /^\.kiro-phone-uploads\/[^\/\\]+\.(png|jpg|webp)$/.test(p) || (/^\.kiro-phone-uploads\/[^\/\\]+$/.test(p) && kindOf(p) === "doc"); }) };
}

function isApproval(it) { return it.who === "act" && /^asked to approve /.test(it.text || ""); }

// A command the gate handed to the laptop: rose while it waits there, grey once it's answered.
function laptopEl(it) {
  var m = text("div", "msg laptop" + (it.done ? " done" : ""));
  var head = text("div", "ml-head");
  head.appendChild(text("span", "ml-title", it.done ? "Sent to laptop \u00B7 " + it.done : "Sent to laptop"));
  head.appendChild(text("span", "ml-when", it.ago || ""));
  m.appendChild(head);
  if (it.text) m.appendChild(text("div", "ml-cmd mono", it.text));
  if (!it.done && it.note) m.appendChild(text("div", "ml-note", it.note));
  return m;
}

function messageEl(it) {
  if (it.who === "laptop") return laptopEl(it);
  var m = text("div", "msg " + it.who + (it.who === "you" && it.phone ? " sent-phone" : ""));
  if (it.who === "you" || it.who === "kiro") {
    // who spoke: a star for Kiro, a dot for you (blue when it came from the phone), the name in bold
    var meta = text("div", "meta");
    var who = text("span", "who");
    var mark = text("span", "mark"); mark.setAttribute("aria-hidden", "true");
    who.appendChild(mark);
    who.appendChild(text("span", "name", it.who === "you" ? "You" : "Kiro"));
    if (it.who === "you" && it.phone) { who.appendChild(document.createTextNode(" ")); who.appendChild(text("span", "phone", "from your phone")); }
    meta.appendChild(who);
    meta.appendChild(text("span", null, it.ago || ""));
    m.appendChild(meta);
    var parts = it.who === "you" ? splitAttached(it.text || "") : { text: it.text || "", files: [] };
    if (parts.text) m.appendChild(messageBody({ id: it.id, text: parts.text }));
    if (it.renders && it.renders.length) {   // its pictures and write-ups: cards under the words, outside the fold
      var rc = text("div", "rcards");
      it.renders.forEach(function (r) { rc.appendChild(renderCard(r)); });
      m.appendChild(rc);
    }
    if (parts.files.length) {
      var fl = text("div", "msg-files");
      parts.files.forEach(function (f) {
        var doc = kindOf(f) === "doc", c = text("div", "mfile" + (doc ? " doc" : ""));
        if (doc) c.appendChild(docIcon(f));
        c.appendChild(text("span", null, f)); fl.appendChild(c);
      });
      m.appendChild(fl);
    }
  } else if (isApproval(it)) {
    m.className = "msg wait";
    m.appendChild(text("div", null, cap(it.text)));
  } else {
    m.appendChild(text("div", null, it.text));
  }
  // hold a message: Copy for any message, Restore too on yours
  if ((it.who === "you" || it.who === "kiro") && it.id) { m.setAttribute("data-mid", it.id); attachRestoreHold(m, it); }
  return m;
}

function stepsBlock(group, live) {
  var key = group[0].id;
  var open = openSteps.has(key);
  var n = group.length;
  var wrap = text("div", "steps-wrap");
  var btn = text("button", "steps " + (live ? "live" : "done") + (open ? " open" : ""));
  var t = text("span", "st-text");
  if (live) {
    t.appendChild(text("span", "st-lead", cap(group[n - 1].text || "working")));
    t.appendChild(text("span", "st-count", " \u00B7 " + n + (n === 1 ? " step so far" : " steps so far")));
  } else {
    t.appendChild(text("span", "st-lead", "Ran " + n + (n === 1 ? " step" : " steps")));
  }
  btn.appendChild(t);
  btn.appendChild(text("span", "steps-chev"));
  btn.setAttribute("aria-expanded", open ? "true" : "false");
  btn.onclick = function () {
    if (openSteps.has(key)) openSteps.delete(key); else openSteps.add(key);
    renderDetail.sig = null;
    if (lastDetail) renderDetail(lastDetail);
  };
  wrap.appendChild(btn);
  if (open) {
    var list = text("div", "steps-list");
    group.forEach(function (g) { list.appendChild(text("div", "msg act", cap(g.text))); });
    wrap.appendChild(list);
  }
  return wrap;
}

// ---- a chat's renders: the pictures and write-ups it made (11 Dec). Never inside a message: a
// card under the message that made one, and the picture button in the bar lists them all. A
// picture opens full screen (pinch or double-tap to zoom, swipe for the chat's others, swipe down
// or Android's back to close, Save as a PNG); a write-up opens as a page. ----

var renders = { chat: null, count: 0, items: null, loading: null };   // the open chat's list, once fetched
var vw = null;                 // the viewer: { item, seq (the chat's pictures, oldest first), at }
var vz = { s: 1, x: 0, y: 0 };  // the picture's zoom and pan
var overlays = [];             // what Android's back gesture closes, the top one first
var skipPops = 0;              // back-steps taken here when closing by a tap, not by the gesture

function artUrl(id) { return "/api/artifact?id=" + encodeURIComponent(id); }
function fileBase(t) { return String(t || "").replace(/[^\w .()-]+/g, "").replace(/\s+/g, " ").trim().slice(0, 80) || "render"; }

function pushOverlay(name) {
  overlays.push(name);
  try { if (window.history && window.history.pushState) window.history.pushState({ kp: name }, ""); } catch (e) {}
}
function dropOverlay(name) {
  var i = overlays.lastIndexOf(name);
  if (i < 0) return;
  overlays.splice(i, 1);
  try { if (window.history && window.history.back) { skipPops++; window.history.back(); } } catch (e) { skipPops = Math.max(0, skipPops - 1); }
}
function onPop() {
  if (skipPops > 0) { skipPops--; return; }
  var top = overlays.pop();
  if (top === "viewer") closeViewer(true);
  else if (top === "list") closeRendersList(true);
  else if (top === "outfit") closeOutfits(true);
  else if (top === "settings") closeSettings(true);
}
function closeOverlays() { closeViewer(); closeRendersList(); closeAttachSheet(); talkEnd(); }

function renderCard(r) {
  var openable = r.kind === "picture" || r.kind === "writeup";
  var c = text(openable ? "button" : "div", "rcard" + (openable ? "" : " none"));
  var th = text("span", "rc-thumb" + (r.kind === "picture" ? "" : " doc"));
  if (r.kind === "picture") {
    var img = text("img");
    img.alt = ""; img.loading = "lazy"; img.decoding = "async"; img.src = artUrl(r.id);
    th.appendChild(img);
  }
  c.appendChild(th);
  var t = text("span", "rc-text");
  t.appendChild(text("span", "rc-title", r.title || "A render"));
  t.appendChild(text("span", "rc-kind", r.kind === "picture" ? "Picture" : (r.kind === "writeup" ? "Write-up" : "Open it on the Mac")));
  c.appendChild(t);
  if (openable) {
    c.setAttribute("aria-label", (r.kind === "picture" ? "Open the picture: " : "Read the write-up: ") + (r.title || ""));
    c.onclick = function (e) { if (e && e.stopPropagation) e.stopPropagation(); openViewer(r); };
  }
  return c;
}

// the picture button in the bar: shown in a chat that made any, with how many
function renderRendersButton(d) {
  var n = (d && d.rendersCount) || 0;
  el("rbtn").hidden = !(openId !== null && n > 0);
  el("rbtn-count").textContent = n > 99 ? "99+" : String(n);
  el("rbtn").setAttribute("aria-label", (n === 1 ? "1 render" : n + " renders") + " in this chat");
  if (!d) return;
  if (renders.chat !== d.id) renders = { chat: d.id, count: n, items: null, loading: null };
  else if (renders.count === -1) renders.count = n;
  else if (renders.count !== n) {   // a new one came: the list fetches again
    renders = { chat: d.id, count: n, items: null, loading: null };
    if (isListOpen()) loadRenders().then(function (items) { if (isListOpen()) renderRendersList(items); }).catch(function () {});
  }
}

function loadRenders() {
  var id = openId;
  if (id === null) return Promise.resolve([]);
  if (renders.chat !== id) renders = { chat: id, count: -1, items: null, loading: null };
  var r = renders;
  if (r.items) return Promise.resolve(r.items);
  if (r.loading) return r.loading;
  r.loading = api("/api/artifacts?chat=" + encodeURIComponent(id)).then(function (j) {
    r.items = (j && j.items) || []; r.loading = null; return r.items;
  }, function (e) { r.loading = null; throw e; });
  return r.loading;
}

function isListOpen() { return el("rl-sheet").className.indexOf("open") >= 0; }
function openRendersList() {
  if (openId === null) return;
  el("rl-sheet").className = "rl-sheet open";
  el("rl-scrim").className = "rl-scrim open";
  if (overlays.indexOf("list") < 0) pushOverlay("list");
  el("rl-sheet").scrollTop = 0;
  renderRendersList(renders.chat === openId ? renders.items : null);
  loadRenders().then(function (items) { if (isListOpen()) renderRendersList(items); })
    .catch(function () { if (isListOpen()) { closeRendersList(); showToast("Couldn't load this chat's renders."); } });
}
function closeRendersList(fromBack) {
  if (!isListOpen()) return;
  el("rl-sheet").className = "rl-sheet";
  el("rl-scrim").className = "rl-scrim";
  if (!fromBack) dropOverlay("list");
}
function renderRendersList(items) {
  var body = el("rl-body");
  body.innerHTML = "";
  if (!items) { el("rl-sub").textContent = ""; return; }
  var pics = items.filter(function (a) { return a.kind === "picture"; });
  var docs = items.filter(function (a) { return a.kind === "writeup"; });
  var said = [];
  if (pics.length) said.push(pics.length + (pics.length === 1 ? " picture" : " pictures"));
  if (docs.length) said.push(docs.length + (docs.length === 1 ? " write-up" : " write-ups"));
  el("rl-sub").textContent = said.join(", ") || "Nothing yet";
  if (pics.length) {
    body.appendChild(secHead("Pictures"));
    var grid = text("div", "rl-grid");
    pics.forEach(function (a) {
      var b = text("button", "rl-pic");
      b.setAttribute("aria-label", "Open the picture: " + a.title);
      var th = text("span", "rl-thumb"), img = text("img");
      img.alt = ""; img.loading = "lazy"; img.decoding = "async"; img.src = artUrl(a.id);
      th.appendChild(img);
      b.appendChild(th);
      b.appendChild(text("span", "rl-name", a.title));
      b.appendChild(text("span", "rl-when", a.when || ""));
      b.onclick = function () { openViewer(a); };
      grid.appendChild(b);
    });
    body.appendChild(grid);
  }
  if (docs.length) {
    body.appendChild(secHead("Write-ups"));
    var list = text("div", "rl-docs");
    docs.forEach(function (a) {
      var b = text("button", "rl-doc");
      b.setAttribute("aria-label", "Read the write-up: " + a.title);
      b.appendChild(text("span", "rc-thumb doc"));
      var t = text("span", "rc-text");
      t.appendChild(text("span", "rc-title", a.title));
      t.appendChild(text("span", "rc-kind", a.when || ""));
      b.appendChild(t);
      b.onclick = function () { openViewer(a); };
      list.appendChild(b);
    });
    body.appendChild(list);
  }
}

function openViewer(item) {
  if (!item) return;
  var wasOpen = !!vw;
  vw = { item: item, seq: [item], at: 0 };
  showViewerItem();
  if (!wasOpen) { el("viewer").hidden = false; pushOverlay("viewer"); }
  if (item.kind !== "picture") return;
  loadRenders().then(function (items) {
    if (!vw || vw.item.id !== item.id) return;
    var pics = items.filter(function (a) { return a.kind === "picture"; }).reverse();   // oldest first
    for (var i = 0; i < pics.length; i++) {
      if (pics[i].id === item.id) { vw.seq = pics; vw.at = i; renderViewerSub(); return; }
    }
  }).catch(function () {});
}
function renderViewerSub() {
  var a = vw.item;
  el("vw-sub").textContent = a.kind === "picture" ? (vw.seq.length > 1 ? "Picture " + (vw.at + 1) + " of " + vw.seq.length : "Picture")
                                                  : (a.when || "Write-up");
}
function showViewerItem() {
  var a = vw.item, pic = a.kind === "picture";
  el("vw-title").textContent = a.title || "A render";
  renderViewerSub();
  el("vw-stage").hidden = !pic;
  el("vw-doc").hidden = pic;
  vz = { s: 1, x: 0, y: 0 };
  if (pic) {
    var img = el("vw-img");
    img.style.transform = "";
    img.alt = a.title || "";
    img.onerror = function () { if (vw && vw.item.id === a.id) el("vw-sub").textContent = "Couldn't load this picture"; };
    img.src = artUrl(a.id);
    return;
  }
  var doc = el("vw-doc"), want = a.id;
  doc.innerHTML = "";
  doc.scrollTop = 0;
  fetch(artUrl(a.id), { credentials: "same-origin" })
    .then(function (r) { if (!r.ok) throw new Error(r.status); return r.text(); })
    .then(function (s) {
      if (!vw || vw.item.id !== want) return;
      if (/^(md|markdown)$/.test(a.format || "")) renderMarkdown(doc, s, true);
      else { var pre = text("pre", "md-pre mono"); pre.textContent = s; doc.appendChild(pre); }
    })
    .catch(function () { if (vw && vw.item.id === want) showToast("Couldn't open this write-up."); });
}
function closeViewer(fromBack) {
  if (!vw) return;
  vw = null;
  el("viewer").hidden = true;
  if (!fromBack) dropOverlay("viewer");
}
function vwStep(d) {
  if (!vw || vw.item.kind !== "picture") return;
  var n = vw.at + d;
  if (n < 0 || n >= vw.seq.length) { vwApply(); return; }   // the first or the last: it springs back
  vw.at = n;
  vw.item = vw.seq[n];
  showViewerItem();
}

function vwApply(dx, dy) {
  el("vw-img").style.transform = "translate(" + (vz.x + (dx || 0)) + "px," + (vz.y + (dy || 0)) + "px) scale(" + vz.s + ")";
}
function vwBox() {
  var st = el("vw-stage");
  return st.getBoundingClientRect ? st.getBoundingClientRect() : { left: 0, top: 0, width: 0, height: 0 };
}
function vwClamp() {   // zoomed in, the picture can't be dragged off the screen
  var r = vwBox(), W = r.width || 0, H = r.height || 0;
  if (vz.s <= 1.001) { vz = { s: 1, x: 0, y: 0 }; return; }
  vz.x = Math.min(0, Math.max(W - vz.s * W, vz.x));
  vz.y = Math.min(0, Math.max(H - vz.s * H, vz.y));
}
function vwZoomAt(s2, cx, cy) {   // to zoom s2, keeping the point (cx, cy) of the screen where it is
  s2 = Math.max(1, Math.min(6, s2));
  var k = s2 / vz.s;
  vz = { s: s2, x: cx - k * (cx - vz.x), y: cy - k * (cy - vz.y) };
  vwClamp(); vwApply();
}

// Save: a picture as it is, except an SVG, which most phones can't open, as a PNG drawn from it
function saveFile(href, name) {
  var a = document.createElement("a");
  a.href = href; a.download = name; a.rel = "noopener";
  if (a.click) a.click();
}
function svgToPng(url) {
  return new Promise(function (resolve, reject) {
    if (typeof Image === "undefined") { reject(new Error("no Image")); return; }
    var img = new Image();
    img.onload = function () {
      try {
        var w = img.naturalWidth || 1400, h = img.naturalHeight || 1000;
        var k = Math.min(2, 4096 / Math.max(w, h));
        var c = document.createElement("canvas");
        c.width = Math.round(w * k); c.height = Math.round(h * k);
        c.getContext("2d").drawImage(img, 0, 0, c.width, c.height);
        c.toBlob(function (b) { if (b) resolve(b); else reject(new Error("png")); }, "image/png");
      } catch (e) { reject(e); }
    };
    img.onerror = function () { reject(new Error("load")); };
    img.src = url;
  });
}
function saveViewerItem() {
  if (!vw) return;
  var a = vw.item, url = artUrl(a.id), base = fileBase(a.title);
  if (a.kind === "picture" && a.format === "svg") {
    svgToPng(url).then(function (blob) {
      var u = window.URL.createObjectURL(blob);
      saveFile(u, base + ".png");
      setTimeout(function () { try { window.URL.revokeObjectURL(u); } catch (e) {} }, 30000);
    }).catch(function () { saveFile(url, base + ".svg"); });
  } else if (a.kind === "picture") saveFile(url, base + "." + (a.format === "jpeg" ? "jpg" : a.format));
  else saveFile(url, base + (/^(md|markdown)$/.test(a.format || "") ? ".md" : ".txt"));
}

function renderDetail(d) {
  lastDetail = d;
  lastControl = { canStop: !!d.canStop, canRestore: RESTORE_ON && !!d.canRestore };
  el("heading").textContent = d.title;
  var st = detailStatus(d);
  el("sub").className = "sub " + st.cls;
  el("sub").textContent = st.text;
  renderRendersButton(d);
  var firstForChat = renderDetail.curId !== d.id;
  // a draft waiting on the Mac goes back in the box when the chat opens
  if (firstForChat && typeof d.draft === "string" && d.draft && !(el("compose-text").value || "").trim()) {
    el("compose-text").value = d.draft;
    growBox();
    drafts[d.id] = d.draft;
    draftWasSaved = true;
  }
  renderComposer(d.send);

  var items = d.timeline || [];
  var last = items.length ? items[items.length - 1] : null;
  var phones = items.filter(function (it) { return it.phone; }).length;
  var sig = d.id + "|" + items.length + "|" + (last ? last.id + last.who + last.text.length : "") + "|" + phones + "|" + d.state
    + "|" + (d.interrupted ? 1 : 0) + "|" + (lastSend && lastSend.can ? 1 : 0);
  if (!firstForChat && sig === renderDetail.sig) return;

  var atBottom = (window.innerHeight + window.scrollY) >= (document.body.scrollHeight - 140);
  var prevY = window.scrollY;
  var tl = el("timeline");
  tl.innerHTML = "";
  var i = 0;
  while (i < items.length) {
    if (items[i].who === "act" && !isApproval(items[i])) {
      var group = [];
      while (i < items.length && items[i].who === "act" && !isApproval(items[i])) { group.push(items[i]); i++; }
      tl.appendChild(stepsBlock(group, d.state === "working" && i === items.length));
      continue;
    }
    tl.appendChild(messageEl(items[i]));
    i++;
  }
  if (d.interrupted) tl.appendChild(interruptedNote(d));
  renderDetail.curId = d.id;
  renderDetail.sig = sig;
  if (selMsg) reselect();   // the timeline was rebuilt: put the blue ring back on the held message
  if (firstForChat || atBottom) window.scrollTo(0, document.body.scrollHeight);
  else window.scrollTo(0, prevY);
}

// Kiro gave up on this chat's last turn (its red dot on the laptop). Resume sends "resume", what you'd
// type on the laptop (one prompt); it shows only where the message box can send.
function interruptedNote(d) {
  var box = text("div", "int-note");
  var t = text("div", "int-text");
  t.appendChild(text("div", "int-title", "Interrupted"));
  t.appendChild(text("div", "int-sub", "Kiro stopped before it was done."));
  box.appendChild(t);
  if (lastSend && lastSend.can) {
    var b = text("button", "int-go", "Resume");
    b.onclick = function () {
      if (b.disabled) return;
      b.disabled = true;
      post("/api/prompt", { chatId: d.id, text: "resume" }).then(function () { pollDetail(); pollState(); })
        .catch(function (e) { b.disabled = false; showToast(friendly(e, "Couldn't send it. Try again.")); });
    };
    box.appendChild(b);
  }
  return box;
}
function pollDetail() {
  if (openId === null) return;
  // A page in the background (another tab in front, the browser behind another app, the screen off)
  // doesn't ask for its chat (22 Dec): the Mac counts every ask as the phone looking at it, so its reply
  // is no longer a New reply. A tab left on a chat (an alert's tap opens a new one) used to take the
  // chat's New reply away before you saw it. It asks again the moment it's in front (visibilitychange).
  if (document.hidden) return;
  if (openId === NEW_CHAT) { pollNewChat(); return; }
  var id = openId;
  api("/api/chat?id=" + encodeURIComponent(id)).then(function (d) { setConn(true); renderDetail(d); }).catch(function (e) {
    if (id === justMade && e && e.message === "404") return;   // just started: the Mac shows it in a moment
    setConn(false, e);
  });
}

function openDetail(id) {
  if (settingsOpen) closeSettings();
  if (openId !== null) { flushDraft(); drafts[openId] = el("compose-text").value || ""; stashAttachments(openId); }
  closeOverlays();
  exitSelect();
  el("rbtn").hidden = true;
  openId = id;
  el("newchat").hidden = true;
  expandedIds = new Set();
  openSteps = new Set();
  renderDetail.curId = null;
  lastSend = null; lastDetail = null;
  draftWasSaved = false; heardIn = null;
  restoreAttachments(id);
  // drafts kept on the Mac fill the box when the chat arrives; an older server: this phone's copy
  el("compose-text").value = (draftsOnMac && id !== NEW_CHAT) ? "" : (drafts[id] || "");
  growBox();
  el("composer").hidden = true; setComposing(false);
  el("top").className = "";
  el("hero").hidden = true;
  el("chips").hidden = true;
  el("list").hidden = true;
  el("detail").hidden = false;
  el("menu").hidden = true;
  el("back").hidden = false;
  window.scrollTo(0, 0);
  renderSheet();
  restart(pollDetail, DETAIL_POLL);
}

function closeDetail() {
  if (openId !== null) { flushDraft(); drafts[openId] = el("compose-text").value || ""; stashAttachments(openId); }
  closeOverlays();
  exitSelect();
  el("rbtn").hidden = true;
  openId = null;
  tucked = false;
  lastSend = null; lastDetail = null;
  draftWasSaved = false;
  el("composer").hidden = true; setComposing(false);
  el("detail").hidden = true;
  el("list").hidden = false;
  el("chips").hidden = false;
  el("hero").hidden = false;
  el("top").className = "home";
  el("back").hidden = true;
  el("menu").hidden = false;
  setHeading();
  renderSheet();
  if (lastData) renderList(lastData);
  updateScrolled();
  restart(pollList, LIST_POLL);
}

// ---- the Settings screen (24 Dec) ----
var settingsOpen = false;
function openSettings() {
  if (settingsOpen) return;
  closeDrawer(); closeOverlays(); exitSelect();
  settingsOpen = true;
  ["hero", "chips", "list", "detail"].forEach(function (id) { el(id).hidden = true; });
  el("settings").hidden = false;
  el("top").className = "";
  el("menu").hidden = true; el("back").hidden = false; el("hbtn").hidden = true;
  el("heading").textContent = "Settings";
  el("sub").textContent = "On this phone"; el("sub").className = "sub";
  renderSettings();
  window.scrollTo(0, 0);
  pushOverlay("settings");
}
function closeSettings(byGesture) {
  if (!settingsOpen) return;
  closeOutfits(byGesture);
  settingsOpen = false;
  el("settings").hidden = true;
  el("list").hidden = false; el("chips").hidden = false; el("hero").hidden = false;
  el("top").className = "home";
  el("back").hidden = true; el("menu").hidden = false; el("hbtn").hidden = false;
  setHeading();
  if (lastData) renderList(lastData);
  updateScrolled();
  window.scrollTo(0, 0);
  if (!byGesture) dropOverlay("settings");
}
function setSetting(k, v) {
  settings[k] = v;
  saveSettings();
  applySettings();
  renderSettings();
  if (lastData && !settingsOpen) renderList(lastData);
}
function stSection(title, rows, note) {
  var sec = text("section", "set-sec");
  var head = text("h2", "set-head", title);
  if (note) head.appendChild(text("span", "set-head-note", note));
  sec.appendChild(head);
  var card = text("div", "set-card");
  rows.forEach(function (r) { if (r) card.appendChild(r); });
  sec.appendChild(card);
  return sec;
}
function stRow(label, desc, control, stack) {
  var row = text("div", "set-row" + (stack ? " stack" : ""));
  var t = text("div", "set-text");
  var l = text("div", "set-label", label);
  t.appendChild(l);
  if (desc) t.appendChild(text("div", "set-desc", desc));
  row.appendChild(t);
  if (control) row.appendChild(control);
  return { row: row, label: l };
}
// one of a few choices, as a pill of buttons (a radio group to a screen reader)
function stChoice(label, desc, key, options) {
  var r = stRow(label, desc, null, true);
  var id = "set-" + key;
  r.label.id = id;
  var seg = text("div", "set-seg");
  seg.setAttribute("role", "radiogroup");
  seg.setAttribute("aria-labelledby", id);
  options.forEach(function (o) {
    var on = settings[key] === o[0];
    var b = text("button", on ? "on" : "", o[1]);
    b.setAttribute("role", "radio");
    b.setAttribute("aria-checked", on ? "true" : "false");
    b.onclick = function () { if (settings[key] !== o[0]) setSetting(key, o[0]); };
    seg.appendChild(b);
  });
  r.row.appendChild(seg);
  return r.row;
}
function stSwitch(label, desc, key, disabled) {
  var b = text("button", "switch" + (settings[key] ? " on" : ""));
  b.setAttribute("role", "switch");
  b.setAttribute("aria-checked", settings[key] ? "true" : "false");
  b.appendChild(text("span", "knob"));
  b.disabled = !!disabled;
  var r = stRow(label, desc, b);
  var id = "set-" + key;
  r.label.id = id;
  b.setAttribute("aria-labelledby", id);
  b.onclick = function () { setSetting(key, !settings[key]); };
  if (disabled) r.row.className += " off";
  return r.row;
}
var OUTFIT_NAMES = { classic: "Classic", seasonal: "Seasonal", party: "Party hat", shades: "Shades", witch: "Witch hat", crown: "Crown" };
function outfitDesc() {
  if (settings.outfit !== "seasonal" || typeof KPGhost === "undefined") return "";
  var now = KPGhost.wearing("seasonal");
  return now === "santa" ? "A Santa hat until 26 Dec." : now === "party" ? "A party hat for the new year." :
    now === "witch" ? "A witch hat until Halloween." : "Classic for now; hats for Halloween, Christmas and New Year.";
}
function renderSettings() {
  var v = el("settings");
  v.innerHTML = "";
  v.appendChild(stSection("Look", [
    stChoice("Text size", null, "text", [["default", "Default"], ["large", "Large"], ["largest", "Largest"]]),
  ]));
  var ghostOn = typeof KPGhost !== "undefined" && settings.ghost;
  var outfit = null;
  if (typeof KPGhost !== "undefined") {
    var pick = text("button", "set-value set-outfit");
    pick.setAttribute("aria-label", "His outfit: " + OUTFIT_NAMES[settings.outfit]);
    var art = text("span", "gart set-mini");
    art.setAttribute("aria-hidden", "true");
    art.innerHTML = KPGhost.svgIn("found", settings.outfit);
    pick.appendChild(art);
    pick.appendChild(text("span", "", OUTFIT_NAMES[settings.outfit]));
    pick.appendChild(text("span", "set-chev"));
    pick.disabled = !ghostOn;
    pick.onclick = openOutfits;
    var or = stRow("His outfit", outfitDesc(), pick);
    if (!ghostOn) or.row.className += " off";
    outfit = or.row;
  }
  v.appendChild(stSection("Motion", [
    stChoice("Animations", "Off holds everything still, the ghost too.", "motion", [["phone", "Match phone"], ["on", "On"], ["off", "Off"]]),
    typeof KPGhost !== "undefined" ? stSwitch("Kiro\u2019s ghost", "On empty screens and in a few notes.", "ghost") : null,
    outfit,
  ]));
  v.appendChild(stSection("Feel", [
    stSwitch("Buzz when you hold", "A chat, a message or the mic.", "buzz"),
    stSwitch("Ask before Approve all", "A second tap to confirm.", "confirmAll"),
  ]));
  // what's set on the Mac, to read here
  var ws = stRow("Enable a workspace", "Run this on the Mac:");
  ws.row.firstChild.appendChild(text("div", "set-cmd mono", "approvals enable <name>"));
  var rows = [ws.row];
  var host = (window.location && window.location.host) || "";
  if (host) {
    var cp = text("button", "set-copy");
    cp.setAttribute("aria-label", "Copy this address");
    cp.onclick = function () { copyPlain("https://" + host.replace(/^https?:\/\//, ""), "Address copied"); };
    rows.push(stRow("This address", host, window.location.protocol === "https:" ? cp : null).row);
  }
  if (lastKiro && lastKiro.version) rows.push(stRow("Kiro on the Mac", lastKiro.version + (lastKiro.differs ? " (Kiro Phone was tested with " + lastKiro.tested + ")" : "")).row);
  v.appendChild(stSection("On the Mac", rows));
  v.appendChild(text("p", "set-foot", "Look, Motion and Feel are kept in this browser. Chrome and Samsung Internet each keep their own."));
}
function copyPlain(s, done) {
  var ok = function () { showToast(done); };
  var no = function () { showToast("Couldn't copy it."); };
  try {
    if (navigator.clipboard && navigator.clipboard.writeText && window.isSecureContext) { navigator.clipboard.writeText(s).then(ok, no); return; }
  } catch (e) {}
  no();
}
// his outfits: a sheet from the bottom, one tap to choose
var outfitSheet = null, outfitScrim = null;
function openOutfits() {
  if (typeof KPGhost === "undefined" || outfitSheet) return;
  var scrim = text("div", "set-scrim");
  scrim.id = "outfit-scrim";
  scrim.onclick = function () { closeOutfits(); };
  var sheet = text("section", "set-sheet");
  sheet.id = "outfit-sheet";
  sheet.setAttribute("role", "dialog");
  sheet.setAttribute("aria-label", "His outfit");
  sheet.appendChild(text("div", "set-grab"));
  sheet.appendChild(text("div", "set-sheet-title", "His outfit"));
  sheet.appendChild(text("div", "set-sheet-sub", "Seasonal changes with the date: a witch hat in late October, a Santa hat until 26 Dec, a party hat for the new year."));
  var grid = text("div", "set-grid");
  KPGhost.outfits.forEach(function (o) {
    var b = text("button", "set-pick" + (settings.outfit === o ? " on" : ""));
    b.setAttribute("aria-pressed", settings.outfit === o ? "true" : "false");
    var art = text("span", "gart set-pick-g");
    art.setAttribute("aria-hidden", "true");
    art.innerHTML = KPGhost.svgIn(o === "classic" ? "wave" : "found", o);
    b.appendChild(art);
    b.appendChild(text("span", "", OUTFIT_NAMES[o]));
    b.onclick = function () { closeOutfits(); setSetting("outfit", o); };
    grid.appendChild(b);
  });
  sheet.appendChild(grid);
  document.body.appendChild(scrim);
  document.body.appendChild(sheet);
  outfitSheet = sheet; outfitScrim = scrim;
  pushOverlay("outfit");
}
function closeOutfits(byGesture) {
  if (!outfitSheet) return;
  [outfitSheet, outfitScrim].forEach(function (e) { if (e && e.parentNode) e.parentNode.removeChild(e); });
  outfitSheet = outfitScrim = null;
  if (!byGesture) dropOverlay("outfit");
}
function restart(fn, every) { if (timer) clearInterval(timer); fn(); timer = setInterval(fn, every); }

// ---- projects drawer (switcher) ----

var drawerNews = [];   // every workspace's new replies and interrupted chats (FEATURES #45)

function pollProjects() {
  api("/api/projects").then(function (d) {
    projects = d.projects || [];
    drawerNews = d.news || [];
    macBattery = d.battery || null;   // none from a Mac with no battery, or a server from before 18 Dec
    var cur = null, i;
    for (i = 0; i < projects.length; i++) { if (projects[i].key === projectKey) { cur = projects[i]; break; } }
    if (!cur) {
      for (i = 0; i < projects.length; i++) { if (projects[i].approvable) { cur = projects[i]; break; } }
      if (!cur && projects.length) cur = projects[0];
      projectKey = cur ? cur.key : null;
      saveProjectKey();
      if (openId === null) restart(pollList, LIST_POLL);
    }
    projectName = cur ? cur.name : "";
    if (openId === null) setHeading();
    renderDrawer();
    renderFooter();
    renderKiroNote(d.kiro);
  }).catch(function () {});
}

// A side-menu note, only when this Mac's Kiro isn't the version Kiro Phone was tested
// with: Kiro Phone reads Kiro's own files, which a Kiro update can change.
var lastKiro = null;   // the Mac's Kiro version, as the side menu last heard it (Settings shows it)
function renderKiroNote(k) {
  lastKiro = k || null;
  var n = el("kiro-note");
  if (!k || !k.differs || !k.version) { n.hidden = true; return; }
  n.textContent = "Kiro Phone was tested with Kiro " + k.tested + ". This Mac has " + k.version +
    ", so if something looks wrong, that may be why.";
  n.hidden = false;
}

// The Mac's battery, on the right of the side menu's Projects line (18 Dec): "Mac [battery] 86% · 20 h left",
// grey, amber at 20% or less on battery, a bolt when plugged in. Nothing for a Mac with no battery.
var macBattery = null;
function batteryEl(b) {
  if (!b || typeof b.pct !== "number") return null;
  var s = text("span", "dbat" + (b.onBattery && b.pct <= 20 ? " low" : ""));
  s.setAttribute("aria-label", "Mac battery: " + (b.label || b.pct + "%"));
  s.appendChild(text("span", "dbat-mac", "Mac"));
  var icon = text("span", "dbat-i" + (b.onBattery ? "" : " plug"));
  icon.setAttribute("aria-hidden", "true");
  var fill = text("i");
  fill.style.width = "calc((100% - 3px) * " + Math.max(0, Math.min(100, b.pct)) / 100 + ")";
  icon.appendChild(fill);
  s.appendChild(icon);
  s.appendChild(text("span", "dbat-t", b.label || b.pct + "%"));
  return s;
}
function renderDrawer() {
  var box = el("projects");
  box.innerHTML = "";
  var others = drawerNews.filter(function (n) { return n.project !== projectKey; });
  renderNews(box, others);
  el("menu-dot").hidden = !others.length;   // the menu button's green dot
  el("menu").setAttribute("aria-label", others.length ? "Projects, something new in another workspace" : "Projects");
  el("drawer-head").hidden = !!others.length;   // the list's headings come first, then "Projects"
  var head = el("drawer-head"), bat = batteryEl(macBattery);
  head.textContent = "Projects";
  if (others.length) { head = text("div", "drawer-sub", "Projects"); box.appendChild(head); }
  if (bat) head.appendChild(bat);
  var kinds = {};
  drawerNews.forEach(function (n) { if (!kinds[n.project] || n.kind === "interrupted") kinds[n.project] = n.kind; });
  projects.forEach(function (p) {
    var row = text("button", "proj" + (p.key === projectKey ? " sel" : ""));
    var k = kinds[p.key], dot = p.needs ? " needs" : (p.working ? " working" : (k === "interrupted" ? " interrupted" : (k ? " fresh" : "")));
    row.appendChild(text("span", "proj-dot" + dot));
    var mid = text("div", "proj-mid");
    mid.appendChild(text("div", "proj-name", p.name));
    var sub = p.chats + " " + (p.chats === 1 ? "chat" : "chats");
    if (p.approvable && p.left) sub += " \u00B7 " + p.left;
    if (p.needs) sub += " \u00B7 " + p.needs + " needs you";
    else if (p.arming) sub += " \u00B7 starts at its next command";
    else if (p.working) sub += " \u00B7 " + p.working + " active";
    mid.appendChild(text("div", "proj-sub", sub));
    row.appendChild(mid);
    // enabled project: whether its approvals are on right now; the rest are view only
    var on = p.approvable && isOn(p.key);
    row.appendChild(text("span", "proj-tag" + (on ? " appr" : ""), p.approvable ? (on ? "On" : "Off") : "View only"));
    row.onclick = function () { selectProject(p.key, p.name); };
    box.appendChild(row);
  });
}

// Other workspaces' chats that are new: interrupted ones first (red), then new replies (green), newest first
// in each. A tap opens the chat in its workspace, as an alert's link does (FEATURES #45).
function renderNews(box, items) {
  [["interrupted", "Interrupted"], ["reply", "New reply"]].forEach(function (g) {
    var these = items.filter(function (n) { return n.kind === g[0]; });
    if (!these.length) return;
    box.appendChild(text("div", "drawer-sub " + (g[0] === "reply" ? "fresh" : g[0]), g[1]));
    these.forEach(function (n) {
      var b = text("button", "dnews " + g[0]);
      var top = text("span", "dn-top");
      top.appendChild(text("span", "dn-title", n.title));
      top.appendChild(text("span", "dn-ago", String(n.ago || "").replace(/ ago$/, "")));
      b.appendChild(top);
      b.appendChild(text("span", "dn-ws", n.projectName));
      b.onclick = function () { closeDrawer(); openFromLink(n.id); };
      box.appendChild(b);
    });
  });
}

function selectProject(key, name) {
  closeDrawer();
  projectKey = key;
  projectName = name;
  saveProjectKey();
  renderDrawer();
  setHeading();
  renderFooter();
  if (openId !== null) closeDetail();
  else restart(pollList, LIST_POLL);
}

// From an alert: switch to that chat's workspace, open the chat, and let the
// approval sheet rise if one of its commands is waiting. ?open= is dropped from
// the address first, so a reload doesn't reopen the chat.
function openFromLink(id) {
  try {
    if (window.history && window.history.replaceState) window.history.replaceState(null, "", window.location.pathname || "/");
  } catch (e) {}
  api("/api/chat?id=" + encodeURIComponent(id)).then(function (d) {
    if (d.project && d.project !== projectKey) {
      projectKey = d.project;
      projectName = d.projectName || "";
      saveProjectKey();
      renderDrawer();
      renderFooter();
    }
    openDetail(id);
    renderDetail(d);
    pollState();
  }).catch(function () {});
}

function openDrawer() { pollProjects(); el("drawer").className = "drawer open"; el("drawer-scrim").className = "drawer-scrim open"; }
function closeDrawer() { el("drawer").className = "drawer"; el("drawer-scrim").className = "drawer-scrim"; }

// ---- approvals footer + per-chat sheet ----

// The footer switch belongs to the project on screen. Only an enabled project
// (the main workspace always; others while enabled on the Mac) can use it; on a view-only
// project it is greyed out and can't be tapped.
function currentProject() {
  for (var i = 0; i < projects.length; i++) { if (projects[i].key === projectKey) return projects[i]; }
  return null;
}
function currentApprovable() {
  var cur = currentProject();
  if (cur) return !!cur.approvable;
  var p = lastData && lastData.project;
  return !!(p && p.approvable && (!projectKey || p.key === projectKey));
}
function currentKey() {
  if (projectKey) return projectKey;
  var p = lastData && lastData.project;
  return p ? p.key : null;
}
function isOn(key) { return !!key && onKeys.indexOf(key) >= 0; }
// "7 days left" for a workspace enabled from the Mac; "" for the main workspace (no expiry)
function timeLeft() {
  var cur = currentProject();
  return cur && cur.until && cur.left ? cur.left : "";
}

// The header button (top right, every screen) says where this workspace stands: green On,
// grey Off, or View only. Tapping it opens the sheet with its Approvals and Prompting switches.
function renderFooter() { renderHeaderButton(); renderControls(); }   // (the name from when they sat in a footer)

// The header button: two dots, Approvals on the left and Prompting on the right. Green when on,
// a grey ring when off, a faint ring when the Mac hasn't enabled it. The same dots sit beside
// the two switches in its sheet.
function dotStates() {
  var key = currentKey();
  var can = currentApprovable();
  var on = can && isOn(key);
  var prOn = !!key && promptOnKeys.indexOf(key) >= 0;
  var prEnabled = !!key && promptableKeys.indexOf(key) >= 0;
  return { can: can, appr: !can ? "na" : (on ? "on" : "off"), pr: prOn ? "on" : (prEnabled && can ? "off" : "na") };
}

function renderHeaderButton() {
  var d = dotStates();
  appr = d.appr === "on";
  el("hbtn").className = "hbtn " + (!d.can ? "view" : (appr ? "on" : "off")) + (away.on ? " away" : "");
  el("hdot-away").hidden = !away.on;
  el("hdot-appr").className = "hdot " + d.appr;
  el("hdot-pr").className = "hdot " + d.pr;
  var say = { on: "on", off: "off", na: "not enabled on the Mac" };
  var label = (projectName || "This workspace") + ": " + (!d.can ? "view only" :
    "approvals " + say[d.appr] + ", prompting " + say[d.pr]) + ". Opens its switches.";
  el("hbtn").setAttribute("aria-label", label);
  el("hbtn").title = !d.can ? "View only" : "Approvals " + say[d.appr] + " \u00B7 Prompting " + say[d.pr];
}

function renderControls() {
  var can = currentApprovable();
  var key = currentKey();
  var on = can && isOn(key);
  var name = projectName || "this workspace";
  el("ctl-name").textContent = projectName || "This workspace";
  el("ctl-days").textContent = can ? timeLeft() : "View only";
  el("ctl-switches").hidden = !can;
  el("ctl-view").hidden = can;
  el("ctl-cmd").textContent = "approvals enable " + name;
  var sw = el("appr-switch");
  sw.className = "switch" + (on ? " on" : "");
  sw.disabled = !can;
  sw.setAttribute("aria-checked", on ? "true" : "false");
  // Prompting: only where it's enabled on the Mac and Approvals is on
  var prOn = !!key && promptOnKeys.indexOf(key) >= 0;
  var onMac = !!key && promptableKeys.indexOf(key) >= 0;
  var prCan = onMac && on;
  var ps = el("pr-switch");
  ps.className = "switch" + (prOn ? " on" : "");
  ps.disabled = !prCan && !prOn;
  ps.setAttribute("aria-checked", prOn ? "true" : "false");
  // one small note beside Prompting: the messages left today, or why the switch is greyed
  var desc = "";
  if (!onMac) desc = "Not enabled on the Mac";
  else if (!on && !prOn) desc = "Needs Approvals on";
  else if (promptLeftToday != null) desc = promptLeftToday + (promptLeftToday === 1 ? " prompt" : " prompts") + " left";
  el("pr-desc").textContent = desc;
  el("pr-label").className = "ctl-label" + (prCan || prOn ? "" : " faint");
  var d = dotStates();
  el("ctl-dot-appr").className = "hdot " + d.appr;
  el("ctl-dot-pr").className = "hdot " + d.pr;
  renderAway();
}

// The away timer's row in the sheet, with a switch like the other two (12 Dec). Turning it on shows the
// lengths to pick from, and picking one starts the timer; turning it on and then off again picks
// nothing. While it runs: when it ends, and two ways to make it longer; turning it off stops it. Plus
// the line under the home screen's name.
var AWAY_PICKS = [[30, "30 min"], [60, "1 h"], [90, "1 h 30"], [120, "2 h"], [180, "3 h"]];
var AWAY_MORE = [[30, "+30 min"], [60, "+1 h"]];
var awayChoosing = false;   // the switch was turned on and the lengths show; none picked yet
function renderAway() {
  var on = !!away.on, choosing = !on && awayChoosing;
  el("away-row").hidden = !awayKnown;
  el("away-chips").hidden = !awayKnown || !(on || choosing);
  el("away-note").textContent = on ? "until " + away.label : "every workspace";
  el("away-note").className = "ctl-note" + (on ? " on" : "");
  var sw = el("away-switch");
  sw.className = "switch" + (on || choosing ? " on" : "");
  sw.setAttribute("aria-checked", on || choosing ? "true" : "false");
  sw.disabled = awayBusy;
  var sig = on + "|" + choosing + "|" + awayBusy;
  if (renderAway.sig !== sig) {   // rebuilt only when it changes, not on every poll, so a tap isn't lost
    renderAway.sig = sig;
    var box = el("away-chips");
    box.innerHTML = "";
    (on ? AWAY_MORE : AWAY_PICKS).forEach(function (p) {
      var b = text("button", "away-chip", p[1]);
      b.disabled = awayBusy;
      b.setAttribute("aria-label", on ? p[1].replace("+", "") + " longer" : "Away for " + p[1]);
      b.onclick = function () { setAway(on ? { add: p[0] } : { minutes: p[0] }); };
      box.appendChild(b);
    });
  }
  el("hero-away").hidden = !on;
  el("hero-away").textContent = on ? "Away until " + away.label : "";
}
function setAway(body) {
  if (awayBusy) return;
  awayBusy = true;
  renderAway();
  post("/api/away", body).then(function (r) {
    awayBusy = false;
    awayChoosing = false;
    away = r || { on: false };
    renderHeaderButton(); renderAway();
    pollState();
  }).catch(function (e) {
    awayBusy = false;
    renderAway();
    showToast(friendly(e, "Couldn't change the timer. Try again."));
  });
}

function toggleAway() {
  if (awayBusy) return;
  if (away.on) { setAway({ stop: true }); return; }
  awayChoosing = !awayChoosing;
  renderAway();
}

function openControls() {
  renderControls();
  el("ctl-scrim").className = "ctl-scrim open";
  el("ctl-sheet").className = "ctl-sheet open";
}
function closeControls() {
  el("ctl-scrim").className = "ctl-scrim";
  el("ctl-sheet").className = "ctl-sheet";
  if (awayChoosing) { awayChoosing = false; renderAway(); }   // closed without picking a length: still off
}

function renderSheetLeft(p, count) {
  var box = el("sheet-left");
  box.innerHTML = "";
  var s = secsLeft(p);
  var more = (count || 0) > 1 ? " \u00B7 " + (count - 1) + " more after this" : "";
  var line = text("span", "sl-text");
  box.appendChild(line);
  if (s == null) { line.textContent = "Started " + (p.ago || "just now") + more; return; }   // a server from before the countdown
  line.appendChild(text("span", "t", clock(s) + " left"));
  line.appendChild(document.createTextNode(", then it asks on the laptop" + more));
}

function renderSheet() {
  var mine = openId ? pendingFor(openId) : [];
  var open = mine.length > 0 && !tucked;
  el("scrim").className = "scrim" + (open ? " open" : "");
  el("sheet").className = "sheet" + (open ? " open" : "");
  var showTucked = !!openId && mine.length > 0 && tucked;
  el("tucked").hidden = !showTucked;
  if (showTucked) el("tucked").textContent = mine.length + " waiting \u00B7 Review";
  if (open) {
    var p = mine[0];
    shownId = p.id;
    el("sheet-where").textContent = (p.chatTitle || "a chat") + (p.projectName ? " \u00B7 " + p.projectName : "");
    el("sheet-cmd").textContent = p.command;
    el("sheet-desc").hidden = !p.desc;
    el("sheet-desc").textContent = p.desc || "";
    renderSheetLeft(p, mine.length);
    el("allow").setAttribute("data-pid", p.id);   // which command these two buttons answer right now
    el("reject").setAttribute("data-pid", p.id);
    el("allow").disabled = el("reject").disabled = false;
  } else if (!mine.length) {
    shownId = null;
  }
}

// The open chat's command left the phone without an answer from here: its time ran out (or
// approvals went off), so the gate handed it to the laptop. Say so as the sheet slides away.
function noteSentToLaptop(before) {
  if (openId === null) return;
  var still = {};
  pending.forEach(function (p) { still[p.id] = true; });
  var gone = before.filter(function (b) {
    return !still[b.p.id] && !decidedIds[b.p.id] && ((b.left != null && b.left <= 6) || !isOn(b.p.project));
  });
  if (gone.length) showToast("Sent to laptop. Approve it at the Mac.", null, "laptop");
}

function applyState(st, fromList) {
  var was = onKeys.slice().sort().join(",");
  var before = (openId ? pendingFor(openId) : []).map(function (p) { return { p: p, left: secsLeft(p) }; });
  onKeys = (st && st.on) || [];
  pending = (st && st.pending) || [];
  pendingAt = Date.now();
  if (before.length) noteSentToLaptop(before);
  promptOnKeys = (st && st.promptOn) || [];
  promptableKeys = (st && st.promptable) || [];
  promptLeftToday = (st && typeof st.promptLeft === "number") ? st.promptLeft : null;
  awayKnown = !!(st && st.away);
  if (!awayBusy) away = (st && st.away) || { on: false, left: 0, label: "" };
  if (away.on) awayChoosing = false;   // started (here or from another phone): nothing left to pick
  renderFooter();
  renderSheet();
  if (onKeys.slice().sort().join(",") !== was) renderDrawer();  // keep the drawer's On/Off tags current
  var key = pending.map(function (p) { return p.chatId; }).sort().join(",");
  if (key !== lastPendingKey) {
    lastPendingKey = key;
    if (openId === null && !fromList) pollList();  // refresh the amber "Needs you" promptly
  }
}

function pollState() { api("/api/state").then(function (st) { setConn(true); applyState(st, false); }).catch(function (e) { setConn(false, e); }); }

function decidePending(decision) {
  if (!shownId) return;
  if (pressedElsewhere(shownId)) return;   // the finger went down on another command's button: not this one
  var id = shownId;
  decidedIds[id] = true;   // answered here: its leaving the sheet isn't "sent to laptop"
  el("allow").disabled = el("reject").disabled = true;
  post("/api/decide", { id: id, decision: decision }).then(function () {
    pending = pending.filter(function (p) { return p.id !== id; });
    renderSheet();
    pollState();
  }).catch(function () { el("allow").disabled = el("reject").disabled = false; });
}

// ---- wiring ----

el("back").onclick = function () { if (settingsOpen) closeSettings(); else closeDetail(); };
el("menu").onclick = openDrawer;
el("open-settings").onclick = openSettings;
el("drawer-scrim").onclick = closeDrawer;
el("appr-switch").onclick = function () {
  if (!currentApprovable()) return;  // view-only project: the switch does nothing
  var key = currentKey();
  if (!key) return;
  post("/api/approvals", { project: key, on: !isOn(key) }).then(function (r) {
    onKeys = onKeys.filter(function (k) { return k !== key; });
    if (r.on) onKeys.push(key);
    renderFooter(); renderDrawer(); pollState();
  }).catch(function () { pollState(); });
};
el("pr-switch").onclick = function () {
  var key = currentKey();
  if (!key) return;
  var prOn = promptOnKeys.indexOf(key) >= 0;
  if (!prOn && (promptableKeys.indexOf(key) < 0 || !isOn(key))) return;   // greyed out: nothing to do
  post("/api/prompting", { project: key, on: !prOn }).then(function (r) {
    promptOnKeys = promptOnKeys.filter(function (k) { return k !== key; });
    if (r.on) promptOnKeys.push(key);
    renderFooter(); pollState(); if (openId !== null) pollDetail();
  }).catch(function () { pollState(); });
};
// Typing, or words you said going in: kept as the chat's draft a second after the last change.
function boxChanged() {
  if (openId === null) return;
  var id = openId, val = el("compose-text").value || "";
  drafts[id] = val;
  growBox();
  if (!val.trim()) { draftWasSaved = false; heardIn = null; }   // emptied: the draft is gone, the box isn't violet (or blue)
  if (draftTimer) clearTimeout(draftTimer);
  draftTimer = setTimeout(function () { draftTimer = null; saveDraftNow(id, val); }, 1000);
  updateSendButton();
  skillPop(val);
}
el("compose-text").addEventListener("input", boxChanged);

// The / list (FEATURES #47): type / first in the box and the skills this chat can use pop up, by name. A tap
// puts /name and a space in the box; the chat on the Mac runs the skill as when it's typed there.
var skillsBy = {};   // chat id -> { at, names, asking } from the Mac
var SKILLS_FRESH_MS = 60000;
function skillPop(val) {
  var pop = el("skill-pop"), m = /^\/([A-Za-z0-9._-]*)$/.exec(val || "");
  if (!m || openId === null || talk) { pop.hidden = true; return; }
  var got = skillsBy[openId];
  if (!got || (!got.asking && Date.now() - got.at > SKILLS_FRESH_MS)) loadSkills(openId);
  var q = m[1].toLowerCase(), names = (skillsBy[openId] && skillsBy[openId].names) || [];
  var list = names.filter(function (n) { return n.toLowerCase().indexOf(q) === 0; })   // starts with it first
    .concat(names.filter(function (n) { return n.toLowerCase().indexOf(q) > 0; }));
  pop.innerHTML = "";
  list.forEach(function (n) {
    var b = text("button", "skill-row");
    b.type = "button";
    b.appendChild(text("span", "sk-slash", "/"));
    b.appendChild(text("span", null, n));
    b.onclick = function () { pickSkill(n); };
    pop.appendChild(b);
  });
  pop.hidden = !list.length;
}
function loadSkills(id) {
  var old = skillsBy[id];
  skillsBy[id] = { at: old ? old.at : 0, names: old ? old.names : [], asking: true };
  api(id === NEW_CHAT ? "/api/skills?project=" + encodeURIComponent(currentKey() || "") : "/api/skills?chat=" + encodeURIComponent(id)).then(function (r) {
    return r && Array.isArray(r.skills) ? r.skills : [];
  }, function () { return old ? old.names : []; }).then(function (names) {
    skillsBy[id] = { at: Date.now(), names: names };
    if (openId === id) skillPop(el("compose-text").value || "");
  });
}
function pickSkill(name) {
  var t = el("compose-text");
  t.value = "/" + name + " ";
  el("skill-pop").hidden = true;
  boxChanged();
  try { if (t.focus) t.focus(); } catch (e) {}
}
// a tap on the list keeps the keyboard up: the box keeps its focus
el("skill-pop").addEventListener("pointerdown", function (e) { if (e && e.preventDefault) e.preventDefault(); });
el("skill-pop").addEventListener("mousedown", function (e) { if (e && e.preventDefault) e.preventDefault(); });
// the box changes height on its own too (a note instead of the box, text wrapping, the keyboard)
if (typeof ResizeObserver !== "undefined" && el("composer") && el("composer").nodeType === 1) new ResizeObserver(syncComposerHeight).observe(el("composer"));
if (window.addEventListener) window.addEventListener("resize", syncComposerHeight);
if (window.visualViewport) window.visualViewport.addEventListener("resize", syncComposerHeight);

// The paperclip's sheet (FEATURES #2): Document, Photos, Camera. Each opens the phone's own picker.
var sheetOpen = false;
function pick(id) {
  closeAttachSheet();
  if (sending || attachments.length >= 3) { if (attachments.length >= 3) showToast("3 files at most in one message."); return; }
  if (el(id).click) el(id).click();
}
function openPicker() { pick("attach-input"); }
function openAttachSheet() { if (talk) return; sheetOpen = true; el("skill-pop").hidden = true; el("att-sheet").hidden = false; el("att-scrim").hidden = false; }
function closeAttachSheet() { sheetOpen = false; el("att-sheet").hidden = true; el("att-scrim").hidden = true; el("skill-pop").hidden = true; }
el("clip").onclick = function () { if (sheetOpen) closeAttachSheet(); else openAttachSheet(); };
el("att-scrim").onclick = closeAttachSheet;
el("att-doc").onclick = function () { pick("doc-input"); };
el("att-photos").onclick = openPicker;
el("att-camera").onclick = function () { pick("cam-input"); };

// ---- voice into words (FEATURES #46): hold the mic and talk, let go, and the words wait in the box ----
// The phone's own speech recognition (Chrome's Web Speech API, the service behind voice typing).
var talk = null;      // while you talk: { rec, kept, now, locked, done, t0, cap, tick, ends }
var heardIn = null;   // the chat whose box holds words you said (its edge stays blue)
var TALK_HOLD_MS = 200, TALK_CANCEL_PX = 90, TALK_LOCK_PX = 70, TALK_MAX_MS = 120000, TALK_END_MS = 1500;
// Chrome on Android can send again, longer, what it already sent: keep the longer one, not both
function joinHeard(a, b) {
  a = String(a || "").trim(); b = String(b || "").trim();
  if (!a || !b) return a || b;
  return b.toLowerCase().indexOf(a.toLowerCase()) === 0 ? b : a + " " + b;
}
function heardText(results) {
  var out = "";
  for (var i = 0; i < (results ? results.length : 0); i++) out = joinHeard(out, results[i] && results[i][0] ? results[i][0].transcript : "");
  return out;
}
function clockOf(ms) { var s = Math.floor(ms / 1000); return Math.floor(s / 60) + ":" + ("0" + (s % 60)).slice(-2); }
function talkLook() {   // the box while you talk: blue edge, dot, time, your words; the hint and the lock above
  var on = !!talk, locked = on && talk.locked, b = el("compose-send"), hint = el("rec-hint");
  if (el("composer").classList) el("composer").classList.toggle("rec", on);
  el("rec-bar").hidden = !on; hint.hidden = !on; el("rec-lock").hidden = !on || locked;
  hint.className = "rec-hint" + (locked ? " cancel" : "");
  hint.textContent = locked ? "Cancel" : "\u2039\u00A0 Slide left to cancel";
  hint.style.transform = "";
  if (!on) { el("rec-said").textContent = ""; el("rec-time").textContent = "0:00"; return; }
  b.className = "compose-send rec" + (locked ? " locked" : "");
  b.setAttribute("data-mode", "rec");
  b.setAttribute("aria-label", locked ? "Done talking" : "Talking. Let go when you're done");
  b.disabled = false;
}
function talkShow() {
  if (!talk) return;
  var said = el("rec-said"), w = el("rec-words");
  said.textContent = joinHeard(talk.kept, talk.now);
  if (w.classList) w.classList.toggle("long", said.offsetWidth > w.clientWidth);
}
function talkStart() {
  var R = window.SpeechRecognition || window.webkitSpeechRecognition;
  if (talk || !R || openId === null) return;
  var rec;
  try { rec = new R(); } catch (e) { return; }
  var me = talk = { rec: rec, kept: "", now: "", locked: false, done: false, t0: Date.now(), cap: null, tick: null, ends: [] };
  rec.continuous = true; rec.interimResults = true;
  try { if (navigator.language) rec.lang = navigator.language; } catch (e) {}
  rec.onresult = function (e) { if (talk === me) { me.now = heardText(e && e.results); talkShow(); } };
  rec.onerror = function (e) {
    if (talk !== me) return;
    var why = e && e.error;
    if (why === "not-allowed" || why === "service-not-allowed") { talkEnd(); showToast("The phone didn't let this page use the mic."); }
    else if (why === "audio-capture") { talkEnd(); showToast("No mic was found on the phone."); }
    else if (why === "network") { talkFinish(); showToast("Voice needs the internet. Try again."); }
  };
  rec.onend = function () {   // Chrome stops after a pause; while you still hold (or it's locked), it listens on
    if (talk !== me) return;
    me.kept = joinHeard(me.kept, me.now); me.now = "";
    var now = Date.now();
    me.ends = me.ends.filter(function (x) { return now - x < 2000; }).concat([now]);
    if (me.done || me.ends.length > 3) { talkFinish(); return; }   // done, or it keeps stopping at once
    try { rec.start(); } catch (e) { talkFinish(); }
  };
  try { rec.start(); } catch (e) { talk = null; return; }
  buzz();
  closeAttachSheet();
  var t = el("compose-text"); if (t.blur) t.blur();
  talkLook();
  me.cap = setTimeout(function () { if (talk === me) talkStop(); }, TALK_MAX_MS);
  me.tick = setInterval(function () { if (talk === me) el("rec-time").textContent = clockOf(Date.now() - me.t0); }, 500);
}
function talkStop() {   // let go (or the locked mic tapped, or two minutes up): the last words, then the box
  var me = talk;
  if (!me || me.done) return;
  me.done = true;
  try { me.rec.stop(); } catch (e) { talkFinish(); return; }
  setTimeout(function () { if (talk === me) talkFinish(); }, TALK_END_MS);   // no last word from the phone: keep what came
}
function talkFinish() {
  var me = talk;
  if (!me) return;
  var said = joinHeard(me.kept, me.now);
  talkEnd();
  if (!said || openId === null) return;
  var t = el("compose-text"), was = (t.value || "").replace(/\s+$/, "");
  t.value = ((was ? was + " " : "") + said).slice(0, 4000);
  heardIn = openId;
  boxChanged();
}
function talkEnd() {   // nothing listens any more; the box as it was
  var me = talk;
  if (!me) return;
  talk = null;
  clearTimeout(me.cap); clearInterval(me.tick);
  try { me.rec.onresult = me.rec.onerror = me.rec.onend = null; me.rec.abort(); } catch (e) {}
  talkLook();
  updateSendButton();
}
function talkCancel() { if (!talk) return; talkEnd(); buzz(); }
// The round button. A tap sends, or stops the chat while it works. With nothing to send it's the mic: hold it and
// talk, let go and the words wait in the box; slide left to cancel, or up to lock it (then tap it when you're
// done). A quick tap only says to hold it. A hold never sends.
(function () {
  var b = el("compose-send"), holdTimer = null, held = false, x0 = 0, y0 = 0;
  function stop() { if (holdTimer) { clearTimeout(holdTimer); holdTimer = null; } }
  b.addEventListener("pointerdown", function (e) {
    e = e || {};
    held = false; stop();
    x0 = e.clientX || 0; y0 = e.clientY || 0;
    var mode = b.getAttribute("data-mode");
    if (mode === "rec") return;   // locked: this tap finishes
    if (mode === "mic") {
      try { if (b.setPointerCapture && e.pointerId != null) b.setPointerCapture(e.pointerId); } catch (err) {}
      holdTimer = setTimeout(function () { holdTimer = null; held = true; talkStart(); }, TALK_HOLD_MS);
      return;
    }
    holdTimer = setTimeout(function () { holdTimer = null; held = true; }, 500);
  });
  b.addEventListener("pointermove", function (e) {
    if (!talk || talk.locked || !e) return;
    var dx = (e.clientX || 0) - x0, dy = (e.clientY || 0) - y0;
    if (dx < -TALK_CANCEL_PX) { held = true; talkCancel(); return; }
    if (dy < -TALK_LOCK_PX) {
      held = true; talk.locked = true; talkLook();
      buzz();
      return;
    }
    el("rec-hint").style.transform = dx < 0 ? "translateX(" + Math.round(dx / 2) + "px)" : "";
  });
  function up() {
    var quick = !!holdTimer && b.getAttribute("data-mode") === "mic";
    stop();
    if (talk && !talk.locked) { held = true; talkStop(); return; }
    if (quick) { held = true; showToast("Hold to talk."); }
  }
  b.addEventListener("pointerup", up);
  b.addEventListener("pointercancel", up);
  b.addEventListener("contextmenu", function (e) { if (e && e.preventDefault) e.preventDefault(); });
  b.onclick = function () {
    if (held) { held = false; return; }
    var mode = b.getAttribute("data-mode");
    if (mode === "rec") { talkStop(); return; }
    if (mode === "stop") { if (openId !== null) stopChat(openId, b); return; }
    if (mode === "ready") sendMessage();
  };
})();
el("rec-hint").onclick = function () { if (talk && talk.locked) talkCancel(); };
["attach-input", "doc-input", "cam-input"].forEach(function (id) {
  el(id).addEventListener("change", function () {
    var input = el(id);
    addAttachments(Array.prototype.slice.call(input.files || []));
    input.value = "";
  });
});
el("hbtn").onclick = openControls;
el("newchat").onclick = openNewChat;
if (window.addEventListener) window.addEventListener("scroll", onScroll, { passive: true });
el("ctl-scrim").onclick = closeControls;
el("disconnect").onclick = function () {
  // Log out: the server drops the unlock cookie; reloading lands on the key
  // screen when off-network, or just reopens the app at home. Approvals are
  // left as they are, so logging back in resumes approving.
  post("/api/disconnect", {}).then(function () {
    if (window.location && window.location.reload) window.location.reload();
  }).catch(function () { pollState(); });
};
el("allow").onclick = function () { decidePending("allow"); };
el("reject").onclick = function () { decidePending("deny"); };
el("scrim").onclick = function () { if (openId && pendingFor(openId).length) { tucked = true; renderSheet(); } };
el("tucked").onclick = function () { tucked = false; renderSheet(); };
el("move-scrim").onclick = closeMove;
el("away-switch").onclick = toggleAway;
el("rbtn").onclick = openRendersList;
el("rl-scrim").onclick = function () { closeRendersList(); };
el("vw-close").onclick = function () { closeViewer(); };
el("vw-save").onclick = saveViewerItem;
if (window.addEventListener) window.addEventListener("popstate", onPop);
try {
  var calmQuery = window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)");
  if (calmQuery && calmQuery.addEventListener) calmQuery.addEventListener("change", applySettings);
} catch (e) {}
document.addEventListener("keydown", function (e) {
  if (!vw) { if (e && e.key === "Escape" && isListOpen()) closeRendersList(); return; }
  if (e.key === "Escape") closeViewer();
  else if (e.key === "ArrowRight") vwStep(1);
  else if (e.key === "ArrowLeft") vwStep(-1);
});

// the renders list: swipe down from its top to close it, like the other sheets
(function () {
  var sy = null, sh = el("rl-sheet");
  sh.addEventListener("touchstart", function (e) { sy = (sh.scrollTop || 0) <= 0 ? e.touches[0].clientY : null; }, { passive: true });
  sh.addEventListener("touchmove", function (e) { if (sy != null && e.touches[0].clientY - sy > 60) { sy = null; closeRendersList(); } }, { passive: true });
  sh.addEventListener("touchend", function () { sy = null; }, { passive: true });
})();

// the viewer: two fingers zoom, one finger pans a zoomed picture, otherwise swipes to the next
// or the previous one, or down to close; a double tap zooms in on that spot, or back out
(function () {
  var st = el("vw-stage"), g = null, lastTap = null;
  function pt(t, r) { return { x: t.clientX - r.left, y: t.clientY - r.top }; }
  function begin(e) {
    var r = vwBox(), ts = (e && e.touches) || [];
    if (ts.length >= 2) {
      var a = pt(ts[0], r), b = pt(ts[1], r);
      g = { pinch: true, d: Math.hypot(a.x - b.x, a.y - b.y) || 1, c: { x: (a.x + b.x) / 2, y: (a.y + b.y) / 2 },
            base: { s: vz.s, x: vz.x, y: vz.y } };
    } else if (ts.length === 1) {
      g = { pinch: false, p: pt(ts[0], r), base: { s: vz.s, x: vz.x, y: vz.y }, t: Date.now(), moved: false, dx: 0, dy: 0 };
    } else g = null;
  }
  st.addEventListener("touchstart", function (e) { if (vw) begin(e); }, { passive: true });
  st.addEventListener("touchmove", function (e) {
    if (!g || !vw) return;
    var r = vwBox(), ts = (e && e.touches) || [];
    if (g.pinch && ts.length >= 2) {
      var a = pt(ts[0], r), b = pt(ts[1], r);
      var d = Math.hypot(a.x - b.x, a.y - b.y) || 1, m = { x: (a.x + b.x) / 2, y: (a.y + b.y) / 2 };
      var s2 = Math.max(1, Math.min(6, g.base.s * d / g.d)), k = s2 / g.base.s;
      vz = { s: s2, x: m.x - k * (g.c.x - g.base.x), y: m.y - k * (g.c.y - g.base.y) };
      vwClamp(); vwApply();
    } else if (!g.pinch && ts.length === 1) {
      var p = pt(ts[0], r);
      g.dx = p.x - g.p.x; g.dy = p.y - g.p.y;
      if (Math.abs(g.dx) > 8 || Math.abs(g.dy) > 8) g.moved = true;
      if (g.base.s > 1) { vz = { s: g.base.s, x: g.base.x + g.dx, y: g.base.y + g.dy }; vwClamp(); vwApply(); }
      else if (Math.abs(g.dx) > Math.abs(g.dy)) vwApply(g.dx, 0);   // it follows the finger to the next one
      else if (g.dy > 0) vwApply(0, g.dy);                          // or down, to close
    }
  }, { passive: true });
  st.addEventListener("touchend", function (e) {
    if (!g || !vw) { g = null; return; }
    if (g.pinch) { begin(e); return; }   // one finger still down: it pans from here
    var was = g;
    g = null;
    if (was.base.s <= 1) {
      if (Math.abs(was.dx) > 60 && Math.abs(was.dx) > 1.5 * Math.abs(was.dy)) { vwStep(was.dx < 0 ? 1 : -1); return; }
      if (was.dy > 110 && was.dy > 1.5 * Math.abs(was.dx)) { closeViewer(); return; }
    }
    if (!was.moved && Date.now() - was.t < 300) {
      var now = Date.now();
      if (lastTap && now - lastTap.t < 320 && Math.abs(lastTap.p.x - was.p.x) < 30 && Math.abs(lastTap.p.y - was.p.y) < 30) {
        lastTap = null;
        if (vz.s > 1) { vz = { s: 1, x: 0, y: 0 }; vwApply(); } else vwZoomAt(2.5, was.p.x, was.p.y);
        return;
      }
      lastTap = { t: now, p: was.p };
    }
    vwApply();
  }, { passive: true });
  st.addEventListener("touchcancel", function () { g = null; vwApply(); }, { passive: true });
})();

(function () {
  var sy = null;
  var sh = el("move-sheet");
  sh.addEventListener("touchstart", function (e) { sy = e.touches[0].clientY; }, { passive: true });
  sh.addEventListener("touchmove", function (e) { if (sy != null && e.touches[0].clientY - sy > 60) { sy = null; closeMove(); } }, { passive: true });
  sh.addEventListener("touchend", function () { sy = null; }, { passive: true });
})();

(function () {
  var sy = null;
  var sh = el("ctl-sheet");
  sh.addEventListener("touchstart", function (e) { sy = e.touches[0].clientY; }, { passive: true });
  sh.addEventListener("touchmove", function (e) { if (sy != null && e.touches[0].clientY - sy > 60) { sy = null; closeControls(); } }, { passive: true });
  sh.addEventListener("touchend", function () { sy = null; }, { passive: true });
})();

(function () {
  var sy = null;
  var sh = el("sheet");
  sh.addEventListener("touchstart", function (e) { sy = e.touches[0].clientY; }, { passive: true });
  sh.addEventListener("touchmove", function (e) { if (sy != null && e.touches[0].clientY - sy > 60) { sy = null; if (openId && pendingFor(openId).length) { tucked = true; renderSheet(); } } }, { passive: true });
  sh.addEventListener("touchend", function () { sy = null; }, { passive: true });
})();

(function () {
  var sx = null, sy = null;
  document.addEventListener("touchstart", function (e) {
    if (openId !== null) return;
    if (el("drawer").className.indexOf("open") >= 0) return;
    var t = e.touches[0];
    if (t.clientX <= 24) { sx = t.clientX; sy = t.clientY; }
  }, { passive: true });
  document.addEventListener("touchmove", function (e) {
    if (sx == null) return;
    var t = e.touches[0];
    if (t.clientX - sx > 50 && Math.abs(t.clientY - sy) < 45) { sx = null; openDrawer(); }
  }, { passive: true });
  document.addEventListener("touchend", function () { sx = null; }, { passive: true });
  var dx = null, dr = el("drawer");
  dr.addEventListener("touchstart", function (e) { dx = e.touches[0].clientX; }, { passive: true });
  dr.addEventListener("touchmove", function (e) { if (dx != null && dx - e.touches[0].clientX > 50) { dx = null; closeDrawer(); } }, { passive: true });
  dr.addEventListener("touchend", function () { dx = null; }, { passive: true });
})();

// A hidden one: tap the workspace's big name five times in two seconds, and the ghost flies by.
(function () {
  var taps = [];
  el("hero-name").addEventListener("click", function () {
    var now = Date.now();
    taps = taps.filter(function (t) { return now - t < 2000; }).concat([now]);
    if (taps.length < 5 || !hasGhost()) return;
    taps = [];
    var calm = isCalm();
    var f = text("div", "fly-by" + (calm ? " calm" : ""));
    f.setAttribute("aria-hidden", "true");
    f.innerHTML = KPGhost.svg("fly");
    document.body.appendChild(f);
    setTimeout(function () { if (f.parentNode) f.parentNode.removeChild(f); }, calm ? 1200 : 1700);
  });
})();
document.addEventListener("visibilitychange", function () { if (!document.hidden) { (openId === null ? pollList : pollDetail)(); pollState(); pollProjects(); } });

pollProjects();
setInterval(pollProjects, 6000);
restart(pollList, LIST_POLL);
setInterval(pollState, STATE_POLL);
setInterval(tick, 1000);   // the countdowns
pollState();
if (openLink) openFromLink(openLink);
