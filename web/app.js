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

var promptOnKeys = [];    // projects whose Prompting switch is on
var promptableKeys = [];  // projects enabled for prompting on the Mac (not lapsed)
var drafts = {};          // chat id -> what you've typed in its message box
var sending = false;      // a message is on its way to the Mac
var composeError = "";    // why the last Send didn't go (shown under the box)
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
function setHeading() { el("heading").textContent = projectName || "Chats"; }

function setConn(ok) { el("conn").className = "conn " + (ok ? "ok" : "bad"); }

function api(path) {
  return fetch(path, { credentials: "same-origin" }).then(function (r) { if (!r.ok) throw new Error(r.status); return r.json(); });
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
function pill(state) {
  var labels = { working: "Working", waiting: "Needs you", idle: "Idle" };
  return text("span", "pill " + state, labels[state] || state);
}

function makeCard(c) {
  var card = text("button", "card");
  attachLongPress(card, c);
  var top = text("div", "card-top");
  top.appendChild(text("span", "title", c.title));
  top.appendChild(text("span", "when", c.ago));
  card.appendChild(top);
  card.appendChild(pill(c.state));
  if (c.state === "waiting" && c.waiting) card.appendChild(text("div", "wait-line", "Needs you · " + c.waiting));
  else if (c.state === "working" && c.activity) card.appendChild(text("div", "line activity", c.activity));
  else if (c.preview) card.appendChild(text("div", "line", c.preview));
  return card;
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
      if (!foldersOn()) return;   // no Session Folders on the Mac: a hold does nothing
      fired = true;
      try { if (window.navigator && navigator.vibrate) navigator.vibrate(15); } catch (err) {}
      openMove(c);
    }, 500);
  }, { passive: true });
  card.addEventListener("touchmove", function (e) {
    var t = e.touches[0];
    if (Math.abs(t.clientX - sx) > 10 || Math.abs(t.clientY - sy) > 10) clear();  // a scroll, not a hold
  }, { passive: true });
  card.addEventListener("touchend", clear, { passive: true });
  card.addEventListener("touchcancel", clear, { passive: true });
  card.oncontextmenu = function (e) { e.preventDefault(); if (!foldersOn()) return; fired = true; openMove(c); };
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
  setMoveHead("Move to folder", c.title);
  renderMoveList(c);
  el("move-scrim").className = "move-scrim open";
  el("move-sheet").className = "move-sheet open";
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
  back.onclick = function () { setMoveHead("Move to folder", c.title); renderMoveList(c); };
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
    showToast((e && e.message) ? e.message : "Couldn't move it", null);
  });
}

