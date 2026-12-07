// Checks the "move to folder" UI in web/app.js, loaded headless with a small DOM
// stub and a fake server. No browser, nothing real is touched. Run: node tests/move_check.js
"use strict";
const fs = require("fs");
const path = require("path");
const vm = require("vm");

class El {
  constructor(id, tag) {
    this.id = id || ""; this.tagName = tag || "div";
    this.className = ""; this._text = ""; this.hidden = false; this.disabled = false;
    this.style = {}; this.attrs = {}; this.children = []; this.onclick = null;
    this.oncontextmenu = null; this.title = "";
  }
  set textContent(v) { this._text = String(v); this.children = []; }
  get textContent() { return this._text; }
  set innerHTML(v) { this._text = ""; this.children = []; }
  get innerHTML() { return ""; }
  setAttribute(k, v) { this.attrs[k] = String(v); }
  getAttribute(k) { return this.attrs[k]; }
  appendChild(c) { this.children.push(c); return c; }
  addEventListener() {}   // touch handlers aren't exercised here; we drive onclick/oncontextmenu
}

const byId = {};
const document = {
  hidden: false,
  body: { scrollHeight: 0 },
  getElementById: (id) => byId[id] || (byId[id] = new El(id)),
  createElement: (t) => new El("", t),
  createTextNode: (t) => { const e = new El("", "#text"); e.textContent = t; return e; },
  createDocumentFragment: () => new El("", "#fragment"),
  addEventListener() {},
};
const store = { kp_project: "pa", kp_filter: "all" };
const localStorage = { getItem: (k) => (k in store ? store[k] : null), setItem: (k, v) => { store[k] = String(v); } };

// fake server
let FOLDERS = [{ id: "f1", name: "Folder A" }, { id: "f2", name: "Folder B" }];
let CHATS = [{ id: "c1", title: "Dark mode", state: "idle", waiting: null, activity: null, preview: "hi", ago: "1m ago", folderId: null, needs: 0 }];
let moveResult = { ok: true };   // overridable per test
const posts = [];
function reply(data, status) { status = status || 200; return Promise.resolve({ ok: status < 400, status, json: () => Promise.resolve(data) }); }
function fetch(url, opts) {
  if (opts && opts.method === "POST") {
    const body = JSON.parse(opts.body || "{}");
    posts.push({ url, body });
    if (url === "/api/move") {
      if (moveResult.error) return reply({ error: moveResult.error }, 400);
      const f = FOLDERS.filter((x) => x.id === body.folderId)[0];
      return reply({ ok: true, chatId: body.chatId, folderId: body.folderId || null, folderName: f ? f.name : null });
    }
    return reply({});
  }
  if (url === "/api/projects") return reply({ projects: [{ key: "pa", name: "projA", chats: 1, working: 0, needs: 0, approvable: false, left: null, until: null }] });
  if (url.indexOf("/api/chats") === 0) return reply({ chats: CHATS, folders: FOLDERS, project: { key: "pa", approvable: false, left: null }, state: { approvals: false, on: [], arming: [], pending: [] } });
  if (url === "/api/state") return reply({ approvals: false, on: [], arming: [], pending: [] });
  return Promise.reject(new Error("unexpected " + url));
}

const ctx = vm.createContext({
  document, localStorage, fetch, console,
  window: { scrollTo() {}, innerHeight: 800, scrollY: 0, navigator: {} },
  navigator: {}, setInterval: () => 1, clearInterval() {}, setTimeout, clearTimeout,
});
vm.runInContext(fs.readFileSync(path.join(__dirname, "..", "web", "app.js"), "utf8"), ctx, { filename: "app.js" });

const flush = () => new Promise((r) => setTimeout(r, 20));
const fails = [];
function check(name, ok, info) { console.log((ok ? "PASS " : "FAIL ") + name + (ok || info == null ? "" : "  [" + info + "]")); if (!ok) fails.push(name); }
const sheetOpen = () => byId["move-sheet"].className.indexOf("open") >= 0;
function moveOptions() {   // the option buttons in the move list
  return byId["move-list"].children.filter((e) => e.tagName === "button");
}
function optLabel(b) { return b.children.length ? b.children[0].textContent : ""; }
function optTicked(b) { return b.children.some((x) => x.className === "tick"); }

