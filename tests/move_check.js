// Checks the "move to folder" UI in web/app.js, loaded headless with a small DOM
// stub and a fake server: moving a chat, Undo, and making a new folder from the
// list. No browser, nothing real is touched. Run: node tests/move_check.js
"use strict";
const fs = require("fs");
const path = require("path");
const vm = require("vm");

class El {
  constructor(id, tag) {
    this.id = id || ""; this.tagName = tag || "div";
    this.className = ""; this._text = ""; this.hidden = false; this.disabled = false;
    this.style = {}; this.attrs = {}; this.children = []; this.onclick = null;
    this.oncontextmenu = null; this.title = ""; this.value = "";
  }
  set textContent(v) { this._text = String(v); this.children = []; }
  get textContent() { return this._text; }
  set innerHTML(v) { this._text = ""; this.children = []; }
  get innerHTML() { return ""; }
  setAttribute(k, v) { this.attrs[k] = String(v); }
  getAttribute(k) { return this.attrs[k]; }
  removeAttribute(k) { delete this.attrs[k]; }
  appendChild(c) { this.children.push(c); return c; }
  addEventListener() {}   // touch handlers aren't exercised here; we drive onclick/oncontextmenu
  focus() { this.focused = true; }
  blur() { this.focused = false; }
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
let moveResult = { ok: true };     // overridable per test
let folderResult = { ok: true };   // overridable per test
const madeHere = new Set();
let nextId = 1;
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
    if (url === "/api/folder") {
      if (folderResult.error) return reply({ error: folderResult.error }, folderResult.status || 400);
      const name = String(body.name || "").trim();
      const prev = (CHATS.filter((x) => x.id === body.chatId)[0] || {}).folderId || null;
      let f = FOLDERS.filter((x) => x.name.toLowerCase() === name.toLowerCase())[0];
      const created = !f;
      if (!f) { f = { id: "new" + nextId++, name }; FOLDERS.push(f); madeHere.add(f.id); }
      return reply({ ok: true, chatId: body.chatId, folderId: f.id, folderName: f.name, created, prevFolderId: prev });
    }
    if (url === "/api/folder/undo") {
      const back = FOLDERS.filter((x) => x.id === body.prevFolderId)[0];
      const removed = madeHere.has(body.folderId);
      if (removed) { FOLDERS = FOLDERS.filter((x) => x.id !== body.folderId); madeHere.delete(body.folderId); }
      return reply({ ok: true, chatId: body.chatId, folderId: back ? back.id : null, folderName: back ? back.name : null, removedFolder: removed });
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
function optLabel(b) { return b.children.filter((x) => x.className !== "tick" && x.className !== "plus").map((x) => x.textContent).join(""); }
function optTicked(b) { return b.children.some((x) => x.className === "tick"); }
function form() {   // the New folder form: label, input, note, actions(create, back)
  const kids = byId["move-list"].children;
  const actions = kids.filter((e) => e.className === "nf-actions")[0];
  return {
    label: kids.filter((e) => e.tagName === "label")[0],
    input: kids.filter((e) => e.tagName === "input")[0],
    msg: kids.filter((e) => e.id === "nf-msg")[0],
    create: actions && actions.children[0],
    back: actions && actions.children[1],
  };
}
function type(f, s) { f.input.value = s; f.input.oninput(); }

(async () => {
  await flush();   // pollProjects + pollList have run; ctx.lastData is populated

  const c = ctx.lastData.chats[0];
  const card = ctx.makeCard(c);
  check("a tap opens the chat, not the move sheet", typeof card.onclick === "function" && !sheetOpen());

  // long-press / right-click opens the move sheet
  card.oncontextmenu({ preventDefault() {} });
  check("long-press opens the move sheet", sheetOpen());
  // since 21 Dec the sheet is titled with the chat, then Pin Session and Archive Session, then "Move to folder"
  check("sheet title names the chat", byId["move-title"].textContent === "Dark mode", byId["move-title"].textContent);
  const acts = () => (byId["move-acts"].children || []).map((e) => (e.children && e.children.length ? e.children.map((c) => c.textContent).join("") : e.textContent));
  check("...then Pin Session, Archive Session and Move to folder", JSON.stringify(acts()) === JSON.stringify(["Pin Session", "Archive Session", "Move to folder"]),
        JSON.stringify(acts()));
  const opts = moveOptions();
  check("lists the project's folders, No folder and New folder", opts.length === 4, opts.map(optLabel));
  check("options are the two folders, No folder, then New folder",
    optLabel(opts[0]) === "Folder A" && optLabel(opts[1]) === "Folder B" && optLabel(opts[2]) === "No folder"
    && optLabel(opts[3]) === "New folder", opts.map(optLabel));
  check("New folder row is styled apart", opts[3].className.indexOf("move-new") >= 0, opts[3].className);
  check("current (no folder) is ticked", optTicked(opts[2]) && !optTicked(opts[0]) && !optTicked(opts[3]), opts.map(optTicked));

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

  // ---- New folder ----
  c.folderId = null;
  ctx.openMove(c);
  moveOptions()[3].onclick();
  let f = form();
  check("New folder: the sheet becomes the name form", byId["move-title"].textContent === "New folder"
    && byId["move-sub"].textContent === "In projA", byId["move-title"].textContent + " / " + byId["move-sub"].textContent);
  check("New folder: a labelled field, max 40 characters", f.label && f.input && f.label.attrs.for === f.input.id
    && f.input.maxLength === 40 && f.label.textContent === "Folder name");
  check("New folder: the field gets the focus (keyboard up)", f.input.focused === true);
  check("New folder: Create and move is grey while empty", f.create.disabled === true && f.create.textContent === "Create and move");
  type(f, "Research");
  check("typing a name enables Create and move", f.create.disabled === false && f.create.textContent === "Create and move" && f.msg.textContent === "");
  type(f, "  folder a ");
  check("a name the project has (any capitals) says so", f.msg.textContent.indexOf("You already have a Folder A folder here") === 0, f.msg.textContent);
  check("...and the button moves there instead", f.create.textContent === "Move to Folder A", f.create.textContent);
  type(f, "Research");
  check("back to a new name: note cleared", f.msg.textContent === "" && f.create.textContent === "Create and move");

  f.create.onclick();
  await flush();
  let p = posts[posts.length - 1];
  check("Create and move posts the name for this chat", p.url === "/api/folder" && p.body.chatId === "c1" && p.body.name === "Research", JSON.stringify(p));
  check("sheet closes after making it", !sheetOpen());
  check("toast: Moved to new folder \u201CResearch\u201D", byId["toast-msg"].textContent === "Moved to new folder \u201CResearch\u201D", byId["toast-msg"].textContent);
  const made = ctx.lastData.folders.filter((x) => x.name === "Research")[0];
  check("the new folder shows on the phone at once", !!made);
  check("the chat is in it locally", made && c.folderId === made.id, c.folderId);
  check("toast offers Undo", !byId["toast-undo"].hidden && typeof byId["toast-undo"].onclick === "function");

  byId["toast-undo"].onclick();
  await flush();
  p = posts[posts.length - 1];
  check("Undo posts the folder undo with where it was", p.url === "/api/folder/undo" && p.body.chatId === "c1"
    && made && p.body.folderId === made.id && p.body.prevFolderId === null, JSON.stringify(p));
  check("Undo: back in No folder", c.folderId === null && byId["toast-msg"].textContent === "Back in No folder", byId["toast-msg"].textContent);
  check("Undo: the empty new folder is gone from the phone", !ctx.lastData.folders.some((x) => x.name === "Research"));

  // an existing name reuses the folder; the toast says plain "Moved to"
  ctx.openMove(c);
  moveOptions()[moveOptions().length - 1].onclick();
  f = form();
  type(f, "FOLDER B");
  f.input.onkeydown({ key: "Enter", preventDefault() {} });   // Enter submits too
  await flush();
  p = posts[posts.length - 1];
  check("Enter submits the form", p.url === "/api/folder" && p.body.name === "FOLDER B", JSON.stringify(p));
  check("an existing name: toast says Moved to Folder B", byId["toast-msg"].textContent === "Moved to Folder B", byId["toast-msg"].textContent);
  check("an existing name: no new folder on the phone", ctx.lastData.folders.length === 2, ctx.lastData.folders.map((x) => x.name));

  // Back returns to the list
  c.folderId = null;
  ctx.openMove(c);
  moveOptions()[moveOptions().length - 1].onclick();
  form().back.onclick();
  check("Back returns to the folder list", byId["move-title"].textContent === "Dark mode"
    && byId["move-acts"].hidden === false && moveOptions().length === 4, byId["move-title"].textContent);
  ctx.closeMove();

  // a save failure keeps the sheet open with the reason under the field
  folderResult = { error: "Couldn't make it. Kiro's folders file couldn't be read, so nothing changed. Try again, or make the folder in Kiro." };
  ctx.openMove(c);
  moveOptions()[moveOptions().length - 1].onclick();
  f = form();
  type(f, "Plans");
  f.create.onclick();
  await flush();
  check("save failure: the sheet stays open", sheetOpen());
  check("save failure: the reason shows under the field", f.msg.className === "nf-error" && f.msg.attrs.role === "alert"
    && f.msg.textContent.indexOf("Couldn't make it.") === 0, f.msg.className + " / " + f.msg.textContent);
  check("save failure: both buttons usable again", f.create.disabled === false && f.back.disabled === false);
  folderResult = { error: "not found", status: 404 };   // a server from before this feature
  f.create.onclick();
  await flush();
  check("an old server: says the Mac's server needs a restart", f.msg.textContent.indexOf("needs a restart") >= 0, f.msg.textContent);
  folderResult = { ok: true };
  ctx.closeMove();

  // a project with no folders still offers New folder
  FOLDERS = [];
  ctx.pollList();
  await flush();
  ctx.openMove(ctx.lastData.chats[0]);
  const opts3 = moveOptions();
  check("no folders: No folder and New folder are offered", opts3.length === 2 && optLabel(opts3[0]) === "No folder"
    && optLabel(opts3[1]) === "New folder", opts3.map(optLabel));
  check("no folders: the old 'make one in Kiro' note is gone", !byId["move-list"].children.some((e) => (e.textContent || "").indexOf("Session Folders tab") >= 0));
  ctx.closeMove();

  // a server error on a move surfaces in the toast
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
