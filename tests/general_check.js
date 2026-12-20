// Checks two things that only show on someone else's Mac, with web/app.js loaded
// headless (a small DOM stub and a fake server; no browser, nothing real touched):
//  - without the Session Folders extension the chat list has no folder headings and
//    a long press does nothing; with it (or from an older server that doesn't say)
//    everything is as before;
//  - the side menu notes a Kiro version other than the one Kiro Phone was tested
//    with, and shows nothing when they match.
// Run: node tests/general_check.js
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
  appendChild(c) {   // like the real DOM, a fragment hands over its children
    if (c && c.tagName === "#fragment") { c.children.forEach((x) => this.children.push(x)); c.children = []; return c; }
    this.children.push(c); return c;
  }
  addEventListener() {}
  focus() {}
  blur() {}
}

function load(chatsReply, projectsReply) {
  const byId = {};
  const document = {
    hidden: false, body: { scrollHeight: 0 },
    getElementById: (id) => byId[id] || (byId[id] = new El(id)),
    createElement: (t) => new El("", t),
    createTextNode: (t) => { const e = new El("", "#text"); e.textContent = t; return e; },
    createDocumentFragment: () => new El("", "#fragment"),
    addEventListener() {},
  };
  const store = { kp_project: "pa", kp_filter: "all" };
  const localStorage = { getItem: (k) => (k in store ? store[k] : null), setItem: (k, v) => { store[k] = String(v); } };
  const reply = (data) => Promise.resolve({ ok: true, status: 200, json: () => Promise.resolve(data) });
  function fetch(url, opts) {
    if (opts && opts.method === "POST") return reply({});
    if (url === "/api/projects") return reply(projectsReply);
    if (url.indexOf("/api/chats") === 0) return reply(chatsReply);
    if (url === "/api/state") return reply({ approvals: false, on: [], arming: [], pending: [] });
    return Promise.reject(new Error("unexpected " + url));
  }
  const ctx = vm.createContext({
    document, localStorage, fetch, console,
    window: { scrollTo() {}, innerHeight: 800, scrollY: 0, navigator: {} },
    navigator: {}, setInterval: () => 1, clearInterval() {}, setTimeout, clearTimeout,
  });
  vm.runInContext(fs.readFileSync(path.join(__dirname, "..", "web", "app.js"), "utf8"), ctx, { filename: "app.js" });
  return { ctx, byId };
}

const flush = () => new Promise((r) => setTimeout(r, 30));
const fails = [];
function check(name, ok, info) { console.log((ok ? "PASS " : "FAIL ") + name + (ok || info == null ? "" : "  [" + info + "]")); if (!ok) fails.push(name); }

const CHATS = [
  { id: "c1", title: "Dark mode", state: "idle", ago: "1m ago", preview: "hi", folderId: "f1" },
  { id: "c2", title: "Login page", state: "idle", ago: "2m ago", preview: "yo", folderId: null },
];
const FOLDERS = [{ id: "f1", name: "Folder A" }];
const PROJ = { projects: [{ key: "pa", name: "projA", chats: 2, working: 0, needs: 0, approvable: false, left: null, until: null }] };
const chatsReply = (extra) => Object.assign({ chats: CHATS, folders: FOLDERS, project: { key: "pa", approvable: false, left: null },
  state: { approvals: false, on: [], arming: [], pending: [] } }, extra);
const headings = (byId) => byId.list.children.filter((e) => e.className === "folder");
const cards = (byId) => byId.list.children.filter((e) => e.className === "card");

(async () => {
  // 1. no Session Folders on the Mac
  let { ctx, byId } = load(chatsReply({ foldersAvailable: false }), PROJ);
  await flush();
  check("no Session Folders: no folder headings", headings(byId).length === 0, headings(byId).length);
  check("no Session Folders: every chat in one plain list", cards(byId).length === 2, cards(byId).length);
  check("no Session Folders: the home's summary says nothing needs you",
    byId["hero-sum"].textContent === "Nothing needs you" && byId["hero-name"].textContent === "projA",
    byId["hero-name"].textContent + " / " + byId["hero-sum"].textContent);
  const card = cards(byId)[0];
  card.oncontextmenu({ preventDefault() {} });
  // since 21 Dec a hold offers Pin Session and Archive Session; without Session Folders, no Move to folder
  const actsNoF = ((byId["move-acts"] || {}).children || []).map((e) => (e.children && e.children.length ? e.children.map((c) => c.textContent).join("") : e.textContent));
  check("no Session Folders: a long press offers Pin and Archive, no Move to folder", (byId["move-sheet"] || { className: "" }).className.indexOf("open") >= 0
        && JSON.stringify(actsNoF) === JSON.stringify(["Pin Session", "Archive Session"]) && !((byId["move-list"] || {}).children || []).length, JSON.stringify(actsNoF));
  check("no Session Folders: a tap still opens the chat", typeof card.onclick === "function");

  // 2. Session Folders installed: exactly as before
  ({ ctx, byId } = load(chatsReply({ foldersAvailable: true }), PROJ));
  await flush();
  check("with Session Folders: folder headings as before", headings(byId).length === 2, headings(byId).length);
  check("with Session Folders: the home's summary is the same",
    byId["hero-sum"].textContent === "Nothing needs you", byId["hero-sum"].textContent);
  const fcard = headings(byId)[0].children[1].children[0];
  fcard.oncontextmenu({ preventDefault() {} });
  check("with Session Folders: a long press opens Move to folder", byId["move-sheet"].className.indexOf("open") >= 0);

  // 3. an older server that doesn't say: as before
  ({ ctx, byId } = load(chatsReply({}), PROJ));
  await flush();
  check("older server (no foldersAvailable): folder headings as before", headings(byId).length === 2, headings(byId).length);

  // 4. Kiro version note
  ({ ctx, byId } = load(chatsReply({}), Object.assign({}, PROJ, { kiro: { version: "1.6.42", tested: "1.6.42", differs: false } })));
  await flush();
  check("same Kiro version: no note", byId["kiro-note"].hidden === true);
  ({ ctx, byId } = load(chatsReply({}), Object.assign({}, PROJ, { kiro: { version: "1.7.0", tested: "1.6.42", differs: true } })));
  await flush();
  check("another Kiro version: the side menu says so", byId["kiro-note"].hidden === false
    && byId["kiro-note"].textContent.indexOf("tested with Kiro 1.6.42. This Mac has 1.7.0") >= 0, byId["kiro-note"].textContent);
  ({ ctx, byId } = load(chatsReply({}), PROJ));
  await flush();
  check("older server (no kiro field): no note", byId["kiro-note"].hidden === true);

  console.log(fails.length ? "\n" + fails.length + " FAILED" : "\nALL PASSED");
  process.exit(fails.length ? 1 : 0);
})();