(async () => {
  await flush();   // pollProjects + pollList have run; ctx.lastData is populated

  const c = ctx.lastData.chats[0];
  const card = ctx.makeCard(c);
  check("a tap opens the chat, not the move sheet", typeof card.onclick === "function" && !sheetOpen());

  // long-press / right-click opens the move sheet
  card.oncontextmenu({ preventDefault() {} });
  check("long-press opens the move sheet", sheetOpen());
  check("sheet names the chat", byId["move-sub"].textContent === "Dark mode", byId["move-sub"].textContent);
  const opts = moveOptions();
  check("lists the project's folders plus No folder", opts.length === 3, opts.map(optLabel));
  check("options are the two folders then No folder",
    optLabel(opts[0]) === "Folder A" && optLabel(opts[1]) === "Folder B" && optLabel(opts[2]) === "No folder", opts.map(optLabel));
  check("current (no folder) is ticked", optTicked(opts[2]) && !optTicked(opts[0]), opts.map(optTicked));

  // tap a folder -> posts the move, closes, shows a toast with Undo
  opts[0].onclick();
  await flush();
  const mv = posts[posts.length - 1];
  check("tapping a folder posts the move", mv.url === "/api/move" && mv.body.chatId === "c1" && mv.body.folderId === "f1", JSON.stringify(mv));
  check("sheet closes after the move", !sheetOpen());
  check("toast shows where it went", !byId.toast.hidden && byId["toast-msg"].textContent === "Moved to Folder A", byId["toast-msg"].textContent);
  check("toast offers Undo", !byId["toast-undo"].hidden && typeof byId["toast-undo"].onclick === "function");
  check("the chat's folder updated locally", c.folderId === "f1", c.folderId);

  // Undo puts it back to where it was (no folder)
  byId["toast-undo"].onclick();
  await flush();
  const un = posts[posts.length - 1];
  check("Undo posts the move back to no folder", un.url === "/api/move" && un.body.chatId === "c1" && un.body.folderId === null, JSON.stringify(un));
  check("toast says removed after undo", byId["toast-msg"].textContent === "Removed from folder", byId["toast-msg"].textContent);

  // re-open; the current folder now shows a tick, and tapping it is a no-op (just closes)
  c.folderId = "f2";
  const postsBefore = posts.length;
  ctx.openMove(c);
  const opts2 = moveOptions();
  check("current folder (Folder B) is ticked on reopen", optTicked(opts2[1]), opts2.map(optTicked));
  opts2[1].onclick();   // tap the folder it's already in
  await flush();
  check("tapping the current folder posts nothing", posts.length === postsBefore && !sheetOpen());

  // a project with no folders shows guidance instead of options
  c.folderId = null;
  FOLDERS = [];
  ctx.pollList();
  await flush();
  ctx.openMove(ctx.lastData.chats[0]);
  const opts3 = moveOptions();
  check("no folders: only No folder is offered", opts3.length === 1 && optLabel(opts3[0]) === "No folder", opts3.map(optLabel));
  check("no folders: a note explains to make one in Kiro", byId["move-list"].children.some((e) => (e.textContent || "").indexOf("Session Folders tab") >= 0));
  ctx.closeMove();

  // a server error surfaces in the toast
  FOLDERS = [{ id: "f1", name: "Folder A" }];
  ctx.pollList();
  await flush();
  moveResult = { error: "That folder belongs to a different project." };
  const c2 = ctx.lastData.chats[0];
  ctx.openMove(c2);
  moveOptions()[0].onclick();
  await flush();
  check("a server refusal shows in the toast", byId["toast-msg"].textContent === "That folder belongs to a different project.", byId["toast-msg"].textContent);
  check("toast has no Undo on an error", byId["toast-undo"].hidden);

  console.log(fails.length ? "\n" + fails.length + " FAILED" : "\nALL PASSED");
  process.exit(fails.length ? 1 : 0);
})();