function showToast(msg, undoFn) {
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
function renderMarkdown(container, src) {
  var lines = String(src || "").split("\n");
  var i = 0;
  while (i < lines.length) {
    var line = lines[i];
    if (/^\s*```/.test(line)) {
      var buf = []; i++;
      while (i < lines.length && !/^\s*```/.test(lines[i])) { buf.push(lines[i]); i++; }
      if (i < lines.length) i++;
      var pre = text("pre", "md-pre mono"); pre.textContent = buf.join("\n");
      container.appendChild(pre); continue;
    }
    if (/^\s*$/.test(line)) { i++; continue; }
    var h = line.match(/^\s*(#{1,6})\s+(.*)$/);
    if (h) { var hd = text("div", "md-h"); inlineMd(hd, h[2]); container.appendChild(hd); i++; continue; }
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
           !/^\s*#{1,6}\s+/.test(lines[i]) && !/^\s*[-*]\s+/.test(lines[i]) && !/^\s*\d+\.\s+/.test(lines[i])) { para.push(lines[i]); i++; }
    var p = text("div", "md-p");
    for (var j = 0; j < para.length; j++) { if (j) p.appendChild(document.createElement("br")); inlineMd(p, para[j]); }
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
  if (chats.some(function (c) { return c.state === "working"; })) return "working";
  return "";
}

function section(key, name, chats) {
  var wrap = text("div", "folder");
  var isOpen = !collapsed.has(key);
  var head = text("button", "folder-head");
  var chev = text("span", "chev" + (isOpen ? "" : " closed"), "\u203A");
  head.appendChild(chev);
  head.appendChild(text("span", "folder-name", name));
  var gs = groupState(chats);
  if (gs) head.appendChild(text("span", "folder-dot " + gs));
  head.appendChild(text("span", "folder-count", String(chats.length)));
  var body = text("div", "folder-body");
  if (!isOpen) body.style.display = "none";
  chats.forEach(function (c) { body.appendChild(makeCard(c)); });
  head.onclick = function () {
    if (collapsed.has(key)) { collapsed.delete(key); body.style.display = ""; chev.className = "chev"; }
    else { collapsed.add(key); body.style.display = "none"; chev.className = "chev closed"; }
    saveCollapsed();
  };
  wrap.appendChild(head); wrap.appendChild(body); return wrap;
}

function chip(key, label, count, kind) {
  var b = text("button", "chip" + (kind ? " " + kind : "") + (filter === key ? " sel" : ""));
  if (kind) b.appendChild(text("span", "cdot"));
  b.appendChild(text("span", null, count != null ? label + " " + count : label));
  b.onclick = function () { filter = key; saveFilter(); renderList(lastData); };
  return b;
}

function renderChips(chats) {
  var active = chats.filter(function (c) { return c.state === "working" || c.state === "waiting"; }).length;
  var needs = chats.filter(function (c) { return c.state === "waiting"; }).length;
  var box = el("chips");
  box.innerHTML = "";
  box.appendChild(chip("all", "All", null, null));
  box.appendChild(chip("active", "Active", active, "active"));
  box.appendChild(chip("needs", "Needs you", needs, "needs"));
}

function renderFolders(data) {
  var list = el("list");
  var chats = data.chats || [];
  var folders = data.folders || [];
  var byFolder = {};
  chats.forEach(function (c) { var k = c.folderId || NONE; (byFolder[k] = byFolder[k] || []).push(c); });
  var frag = document.createDocumentFragment();
  var left = timeLeft();
  if (!foldersOn()) {   // no Session Folders on the Mac: one plain list, no folder headings
    list.innerHTML = "";
    chats.forEach(function (c) { frag.appendChild(makeCard(c)); });
    list.appendChild(frag);
    el("sub").className = "sub";
    el("sub").textContent = chats.length + " " + (chats.length === 1 ? "chat" : "chats") + (left ? " \u00B7 " + left : "");
    return;
  }
  folders.forEach(function (f) { if (byFolder[f.id] && byFolder[f.id].length) frag.appendChild(section(f.id, f.name, byFolder[f.id])); });
  if (byFolder[NONE] && byFolder[NONE].length) frag.appendChild(section(NONE, "No folder", byFolder[NONE]));
  list.innerHTML = "";
  list.appendChild(frag);
  el("sub").className = "sub";
  el("sub").textContent = chats.length + " " + (chats.length === 1 ? "chat" : "chats") + " \u00B7 " +
    (left || (folders.length + " " + (folders.length === 1 ? "folder" : "folders")));
}

function renderFlat(data, pred, emptyMsg, label) {
  var list = el("list");
  var rank = { waiting: 0, working: 1, idle: 2 };
  var sel = (data.chats || []).filter(pred).sort(function (a, b) { return (rank[a.state] || 9) - (rank[b.state] || 9); });
  list.innerHTML = "";
  if (!sel.length) list.appendChild(text("div", "empty", emptyMsg));
  else sel.forEach(function (c) { list.appendChild(makeCard(c)); });
  el("sub").className = "sub";
  el("sub").textContent = sel.length + " " + (sel.length === 1 ? "chat" : "chats") + " " + label;
}

function renderList(data) {
  renderChips(data.chats || []);
  if (!(data.chats || []).length) {
    el("list").innerHTML = "";
    el("list").appendChild(text("div", "empty", "No chats for this project yet."));
    el("sub").textContent = "this project";
    return;
  }
  if (filter === "active") renderFlat(data, function (c) { return c.state === "working" || c.state === "waiting"; }, "Nothing is working or waiting right now.", "working or waiting");
  else if (filter === "needs") renderFlat(data, function (c) { return c.state === "waiting"; }, "Nothing needs you right now.", "need you");
  else renderFolders(data);
}

function pollList() {
  api("/api/chats?project=" + encodeURIComponent(projectKey || "")).then(function (d) {
    setConn(true);
    lastData = d;
    if (d.state) applyState(d.state, true);
    if (openId === null) renderList(d);
  }).catch(function () { setConn(false); });
}

// ---- detail ----

function pendingFor(id) { return pending.filter(function (p) { return p.chatId && p.chatId === id; }); }

function detailStatus(d) {
  if (pendingFor(d.id).length) return { cls: "waiting", text: "Needs you · approve a command" };
  if (d.state === "working") return { cls: "working", text: "Working" + (d.activity ? " · " + d.activity : "") };
  if (d.state === "waiting") return { cls: "waiting", text: "Needs you · " + (d.waiting || "approve a command") };
  return { cls: "", text: "Idle · last active " + d.ago };
}

// ---- the message box (Prompting) ----

function setComposing(on) {
  if (document.body) document.body.className = on ? "composing" : "";
}

function renderComposer(s) {
  var box = el("composer");
  if (openId === null || !s || s.show === "none" || !s.show) {
    box.hidden = true; setComposing(false); return;
  }
  lastSend = s;
  box.hidden = false; setComposing(true);
  var note = s.show === "note";
  el("compose-note").hidden = !note;
  el("compose-box").hidden = note;
  el("compose-hint").hidden = note;
  if (note) {
    el("compose-note-main").textContent = s.note || "";
    el("compose-note-sub").textContent = s.sub || "";
    el("compose-note-cmd").hidden = !s.cmd;
    el("compose-note-cmd").textContent = s.cmd || "";
    return;
  }
  var hint = el("compose-hint");
  if (sending) { hint.className = "compose-hint"; hint.textContent = "Sending to the Mac\u2026"; }
  else if (composeError) { hint.className = "compose-hint error"; hint.textContent = composeError; }
  else { hint.className = "compose-hint" + (s.can ? "" : " busy"); hint.textContent = s.hint || ""; }
  updateSendButton();
}

function updateSendButton() {
  var b = el("compose-send");
  var typed = (el("compose-text").value || "").trim().length > 0;
  b.disabled = sending || !lastSend || !lastSend.can || !typed;
  b.textContent = sending ? "\u2026" : "Send";
}

function sendMessage() {
  if (openId === null || sending || !lastSend || !lastSend.can) return;
  var id = openId;
  var msg = (el("compose-text").value || "").trim();
  if (!msg) return;
  sending = true; composeError = "";
  renderComposer(lastSend);
  post("/api/prompt", { chatId: id, text: msg }).then(function () {
    sending = false;
    drafts[id] = "";
    if (openId === id) el("compose-text").value = "";
    showToast("Sent to the chat on your Mac");
    if (openId === id) { lastSend = Object.assign({}, lastSend, { can: false, hint: "Kiro is working. Send unlocks when it's done." }); renderComposer(lastSend); }
    pollDetail(); pollState();
  }).catch(function (e) {
    sending = false;
    composeError = (e && e.message && e.message.length > 3) ? e.message : "Couldn't send it. Try again.";
    if (openId === id) renderComposer(lastSend);
    pollDetail();
  });
}

function renderDetail(d) {
  el("heading").textContent = d.title;
  var st = detailStatus(d);
  el("sub").className = "sub " + st.cls;
  el("sub").textContent = st.text;
  renderComposer(d.send);

  var items = d.timeline || [];
  var last = items.length ? items[items.length - 1] : null;
  var phones = items.filter(function (it) { return it.phone; }).length;
  var sig = d.id + "|" + items.length + "|" + (last ? last.who + last.text.length : "") + "|" + phones;
  var firstForChat = renderDetail.curId !== d.id;
  if (!firstForChat && sig === renderDetail.sig) return;

  var atBottom = (window.innerHeight + window.scrollY) >= (document.body.scrollHeight - 140);
  var prevY = window.scrollY;
  var tl = el("timeline");
  tl.innerHTML = "";
  items.forEach(function (it) {
    var m = text("div", "msg " + it.who);
    if (it.who === "you" || it.who === "kiro") {
      var meta = text("div", "meta");
      if (it.who === "you" && it.phone) {
        var who = text("span", null, "You \u00B7 ");
        who.appendChild(text("span", "phone", "from your phone"));
        meta.appendChild(who);
      } else {
        meta.appendChild(text("span", null, it.who === "you" ? "You" : "Kiro"));
      }
      meta.appendChild(text("span", null, it.ago || ""));
      m.appendChild(meta);
      m.appendChild(messageBody(it));
    } else {
      m.appendChild(text("div", null, it.text));
    }
    tl.appendChild(m);
  });
  renderDetail.curId = d.id;
  renderDetail.sig = sig;
  if (firstForChat || atBottom) window.scrollTo(0, document.body.scrollHeight);
  else window.scrollTo(0, prevY);
}

function pollDetail() {
  if (openId === null) return;
  api("/api/chat?id=" + encodeURIComponent(openId)).then(function (d) { setConn(true); renderDetail(d); }).catch(function () { setConn(false); });
}

function openDetail(id) {
  if (openId !== null) drafts[openId] = el("compose-text").value || "";
  openId = id;
  expandedIds = new Set();
  renderDetail.curId = null;
  composeError = ""; lastSend = null;
  el("compose-text").value = drafts[id] || "";
  el("composer").hidden = true; setComposing(false);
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
  if (openId !== null) drafts[openId] = el("compose-text").value || "";
  openId = null;
  tucked = false;
  composeError = ""; lastSend = null;
  el("composer").hidden = true; setComposing(false);
  el("detail").hidden = true;
  el("list").hidden = false;
  el("chips").hidden = false;
  el("back").hidden = true;
  el("menu").hidden = false;
  setHeading();
  renderSheet();
  restart(pollList, LIST_POLL);
}

function restart(fn, every) { if (timer) clearInterval(timer); fn(); timer = setInterval(fn, every); }

// ---- projects drawer (switcher) ----

function pollProjects() {
  api("/api/projects").then(function (d) {
    projects = d.projects || [];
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
function renderKiroNote(k) {
  var n = el("kiro-note");
  if (!k || !k.differs || !k.version) { n.hidden = true; return; }
  n.textContent = "Kiro Phone was tested with Kiro " + k.tested + ". This Mac has " + k.version +
    ", so if something looks wrong, that may be why.";
  n.hidden = false;
}

function renderDrawer() {
  var box = el("projects");
  box.innerHTML = "";
  projects.forEach(function (p) {
    var row = text("button", "proj" + (p.key === projectKey ? " sel" : ""));
    row.appendChild(text("span", "proj-dot" + (p.needs ? " needs" : (p.working ? " working" : ""))));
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

function openDrawer() { el("drawer").className = "drawer open"; el("drawer-scrim").className = "drawer-scrim open"; }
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

function renderFooter() {
  var can = currentApprovable();
  appr = can && isOn(currentKey());
  var on = appr;
  el("footer").className = (on ? "" : "off") + (can ? "" : " view-only");
  el("appr-dot").className = "appr-dot" + (on ? " on" : "");
  el("appr-label").textContent = can ? "Approvals" : "View only";
  var sw = el("appr-switch");
  sw.className = "switch" + (on ? " on" : "");
  sw.disabled = !can;
  sw.setAttribute("aria-checked", on ? "true" : "false");
  sw.title = can ? "Approvals on/off" : "This project is view only";
  // Prompting: only where it's enabled on the Mac and Approvals is on
  var key = currentKey();
  var prOn = !!key && promptOnKeys.indexOf(key) >= 0;
  var prCan = !!key && promptableKeys.indexOf(key) >= 0 && on;
  var ps = el("pr-switch");
  ps.className = "switch pr" + (prOn ? " on" : "");
  ps.disabled = !prCan && !prOn;
  ps.setAttribute("aria-checked", prOn ? "true" : "false");
  ps.title = prCan || prOn ? "Prompting on/off" : (promptableKeys.indexOf(key) < 0
    ? "Enable prompting on the Mac: prompting enable <name>" : "Switch Approvals on first");
  el("pr-label").className = "appr-label pr-label" + (prCan || prOn ? "" : " faint");
}

function renderSheet() {
  var mine = openId ? pendingFor(openId) : [];
  var open = mine.length > 0 && !tucked;
  el("scrim").className = "scrim" + (open ? " open" : "");
  el("sheet").className = "sheet" + (open ? " open" : "");
  var showTucked = !!openId && mine.length > 0 && tucked;
  el("tucked").hidden = !showTucked;
  if (showTucked) el("tucked").textContent = mine.length + " waiting · Review";
  if (open) {
    var p = mine[0];
    shownId = p.id;
    el("sheet-cmd").textContent = p.command;
    el("sheet-ctx").textContent = (mine.length > 1 ? (mine.length - 1) + " more after this · " : "") + "started " + p.ago;
    el("allow").disabled = el("reject").disabled = false;
  } else if (!mine.length) {
    shownId = null;
  }
}

function applyState(st, fromList) {
  var was = onKeys.slice().sort().join(",");
  onKeys = (st && st.on) || [];
  pending = (st && st.pending) || [];
  promptOnKeys = (st && st.promptOn) || [];
  promptableKeys = (st && st.promptable) || [];
  renderFooter();
  renderSheet();
  if (onKeys.slice().sort().join(",") !== was) renderDrawer();  // keep the drawer's On/Off tags current
  var key = pending.map(function (p) { return p.chatId; }).sort().join(",");
  if (key !== lastPendingKey) {
    lastPendingKey = key;
    if (openId === null && !fromList) pollList();  // refresh the amber "Needs you" promptly
  }
}

function pollState() { api("/api/state").then(function (st) { setConn(true); applyState(st, false); }).catch(function () { setConn(false); }); }

function decidePending(decision) {
  if (!shownId) return;
  var id = shownId;
  el("allow").disabled = el("reject").disabled = true;
  post("/api/decide", { id: id, decision: decision }).then(function () {
    pending = pending.filter(function (p) { return p.id !== id; });
    renderSheet();
    pollState();
  }).catch(function () { el("allow").disabled = el("reject").disabled = false; });
}

// ---- wiring ----

el("back").onclick = closeDetail;
el("menu").onclick = openDrawer;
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
el("compose-text").addEventListener("input", function () {
  if (openId !== null) drafts[openId] = el("compose-text").value || "";
  if (composeError) { composeError = ""; renderComposer(lastSend); }
  updateSendButton();
});
el("compose-send").onclick = sendMessage;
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

(function () {
  var sy = null;
  var sh = el("move-sheet");
  sh.addEventListener("touchstart", function (e) { sy = e.touches[0].clientY; }, { passive: true });
  sh.addEventListener("touchmove", function (e) { if (sy != null && e.touches[0].clientY - sy > 60) { sy = null; closeMove(); } }, { passive: true });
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

document.addEventListener("visibilitychange", function () { if (!document.hidden) { (openId === null ? pollList : pollDetail)(); pollState(); pollProjects(); } });

pollProjects();
setInterval(pollProjects, 6000);
restart(pollList, LIST_POLL);
setInterval(pollState, STATE_POLL);
pollState();
if (openLink) openFromLink(openLink);
